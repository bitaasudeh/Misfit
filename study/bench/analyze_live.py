#!/usr/bin/env python3
"""Summarise live sessions run with a hosted model (agent_run_api.py) and their replays (replay_live.py).

    python3 bench/analyze_live.py opus55_session_r0 [more run ids]

Prints, per run: how each session ended, where its time went (waiting for the model, running commands, harness),
what the sandbox held between commands, what the session cost, and, when results/replay_live_<run>.jsonl exists,
which commands each stateless policy broke. A command counts as broken only when the control replay reproduced it
and the policy did not, as in the paper (figures/paper_data.py).
"""
import collections, glob, json, os, statistics as st, sys

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.environ.get("MISFIT_STUDY") or os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(STUDY), "figures"))
from paper_data import is_install, pct  # noqa: E402


def med(xs):
    xs = list(xs)
    return st.median(xs) if xs else float("nan")


def sessions(run):
    return [json.load(open(f)) for f in sorted(glob.glob(os.path.join(STUDY, "results", "agent", run, "*.json")))]


def time_split(t):
    """Seconds waiting for the model, running commands and in the harness, between the first model call and the
    last command."""
    steps = [s for s in t["steps"] if s.get("model_call")]
    llm = sum(s["llm_s"] for s in steps); tool = sum(s["tool_s"] for s in steps); har = sum(s["harness_s"] for s in steps)
    return llm, tool, har


def summarise(run):
    T = sessions(run)
    if not T:
        print(run, ": no sessions"); return
    print(f"===== {run}: {len(T)} sessions, policy {T[0].get('policy')}, model {T[0].get('model')}")
    print("%-34s %-16s %5s %5s %7s %6s %6s %6s %5s %7s %7s" % ("task", "exit", "turns", "cmds", "min", "model%", "tool%", "inst", "usd", "RSSmax", "idleMB"))
    rows = []
    for t in T:
        llm, tool, har = time_split(t)
        tot = llm + tool + har
        cmds = [c for c in t["tool_calls"]]
        inst = sum(is_install(c.get("command", "")) for c in cmds)
        samples = t.get("samples", [])
        rss = max((s["vmm_rss_kb"] for s in samples), default=0) / 1024
        # guest memory in use at the samples taken while no command runs
        busy = [(c["t_start"], c["t_end"]) for c in cmds]
        idle = [s["guest_used_kb"] / 1024 for s in samples if not any(a <= s["t"] <= b for a, b in busy)]
        row = dict(iid=t["instance_id"], exit=str(t.get("exit_status"))[:16], turns=len(t["model_calls"]), cmds=len(cmds),
                   minutes=(t["t_end"] - t["t_begin"]) / 60, model=llm / tot if tot else 0, tool=tool / tot if tot else 0,
                   inst=inst, usd=t.get("usd_list", 0.0), rss=rss, idle=med(idle), llm_s=llm, tool_s=tool,
                   waits=[s["llm_s"] for s in t["steps"] if s.get("model_call")],
                   tools=[c["t_end"] - c["t_start"] for c in cmds],
                   tok=dict(unc=sum(m["uncached_tokens"] for m in t["model_calls"]), wr=sum(m["cache_write_tokens"] for m in t["model_calls"]),
                            rd=sum(m["cached_tokens"] for m in t["model_calls"]), out=sum(m["completion_tokens"] for m in t["model_calls"])))
        rows.append(row)
        print("%-34s %-16s %5d %5d %7.1f %5.1f%% %5.1f%% %6d %5.2f %7.0f %7.0f" % (row["iid"], row["exit"], row["turns"], row["cmds"],
              row["minutes"], 100 * row["model"], 100 * row["tool"], inst, row["usd"], rss, row["idle"]))
    W = [w for r in rows for w in r["waits"]]; X = [x for r in rows for x in r["tools"]]
    print("median over sessions: turns %.0f | commands %.0f | minutes %.1f | waiting for the model %.1f%% (min %.1f%%, max %.1f%%) | sessions with an install %d of %d"
          % (med(r["turns"] for r in rows), med(r["cmds"] for r in rows), med(r["minutes"] for r in rows), 100 * med(r["model"] for r in rows),
             100 * min(r["model"] for r in rows), 100 * max(r["model"] for r in rows), sum(r["inst"] > 0 for r in rows), len(rows)))
    print("per turn: model wait median %.1f s, p90 %.1f, max %.1f | command (round trip) median %.3f s, p90 %.2f, max %.1f"
          % (med(W), pct(W, 90), max(W), med(X), pct(X, 90), max(X)))
    if any(r["rss"] for r in rows):
        print("memory: VMM resident peak median %.0f MB (max %.0f) | guest memory in use between commands median %.0f MB"
              % (med(r["rss"] for r in rows if r["rss"]), max(r["rss"] for r in rows), med(r["idle"] for r in rows if r["idle"] == r["idle"])))
    tok = collections.Counter()
    for r in rows:
        tok.update(r["tok"])
    print("tokens: uncached input %d | cache writes %d | cache reads %d | output %d | list-price estimate %.2f USD"
          % (tok["unc"], tok["wr"], tok["rd"], tok["out"], sum(r["usd"] for r in rows)))
    print("exit:", dict(collections.Counter(r["exit"] for r in rows)))
    replays(run, T)


def replays(run, T):
    path = os.path.join(STUDY, "results", f"replay_live_{run}.jsonl")
    if not os.path.exists(path):
        return
    by = collections.defaultdict(dict)
    for line in open(path):
        r = json.loads(line); by[r["instance_id"]][r["policy"]] = r
    cmds = {t["instance_id"]: [c.get("command", "") for c in t["tool_calls"]] for t in T}
    agg = collections.defaultdict(collections.Counter)
    zones = collections.defaultdict(collections.Counter)
    n_ctrl = n_ok = 0
    for iid, d in sorted(by.items()):
        if "stateful_census" not in d:
            continue
        ok = {c["idx"]: not c["diverged"] for c in d["stateful_census"]["calls"]}
        n_ctrl += len(ok); n_ok += sum(ok.values())
        hits = [i for i, c in enumerate(cmds.get(iid, [])) if is_install(c)]
        for p, r in d.items():
            if p == "stateful_census":
                continue
            n = br = 0
            for c in r["calls"]:
                killed = (c.get("oom_kills") or 0) > 0
                if p.startswith("memcap:"):
                    agg[p].update(calls=1, broken=int(killed or (ok.get(c["idx"], False) and bool(c["diverged"]))), oom=int(killed))
                    continue
                if not ok.get(c["idx"], False):
                    continue
                n += 1; br += bool(c["diverged"])
                z = "none" if not hits else "before" if c["idx"] <= hits[0] else "after"
                zones[(p, z)].update(calls=1, broken=int(bool(c["diverged"])))
            if not p.startswith("memcap:"):
                agg[p].update(calls=n, broken=br, sessions=1, sessions_broken=int(br > 0))
    print(f"--- replays of {run}: {len(by)} sessions; the control reproduces {n_ok} of {n_ctrl} commands")
    for p in ("fresh", "fresh_extstate", "reset"):
        a = agg.get(p)
        if a and a["calls"]:
            z = {k: zones[(p, k)] for k in ("before", "after", "none")}
            print("  %-15s broken %4d of %4d (%.1f%%) in %d of %d sessions | up to the first install %d of %d, after it %d of %d, sessions without one %d of %d"
                  % (p, a["broken"], a["calls"], 100 * a["broken"] / a["calls"], a["sessions_broken"], a["sessions"],
                     z["before"]["broken"], z["before"]["calls"], z["after"]["broken"], z["after"]["calls"], z["none"]["broken"], z["none"]["calls"]))
    for p in sorted((k for k in agg if k.startswith("memcap:")), key=lambda k: int(k.split(":")[1])):
        a = agg[p]
        print("  %-15s failed %4d of %4d (%.1f%%), %d killed by the OOM killer" % (p, a["broken"], a["calls"], 100 * a["broken"] / a["calls"], a["oom"]))
    cen = []
    for iid, d in by.items():
        cs = [c["census"] for c in d.get("stateful_census", {}).get("calls", []) if c.get("census")]
        if cs:
            cen.append(dict(outside=max(0, max(c.get("changed_outside_no_pyc") or c["changed_outside_testbed"] for c in cs) - 1),
                            tmp=max(c["tmp_entries"] for c in cs), procs=max(c["leftover_procs"] for c in cs)))
    if cen:
        print("  census: sessions that change files outside the repository %d of %d (median %d files, max %d) | leave files in /tmp %d | leave a process running %d"
              % (sum(c["outside"] > 0 for c in cen), len(cen), med(c["outside"] for c in cen), max(c["outside"] for c in cen),
                 sum(c["tmp"] > 0 for c in cen), sum(c["procs"] > 0 for c in cen)))


if __name__ == "__main__":
    for run in sys.argv[1:]:
        summarise(run)
