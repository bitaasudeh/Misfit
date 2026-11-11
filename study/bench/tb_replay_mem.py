#!/usr/bin/env python3
"""Replay Terminal-Bench sessions under a fixed memory size per command, without the model.

Every graded session of a `session` run of tb_run.py is re-executed in one microVM: the same commands in the same
order, each under a memory limit of <cap> MiB (cgroup memory.max, no swap), as a function has one configured
memory size. A command fails under a size when the kernel's out-of-memory killer kills one of its processes
("oom"), or when it does not finish within 20 times the time it took live (at least 120 s, at most its live time
limit) although it finished live ("slow": under a tight limit the kernel reclaims the page cache over and over
before it kills anything; the analysis counts a slow command only when its live memory peak was above the limit,
figures/paper_data.py: tb_memcap). The replay of a session stops at the first failed command, because the commands
after it would run in a different state than they did live. No model is called and nothing is graded: the result is
whether, and where, a session's commands outgrow the size.

One JSON line per (session, cap) in <out>/tb_memcap_<run-id>.jsonl.

    FC_RUN=/tmp/fcxfs/run python3 bench/tb_replay_mem.py --run-id tb_opus55_session_r0 --jobs 16
"""
import argparse, json, multiprocessing as mp, os, shlex, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.environ.get("MISFIT_STUDY") or os.path.dirname(HERE)
for p in (os.path.join(STUDY, "bench"), os.path.join(STUDY, "fc"), HERE):   # this folder first
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

ROOT = os.environ.get("MISFIT_LIVE", "/root/misfit-live")
CAPS = [128, 256, 512, 1024, 2048]
# the environment that the harness exports before every command (mini-SWE-agent's mini_textbased.yaml)
HARNESS_ENV = {"PAGER": "cat", "MANPAGER": "cat", "LESS": "-R", "PIP_PROGRESS_BAR": "off", "TQDM_DISABLE": "1"}


def one(job):
    path, cap, task = job
    import fcvm
    import tb_run
    d = json.load(open(path))
    env_vars = {e.split("=", 1)[0]: e.split("=", 1)[1] for e in task["env"] if "=" in e}
    env_vars.update(HARNESS_ENV)
    prefix = tb_run.NET + "".join(f"export {k}={shlex.quote(str(v))}; " for k, v in env_vars.items())
    rec = {"instance_id": d["instance_id"], "cap_mib": cap, "commands": len(d["tool_calls"]), "calls": [],
           "first_fail": None, "fail_kind": None, "t_begin": time.time()}
    vm = None
    try:
        vm = fcvm.VM(task["rootfs"], vcpus=2, mem_mib=4096, name=f"tbmem-{cap}-{d['instance_id'][:40]}")
        vm.boot()
        vm.exec(prefix + "true", cwd="/", timeout=30)
        for i, c in enumerate(d["tool_calls"]):
            live_limit = int(c.get("limit_s") or tb_run.CMD_TIMEOUT)
            limit = int(min(live_limit, max(120, 20 * (c.get("guest_wall_s") or 0))))
            r = vm.exec(prefix + c["command"], cwd=task["workdir"], timeout=limit, keep=True, mem_max=cap << 20)
            row = {"idx": i, "rc": r["rc"], "live_rc": c.get("rc"), "oom_kills": r.get("oom_kills") or 0,
                   "mem_peak_bytes": r["mem_peak_bytes"], "live_mem_peak_bytes": c.get("mem_peak_bytes"),
                   "guest_wall_s": r["guest_wall_s"], "live_guest_wall_s": c.get("guest_wall_s"), "limit_s": limit}
            rec["calls"].append(row)
            kind = "oom" if row["oom_kills"] > 0 else "slow" if r["rc"] == 124 and c.get("rc") != 124 else None
            if kind:
                rec["first_fail"], rec["fail_kind"] = i, kind
                rec["first_fail_command"] = c["command"][:400]
                break
    except Exception as e:
        rec["error"] = str(e)[:400]
    finally:
        if vm is not None:
            vm.stop()
    rec["t_end"] = time.time()
    return rec


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--traces", default=os.path.join(STUDY, "results", "agent"))
    ap.add_argument("--out", default=os.path.join(STUDY, "results"))
    ap.add_argument("--sample", default=os.path.join(ROOT, "tb_all10.json"))
    ap.add_argument("--caps", nargs="+", type=int, default=CAPS)
    ap.add_argument("--jobs", type=int, default=8)
    a = ap.parse_args()
    import analyze_tb as A
    tasks = {t["name"]: t for t in json.load(open(a.sample))["tasks"]}
    out = os.path.join(a.out, f"tb_memcap_{a.run_id}.jsonl")
    done = set()
    if os.path.exists(out):
        for line in open(out):
            r = json.loads(line); done.add((r["instance_id"], r["cap_mib"]))
    jobs = []
    trace_dir = os.path.join(a.traces, a.run_id)
    for fn in sorted(os.listdir(trace_dir)):
        if not fn.endswith(".json"):
            continue
        d = json.load(open(os.path.join(trace_dir, fn)))
        if A.session(d)["stopped"] or d.get("policy") != "session" or d.get("cmd_mem_mib"):
            continue                                        # only sessions that ran to their own end, without a limit
        jobs += [(os.path.join(trace_dir, fn), cap, tasks[d["instance_id"]]) for cap in a.caps
                 if (d["instance_id"], cap) not in done]
    jobs.sort(key=lambda j: j[1])                           # small sizes first: they stop early
    print(f"{len(jobs)} replays", flush=True)
    with mp.get_context("spawn").Pool(a.jobs) as pool, open(out, "a") as f:
        for r in pool.imap_unordered(one, jobs):
            f.write(json.dumps(r) + "\n"); f.flush()
            print(f"{r['instance_id']} {r['cap_mib']} MiB: {len(r['calls'])} of {r['commands']} commands, "
                  f"first failure at {r['first_fail']} ({r['fail_kind']}){' ERROR ' + r['error'] if r.get('error') else ''}", flush=True)
