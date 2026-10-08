"""E6b: trace-driven KV-cache pressure test.

Replays the recorded conversation histories of N baseline sessions against vLLM at the same time.
Each session sends turn k's full prompt (system + all messages up to that turn), waits the recorded
gap to the next turn (the model's decode time is replaced by generating 1 token, so this measures
prefill and cache reuse only), and records how many prompt tokens came from the prefix cache.
Output: results/e6b.jsonl
"""
import argparse, glob, json, os, threading, time, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "http://127.0.0.1:8000/v1/chat/completions"


def sessions(n_min_turns=10):
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "results", "agent", "baseline", "*.json"))):
        t = json.load(open(f))
        msgs = [m for m in t["messages"] if m["role"] in ("system", "user", "assistant")]
        mc = t["model_calls"]
        if len(mc) < n_min_turns:
            continue
        # prompt for call i = messages before the i-th assistant message
        prompts, idx = [], 0
        for j, m in enumerate(msgs):
            if m["role"] == "assistant":
                prompts.append(msgs[:j])
        gaps = [max(0.0, mc[i + 1]["t_start"] - mc[i]["t_end"]) for i in range(len(mc) - 1)] + [0.0]
        out.append({"id": os.path.basename(f)[:-5], "prompts": prompts[:len(mc)], "gaps": gaps})
    return out


def run_session(s, rows, lock, gap_scale):
    for i, p in enumerate(s["prompts"]):
        body = json.dumps({"model": "qwen3-4b", "messages": p, "max_tokens": 1, "temperature": 0,
                           "chat_template_kwargs": {"enable_thinking": True}}).encode()
        t0 = time.time()
        try:
            r = json.load(urllib.request.urlopen(urllib.request.Request(URL, body, {"Content-Type": "application/json"}), timeout=600))
            u = r["usage"]; cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0) or 0
            rec = {"session": s["id"], "turn": i, "prompt_tokens": u["prompt_tokens"], "cached_tokens": cached,
                   "latency_s": time.time() - t0}
        except Exception as e:
            rec = {"session": s["id"], "turn": i, "error": str(e)[:200]}
        with lock:
            rows.append(rec)
        time.sleep(s["gaps"][i] * gap_scale)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", nargs="+", type=int, default=[1, 2, 4, 6, 8])
    ap.add_argument("--gap-scale", type=float, default=1.0)
    ap.add_argument("--max-turns", type=int, default=40)
    ap.add_argument("--reset", action="store_true",
                    help="empty the prefix cache before each level (needs VLLM_SERVER_DEV_MODE=1)")
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "e6b.jsonl"))
    a = ap.parse_args()
    S = sessions()
    for s in S:
        s["prompts"] = s["prompts"][:a.max_turns]; s["gaps"] = s["gaps"][:a.max_turns]
    S.sort(key=lambda s: -len(s["prompts"]))
    out = open(a.out, "a")
    for n in a.n:
        if a.reset:   # each level starts with an empty prefix cache, so no level inherits the previous one's prefixes
            req = urllib.request.Request(URL.replace("/v1/chat/completions", "/reset_prefix_cache"), b"", method="POST")
            urllib.request.urlopen(req, timeout=60).read()
        rows, lock = [], threading.Lock()
        chosen = S[:n]
        th = [threading.Thread(target=run_session, args=(s, rows, lock, a.gap_scale)) for s in chosen]
        t0 = time.time()
        for t in th:
            t.start(); time.sleep(1.0)
        for t in th:
            t.join()
        ok = [r for r in rows if "error" not in r and r["turn"] > 0]
        hit = sum(r["cached_tokens"] for r in ok) / max(1, sum(r["prompt_tokens"] for r in ok))
        out.write(json.dumps({"n": n, "gap_scale": a.gap_scale, "reset": a.reset, "sessions": [s["id"] for s in chosen],
                              "rows": rows, "wall_s": time.time() - t0}) + "\n"); out.flush()
        print(f"n={n} turns={len(ok)} cache hit={hit:.3f} errors={len(rows)-len(ok)-n} wall={time.time()-t0:.0f}s", flush=True)
