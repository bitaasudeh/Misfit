"""fcvm: minimal Firecracker microVM driver for the agent-vs-serverless study.

build_rootfs(image, out)      docker image -> ext4 with /sbin/fc-agent as init
VM(...)                       boot a microVM, exec commands, snapshot/restore, stop
"""
import json, os, shutil, socket, subprocess, tempfile, threading, time, urllib.parse
import http.client

HERE = os.path.dirname(os.path.abspath(__file__))
FC_BIN = shutil.which("firecracker") or "/root/.local/bin/firecracker"
KERNEL = os.path.join(HERE, "vmlinux")
AGENT = os.path.join(HERE, "fc-agent")
RUN = os.environ.get("FC_RUN", "/tmp/fcstudy")
os.makedirs(RUN, exist_ok=True)

_slot_lock = threading.Lock()
_slots_used = set()
_slot_fds = {}
SLOTDIR = "/tmp/fcstudy/slots"   # shared by all processes, whatever their RUN dir
os.makedirs(SLOTDIR, exist_ok=True)


_held = set()   # slots kept by this process across stop()/restore() (snapshot reuse)


def _claim_slot(slot=None):
    """Claim a network slot (tap fct<N>, 172.30.<N>.0/24) across all processes via flock."""
    import fcntl
    with _slot_lock:
        if slot and slot in _held:
            _held.discard(slot); return slot      # we kept it on purpose for this snapshot
        cands = [slot] if slot else range(1, 250)
        for i in cands:
            if i in _slots_used:
                continue
            fd = os.open(os.path.join(SLOTDIR, str(i)), os.O_CREAT | os.O_RDWR, 0o644)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                os.close(fd); continue
            _slots_used.add(i); _slot_fds[i] = fd
            return i
    raise RuntimeError(f"no free network slot (wanted {slot})")


def release_held(i):
    with _slot_lock:
        _held.discard(i)
    _release_slot(i)


def _release_slot(i):
    with _slot_lock:
        _slots_used.discard(i)
        fd = _slot_fds.pop(i, None)
        if fd is not None:
            os.close(fd)


def sh(cmd, check=True, **kw):
    return subprocess.run(cmd, shell=True, check=check, capture_output=True, text=True, **kw)


def build_rootfs(image, out, extra_mb=3072, force=False):
    """Export a docker image into an ext4 file whose init is fc-agent."""
    if os.path.exists(out) and not force:
        return out
    tmp = tempfile.mkdtemp(dir="/tmp", prefix="rootfs-")
    cid = sh(f"docker create {image} /bin/true").stdout.strip()
    try:
        sh(f"docker export {cid} | tar -C {tmp} -xf -")
    finally:
        sh(f"docker rm -f {cid}", check=False)
    os.makedirs(f"{tmp}/sbin", exist_ok=True)
    shutil.copy(AGENT, f"{tmp}/sbin/fc-agent")
    os.chmod(f"{tmp}/sbin/fc-agent", 0o755)
    for d in ("proc", "sys", "dev", "tmp", "run"):
        os.makedirs(f"{tmp}/{d}", exist_ok=True)
    os.chmod(f"{tmp}/tmp", 0o1777)
    used_mb = int(sh(f"du -sm {tmp}").stdout.split()[0])
    size_mb = used_mb + extra_mb
    part = out + ".part"
    sh(f"rm -f {part} && truncate -s {size_mb}M {part} && mkfs.ext4 -q -F -d {tmp} -L root {part}")
    os.rename(part, out)
    sh(f"rm -rf {tmp}")
    return out


class FCError(RuntimeError):
    pass


class _UDS(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=60)
        self.path_ = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.connect(self.path_)
        self.sock = s


class VM:
    """One Firecracker microVM with tap networking and the fc-agent protocol."""

    def __init__(self, rootfs, vcpus=2, mem_mib=4096, copy_rootfs=True, name=None):
        self.slot = _claim_slot()
        self.name = name or f"vm{self.slot}"
        self.dir = os.path.join(RUN, self.name)
        shutil.rmtree(self.dir, ignore_errors=True)
        os.makedirs(self.dir)
        self.tap = f"fct{self.slot}"
        self.host_ip = f"172.30.{self.slot}.1"
        self.guest_ip = f"172.30.{self.slot}.2"
        self.api = os.path.join(self.dir, "api.sock")
        self.vcpus, self.mem_mib = vcpus, mem_mib
        if copy_rootfs:
            self.rootfs = os.path.join(self.dir, "rootfs.ext4")
            sh(f"cp --reflink=auto --sparse=always {rootfs} {self.rootfs}")
        else:
            self.rootfs = rootfs
        self.proc = None
        self.timings = {}
        self.track_dirty = False          # set before boot() to allow Diff snapshots (M1 versioning)

    # ---------------- lifecycle ----------------
    def _net_up(self):
        sh(f"ip link del {self.tap}", check=False)
        sh(f"ip tuntap add dev {self.tap} mode tap && ip addr add {self.host_ip}/24 dev {self.tap} && ip link set {self.tap} up")

    def _api(self, method, path, body=None):
        c = _UDS(self.api)
        c.request(method, path, body=json.dumps(body) if body is not None else None,
                  headers={"Content-Type": "application/json"})
        r = c.getresponse()
        data = r.read()
        c.close()
        if r.status >= 300:
            raise FCError(f"{method} {path} -> {r.status} {data!r}")
        return data

    def _spawn_fc(self):
        log = open(os.path.join(self.dir, "fc.log"), "w")
        self.proc = subprocess.Popen([FC_BIN, "--api-sock", self.api, "--level", "Warning"],
                                     stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        for _ in range(500):
            if os.path.exists(self.api):
                return
            time.sleep(0.002)
        raise FCError("api socket never appeared")

    def boot(self, timeout=60):
        t0 = time.perf_counter()
        self._net_up()
        self._spawn_fc()
        t1 = time.perf_counter()
        args = (f"console=ttyS0 reboot=k panic=1 pci=off quiet loglevel=1 i8042.nokbd i8042.noaux init=/sbin/fc-agent "
                f"ip={self.guest_ip}::{self.host_ip}:255.255.255.0::eth0:off")
        self._api("PUT", "/boot-source", {"kernel_image_path": KERNEL, "boot_args": args})
        self._api("PUT", "/drives/root", {"drive_id": "root", "path_on_host": self.rootfs,
                                           "is_root_device": True, "is_read_only": False})
        self._api("PUT", "/machine-config", {"vcpu_count": self.vcpus, "mem_size_mib": self.mem_mib,
                                             "track_dirty_pages": bool(getattr(self, "track_dirty", False))})
        self._api("PUT", "/network-interfaces/eth0", {"iface_id": "eth0", "host_dev_name": self.tap})
        t2 = time.perf_counter()
        self._api("PUT", "/actions", {"action_type": "InstanceStart"})
        self._wait_agent(timeout)
        t3 = time.perf_counter()
        self.timings = {"vmm_spawn_s": t1 - t0, "configure_s": t2 - t1, "guest_boot_s": t3 - t2, "total_s": t3 - t0}
        return self.timings

    def _wait_agent(self, timeout, via_log=True):
        """Wait until fc-agent accepts connections.

        On a fresh boot, fc-agent prints 'fc-agent: ready' on the serial console (captured in
        fc.log), so poll the log first; a TCP probe before the guest's network is up blocks on
        ARP resolution and would inflate the measured boot time by ~1 s."""
        dl = time.time() + timeout
        logp = os.path.join(self.dir, "fc.log")
        if via_log:
            while time.time() < dl:
                try:
                    with open(logp, "rb") as f:
                        if b"fc-agent: ready" in f.read():
                            break
                except OSError:
                    pass
                time.sleep(0.001)
        while time.time() < dl:
            try:
                with socket.create_connection((self.guest_ip, 7000), timeout=0.05) as s:
                    s.settimeout(2)
                    s.sendall(b"PING\n")
                    if s.recv(16).startswith(b"PONG"):
                        return
            except OSError:
                time.sleep(0.001)
        raise FCError(f"agent not reachable; see {self.dir}/fc.log")

    def pause(self):
        self._api("PATCH", "/vm", {"state": "Paused"})

    def resume(self):
        self._api("PATCH", "/vm", {"state": "Resumed"})

    def snapshot(self, path_prefix, kind="Full"):
        """Full or Diff snapshot (memory + VM state); Diff needs track_dirty at boot and writes only the pages
        dirtied since the previous snapshot. Disk is the rootfs file, copied separately. Leaves the VM paused."""
        t0 = time.perf_counter()
        self.pause()
        self._api("PUT", "/snapshot/create", {"snapshot_type": kind, "snapshot_path": path_prefix + ".vmstate",
                                              "mem_file_path": path_prefix + ".mem"})
        t1 = time.perf_counter()
        return t1 - t0

    @classmethod
    def restore(cls, path_prefix, rootfs, name=None, vcpus=2, mem_mib=4096):
        """Restore a snapshot taken from a VM with the same slot layout.

        Firecracker restores the tap name recorded in the snapshot, so the snapshot's
        source VM slot must be free; we re-create that tap here."""
        meta = json.load(open(path_prefix + ".json"))
        vm = cls.__new__(cls)
        vm.slot = _claim_slot(meta["slot"]); vm.name = name or f"r{vm.slot}"
        vm.dir = os.path.join(RUN, vm.name); shutil.rmtree(vm.dir, ignore_errors=True); os.makedirs(vm.dir)
        vm.tap = f"fct{vm.slot}"; vm.host_ip = f"172.30.{vm.slot}.1"; vm.guest_ip = f"172.30.{vm.slot}.2"
        vm.api = os.path.join(vm.dir, "api.sock"); vm.vcpus = vcpus; vm.mem_mib = mem_mib
        vm.rootfs = meta["rootfs"]
        if rootfs and rootfs != meta["rootfs"]:
            sh(f"cp --reflink=auto --sparse=always {rootfs} {meta['rootfs']}")
        vm.proc = None
        t0 = time.perf_counter()
        vm._net_up(); vm._spawn_fc()
        t1 = time.perf_counter()
        vm._api("PUT", "/snapshot/load", {"snapshot_path": path_prefix + ".vmstate",
                                          "mem_backend": {"backend_type": "File", "backend_path": path_prefix + ".mem"},
                                          "enable_diff_snapshots": False, "resume_vm": True})
        vm._wait_agent(30, via_log=False)
        t2 = time.perf_counter()
        vm.timings = {"vmm_spawn_s": t1 - t0, "load_resume_s": t2 - t1, "total_s": t2 - t0}
        return vm

    def save_snapshot(self, path_prefix):
        took = self.snapshot(path_prefix)
        json.dump({"slot": self.slot, "rootfs": self.rootfs}, open(path_prefix + ".json", "w"))
        return took

    def stop(self, keep_dir=False, keep_slot=False):
        """keep_slot=True keeps this process's lock on the network slot so a snapshot of this VM
        can later be restored (Firecracker restores the tap name recorded in the snapshot)."""
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        sh(f"ip link del {self.tap}", check=False)
        if keep_slot:
            with _slot_lock:
                _held.add(self.slot)
        else:
            _release_slot(self.slot)
        if not keep_dir:
            shutil.rmtree(self.dir, ignore_errors=True)

    def vmm_rss_kb(self):
        try:
            for line in open(f"/proc/{self.proc.pid}/status"):
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
        except Exception:
            return -1
        return -1

    # ---------------- agent protocol ----------------
    def _conn(self, timeout=3700):
        return socket.create_connection((self.guest_ip, 7000), timeout=timeout)

    def exec(self, cmd, cwd="/", timeout=300, keep=False, mem_max=0):
        """Run cmd in a fresh guest cgroup. mem_max>0 sets memory.max (bytes) for that cgroup."""
        data_cwd, data_cmd = cwd.encode(), cmd.encode()
        t0 = time.perf_counter()
        with self._conn(timeout=timeout + 60) as s:   # guest enforces `timeout`; this only catches a lost guest
            if mem_max:
                head = f"EXECM {int(timeout)} {1 if keep else 0} {int(mem_max)} {len(data_cwd)} {len(data_cmd)}\n"
            else:
                head = f"EXEC {int(timeout)} {1 if keep else 0} {len(data_cwd)} {len(data_cmd)}\n"
            s.sendall(head.encode() + data_cwd + data_cmd)
            f = s.makefile("rb")
            hdr = f.readline().decode().split()
            if not hdr or hdr[0] != "RESULT":
                raise FCError(f"bad reply {hdr}")
            rc, wall_us, peak, cpu, olen = int(hdr[1]), int(hdr[2]), int(hdr[3]), int(hdr[4]), int(hdr[5])
            ooms = int(hdr[6]) if len(hdr) > 6 else None
            out = f.read(olen).decode("utf-8", "replace")
        rt = time.perf_counter() - t0
        return {"rc": rc, "output": out, "guest_wall_s": wall_us / 1e6, "mem_peak_bytes": peak,
                "cpu_s": cpu / 1e6 if cpu >= 0 else None, "roundtrip_s": rt, "oom_kills": ooms}

    def spawn(self, cmd):
        with self._conn() as s:
            b = cmd.encode()
            s.sendall(f"SPAWN {len(b)}\n".encode() + b)
            return s.makefile("rb").readline().decode().strip()

    def stat(self):
        with self._conn(timeout=10) as s:
            s.sendall(b"STAT\n")
            p = s.makefile("rb").readline().decode().split()
        return {"mem_total_kb": int(p[1]), "mem_avail_kb": int(p[2]), "root_mem_current": int(p[3]),
                "svc_mem_current": int(p[4]), "svc_mem_peak": int(p[5])}

    def sync(self):
        with self._conn() as s:
            s.sendall(b"SYNC\n")
            s.makefile("rb").readline()
