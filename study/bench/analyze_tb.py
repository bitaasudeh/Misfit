#!/usr/bin/env python3
"""Summarise Terminal-Bench runs of tb_run.py: one line per session, and the totals the paper's claims need.

    python3 bench/analyze_tb.py results/agent/tb_opus55_session_r0 [results/agent/tb_opus55_ffiles_r0 ...]

With two or more runs it also prints the tasks side by side (reward under each run).
"""
import json, os, re, statistics as st, sys

LAMBDA_S = 900
SUBMIT = "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"
RESOLV = "/etc/resolv.conf: No such file or directory"
STOPPED_AT = 1794321772                                       # 2026-11-10 14:42:52 UTC: every run was stopped by hand
INSTALL = re.compile(r"(?:^|[;&|(\s])(?:sudo\s+)?(?:apt(?:-get)?\s+(?:-\S+\s+)*install|pip3?\s+(?:-\S+\s+)*install|python3?\s+-m\s+pip\s+install|"
                     r"uv\s+(?:pip\s+install|add|sync|tool\s+install)|conda\s+install|mamba\s+install|npm\s+(?:install|i)\b|"
                     r"cargo\s+install|gem\s+install|go\s+install|make\s+install|apk\s+add|dnf\s+install|yum\s+install)")
# a lone "&" (not "&&", ">&", "&>", "|&") puts a command in the background; so do nohup, setsid and service managers
BACKGROUND = re.compile(r"(?<![&>|<\\])&(?![&>])|\bnohup\b|\bsetsid\b|--daemon\b|\bservice\s+\S+\s+(?:re)?start|systemctl\s+(?:re)?start")


def strip_heredocs(cmd):
    """The text of a command without the bodies of its here-documents (they are data, not commands)."""
    out, lines, i = [], cmd.split("\n"), 0
    while i < len(lines):
        out.append(lines[i])
        m = re.search(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?", lines[i])
        if m:
            end = m.group(1); i += 1
            while i < len(lines) and lines[i].strip() != end:
                i += 1
        i += 1
    return "\n".join(out)


def med(xs):
    xs = [x for x in xs if x is not None]
    return st.median(xs) if xs else float("nan")


def load(run_dir):
    rows = []
    for fn in sorted(os.listdir(run_dir)):
        if fn.endswith(".json"):
            rows.append(json.load(open(os.path.join(run_dir, fn))))
    return rows


def is_submit(command):
    """The harness's last step, which only hands in the result: not a tool call (replay.py leaves it out too)."""
    return (command or "").strip().startswith("echo " + SUBMIT)


def session(d):
    calls = [c for c in d.get("tool_calls") or [] if not is_submit(c.get("command"))]
    mcalls = d.get("model_calls") or []
    t0 = d.get("t_begin"); t1 = d.get("t_agent_end") or d.get("t_end")
    wall = (t1 - t0) if t0 and t1 else float("nan")
    llm = sum(c["t_end"] - c["t_start"] for c in mcalls)
    tool = sum(c["t_end"] - c["t_start"] for c in d.get("tool_calls") or [])
    run = [c.get("guest_wall_s") or 0.0 for c in calls]
    peaks = [c.get("mem_peak_bytes") or 0 for c in calls if c.get("mem_peak_bytes")]
    cmds = [strip_heredocs(c.get("command", "")) for c in calls]
    inst = [i for i, c in enumerate(cmds) if INSTALL.search(c)]
    bg = [i for i, c in enumerate(cmds) if BACKGROUND.search(c)]
    keys = ("start_s", "state_restore_s", "state_save_s")          # what a stateless policy adds to a command
    over = [sum(c.get(k) or 0.0 for k in keys) for c in calls if any(c.get(k) for k in keys)]
    cen = d.get("census") or {}
    filt = sum(1 for c in mcalls if c.get("finish_reason") == "content_filter")
    # Sessions that say nothing about a policy are set aside, with the reason:
    #   filter  the provider's safety filter cut the model's last replies and the harness gave up
    #   api     the model's API refused the session (for example a suspended model)
    #   killed  the session was in flight when all runs were stopped by hand (STOPPED_AT): its microVM was killed
    #   disk    the task's tests could not be installed because the root file system was full (the first pass
    #           ran on images with 4,096 MB free; the tasks declare 10,240 MB)
    #   dns     the harness's own resolver line failed: a package had made /etc/resolv.conf a link into /run,
    #           which is empty after the restart of the keep-the-disk policy (a platform would set DNS at boot)
    status = str(d.get("exit_status"))
    why = None
    if filt and status == "RepeatedFormatError" and mcalls[-1].get("finish_reason") == "content_filter":
        why = "filter"
    elif status == "GuardStop":                                # tb_run.py's guard ended the session
        why = "filter" if mcalls and mcalls[-1].get("finish_reason") == "content_filter" else "api"
    elif status.startswith("Error:"):
        why = "api" if "PermissionDenied" in status or "RateLimit" in status or "APIError" in status or "Authentication" in status else "error"
    elif (d.get("t_begin") or 0) < STOPPED_AT < (d.get("t_end") or 0):
        why = "killed"
    elif d.get("reward") != 1:
        tail = re.sub(r"[^\x20-\x7e]+", " ", (d.get("verify") or {}).get("tail") or "")      # uv wraps its messages in a box
        tail = re.sub(r"\s+", " ", tail)
        if "No space left on device" in tail or "os error 28" in tail:
            why = "disk"
        elif RESOLV in tail or "Could not resolve host" in tail or any(RESOLV in (m.get("content") or "") for m in d.get("messages") or []
                                                                         if m.get("role") == "user"):
            why = "dns"
    stopped = why is not None
    samples = d.get("samples") or []
    policy = d.get("policy") + (f"_cap{d['cmd_mem_mib']}" if d.get("cmd_mem_mib") else "") + ("_told" if d.get("told") else "")
    label = {"filter": "FilterStopped", "api": "ApiRefused", "error": "HarnessError", "disk": "DiskFull", "dns": "NoResolver",
             "killed": "StoppedByHand"}
    return dict(name=d["instance_id"], policy=policy, status=label[why] if stopped else d.get("exit_status"),
                reward=None if stopped else d.get("reward"), filtered=filt, stopped=stopped, why=why,
                steps=len(d.get("steps") or []), cmds=len(calls), wall_s=wall, limit_s=d.get("wall_limit"),
                llm_s=llm, tool_s=tool, wait_share=llm / wall if wall and wall == wall and wall > 0 else float("nan"),
                run_s=run, replies=[c["t_end"] - c["t_start"] for c in mcalls],      # every command and every reply
                reply_s=med([c["t_end"] - c["t_start"] for c in mcalls]),
                cmd_med_s=med(run), cmd_max_s=max(run) if run else 0.0, cmd_over_60=sum(r > 60 for r in run),
                cmd_timeouts=sum(1 for c in calls if c.get("rc") == 124),
                # commands that ran into the per-command limit itself (900 s, a Lambda call's maximum), not into the
                # end of the session
                cmd_at_limit=sum(1 for c in calls if c.get("rc") == 124 and (c.get("limit_s") or 0) >= LAMBDA_S),
                peak_med=med(peaks), peak_max=max(peaks) if peaks else 0, ooms=sum(c.get("oom_kills") or 0 for c in calls),
                installs=len(inst), first_install=inst[0] if inst else None, background=len(bg),
                overhead_med=med(over) if over else None, overhead_sum=sum(over) if over else 0.0,
                procs=cen.get("procs"), files_outside=cen.get("files_outside"), pyc=cen.get("pyc"), dirs=cen.get("dirs") or {},
                proc_names=cen.get("proc_names") or {},
                guest_mb=med([s["guest_used_kb"] / 1024 for s in samples if "guest_used_kb" in s]),
                vmm_peak_mb=max([s["vmm_rss_kb"] / 1024 for s in samples if s.get("vmm_rss_kb", -1) > 0], default=float("nan")),
                usd=d.get("usd_list") or 0.0, verify=(d.get("verify") or {}), difficulty=(d.get("task") or {}).get("difficulty"),
                category=(d.get("task") or {}).get("category"), state_bytes=d.get("state_bytes"))


def show(run_dir):
    rows = [session(d) for d in load(run_dir)]
    if not rows:
        print(f"{run_dir}: no sessions"); return rows
    print(f"\n=== {os.path.basename(run_dir.rstrip('/'))}: {len(rows)} sessions, policy {rows[0]['policy']}")
    print(f"{'task':30s} {'rew':>3s} {'status':14s} {'cmds':>4s} {'min':>5s} {'lim':>4s} {'wait':>5s} {'cmdmax':>7s} {'>60s':>4s} "
          f"{'inst':>4s} {'bg':>3s} {'procs':>5s} {'files':>6s} {'peakMB':>6s} {'usd':>5s}")
    for r in rows:
        print(f"{r['name'][:30]:30s} {'' if r['reward'] is None else int(r['reward']):>3} {str(r['status'])[:14]:14s} {r['cmds']:>4d} "
              f"{r['wall_s'] / 60:>5.1f} {(r['limit_s'] or 0) / 60:>4.0f} {100 * r['wait_share']:>4.0f}% {r['cmd_max_s']:>7.1f} {r['cmd_over_60']:>4d} "
              f"{r['installs']:>4d} {r['background']:>3d} {'' if r['procs'] is None else r['procs']:>5} "
              f"{'' if r['files_outside'] is None else r['files_outside']:>6} {r['peak_max'] / 2**20:>6.0f} {r['usd']:>5.2f}")
    for why, text in (("filter", "the model provider's safety filter ended the session"), ("api", "the model's API refused the session"),
                      ("disk", "the tests could not be installed, the disk was full"),
                      ("dns", "the harness's resolver set-up failed"), ("error", "the harness failed"),
                      ("killed", "in flight when the runs were stopped by hand")):
        names = [r["name"] for r in rows if r["why"] == why]
        if names:
            print(f"set aside, {text}: {len(names)} ({', '.join(names)})")
    rows_all, rows = rows, [r for r in rows if not r["stopped"]]
    n = len(rows)
    solved = sum(1 for r in rows if r["reward"] == 1)
    print(f"solved {solved} of {n}; no reward read for {sum(1 for r in rows if r['reward'] is None)}; "
          f"sessions with a filtered reply that went on: {sum(1 for r in rows if r['filtered'])}")
    print(f"commands per session: median {med([r['cmds'] for r in rows]):.0f}, max {max(r['cmds'] for r in rows)}")
    print(f"session minutes: median {med([r['wall_s'] for r in rows]) / 60:.1f}, max {max(r['wall_s'] for r in rows) / 60:.1f}; "
          f"over {LAMBDA_S // 60} min: {sum(r['wall_s'] > LAMBDA_S for r in rows)} of {n}; "
          f"stopped by the task's time limit: {sum(1 for r in rows if r['status'] == 'TimeExceeded')}")
    print(f"waiting for the model: median {100 * med([r['wait_share'] for r in rows]):.0f}% of the session "
          f"(min {100 * min(r['wait_share'] for r in rows):.0f}%, max {100 * max(r['wait_share'] for r in rows):.0f}%); "
          f"model reply median {med([r['reply_s'] for r in rows]):.1f} s")
    print(f"longest command per session: median {med([r['cmd_max_s'] for r in rows]):.1f} s, max {max(r['cmd_max_s'] for r in rows):.0f} s; "
          f"sessions with a command over 60 s: {sum(r['cmd_over_60'] > 0 for r in rows)}; commands cut by a time limit: {sum(r['cmd_timeouts'] for r in rows)}")
    print(f"sessions that install software: {sum(r['installs'] > 0 for r in rows)} of {n} "
          f"({sum(r['installs'] for r in rows)} commands); sessions that start a background process (by the command text): "
          f"{sum(r['background'] > 0 for r in rows)}")
    if any(r["procs"] is not None for r in rows):
        print(f"at the end of the session: {sum((r['procs'] or 0) > 0 for r in rows)} of {n} leave a process running; "
              f"{sum((r['files_outside'] or 0) > 0 for r in rows)} changed files outside the working directory and /tmp "
              f"(median {med([r['files_outside'] for r in rows if r['files_outside'] is not None]):.0f}, "
              f"max {max((r['files_outside'] or 0) for r in rows)})")
    print(f"largest command memory per session: median {med([r['peak_max'] for r in rows]) / 2**20:.0f} MB, "
          f"max {max(r['peak_max'] for r in rows) / 2**20:.0f} MB; median command {med([r['peak_med'] for r in rows]) / 2**20:.0f} MB; "
          f"commands killed for memory: {sum(r['ooms'] for r in rows)}")
    gm = [r["guest_mb"] for r in rows if r["guest_mb"] == r["guest_mb"]]
    if gm:
        vp = [r["vmm_peak_mb"] for r in rows if r["vmm_peak_mb"] == r["vmm_peak_mb"]]
        ratio = [r["peak_max"] / r["peak_med"] for r in rows if r["peak_med"] and r["peak_med"] == r["peak_med"] and r["peak_med"] > 0]
        print(f"guest memory in use over the session: median {med(gm):.0f} MB; host memory of the microVM at its peak: median {med(vp):.0f} MB, "
              f"max {max(vp):.0f} MB; largest command over median command: {med(ratio):.0f}x at the median, max {max(ratio):.0f}x")
        for cap in (128, 256, 512, 1024, 2048):
            ses = sum(1 for r in rows if r["peak_max"] > cap * 2**20)
            print(f"   sessions with a command whose memory (page cache included) passes {cap} MiB: {ses} of {n}")
    if any(r["overhead_med"] is not None for r in rows):
        print(f"policy cost per command (start, restore, save): median {med([r['overhead_med'] for r in rows]):.2f} s; "
              f"per session {med([r['overhead_sum'] for r in rows]):.0f} s")
    print(f"cost at list price: {sum(r['usd'] for r in rows_all):.2f} USD ({med([r['usd'] for r in rows]):.2f} per session at the median)")
    return rows_all


POLICY_NAME = {"session": "one microVM per session", "fresh_disk": "new microVM per command, disk kept",
               "fresh_files": "new microVM per command, working directory and /tmp kept", "fresh": "new microVM per command, nothing kept"}
ORDER = ["session", "fresh_disk", "fresh_files", "fresh"]


def pooled(runs):
    """All runs together: what each policy solves, task by task, and what a stateless policy costs."""
    by = {}                                                    # policy -> task -> list of sessions (one per repetition)
    for rows in runs:
        for r in rows:
            by.setdefault(r["policy"], {}).setdefault(r["name"], []).append(r)
    caps = sorted((p for p in by if p.startswith("session_cap")), key=lambda p: -int(p[11:]))
    for p in caps:
        POLICY_NAME[p] = f"one microVM per session, {p[11:]} MiB per command"
    for p in list(by):
        if p.endswith("_told"):
            POLICY_NAME[p] = POLICY_NAME[p[:-5]] + ", agent told"
    order = ORDER[:1] + caps + [q for p in ORDER[1:] for q in (p, p + "_told")]
    pols = [p for p in order if p in by]
    names = sorted({n for p in pols for n in by[p]})
    graded = lambda p, n: [r for r in by[p].get(n, []) if not r["stopped"] and r["reward"] is not None]
    print("\n=== all runs together")
    for p in pols:
        g = [r for n in names for r in graded(p, n)]
        st_ = sum(1 for n in names for r in by[p].get(n, []) if r["stopped"])
        print(f"{POLICY_NAME[p]:58s} solved {sum(r['reward'] == 1 for r in g):3d} of {len(g):3d} sessions "
              f"({100 * sum(r['reward'] == 1 for r in g) / max(1, len(g)):.0f}%); set aside {st_}")
    # tasks that every policy graded at least once
    common = [n for n in names if all(graded(p, n) for p in pols)]
    rate = lambda p, n: sum(r["reward"] == 1 for r in graded(p, n)) / len(graded(p, n))
    print(f"tasks graded under every policy: {len(common)} of {len(names)}")
    for p in pols:
        print(f"  {POLICY_NAME[p]:58s} mean solve rate {100 * sum(rate(p, n) for n in common) / max(1, len(common)):.0f}%; "
              f"solved in every repetition {sum(rate(p, n) == 1 for n in common)}; never {sum(rate(p, n) == 0 for n in common)}")
    if "session" in pols and len(pols) > 1:
        print("\ntask                           " + " ".join(f"{p[:11]:>11s}" for p in pols) + "   in the session sandbox: processes left, files outside, installs")
        for n in common:
            s0 = graded("session", n)
            cells = " ".join(f"{sum(r['reward'] == 1 for r in graded(p, n)):>8d}/{len(graded(p, n)):<2d}" for p in pols)
            note = f"procs {max((r['procs'] or 0) for r in s0)}, files {max((r['files_outside'] or 0) for r in s0)}, installs {max(r['installs'] for r in s0)}"
            flag = ""
            if rate("session", n) == 1:
                lost = [p for p in pols[1:] if rate(p, n) == 0]
                flag = "  <- lost under: " + ", ".join(lost) if lost else ""
            print(f"{n[:30]:30s} {cells}   {note}{flag}")
        # among the tasks the session sandbox always solves: what do the stateless policies lose
        base = [n for n in common if rate("session", n) == 1]
        print(f"\ntasks the session sandbox solves in every repetition: {len(base)}")
        for p in pols[1:]:
            lost = [n for n in base if rate(p, n) == 0]; part = [n for n in base if 0 < rate(p, n) < 1]
            print(f"  {POLICY_NAME[p]}: never solves {len(lost)} ({', '.join(lost)}); sometimes {len(part)} ({', '.join(part)})")
        # the price on tasks that every policy solved every time
        allsolved = [n for n in common if all(rate(p, n) == 1 for p in pols)]
        print(f"\ntasks solved under every policy, every time: {len(allsolved)}")
        for p in pols:
            rs = [r for n in allsolved for r in graded(p, n)]
            if rs:
                print(f"  {POLICY_NAME[p]:58s} commands {med([r['cmds'] for r in rs]):.0f} (mean {sum(r['cmds'] for r in rs) / len(rs):.1f}), "
                      f"minutes {med([r['wall_s'] for r in rs]) / 60:.2f} (mean {sum(r['wall_s'] for r in rs) / len(rs) / 60:.2f}), "
                      f"install commands {sum(r['installs'] for r in rs)}, USD {sum(r['usd'] for r in rs) / len(rs):.3f} per session")


if __name__ == "__main__":
    runs = [show(p) for p in sys.argv[1:]]
    if len(runs) > 1:
        pooled(runs)
