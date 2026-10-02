"""Every number and every data series in the paper comes from this module.

It reads the study's raw results (study/results, study/traces, study/logs) and computes what the paper
reports. gen_macros.py turns the numbers into LaTeX macros and the figure scripts plot the series.
Metric definitions follow study/bench/analyze_*.py and keepalive_sim.py, so the paper matches
study/FINDINGS.md. What-if models (section "Potential") are marked as such in their docstrings.
"""
from __future__ import annotations

import collections
import csv
import functools
import glob
import json
import re
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "study"
RES = STUDY / "results"
MODELS = {"claude-4-5-sonnet-high": "Claude 4.5 Sonnet", "gpt-5-mini": "GPT-5 mini", "glm-5-high": "GLM-5"}


# ----------------------------------------------------------------------------- helpers
def pct(xs, p):
    """Linear-interpolated percentile, as in study/bench/analyze_e1.py."""
    xs = sorted(xs)
    if not xs:
        return float("nan")
    k = (len(xs) - 1) * p / 100.0
    f = int(k); c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def summ(xs):
    xs = list(xs)
    return {"n": len(xs), "p10": pct(xs, 10), "p50": pct(xs, 50), "p90": pct(xs, 90), "p99": pct(xs, 99),
            "mean": st.mean(xs) if xs else float("nan"), "max": max(xs) if xs else float("nan"),
            "min": min(xs) if xs else float("nan")}


def jsonl(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def rnd(x, nd=0):
    """Round half up (Python's round() is half-to-even), so text and figures print the same digits."""
    from decimal import Decimal, ROUND_HALF_UP
    q = Decimal(1).scaleb(-nd)
    v = Decimal(repr(float(x))).quantize(q, rounding=ROUND_HALF_UP)
    return f"{v:,.{nd}f}"


# ----------------------------------------------------------------------------- host and model facts
@functools.lru_cache(None)
def host():
    """Facts measured on the study host. KV geometry from the served model's config, KV capacity from
    the vLLM log of the server all agent experiments used, copy bandwidth from bench/pcie_bw.py."""
    cfg_path = sorted(glob.glob("/root/.cache/huggingface/hub/models--Qwen--Qwen3-4B-AWQ/snapshots/*/config.json"))
    cfg = json.load(open(cfg_path[0])) if cfg_path else {"num_hidden_layers": 36, "num_key_value_heads": 8,
                                                         "head_dim": 128}
    kv_bytes_tok = 2 * cfg["num_hidden_layers"] * cfg["num_key_value_heads"] * cfg["head_dim"] * 2   # K+V, fp16
    log = (STUDY / "logs" / "vllm.log").read_text(errors="replace")
    cap = int(re.search(r"GPU KV cache size: ([\d,]+) tokens", log).group(1).replace(",", ""))
    kvmem = float(re.search(r"Available KV cache memory: ([\d.]+) GiB", log).group(1))
    bw = json.load(open(RES / "pcie_bw.json"))
    return {"kv_bytes_per_token": kv_bytes_tok, "kv_capacity_tokens": cap, "kv_mem_gib": kvmem,
            "h2d_gbps": bw["h2d_gbps"], "d2h_gbps": bw["d2h_gbps"], "layers": cfg["num_hidden_layers"],
            "kv_heads": cfg["num_key_value_heads"], "head_dim": cfg["head_dim"]}


# ----------------------------------------------------------------------------- serverless side (E1)
@functools.lru_cache(None)
def serverless():
    R = jsonl(RES / "serverless.jsonl")
    cold = [r for r in R if r["kind"] == "cold"]
    warm = [r for r in R if r["kind"] == "warm"]
    rest = [r for r in R if r["kind"] == "restore"]
    peak = {}
    for r in R:
        if "svc_mem_peak" in r:
            peak[r["fn"]] = max(peak.get(r["fn"], 0), r["svc_mem_peak"])
    cur = collections.defaultdict(list)
    for r in warm:
        cur[r["fn"]].append(r["svc_mem_current"])
    ratio = {fn: peak[fn] / st.median(v) for fn, v in cur.items() if st.median(v) > 0}   # same statistic as agents
    per_fn_exec = collections.defaultdict(list)
    for r in warm:
        per_fn_exec[r["fn"]].append(r["exec_s"])
    return {
        "functions": len({r["fn"] for r in R}), "invocations": len(R),
        "n_fb": len({r["fn"] for r in R if r["fn"].startswith("fb_")}),
        "n_vs": len({r["fn"] for r in R if r["fn"].startswith("vs_")}),
        "vm_boot_s": summ(r["vm_boot_s"] for r in cold),
        "runtime_ready_s": summ(r["runtime_ready_s"] for r in cold),
        "cold_start_s": summ(r["vm_boot_s"] + r["runtime_ready_s"] for r in cold),   # boot + runtime, per run
        "cold_runs": len(cold), "warm_runs": len(warm), "restore_runs": len(rest),
        "cold_exec_s": summ(r["exec_s"] for r in cold),
        "cold_total_s": summ(r["cold_total_s"] for r in cold),
        "warm_exec": [r["exec_s"] for r in warm],
        "warm_exec_s": summ(r["exec_s"] for r in warm),
        "overhead_s": summ(r["host_latency_s"] - r["exec_s"] for r in warm),
        "snapshot_s": summ(r["snapshot_s"] for r in rest),
        "restore_s": summ(r["restore_s"] for r in rest),
        "restore_total_s": summ(r["restore_total_s"] for r in rest),
        "snap_mem_mb": rest[0]["mem_file_mb"] if rest else float("nan"),
        "mem_peak_mb": summ(v / 2**20 for v in peak.values()),
        "mem_peak_per_fn_mb": {fn: v / 2**20 for fn, v in peak.items()},
        "peak_over_mean": summ(ratio.values()),
        "peak_over_mean_list": sorted(ratio.values()),
        "exec_cv": summ(st.pstdev(v) / st.mean(v) for v in per_fn_exec.values() if st.mean(v) > 0),
        "vmm_rss_mb": summ(r["vmm_rss_kb"] / 1024 for r in R if r.get("vmm_rss_kb")),
    }


# ----------------------------------------------------------------------------- agent side, live (E1, E6)
@functools.lru_cache(None)
def live_sessions(run="baseline"):
    return [json.load(open(f)) for f in sorted(glob.glob(str(RES / "agent" / run / "*.json")))]


@functools.lru_cache(None)
def live():
    T = live_sessions()
    steps = [s for t in T for s in t["steps"] if s.get("model_call") and s.get("tool_call")]
    tools = [s["tool_call"] for s in steps]
    models = [s["model_call"] for s in steps]
    llm = [sum(s["llm_s"] for s in t["steps"]) for t in T]
    tool = [sum(s["tool_s"] for s in t["steps"]) for t in T]
    harn = [sum(s["harness_s"] for s in t["steps"]) for t in T]
    idle = []
    for t in T:
        tc = [c for c in t["tool_calls"] if "t_end" in c]
        if len(tc) > 1:
            busy = sum(c["t_end"] - c["t_start"] for c in tc)
            span = tc[-1]["t_end"] - tc[0]["t_start"]
            idle.append(1 - busy / span if span > 0 else 0)
    floor = []                                             # guest memory in use while no tool runs
    for t in T:
        u = [x["guest_used_kb"] / 1024 for x in t.get("samples", []) if "guest_used_kb" in x]
        if u:
            floor.append(st.median(u))
    return {
        "sessions": len(T), "steps": len(steps), "repos": len({t["repo"] for t in T}),
        "tasks": len({t["instance_id"] for t in T}),
        "exit": collections.Counter(t.get("exit_status") for t in T),
        "vm_boot_s": summ(t["boot"]["total_s"] for t in T),
        "steps_per_session": summ(len(t["steps"]) for t in T),
        "session_s": summ(t["t_end"] - t["t_begin"] for t in T),
        "share_llm": summ(a / (a + b + c) for a, b, c in zip(llm, tool, harn)),
        "share_tool": summ(b / (a + b + c) for a, b, c in zip(llm, tool, harn)),
        "share_harness": summ(c / (a + b + c) for a, b, c in zip(llm, tool, harn)),
        "step_llm_s": summ(s["llm_s"] for s in steps),
        "step_tool_s": summ(s["tool_s"] for s in steps),
        "step_harness_s": summ(s["harness_s"] for s in steps),
        "tool_guest_s": summ(c["guest_wall_s"] for c in tools),
        "tool_transport_s": summ(c["roundtrip_s"] - c["guest_wall_s"] for c in tools),
        "tool_mem_mb": summ(c["mem_peak_bytes"] / 2**20 for c in tools if (c.get("mem_peak_bytes") or 0) > 0),
        "tool_exec": [c["guest_wall_s"] for c in tools],
        "prompt_tokens": summ(m["prompt_tokens"] for m in models),
        "completion_tokens": summ(m["completion_tokens"] for m in models),
        "cache_hit": summ(m["cached_tokens"] / m["prompt_tokens"] for m in models if m["prompt_tokens"]),
        "sandbox_idle": summ(idle),
        "guest_floor_mb": summ(floor),
    }


def timeline(instance="pytest-dev__pytest-7432.r0"):
    """One live session as time spans and samples, for the session timeline figure."""
    t = next(x for x in live_sessions() if f'{x["instance_id"]}.r' in instance + "." and
             instance.startswith(x["instance_id"]))
    return t


# ----------------------------------------------------------------------------- published trajectories
def _run_of(source):
    return source.replace("20260217_mini-v2.0.0_", "")


@functools.lru_cache(None)
def replays():
    """{(model, instance): {policy: record}} for the published strong-model trajectories."""
    by = collections.defaultdict(dict)
    for f in sorted(glob.glob(str(RES / "replay_published_*.jsonl"))):
        for r in jsonl(f):
            by[(_run_of(r["source"]), r["instance_id"])][r["policy"]] = r
    return by


@functools.lru_cache(None)
def published():
    """Timing and memory of the published trajectories, from the same-sandbox control replay
    (stateful_census) and the recorded command timestamps. Every control call ran in the sandbox, so
    timing and memory use all of them; only broken-call rates need the comparable subset (policies())."""
    by = replays()
    calls, ratios, peaks, spans, gaps, per_model_calls = [], [], [], [], [], collections.Counter()
    sess = []
    n_ok = 0
    for (model, inst), d in sorted(by.items()):
        ctrl = d["stateful_census"]["calls"]
        n_ok += sum(not c["diverged"] for c in ctrl)
        mem = [c["mem_peak_bytes"] for c in ctrl if (c.get("mem_peak_bytes") or 0) > 0]
        calls += ctrl
        per_model_calls[model] += len(ctrl)
        if mem:
            ratios.append(max(mem) / st.median(mem))
            peaks.append(max(mem))
        tr = json.load(open(STUDY / "traces" / "published" / f"20260217_mini-v2.0.0_{model}" / f"{inst}.json"))
        ts = [r["timestamp"] for r in tr["rows"] if r.get("timestamp")]
        g = [b - a for a, b in zip(ts, ts[1:])]
        gaps += g
        spans.append(ts[-1] - ts[0])
        sess.append({"model": model, "instance": inst, "ts": ts, "calls": ctrl, "gaps": g})
    return {
        "sessions": len(by), "models": sorted({m for m, _ in by}), "calls": n_ok,
        "calls_total": len(calls), "per_model_calls": dict(per_model_calls),
        "exec": [c["guest_wall_s"] for c in calls],
        "exec_s": summ(c["guest_wall_s"] for c in calls),
        "mem_mb": [c["mem_peak_bytes"] / 2**20 for c in calls if (c.get("mem_peak_bytes") or 0) > 0],
        "mem_peak_mb": summ(c["mem_peak_bytes"] / 2**20 for c in calls if (c.get("mem_peak_bytes") or 0) > 0),
        "ratio": ratios, "peak_over_typical": summ(ratios),
        "session_peak_mb": summ(p / 2**20 for p in peaks),
        "gaps": gaps, "gap_s": summ(gaps), "span_s": summ(spans),
        "steps": summ(len(s["ts"]) for s in sess), "per_session": sess,
    }


@functools.lru_cache(None)
def policies():
    """E2/E4/E5: broken calls per policy, overall and per model. A call is broken only when the
    same-sandbox control reproduced it and the policy did not (study/bench/analyze_replay.py)."""
    by = replays()
    agg = collections.defaultdict(collections.Counter)
    per_model = collections.defaultdict(collections.Counter)
    costs = collections.defaultdict(list)
    for (model, inst), d in by.items():
        ok = {c["idx"]: not c["diverged"] for c in d["stateful_census"]["calls"]}
        for p, r in d.items():
            if p == "stateful_census":
                continue
            n = br = oom = 0
            for c in r["calls"]:
                if not ok.get(c["idx"], False):
                    continue
                n += 1; br += bool(c["diverged"]); oom += (c.get("oom_kills") or 0) > 0
                for k in ("start_s", "state_save_s", "state_restore_s", "state_bytes", "copy_disk_s", "call_total_s"):
                    if k in c:
                        costs[(p, k)].append(c[k])
            for tgt in (agg[p], per_model[(p, model)]):
                tgt.update(calls=n, broken=br, oom=oom, sessions=1, sessions_broken=int(br > 0))
    rate = {p: a["broken"] / a["calls"] for p, a in agg.items() if a["calls"]}
    rate_model = {k: a["broken"] / a["calls"] for k, a in per_model.items() if a["calls"]}
    return {"agg": {p: dict(a) for p, a in agg.items()}, "rate": rate, "rate_model": rate_model,
            "per_model": {k: dict(a) for k, a in per_model.items()},
            "cost": {k: summ(v) for k, v in costs.items()}}


@functools.lru_cache(None)
def local_policies():
    """The live (local-model) sessions replayed under the same policies (results/replay.jsonl), with the
    same definition of a broken call as policies()."""
    by = collections.defaultdict(dict)
    for r in jsonl(RES / "replay.jsonl"):
        if r.get("source") in ("local-qwen3-4b", None):     # astropy-8707's record predates the source field
            by[r["instance_id"]][r["policy"]] = r
    rate = {}
    for p in ("fresh", "fresh_extstate", "reset"):
        n = br = 0
        for d in by.values():
            ok = {c["idx"]: not c["diverged"] for c in d["stateful_census"]["calls"]}
            for c in d[p]["calls"]:
                if ok.get(c["idx"], False):
                    n += 1; br += bool(c["diverged"])
        rate[p] = br / n
    return {"sessions": len(by), "rate": rate}


@functools.lru_cache(None)
def rerun():
    """Measured time to rebuild a session's state without snapshots: boot a fresh microVM and re-run every
    command of the session in order. This is the wall time of the 1 GiB memory-limit replay (memcap:1024),
    in which no command failed (see memcap())."""
    return summ(d["memcap:1024"]["policy_total_s"] for d in replays().values())


@functools.lru_cache(None)
def memcap():
    """E4: every replayed command re-run in one VM under a fixed cgroup memory.max of <cap> MiB. A command
    fails when the OOM killer killed one of its processes (any of the commands) or, for a comparable
    command (the control reproduced the published output), when its output changed."""
    by = replays()
    out = {}
    for cap in (128, 256, 512, 1024):
        n = fail = oom = 0
        for (model, inst), d in by.items():
            ok = {c["idx"]: not c["diverged"] for c in d["stateful_census"]["calls"]}
            for c in d[f"memcap:{cap}"]["calls"]:
                n += 1
                killed = (c.get("oom_kills") or 0) > 0
                oom += killed
                fail += killed or (ok.get(c["idx"], False) and bool(c["diverged"]))
        out[cap] = {"calls": n, "fail": fail, "oom": oom, "fail_frac": fail / n}
    return out


@functools.lru_cache(None)
def census():
    """E5 shared-sandbox leakage from the census replays (bytecode caches excluded)."""
    rows = []
    for f in sorted(glob.glob(str(RES / "census2_*.jsonl"))):
        for r in jsonl(f):
            cs = [c["census"] for c in r["calls"] if c.get("census")]
            if not cs:
                continue
            # minus /etc/resolv.conf, which bench/replay.py writes before every session's first command
            rows.append({"model": _run_of(r["source"]), "instance": r["instance_id"],
                         "outside": max(0, max(c.get("changed_outside_no_pyc", c["changed_outside_testbed"]) for c in cs) - 1),
                         "tmp": max(c["tmp_entries"] for c in cs),
                         "home_growth": cs[-1]["home_entries"] - cs[0]["home_entries"],
                         "procs": max(c["leftover_procs"] for c in cs)})
    return {"rows": rows, "sessions": len(rows),
            "outside": summ(r["outside"] for r in rows),
            "n_outside": sum(r["outside"] > 0 for r in rows),
            "n_tmp": sum(r["tmp"] > 0 for r in rows),
            "n_home": sum(r["home_growth"] > 0 for r in rows),
            "n_procs": sum(r["procs"] > 0 for r in rows)}


def example_break(model="claude-4-5-sonnet-high", inst="pytest-dev__pytest-7432"):
    """The pip-install example of FINDINGS.md: the first call the workspace-only policy breaks."""
    d = replays()[(model, inst)]
    ctrl = {c["idx"]: c for c in d["stateful_census"]["calls"]}
    tr = json.load(open(STUDY / "traces" / "published" / f"20260217_mini-v2.0.0_{model}" / f"{inst}.json"))
    for c in d["fresh_extstate"]["calls"]:
        if c["diverged"] and not ctrl[c["idx"]]["diverged"]:
            return {"idx": c["idx"], "rc": c["rc"], "rec_rc": c["rec_rc"], "cmd": tr["rows"][c["idx"]]["command"],
                    "prev_cmds": [tr["rows"][i]["command"] for i in range(max(0, c["idx"] - 3), c["idx"])]}
    return None


# ----------------------------------------------------------------------------- keep-alive (E3)
@functools.lru_cache(None)
def keepalive():
    agg = collections.defaultdict(lambda: collections.Counter())
    for r in jsonl(RES / "e3_keepalive.jsonl"):
        a = agg[(r["side"], r["policy"])]
        a["calls"] += r["calls"]; a["cold"] += r["cold"]
        a["idle"] += r["idle_loaded_s"]; a["loaded"] += r["loaded_s"]; a["busy"] += r["busy_s"]; a["units"] += 1
    out = {}
    for k, a in agg.items():
        out[k] = {"cold_frac": a["cold"] / a["calls"], "idle_frac": a["idle"] / a["loaded"] if a["loaded"] else 0,
                  "units": a["units"], "calls": a["calls"]}
    return out


# ----------------------------------------------------------------------------- GPU context (E6, E6b)
@functools.lru_cache(None)
def e6b():
    # e6b_reset.jsonl empties the prefix cache before each level (bench/e6b_kvpressure.py --reset). The first
    # run, e6b.jsonl, let each level inherit the previous level's cached prefixes, which inflated its hits.
    reset = RES / "e6b_reset.jsonl"
    src = reset if reset.exists() and {r["n"] for r in jsonl(reset)} >= {1, 2, 4, 6, 8} else RES / "e6b.jsonl"
    out = {}
    for r in jsonl(src):
        rows = [x for x in r["rows"] if "error" not in x and x["turn"] > 0]
        first = {}
        for x in r["rows"]:
            if "error" not in x:
                first[x["session"]] = max(first.get(x["session"], 0), x["prompt_tokens"])
        out[r["n"]] = {"hit": sum(x["cached_tokens"] for x in rows) / sum(x["prompt_tokens"] for x in rows),
                       "lat": [x["latency_s"] for x in rows], "lat_s": summ(x["latency_s"] for x in rows),
                       "uncached": [x["prompt_tokens"] - x["cached_tokens"] for x in rows],
                       "prompt": [x["prompt_tokens"] for x in rows], "turns": len(rows),
                       "ctx_sum": sum(first.values()), "wall_s": r["wall_s"]}
    return out


def _e6_level(r):
    """Hit rate and prefill latency of one E6b level (turns after the first, as in e6b())."""
    rows = [x for x in r["rows"] if "error" not in x and x["turn"] > 0]
    return {"hit": sum(x["cached_tokens"] for x in rows) / sum(x["prompt_tokens"] for x in rows),
            "lat_s": summ(x["latency_s"] for x in rows), "turns": len(rows),
            "errors": sum("error" in x for x in r["rows"]), "wall_s": r["wall_s"]}


def m4_offload(n=8):
    """M4 (KV half), measured: the same n-session replay, prefix cache emptied first (--reset), on vLLM without
    (results/e6b_reset.jsonl) and with CPU KV offloading (results/m4_offload.jsonl, --kv-offloading-size 32)."""
    out = {}
    for arm, f in (("base", "e6b_reset.jsonl"), ("offload", "m4_offload.jsonl")):
        p = RES / f
        lv = [r for r in jsonl(p) if r["n"] == n] if p.exists() else []
        out[arm] = _e6_level(lv[-1]) if lv else None
    return out


def m1_versioned():
    """M1, measured (bench/mechanisms.py m1): a Diff snapshot + disk reflink after every command, and undo to
    the middle version by restoring it or by re-running the commands in a fresh microVM."""
    p = RES / "m1_versioned.jsonl"
    if not p.exists():
        return None
    allr = jsonl(p)
    R = [r for r in allr if "error" not in r]
    steps = [x for r in R for x in r["steps"]]
    und = [r for r in R if "undo_restore" in r and "undo_rerun" in r]
    return {"sessions": len(R), "errors": len(allr) - len(R), "versions": len(steps),
            "version_s": summ(x["version_s"] for x in steps), "diff_mb": summ(x["diff_bytes"] / 1e6 for x in steps),
            "full_s": summ(x["full_version_s"] for x in steps if "full_version_s" in x),
            "undo_n": len(und), "restore_s": summ(r["undo_restore"]["total_s"] for r in und),
            "rerun_s": summ(r["undo_rerun"]["total_s"] for r in und),
            "restore_ok": sum(bool(r["undo_restore"]["next_ok"]) for r in und),
            "rerun_ok": sum(bool(r["undo_rerun"]["next_ok"]) for r in und)}


@functools.lru_cache(None)
def e6_live():
    return json.load(open(RES / "analysis" / "e6.json"))


def prefill_rate():
    """Prefill throughput on this GPU (tokens/s): least-squares slope of latency on recomputed tokens
    over the single-session E6b turns (no contention)."""
    d = e6b()[1]
    xs, ys = d["uncached"], d["lat"]
    mx, my = st.mean(xs), st.mean(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return 1.0 / slope, my - slope * mx


# ----------------------------------------------------------------------------- what-if models (Potential)
def whatif_memory(floor_mb=None):
    """WHAT-IF (trace-driven upper bound). Reserved memory-time of a session sandbox under
    (a) a fixed 4 GiB VM (our shape), (b) a fixed size at the session's own peak (the best any fixed
    per-call size can do without OOM), (c) an elastic envelope: the idle floor between calls plus the
    call's own peak while it runs. Timing from published timestamps, call peaks and durations from the
    control replay; the floor is the median guest memory of the live sessions."""
    floor = floor_mb if floor_mb is not None else live()["guest_floor_mb"]["p50"]
    rows = []
    for s in published()["per_session"]:
        span = s["ts"][-1] - s["ts"][0]
        if span <= 0:
            continue
        mem = [(c.get("mem_peak_bytes") or 0) / 2**20 for c in s["calls"]]
        dur = [c.get("guest_wall_s") or 0 for c in s["calls"]]
        peak = max(mem)
        fixed_vm = 4096 * span
        fixed_peak = (floor + peak) * span
        elastic = floor * span + sum(m * d for m, d in zip(mem, dur))
        rows.append({"span": span, "fixed_vm": fixed_vm, "fixed_peak": fixed_peak, "elastic": elastic, "peak": peak})
    tot = {k: sum(r[k] for r in rows) for k in ("fixed_vm", "fixed_peak", "elastic")}
    return {"floor_mb": floor, "rows": rows,
            "save_vs_peak": 1 - tot["elastic"] / tot["fixed_peak"], "save_vs_vm": 1 - tot["elastic"] / tot["fixed_vm"],
            "density_vs_peak": tot["fixed_peak"] / tot["elastic"], "density_vs_vm": tot["fixed_vm"] / tot["elastic"],
            "per_session_save": summ(1 - r["elastic"] / r["fixed_peak"] for r in rows)}


def whatif_suspend(thresholds=(0.5, 1, 2, 5, 10, 30, 60)):
    """WHAT-IF. A session-aware sandbox that suspends after T idle seconds and resumes on the next call.
    Suspension saves a snapshot off the critical path (measured 4 GiB save time); the resume waits for
    a restore (measured). Reports the share of session time the sandbox holds no memory and the added
    latency per step, relative to the gap the step already waits for the model."""
    sv = serverless()
    save, restore = sv["snapshot_s"]["p50"], sv["restore_s"]["p50"]
    out = []
    P = published()
    tot_span = sum(s["ts"][-1] - s["ts"][0] for s in P["per_session"])
    for T in thresholds:
        released = 0.0; resumes = 0; steps = 0
        for s in P["per_session"]:
            for g in s["gaps"]:
                steps += 1
                if g > T + save:
                    released += g - T - save; resumes += 1
        out.append({"T": T, "released_frac": released / tot_span, "resume_frac": resumes / steps,
                    "added_per_step_s": restore * resumes / steps})
    return {"rows": out, "save_s": save, "restore_s": restore}


def whatif_kv():
    """WHAT-IF. GPU context evicted under concurrency (E6b) is recomputed today. Keeping it in host
    DRAM while the session runs its tool, then copying it back, costs bytes / measured PCIe bandwidth.
    Compares, per turn and in total, recompute time (tokens / measured prefill rate) with reload time."""
    H = host(); rate, _ = prefill_rate()
    bpt = H["kv_bytes_per_token"]; bw = H["h2d_gbps"] * 1e9
    out = {}
    for n, d in sorted(e6b().items()):
        rec = [u / rate for u in d["uncached"]]
        rel = [u * bpt / bw for u in d["uncached"]]
        out[n] = {"recompute_s": summ(rec), "reload_s": summ(rel), "recompute_total": sum(rec),
                  "reload_total": sum(rel), "host_gb": d["ctx_sum"] * bpt / 1e9}
    return {"rows": out, "rate": rate, "speedup": rate and (bw / bpt) / rate}


def whatif_rollback():
    """WHAT-IF. Undoing a session to an earlier call. Without a session snapshot, the only way back is
    to boot a fresh sandbox and re-run every earlier command (cost: the recorded per-call times of the
    control replay). With a copy-on-write session snapshot, it is a restore plus a reflink disk revert
    (measured by the reset policy). Reported at every call index of every session."""
    pol = policies()["cost"]
    restore = pol[("reset", "start_s")]["p50"]; revert = pol[("reset", "copy_disk_s")]["p50"]
    boot = serverless()["vm_boot_s"]["p50"]
    replay = []
    for s in published()["per_session"]:
        acc = 0.0
        for c in s["calls"]:
            replay.append(boot + acc)
            acc += c.get("call_total_s") or 0
    return {"replay_s": summ(replay), "replay": replay, "snapshot_s": restore + revert,
            "restore_s": restore, "revert_s": revert}


def whatif_coldstart():
    """WHAT-IF. Latency to resume a session after its sandbox and its GPU context were both dropped
    (a long pause), for a context of the median live prompt. Three cases:
      lost         serverless teardown: state is gone, so re-run the earlier commands (median prefix
                   replay of whatif_rollback) and re-prefill the context (tokens / measured prefill rate);
      separate     sandbox snapshot restore (measured) and re-prefill, one after the other, as today's
                   separately managed sandbox and model server do;
      coordinated  one session object restores the sandbox while the KV copy streams back from host
                   DRAM (context bytes / measured bandwidth); the slower of the two sets the latency.
    The snapshot save (measured) is taken when the session is suspended, off the critical path."""
    sv = serverless(); H = host(); rate, _ = prefill_rate()
    ctx = live()["prompt_tokens"]["p50"]
    reprefill = ctx / rate
    kv = ctx * H["kv_bytes_per_token"] / (H["h2d_gbps"] * 1e9)
    restore = sv["restore_s"]["p50"]
    return {"ctx_tokens": ctx, "reprefill_s": reprefill, "kv_reload_s": kv, "restore_s": restore,
            "lost_s": whatif_rollback()["replay_s"]["p50"] + reprefill, "separate_s": restore + reprefill,
            "coordinated_s": max(restore, kv), "save_s": sv["snapshot_s"]["p50"]}


# ----------------------------------------------------------------------------- literature survey
def practice_rows():
    rows = []
    for f, side in ((STUDY / "lit" / "serverless_practice.csv", "serverless"),
                    (STUDY / "lit" / "agent_practice.csv", "agent")):
        if f.exists():
            with open(f, newline="") as fh:
                for r in csv.DictReader(fh):
                    r["side"] = side
                    rows.append(r)
    return rows


if __name__ == "__main__":
    import pprint
    H = host(); print("host", H)
    S = serverless(); print("serverless", {k: v for k, v in S.items() if not isinstance(v, list) and k != "mem_peak_per_fn_mb"})
    L = live(); print("live", {k: v for k, v in L.items() if not isinstance(v, list)})
    P = published(); print("published", {k: v for k, v in P.items() if k not in ("exec", "mem_mb", "ratio", "gaps", "per_session")})
    pprint.pprint(policies()["rate"]); pprint.pprint(policies()["rate_model"])
    C = census(); print("census", {k: v for k, v in C.items() if k != "rows"})
    print("example", example_break())
    K = keepalive(); pprint.pprint({k: v for k, v in K.items() if "synthetic" not in k[0]})
    E = e6b(); print("e6b", {n: {"hit": d["hit"], "lat_p50": d["lat_s"]["p50"], "ctx_sum": d["ctx_sum"], "turns": d["turns"]} for n, d in E.items()})
    print("prefill rate tok/s, intercept s", prefill_rate())
    print("whatif memory", {k: v for k, v in whatif_memory().items() if k != "rows"})
    print("whatif suspend", whatif_suspend())
    print("whatif kv", {n: {k: (v if not isinstance(v, dict) else round(v["p50"], 4)) for k, v in r.items()} for n, r in whatif_kv()["rows"].items()}, "speedup", whatif_kv()["speedup"])
    wr = whatif_rollback(); print("whatif rollback", {k: v for k, v in wr.items() if k != "replay"})
    print("whatif coldstart", whatif_coldstart())
