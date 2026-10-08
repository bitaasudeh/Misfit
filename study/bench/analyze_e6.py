"""E6 analysis: GPU-side context state across tool calls under concurrency.

For each LLM call: prompt tokens, tokens served from vLLM's prefix cache, and tokens recomputed.
A drop in cache hit rate as concurrency grows means context was evicted while its session waited
on a tool: the 'second cold start' agents pay on the GPU.
"""
import glob, json, os, statistics as st
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def pct(x, p):
    x = sorted(x)
    if not x:
        return float("nan")
    k = (len(x) - 1) * p / 100; f = int(k); c = min(f + 1, len(x) - 1)
    return x[f] + (x[c] - x[f]) * (k - f)


rows = []
for d in sorted(glob.glob(os.path.join(ROOT, "results", "agent", "e6_*"))):
    T = [json.load(open(f)) for f in glob.glob(os.path.join(d, "*.json"))]
    calls = [m for t in T for m in t["model_calls"]][1:] if T else []
    calls = [m for t in T for m in t["model_calls"][1:]]          # skip each session's first call (cold by definition)
    if not calls:
        continue
    hit = [m["cached_tokens"] / m["prompt_tokens"] for m in calls if m["prompt_tokens"]]
    recomputed = [m["prompt_tokens"] - m["cached_tokens"] for m in calls]
    llm_s = [m["t_end"] - m["t_start"] for m in calls]
    pre = []
    for t in T:
        s = [x for x in t.get("samples", []) if "preemptions" in x]
        if s:
            pre.append(s[-1]["preemptions"] - s[0]["preemptions"])
    kv = [x["kv_usage"] for t in T for x in t.get("samples", []) if "kv_usage" in x]
    name = os.path.basename(d)
    rows.append({"config": name, "sessions": len(T), "llm_calls": len(calls),
                 "cache_hit_p50": pct(hit, 50), "cache_hit_mean": st.mean(hit),
                 "calls_hit_below_50pct": sum(1 for h in hit if h < 0.5) / len(hit),
                 "recomputed_tokens_p50": pct(recomputed, 50), "recomputed_tokens_p90": pct(recomputed, 90),
                 "recomputed_tokens_total": sum(recomputed), "prompt_tokens_total": sum(m["prompt_tokens"] for m in calls),
                 "llm_call_s_p50": pct(llm_s, 50), "llm_call_s_p90": pct(llm_s, 90),
                 "preemptions": max(pre) if pre else None, "kv_usage_p90": pct(kv, 90)})

os.makedirs(os.path.join(ROOT, "results", "analysis"), exist_ok=True)
json.dump(rows, open(os.path.join(ROOT, "results", "analysis", "e6.json"), "w"), indent=1)
for r in rows:
    print(f"{r['config']:10s} sess={r['sessions']} calls={r['llm_calls']:4d} hit p50={r['cache_hit_p50']:.3f} "
          f"mean={r['cache_hit_mean']:.3f} calls<50%hit={100*r['calls_hit_below_50pct']:5.1f}% "
          f"recomputed={r['recomputed_tokens_total']}/{r['prompt_tokens_total']} "
          f"({100*r['recomputed_tokens_total']/r['prompt_tokens_total']:.1f}%) "
          f"llm p50={r['llm_call_s_p50']:.1f}s p90={r['llm_call_s_p90']:.1f}s preempt={r['preemptions']} kv p90={r['kv_usage_p90']:.2f}")
