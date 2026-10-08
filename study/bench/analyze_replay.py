"""E2 / E4 / E5 analysis over replayed tool-call sequences.

A call counts as broken by a policy only if the same-sandbox control reproduced it (control matches the
recording) and the policy did not. This cancels noise both replays share (timestamps, random seeds, etc.).

E2  fresh           stateless FaaS: every call in a new sandbox
    fresh_extstate  stateless FaaS + workspace saved/restored around every call (AgentX/FAME style)
E5  reset           per-call rollback to the pristine snapshot (Groundhog style)
    stateful_census leftovers visible to later calls in the shared session sandbox (SAND style)
E4  memcap:<MB>     fixed per-call memory limit
"""
import collections, glob, json, os, statistics as st, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(pattern):
    out = []
    for f in glob.glob(os.path.join(ROOT, "results", pattern)):
        for l in open(f):
            out.append(json.loads(l))
    return out


def analyze(R, label):
    by = collections.defaultdict(dict)
    for r in R:
        by[(r.get("source", "local"), r["instance_id"])][r["policy"]] = r
    pols = sorted({p for d in by.values() for p in d if p != "stateful_census"},
                  key=lambda p: (p.startswith("memcap"), int(p.split(":")[1]) if ":" in p else 0, p))
    agg = {p: collections.Counter() for p in pols}
    per_session = {p: [] for p in pols}
    costs = collections.defaultdict(list)
    census = []
    for key, d in by.items():
        ctrl = d.get("stateful_census")
        if not ctrl:
            continue
        ok = {c["idx"]: not c["diverged"] for c in ctrl["calls"]}
        cs = [c.get("census") for c in ctrl["calls"] if c.get("census")]
        if cs:
            census.append({"session": key, "first": cs[0], "last": cs[-1],
                           "max_leftover_procs": max(c["leftover_procs"] for c in cs),
                           "max_tmp_entries": max(c["tmp_entries"] for c in cs),
                           "max_changed_outside": max(c["changed_outside_testbed"] for c in cs),
                           "home_growth": cs[-1]["home_entries"] - cs[0]["home_entries"]})
        for p in pols:
            r = d.get(p)
            if not r:
                continue
            n = broken = oom = 0; first_break = None
            for c in r["calls"]:
                if not ok.get(c["idx"], False):
                    continue            # control itself did not reproduce this call: not comparable
                n += 1
                if c["diverged"]:
                    broken += 1
                    if first_break is None:
                        first_break = c["idx"]
                if (c.get("oom_kills") or 0) > 0:
                    oom += 1
                if "start_s" in c:
                    costs[(p, "start_s")].append(c["start_s"])
                for k in ("state_save_s", "state_restore_s", "state_bytes", "copy_disk_s", "call_total_s"):
                    if k in c:
                        costs[(p, k)].append(c[k])
            agg[p].update(calls=n, broken=broken, oom_calls=oom, sessions=1,
                          sessions_broken=1 if broken else 0, sessions_oom=1 if oom else 0)
            per_session[p].append({"session": key, "comparable": n, "broken": broken, "oom": oom,
                                   "first_break": first_break, "total_calls": len(r["calls"])})
    print(f"\n==== {label}: {len(by)} sessions")
    print(f"{'policy':16s} {'sessions':>8s} {'calls':>6s} {'broken':>7s} {'broken%':>8s} {'sess.broken':>12s} {'OOM calls':>10s} {'sess.OOM':>9s}")
    for p in pols:
        a = agg[p]
        if not a["calls"]:
            continue
        print(f"{p:16s} {a['sessions']:8d} {a['calls']:6d} {a['broken']:7d} {100*a['broken']/a['calls']:7.1f}% "
              f"{a['sessions_broken']:6d}/{a['sessions']:<5d} {a['oom_calls']:10d} {a['sessions_oom']:5d}/{a['sessions']}")
    print("per-call cost, median:")
    for (p, k), v in sorted(costs.items()):
        if v:
            print(f"  {p:16s} {k:16s} p50={st.median(v):.4g}  p90={sorted(v)[int(0.9*(len(v)-1))]:.4g}  n={len(v)}")
    if census:
        print("shared-sandbox leakage (census):")
        print(f"  sessions with leftover processes: {sum(1 for c in census if c['max_leftover_procs']>0)}/{len(census)}; "
              f"max {max(c['max_leftover_procs'] for c in census)}")
        print(f"  sessions with files in /tmp: {sum(1 for c in census if c['max_tmp_entries']>0)}/{len(census)}; "
              f"max {max(c['max_tmp_entries'] for c in census)}")
        print(f"  sessions changing files outside /testbed: {sum(1 for c in census if c['max_changed_outside']>0)}/{len(census)}; "
              f"max {max(c['max_changed_outside'] for c in census)}")
    return {"agg": {p: dict(a) for p, a in agg.items()}, "per_session": per_session,
            "costs": {f"{p}|{k}": v for (p, k), v in costs.items()}, "census": census}


if __name__ == "__main__":
    os.makedirs(os.path.join(ROOT, "results", "analysis"), exist_ok=True)
    res = {"published": analyze(load("replay_published_*.jsonl"), "published strong-model trajectories"),
           "local": analyze(load("replay.jsonl"), "local Qwen3-4B trajectories")}
    json.dump(res, open(os.path.join(ROOT, "results", "analysis", "replay.json"), "w"), default=str)
