#!/usr/bin/env python3
"""Replay live sessions (agent_run_api.py, policy `session`) under the policies of replay.py.

The commands of each live session are re-executed, in order and without the model, in the environment the live
session had (same PATH, same exported variables, internet), under:

  stateful_census   one microVM for all commands: the control, which tells which commands reproduce
  fresh             a new microVM for every command
  fresh_extstate    a new microVM for every command, with the repository's changes and /tmp carried over
  reset             one microVM rolled back to its first snapshot after every command
  memcap:<MiB>      one microVM, every command under a fixed memory limit

One JSON line per (session, policy), in the format of replay.py, with "source" set to the run.

    FC_RUN=/tmp/fcxfs/run python3 bench/replay_live.py --run-id opus55_session --jobs 6
"""
import argparse, json, multiprocessing as mp, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.environ.get("MISFIT_STUDY") or os.path.dirname(HERE)
for p in (os.path.join(STUDY, "bench"), os.path.join(STUDY, "fc"), HERE):   # this folder first
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

POLICIES = ["stateful_census", "fresh", "fresh_extstate", "reset", "memcap:128", "memcap:256", "memcap:512", "memcap:1024"]


def one(job):
    path, policy, source = job
    import replay as rp
    import agent_run_api as live
    tr = json.load(open(path))
    rows = rp.calls_from_trace(tr)
    r = rp.run_policy(tr["instance_id"], rows, policy, env_prefix=live.env_prefix(tr["instance_id"], tr.get("env", "testbed")))
    r["source"] = source
    return r


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--traces", default=os.path.join(STUDY, "results", "agent"))
    ap.add_argument("--out", default=os.path.join(STUDY, "results"))
    ap.add_argument("--policies", nargs="+", default=POLICIES)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    trace_dir = os.path.join(a.traces, a.run_id)
    out = os.path.join(a.out, f"replay_live_{a.run_id}.jsonl")
    done = set()
    if os.path.exists(out):
        for line in open(out):
            d = json.loads(line); done.add((d["instance_id"], d["policy"]))
    jobs = []
    for fn in sorted(os.listdir(trace_dir)):
        if fn.endswith(".json"):
            iid = fn[:-5]
            jobs += [(os.path.join(trace_dir, fn), p, a.run_id) for p in a.policies if (iid, p) not in done]
    with mp.get_context("spawn").Pool(a.jobs) as pool, open(out, "a") as f:
        for r in pool.imap_unordered(one, jobs):
            f.write(json.dumps(r) + "\n"); f.flush()
            dv = sum(c["diverged"] for c in r["calls"])
            print(f"{r['instance_id']} {r['policy']}: {len(r['calls'])} calls, diverged {dv}, {r['policy_total_s']:.0f}s", flush=True)
