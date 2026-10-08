"""E1 analysis: per-call breakdown, serverless invocation vs agent tool call, same host and sandbox.

Inputs : results/serverless.jsonl, results/agent/baseline/*.json
Output : results/analysis/e1.json and printed tables
"""
import glob, json, os, statistics as st, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "results", "analysis")


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return float("nan")
    k = (len(xs) - 1) * p / 100.0
    f = int(k); c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def summ(xs):
    return {"n": len(xs), "p50": pct(xs, 50), "p90": pct(xs, 90), "p99": pct(xs, 99),
            "mean": st.mean(xs) if xs else float("nan"), "max": max(xs) if xs else float("nan")}


def load_agent(run="baseline"):
    return [json.load(open(f)) for f in sorted(glob.glob(os.path.join(ROOT, "results", "agent", run, "*.json")))]


def serverless_summary():
    R = [json.loads(l) for l in open(os.path.join(ROOT, "results", "serverless.jsonl"))]
    cold = [r for r in R if r["kind"] == "cold"]; warm = [r for r in R if r["kind"] == "warm"]
    rest = [r for r in R if r["kind"] == "restore"]
    per_fn_peak = {}
    for r in R:
        if "svc_mem_peak" in r:
            per_fn_peak[r["fn"]] = max(per_fn_peak.get(r["fn"], 0), r["svc_mem_peak"])
    per_fn_cur = {}
    for r in warm:
        per_fn_cur.setdefault(r["fn"], []).append(r["svc_mem_current"])
    ratio = {fn: per_fn_peak[fn] / st.mean(v) for fn, v in per_fn_cur.items() if st.mean(v) > 0}
    return {
        "functions": len({r["fn"] for r in R}),
        "invocations": len(R),
        "vm_boot_s": summ([r["vm_boot_s"] for r in cold]),
        "runtime_ready_s": summ([r["runtime_ready_s"] for r in cold]),
        "cold_total_s": summ([r["cold_total_s"] for r in cold]),
        "warm_exec_s": summ([r["exec_s"] for r in warm]),
        "warm_host_latency_s": summ([r["host_latency_s"] for r in warm]),
        "platform_overhead_warm_s": summ([r["host_latency_s"] - r["exec_s"] for r in warm]),
        "restore_total_s": summ([r["restore_total_s"] for r in rest]),
        "mem_peak_mb": summ([v / 2**20 for v in per_fn_peak.values()]),
        "mem_peak_over_mean": summ(list(ratio.values())),
        "exec_cv_warm": summ([st.pstdev(v) / st.mean(v) for fn in {r["fn"] for r in warm}
                              for v in [[r["exec_s"] for r in warm if r["fn"] == fn]] if st.mean(v) > 0]),
    }


def agent_summary(T):
    steps = [s for t in T for s in t["steps"] if s.get("model_call") and s.get("tool_call")]
    tools = [s["tool_call"] for s in steps]
    models = [s["model_call"] for s in steps]
    sess_total = [t["t_end"] - t["t_begin"] for t in T]
    sess_llm = [sum(s["llm_s"] for s in t["steps"]) for t in T]
    sess_tool = [sum(s["tool_s"] for s in t["steps"]) for t in T]
    sess_harn = [sum(s["harness_s"] for s in t["steps"]) for t in T]
    boot = [t["boot"]["total_s"] for t in T if "boot" in t]
    # idle: sandbox idle between tool calls (model decoding + harness) as a fraction of session time
    idle_frac = []
    for t in T:
        tc = [c for c in t["tool_calls"] if "t_end" in c]
        if len(tc) > 1:
            busy = sum(c["t_end"] - c["t_start"] for c in tc)
            span = tc[-1]["t_end"] - tc[0]["t_start"]
            idle_frac.append(1 - busy / span if span > 0 else 0)
    # memory: peak over mean of guest memory in use across the session timeline
    pm = []
    for t in T:
        u = [s["guest_used_kb"] for s in t.get("samples", []) if "guest_used_kb" in s]
        peaks = [c.get("mem_peak_bytes", 0) or 0 for c in t["tool_calls"]]
        if u:
            base = st.mean(u) * 1024
            pm.append(max(max(u) * 1024, max(peaks) if peaks else 0) / base if base else float("nan"))
    ptok = [m["prompt_tokens"] for m in models]
    cached = [m["cached_tokens"] for m in models]
    return {
        "sessions": len(T), "steps": len(steps),
        "exit_status": {k: sum(1 for t in T if t.get("exit_status") == k) for k in {t.get("exit_status") for t in T}},
        "vm_boot_s": summ(boot),
        "steps_per_session": summ([len(t["steps"]) for t in T]),
        "session_s": summ(sess_total),
        "share_llm": summ([a / (a + b + c) for a, b, c in zip(sess_llm, sess_tool, sess_harn) if a + b + c > 0]),
        "share_tool": summ([b / (a + b + c) for a, b, c in zip(sess_llm, sess_tool, sess_harn) if a + b + c > 0]),
        "share_harness": summ([c / (a + b + c) for a, b, c in zip(sess_llm, sess_tool, sess_harn) if a + b + c > 0]),
        "step_llm_s": summ([s["llm_s"] for s in steps]),
        "step_tool_s": summ([s["tool_s"] for s in steps]),
        "step_harness_s": summ([s["harness_s"] for s in steps]),
        "tool_guest_wall_s": summ([c["guest_wall_s"] for c in tools if "guest_wall_s" in c]),
        "tool_transport_s": summ([c["roundtrip_s"] - c["guest_wall_s"] for c in tools if "roundtrip_s" in c]),
        "tool_mem_peak_mb": summ([c["mem_peak_bytes"] / 2**20 for c in tools if (c.get("mem_peak_bytes") or 0) > 0]),
        "prompt_tokens": summ(ptok),
        "prefix_cache_hit": summ([c / p for c, p in zip(cached, ptok) if p]),
        "recomputed_tokens_per_step": summ([p - c for c, p in zip(cached, ptok)]),
        "sandbox_idle_frac": summ(idle_frac),
        "guest_mem_peak_over_mean": summ(pm),
    }


if __name__ == "__main__":
    run = sys.argv[1] if len(sys.argv) > 1 else "baseline"
    os.makedirs(OUT, exist_ok=True)
    res = {"serverless": serverless_summary(), "agent": agent_summary(load_agent(run))}
    json.dump(res, open(os.path.join(OUT, "e1.json"), "w"), indent=1)
    for side, d in res.items():
        print(f"== {side}")
        for k, v in d.items():
            if isinstance(v, dict) and "p50" in v:
                print(f"  {k:28s} n={v['n']:<6d} p50={v['p50']:.4g}  p90={v['p90']:.4g}  p99={v['p99']:.4g}  max={v['max']:.4g}")
            else:
                print(f"  {k:28s} {v}")
