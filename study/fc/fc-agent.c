/* fc-agent: PID 1 inside a Firecracker guest.
 * Mounts pseudo filesystems, enables cgroup v2 controllers, then serves a tiny
 * line protocol on TCP :7000.
 *
 *   PING\n                                   -> PONG\n
 *   EXEC <timeout_s> <keep> <cwd_len> <cmd_len>\n<cwd><cmd>
 *        runs /bin/bash -c <cmd> in <cwd> inside a fresh cgroup /sys/fs/cgroup/c<N>.
 *        keep=0: everything left in the cgroup is killed after the command exits.
 *        keep=1: leftover processes stay alive (moved to /sys/fs/cgroup/leftover).
 *        -> RESULT <rc> <wall_us> <mem_peak_bytes> <cpu_usec> <out_len>\n<output>
 *   SPAWN <cmd_len>\n<cmd>                   background process in cgroup "svc"
 *        -> SPAWNED <pid>\n
 *   STAT\n -> STAT <MemTotal_kB> <MemAvailable_kB> <root_mem_current> <svc_mem_current> <svc_mem_peak>\n
 *   SYNC\n -> sync(); SYNCED\n
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define CG "/sys/fs/cgroup"
#define MAXOUT (8 * 1024 * 1024)

static long long now_us(void) {
    struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t);
    return (long long)t.tv_sec * 1000000LL + t.tv_nsec / 1000;
}
static int wfile(const char *p, const char *s) {
    int fd = open(p, O_WRONLY); if (fd < 0) return -1;
    int r = write(fd, s, strlen(s)); close(fd); return r < 0 ? -1 : 0;
}
static long long rnum(const char *p) {
    char b[64] = {0}; int fd = open(p, O_RDONLY); if (fd < 0) return -1;
    int n = read(fd, b, sizeof b - 1); close(fd); if (n <= 0) return -1;
    return atoll(b);
}
static long long rkey(const char *p, const char *key) {
    char b[4096] = {0}; int fd = open(p, O_RDONLY); if (fd < 0) return -1;
    int n = read(fd, b, sizeof b - 1); close(fd); if (n <= 0) return -1;
    char *s = strstr(b, key); if (!s) return -1;
    s += strlen(key); while (*s == ' ' || *s == ':' || *s == '\t') s++;
    return atoll(s);
}
static int readn(int fd, char *buf, size_t n) {
    size_t got = 0;
    while (got < n) { ssize_t r = read(fd, buf + got, n - got); if (r <= 0) return -1; got += r; }
    return 0;
}
static int readline(int fd, char *buf, size_t max) {
    size_t i = 0;
    while (i + 1 < max) { char c; ssize_t r = read(fd, &c, 1); if (r <= 0) return -1; if (c == '\n') break; buf[i++] = c; }
    buf[i] = 0; return (int)i;
}
static void writeall(int fd, const char *b, size_t n) {
    while (n) { ssize_t w = write(fd, b, n); if (w <= 0) return; b += w; n -= w; }
}

static void setup_system(void) {
    mkdir("/proc", 0755); mkdir("/sys", 0755); mkdir("/dev", 0755); mkdir("/tmp", 01777); mkdir("/run", 0755);
    mount("proc", "/proc", "proc", 0, NULL);
    mount("sysfs", "/sys", "sysfs", 0, NULL);
    mount("devtmpfs", "/dev", "devtmpfs", 0, NULL);
    mkdir("/dev/pts", 0755); mount("devpts", "/dev/pts", "devpts", 0, NULL);
    mkdir("/dev/shm", 01777); mount("tmpfs", "/dev/shm", "tmpfs", 0, NULL);
    mount("tmpfs", "/run", "tmpfs", 0, NULL);
    mount("cgroup2", CG, "cgroup2", 0, NULL);
    wfile(CG "/cgroup.subtree_control", "+memory +cpu +pids");
    mkdir(CG "/leftover", 0755);
    mkdir(CG "/svc", 0755);
    mkdir(CG "/agent", 0755);
    char pid[32]; snprintf(pid, sizeof pid, "%d", getpid());
    wfile(CG "/agent/cgroup.procs", pid);
    sethostname("fcvm", 4);
    /* loopback */
    if (fork() == 0) { execl("/bin/sh", "sh", "-c", "ip link set lo up 2>/dev/null || ifconfig lo up 2>/dev/null", (char *)0); _exit(0); }
}

static const char *ENVP[] = {
    "PATH=/opt/miniconda3/envs/testbed/bin:/opt/miniconda3/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    "HOME=/root", "LANG=C.UTF-8", "TERM=dumb", "PAGER=cat", "MANPAGER=cat", "PIP_PROGRESS_BAR=off",
    "TQDM_DISABLE=1", "PYTHONUNBUFFERED=1", NULL };

static unsigned long seq = 0;

static void do_exec(int cfd, int timeout, int keep, long long memmax, char *cwd, char *cmd) {
    char cg[128], path[256], pidbuf[32];
    snprintf(cg, sizeof cg, CG "/c%d_%lu", (int)getpid(), ++seq);
    mkdir(cg, 0755);
    if (memmax > 0) { char v[32]; snprintf(v, sizeof v, "%lld", memmax); snprintf(path, sizeof path, "%s/memory.max", cg); wfile(path, v); snprintf(path, sizeof path, "%s/memory.swap.max", cg); wfile(path, "0"); }
    int pfd[2]; if (pipe2(pfd, O_CLOEXEC) < 0) return;
    long long t0 = now_us();
    pid_t pid = fork();
    if (pid == 0) {
        snprintf(pidbuf, sizeof pidbuf, "%d", getpid());
        snprintf(path, sizeof path, "%s/cgroup.procs", cg); wfile(path, pidbuf);
        setsid();
        dup2(pfd[1], 1); dup2(pfd[1], 2);
        int nul = open("/dev/null", O_RDONLY); if (nul >= 0) dup2(nul, 0);
        if (chdir(cwd) != 0) chdir("/");
        signal(SIGPIPE, SIG_DFL);
        execle("/bin/bash", "bash", "-c", cmd, (char *)0, ENVP);
        execle("/bin/sh", "sh", "-c", cmd, (char *)0, ENVP);
        _exit(127);
    }
    close(pfd[1]);
    char *out = malloc(MAXOUT); size_t olen = 0; int status = 0, done = 0, timed_out = 0;
    long long deadline = t0 + (long long)timeout * 1000000LL;
    struct pollfd p = { .fd = pfd[0], .events = POLLIN };
    int eof = 0;
    while (!done || !eof) {
        long long left = deadline - now_us();
        if (left <= 0 && !timed_out) {
            timed_out = 1;
            snprintf(path, sizeof path, "%s/cgroup.kill", cg); wfile(path, "1");
            kill(-pid, SIGKILL);
        }
        int ms = left > 0 ? (int)(left / 1000) + 1 : 50;
        if (ms > 200) ms = 200;
        if (!eof) {
            int r = poll(&p, 1, ms);
            if (r > 0) {
                char buf[65536]; ssize_t n = read(pfd[0], buf, sizeof buf);
                if (n <= 0) eof = 1;
                else if (olen < MAXOUT) { size_t c = (size_t)n; if (olen + c > MAXOUT) c = MAXOUT - olen; memcpy(out + olen, buf, c); olen += c; }
            }
        } else usleep(2000);
        if (!done) { pid_t w = waitpid(pid, &status, WNOHANG); if (w == pid) done = 1; }
        /* background children may hold the pipe open; stop reading once main exits and nothing is pending */
        if (done && !eof) {
            struct pollfd q = { .fd = pfd[0], .events = POLLIN };
            if (poll(&q, 1, 20) <= 0) eof = 1;
        }
    }
    long long wall = now_us() - t0;
    close(pfd[0]);
    snprintf(path, sizeof path, "%s/memory.peak", cg); long long peak = rnum(path);
    snprintf(path, sizeof path, "%s/cpu.stat", cg); long long cpu = rkey(path, "usage_usec");
    snprintf(path, sizeof path, "%s/memory.events", cg); long long ooms = rkey(path, "oom_kill");
    if (keep) {
        /* move survivors to the leftover cgroup */
        char procs[8192] = {0}; snprintf(path, sizeof path, "%s/cgroup.procs", cg);
        int fd = open(path, O_RDONLY);
        if (fd >= 0) { read(fd, procs, sizeof procs - 1); close(fd); }
        for (char *s = strtok(procs, "\n"); s; s = strtok(NULL, "\n")) wfile(CG "/leftover/cgroup.procs", s);
    } else {
        snprintf(path, sizeof path, "%s/cgroup.kill", cg); wfile(path, "1");
    }
    for (int i = 0; i < 100 && rmdir(cg) != 0; i++) usleep(5000);
    int rc = timed_out ? 124 : (WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status));
    char hdr[160];
    int h = snprintf(hdr, sizeof hdr, "RESULT %d %lld %lld %lld %zu %lld\n", rc, wall, peak, cpu, olen, ooms);
    writeall(cfd, hdr, h); writeall(cfd, out, olen);
    free(out);
}

static void do_spawn(int cfd, char *cmd) {
    pid_t pid = fork();
    if (pid == 0) {
        char b[32]; snprintf(b, sizeof b, "%d", getpid()); wfile(CG "/svc/cgroup.procs", b);
        setsid();
        int nul = open("/dev/null", O_RDWR); dup2(nul, 0);
        int lf = open("/tmp/svc.log", O_WRONLY | O_CREAT | O_APPEND, 0644); dup2(lf, 1); dup2(lf, 2);
        execle("/bin/sh", "sh", "-c", cmd, (char *)0, ENVP); _exit(127);
    }
    char r[64]; int n = snprintf(r, sizeof r, "SPAWNED %d\n", pid); writeall(cfd, r, n);
}

static void reap(int s) { (void)s; while (waitpid(-1, NULL, WNOHANG) > 0) {} }

int main(void) {
    if (getpid() == 1) setup_system();
    signal(SIGPIPE, SIG_IGN);
    int ls = socket(AF_INET, SOCK_STREAM, 0);
    int one = 1; setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(7000), .sin_addr.s_addr = htonl(INADDR_ANY) };
    if (bind(ls, (struct sockaddr *)&a, sizeof a) < 0 || listen(ls, 16) < 0) { perror("bind"); for (;;) pause(); }
    fprintf(stderr, "fc-agent: ready\n");
    signal(SIGCHLD, reap);
    for (;;) {
        reap(0);
        int c = accept(ls, NULL, NULL); if (c < 0) continue;
        pid_t h = fork();                       /* one handler process per connection */
        if (h != 0) { close(c); continue; }
        close(ls);
        signal(SIGCHLD, SIG_DFL);
        setsockopt(c, IPPROTO_TCP, 1 /*TCP_NODELAY*/, &one, sizeof one);
        char line[512];
        while (readline(c, line, sizeof line) >= 0) {
            if (!strncmp(line, "PING", 4)) { writeall(c, "PONG\n", 5); }
            else if (!strncmp(line, "SYNC", 4)) { sync(); writeall(c, "SYNCED\n", 7); }
            else if (!strncmp(line, "STAT", 4)) {
                char r[256];
                int n = snprintf(r, sizeof r, "STAT %lld %lld %lld %lld %lld\n",
                    rkey("/proc/meminfo", "MemTotal"), rkey("/proc/meminfo", "MemAvailable"),
                    rnum(CG "/memory.current") < 0 ? rkey("/proc/meminfo", "Active") : rnum(CG "/memory.current"),
                    rnum(CG "/svc/memory.current"), rnum(CG "/svc/memory.peak"));
                writeall(c, r, n);
            }
            else if (!strncmp(line, "EXEC ", 5)) {
                int to = 0, keep = 0; size_t cl = 0, ml = 0;
                if (sscanf(line + 5, "%d %d %zu %zu", &to, &keep, &cl, &ml) != 4) break;
                char *cwd = calloc(1, cl + 1), *cmd = calloc(1, ml + 1);
                if (readn(c, cwd, cl) || readn(c, cmd, ml)) { free(cwd); free(cmd); break; }
                do_exec(c, to > 0 ? to : 3600, keep, 0, cwd, cmd);
                free(cwd); free(cmd);
            }
            else if (!strncmp(line, "EXECM ", 6)) {
                int to = 0, keep = 0; long long mm = 0; size_t cl = 0, ml = 0;
                if (sscanf(line + 6, "%d %d %lld %zu %zu", &to, &keep, &mm, &cl, &ml) != 5) break;
                char *cwd = calloc(1, cl + 1), *cmd = calloc(1, ml + 1);
                if (readn(c, cwd, cl) || readn(c, cmd, ml)) { free(cwd); free(cmd); break; }
                do_exec(c, to > 0 ? to : 3600, keep, mm, cwd, cmd);
                free(cwd); free(cmd);
            }
            else if (!strncmp(line, "SPAWN ", 6)) {
                size_t ml = 0; if (sscanf(line + 6, "%zu", &ml) != 1) break;
                char *cmd = calloc(1, ml + 1); if (readn(c, cmd, ml)) { free(cmd); break; }
                do_spawn(c, cmd); free(cmd);
            }
            else break;
        }
        close(c);
        _exit(0);
    }
}
