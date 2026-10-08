"""E3: keep-alive policies, applied to both workloads with the same code.

Serverless input : Azure Functions 2019 trace, day 1 (per-minute invocation counts per function;
                   Shahrad et al., ATC'20). Idle times are measured in 1-minute bins, as in that paper.
Agent input      : our baseline trajectories: the start time of every tool call in a session.
                   An agent sandbox is 'idle' between the end of one tool call and the start of the next
                   (while the model decodes and the harness runs).

Policies (same definitions for both sides)
  ttl:<s>     keep the sandbox for <s> seconds after its last use, then unload it (fixed keep-alive)
  hybrid      Shahrad et al. hybrid histogram: per app, 1-minute idle-time histogram over a 4-hour range;
              pre-warm at the 5th percentile, keep alive until the 99th; falls back to a 10-minute TTL
              until 10 idle times have been seen or while the histogram is not representative (CV < 2)
  zero        unload immediately after every call (Aries' per-call teardown)

Per session / app we count: calls, cold starts, loaded-but-idle seconds (wasted memory time).
Consequence of a cold start (measured on this host, see results/serverless.jsonl and fc snapshot tests):
  serverless : fresh microVM boot + runtime ready   (state lives outside, nothing is lost)
  agent      : the sandbox holds the session state, so a cold start must restore it from a snapshot:
               snapshot on unload + restore on the next call
"""
import argparse, csv, glob, json, math, os, statistics as st
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Hybrid:
    """Shahrad et al. hybrid histogram policy with incremental statistics.
    Idle times in minutes; 4-hour in-bounds range; pre-warm at p5 (-10%), keep-alive to p99 (+10%);
    fixed 10-minute keep-alive until 10 idle times are seen or while CV < 2."""
    def __init__(self):
        import bisect
        self.bisect = bisect; self.s = []; self.n_all = 0; self.sum = 0.0; self.sq = 0.0

    def add(self, x):
        self.n_all += 1
        if x <= 240:
            self.bisect.insort(self.s, x); self.sum += x; self.sq += x * x

    def times(self):
        n = len(self.s)
        if self.n_all < 10 or n == 0:
            return 0.0, 600.0
        mean = self.sum / n; var = max(0.0, self.sq / n - mean * mean)
        if mean <= 0 or (var ** 0.5) / mean < 2:
            return 0.0, 600.0
        p5 = self.s[int(0.05 * n)]; p99 = self.s[min(n - 1, int(math.ceil(0.99 * n)) - 1)]
        return p5 * 60 * 0.9, (p99 - p5) * 60 * 1.1 + 60


def simulate(arrivals, busy, policy):
    """arrivals: sorted call start times (s). busy: per-call busy duration (s).
    Returns cold starts, idle-but-loaded seconds, total loaded seconds."""
    cold = 0; idle_loaded = 0.0; loaded = 0.0
    hy = Hybrid() if policy == "hybrid" else None
    last_end = None
    for i, t in enumerate(arrivals):
        warm = False
        if last_end is not None:
            gap = max(0.0, t - last_end)
            if policy.startswith("ttl:"):
                ttl = float(policy.split(":")[1]); warm = gap <= ttl; idle_loaded += min(gap, ttl)
            elif policy == "hybrid":
                pw, ka = hy.times()
                if pw <= 0:
                    warm = gap <= ka; idle_loaded += min(gap, ka)
                else:  # unloaded after the call, pre-warmed at last_end + pw, kept for ka
                    warm = pw <= gap <= pw + ka; idle_loaded += max(0.0, min(gap, pw + ka) - pw)
                hy.add(gap / 60.0)
        if not warm:
            cold += 1
        last_end = t + busy[i]
        loaded += busy[i]
    return cold, idle_loaded, loaded + idle_loaded


def agent_sessions(trace_dir):
    out = []
    for fn in sorted(glob.glob(os.path.join(trace_dir, "*.json"))):
        tr = json.load(open(fn))
        tc = [c for c in tr.get("tool_calls", []) if "t_start" in c]
        if len(tc) < 2:
            continue
        arr = [c["t_start"] for c in tc]; busy = [c["t_end"] - c["t_start"] for c in tc]
        llm = [(c["t_start"], c["t_end"], c["prompt_tokens"]) for c in tr.get("model_calls", [])]
        out.append({"id": os.path.basename(fn)[:-5], "arrivals": arr, "busy": busy, "llm": llm,
                    "span": arr[-1] + busy[-1] - arr[0]})
    return out


def published_sessions():
    """Sessions from published trajectories (production API models). Only command-completion timestamps
    are recorded, so each call is placed at its completion time with zero busy time: the sandbox gap
    therefore also contains the (short) tool time, a slight overestimate of idle time."""
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "traces", "published", "*", "*.json"))):
        t = json.load(open(f))
        ts = [r["timestamp"] for r in t["rows"] if r.get("timestamp")]
        if len(ts) < 2:
            continue
        run = os.path.basename(os.path.dirname(f)).replace("20260217_mini-v2.0.0_", "")
        out.append({"id": f"{run}/{t['instance_id']}", "arrivals": ts, "busy": [0.0] * len(ts), "llm": [],
                    "span": ts[-1] - ts[0]})
    return out


def serverless_apps(csv_path, dur_path, max_apps=0):
    durs = {}
    with open(dur_path) as f:
        for r in csv.DictReader(f):
            durs[r["HashFunction"]] = float(r["Average"]) / 1000.0
    apps = {}
    with open(csv_path) as f:
        rd = csv.reader(f); hdr = next(rd)
        for row in rd:
            counts = list(map(int, row[4:]))
            a = apps.setdefault(row[1], {"counts": [0] * 1440, "dur": []})
            for i, c in enumerate(counts):
                a["counts"][i] += c
            if row[2] in durs:
                a["dur"].append(durs[row[2]])
    out = []
    for k, a in apps.items():
        mins = [i for i, c in enumerate(a["counts"]) if c > 0]
        if len(mins) < 2:
            continue
        d = min(60.0, st.median(a["dur"])) if a["dur"] else 1.0
        # one arrival per active minute (1-minute resolution, as in Shahrad et al.); busy = median duration
        out.append({"id": k, "arrivals": [m * 60.0 for m in mins], "busy": [d] * len(mins),
                    "invocations": sum(a["counts"])})
        if max_apps and len(out) >= max_apps:
            break
    return out


def run(units, policies, side):
    rows = []
    for u in units:
        for p in policies:
            cold, idle, loaded = simulate(u["arrivals"], u["busy"], p)
            rows.append({"side": side, "unit": u["id"], "policy": p, "calls": len(u["arrivals"]),
                         "cold": cold, "cold_frac": cold / len(u["arrivals"]), "idle_loaded_s": idle,
                         "loaded_s": loaded, "busy_s": sum(u["busy"]),
                         "idle_frac_of_loaded": idle / loaded if loaded else 0})
    return rows


def prompt_cache_misses(sess, ttl=300):
    """GPU side: count LLM calls whose previous call on the same session ended > ttl seconds earlier
    (a provider prompt cache with a fixed TTL, e.g. 5 min), and the prompt tokens recomputed."""
    miss = 0; tokens = 0
    for i in range(1, len(sess["llm"])):
        if sess["llm"][i][0] - sess["llm"][i - 1][1] > ttl:
            miss += 1; tokens += sess["llm"][i][2]
    return miss, tokens


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace-dir", default=os.path.join(ROOT, "results", "agent", "baseline"))
    ap.add_argument("--azure-day", default="d01")
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "e3_keepalive.jsonl"))
    a = ap.parse_args()
    tdir = os.path.join(ROOT, "traces")
    sl = serverless_apps(os.path.join(tdir, f"invocations_per_function_md.anon.{a.azure_day}.csv"),
                         os.path.join(tdir, f"function_durations_percentiles.anon.{a.azure_day}.csv"))
    ag = agent_sessions(a.trace_dir)
    pols = ["zero", "ttl:10", "ttl:60", "ttl:300", "ttl:600", "ttl:900", "hybrid"]
    pub = published_sessions()
    rows = run(sl, pols, "serverless") + run(ag, pols, "agent") + run(pub, pols, "agent-published")
    # pause sensitivity: synthetic human pauses inserted every 10 tool calls (clearly marked synthetic)
    for pause in (60, 300, 900):
        mod = []
        for s in ag:
            shift = 0.0; arr = []
            for i, t in enumerate(s["arrivals"]):
                if i and i % 10 == 0:
                    shift += pause
                arr.append(t + shift)
            mod.append({**s, "id": s["id"] + f"+pause{pause}", "arrivals": arr})
        for r in run(mod, pols, f"agent+pause{pause}(synthetic)"):
            rows.append(r)
    with open(a.out, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    pc = [dict(zip(("session", "misses", "recomputed_tokens"), (s["id"], *prompt_cache_misses(s)))) for s in ag]
    json.dump(pc, open(a.out.replace(".jsonl", "_promptcache.json"), "w"))
    print(f"serverless apps: {len(sl)}  agent sessions: {len(ag)}  published sessions: {len(pub)}  rows: {len(rows)}")
