"""Every number and every data series in the paper comes from this module.

It reads the study's raw results (study/results, study/traces) and computes what the paper reports.
gen_macros.py turns the numbers into LaTeX macros and the figure scripts plot the series.

The paper uses four data sets: the serverless functions (serverless()), the published sessions of three frontier
models and their replays (published(), policies(), memcap(), census(), installs(), m1_versioned()), the live
SWE-bench sessions of a hosted model (hosted*()) and its live Terminal-Bench sessions (tb*()). The sessions of the
local model, the GPU experiments and the keep-alive simulation are documented in study/FINDINGS.md and analysed by
study/bench/analyze_*.py, but the paper no longer reports them, so this module does not load them.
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
def turns():
    """Where a published session's time goes, from its recorded timestamps alone (no replay, no local model).
    A published trace stamps every model reply and every command result (bench/fetch_published.py). For each
    model turn that ran commands:
      tool  = from the reply to the result of the turn's last command: the commands, plus the harness and the
              container call that start them (39 ms at least in these runs);
      wait  = from that result to the next reply: the harness calls the model and the sandbox has nothing to run.
    A session runs from its first reply to its last command result (its last reply only submits the patch), so
    span = sum(tool) + sum(wait). 'share' is sum(wait) / span, as the runs happened; 'share_replay' keeps the
    recorded waits but times the commands in our microVM (the control replay), where they run faster."""
    by = replays()
    sess, waits, tools = [], [], []
    for (model, inst), d in sorted(by.items()):
        tr = json.load(open(STUDY / "traces" / "published" / f"20260217_mini-v2.0.0_{model}" / f"{inst}.json"))
        rows, i, T = tr["rows"], 0, []
        for m in tr["llm"]:                                # commands follow their model reply, in order
            idx = list(range(i, min(i + m["n_actions"], len(rows)))); i += m["n_actions"]
            if idx:
                T.append((m["timestamp"], idx))
        assert i == len(rows) + 1, (model, inst)           # one action more than commands: the final submit
        w = [T[k + 1][0] - rows[T[k][1][-1]]["timestamp"] for k in range(len(T) - 1)]
        t = [rows[idx[-1]]["timestamp"] - ts for ts, idx in T]
        assert min(w) >= 0 and min(t) >= 0, (model, inst)
        replay = sum(c["guest_wall_s"] for c in d["stateful_census"]["calls"])
        sess.append({"model": model, "instance": inst, "turns": len(T), "wait": sum(w), "tool": sum(t),
                     "share": sum(w) / (sum(w) + sum(t)), "share_replay": sum(w) / (sum(w) + replay)})
        waits += w; tools += t
    return {"sessions": sess, "waits": waits, "wait_s": summ(waits), "tool_s": summ(tools),
            "turns": summ(s["turns"] for s in sess), "share": summ(s["share"] for s in sess),
            "share_replay": summ(s["share_replay"] for s in sess),
            "share_model": {m: summ(s["share"] for s in sess if s["model"] == m) for m in MODELS}}


_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?^\2\s*$", re.S | re.M)
_INSTALL = re.compile(r"\b(?:pip3?|conda|mamba|apt(?:-get)?)\s+install\b|\bsetup\.py\s+(?:install|develop|build_ext)\b")


def is_install(command):
    """A command that installs a package or builds the project into the environment: pip, conda or apt install,
    or setup.py install/develop/build_ext. The body of a here-document is text, not a command, and is ignored."""
    return bool(_INSTALL.search(_HEREDOC.sub(" ", command or "")))


@functools.lru_cache(None)
def installs():
    """State outside the workspace: where each published session first installs something (is_install), and how
    many comparable commands each stateless policy breaks up to that command, after it, and in the sessions
    that install nothing. Broken as in policies()."""
    by = replays()
    zones = collections.defaultdict(collections.Counter)
    first, n_cmds = [], 0
    for (model, inst), d in sorted(by.items()):
        tr = json.load(open(STUDY / "traces" / "published" / f"20260217_mini-v2.0.0_{model}" / f"{inst}.json"))
        hits = [i for i, r in enumerate(tr["rows"]) if is_install(r["command"])]
        n_cmds += len(hits)
        if hits:
            first.append(hits[0] + 1)
        ok = {c["idx"]: not c["diverged"] for c in d["stateful_census"]["calls"]}
        for p in ("fresh", "fresh_extstate"):
            for c in d[p]["calls"]:
                if ok.get(c["idx"], False):
                    z = "none" if not hits else "before" if c["idx"] <= hits[0] else "after"
                    zones[(p, z)].update(calls=1, broken=int(bool(c["diverged"])))
    return {"sessions": len(first), "sessions_none": len(by) - len(first), "commands": n_cmds,
            "first": summ(first), "zones": {k: dict(v) for k, v in zones.items()}}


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
        hit = set()                                        # sessions in which at least one command fails
        for (model, inst), d in by.items():
            ok = {c["idx"]: not c["diverged"] for c in d["stateful_census"]["calls"]}
            for c in d[f"memcap:{cap}"]["calls"]:
                n += 1
                killed = (c.get("oom_kills") or 0) > 0
                oom += killed
                failed = killed or (ok.get(c["idx"], False) and bool(c["diverged"]))
                fail += failed
                if failed:
                    hit.add((model, inst))
        out[cap] = {"calls": n, "fail": fail, "oom": oom, "fail_frac": fail / n, "sessions": len(hit)}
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


# ----------------------------------------------------------------------------- agent side, live, hosted model
# Sessions that a hosted frontier model drives in the testbed (bench/agent_run_api.py), their replays under the
# FaaS policies (bench/replay_live.py) and their grades from the official SWE-bench harness (bench/grade_live.py).
# A configuration is <policy>[_img]: "session" (one microVM per session), "ffiles" (a new microVM per command, the
# workspace carried over), "fresh" (a new microVM per command, nothing carried over); "_img" runs in the Docker
# image's own environment, without it in the prepared one. Repetitions are pooled.
HOSTED = "opus55"
HOSTED_NAME = "Claude Opus 5.5"


@functools.lru_cache(None)
def _hosted_all(cfg):
    return [json.load(open(f)) for f in sorted(glob.glob(str(RES / "agent" / f"{HOSTED}_{cfg}_r[0-9]" / "*.json")))]


@functools.lru_cache(None)
def hosted_sessions(cfg):
    """The live SWE-bench sessions of one configuration. A session that the model provider's safety filter ended
    says nothing about the sandbox and is set aside, as for Terminal-Bench (bench/analyze_tb.py)."""
    return [t for t in _hosted_all(cfg) if not _filter_stopped(t)]


@functools.lru_cache(None)
def _hosted_aside():
    """(run folder, instance) of the live SWE-bench sessions that are set aside."""
    out = set()
    for f in glob.glob(str(RES / "agent" / f"{HOSTED}_*_r[0-9]" / "*.json")):
        t = json.load(open(f))
        if _filter_stopped(t):
            out.add((Path(f).parent.name, t["instance_id"]))
    return out


@functools.lru_cache(None)
def hosted_grades():
    """{configuration: resolved, sessions, repetitions, set aside} from the official harness. 'tasks_always' is
    the number of tasks resolved in every graded session of the configuration."""
    out, per_task, aside = {}, collections.defaultdict(lambda: collections.defaultdict(list)), _hosted_aside()
    for f in sorted(glob.glob(str(RES / f"grade_{HOSTED}_*.json"))):
        d = json.load(open(f))
        cfg = d["run"][len(HOSTED) + 1:].rsplit("_r", 1)[0]
        o = out.setdefault(cfg, {"resolved": 0, "sessions": 0, "runs": 0, "aside": 0})
        o["runs"] += 1
        for iid, v in d["sessions"].items():
            if (d["run"], iid) in aside:
                o["aside"] += 1
                continue
            o["sessions"] += 1; o["resolved"] += bool(v.get("resolved"))
            per_task[cfg][iid].append(bool(v.get("resolved")))
    for cfg, o in out.items():
        o["tasks"] = len(per_task[cfg]); o["tasks_always"] = sum(all(v) for v in per_task[cfg].values())
    return out


def _filter_stopped(t):
    """The provider's safety filter cut the model's last replies and the harness gave up on the session."""
    m = t.get("model_calls") or []
    return bool(m) and t.get("exit_status") == "RepeatedFormatError" and m[-1].get("finish_reason") == "content_filter"


_SUBMIT = "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"


def _tool_calls(t):
    """A live session's tool calls: its commands without the harness's last step, which only hands in the result
    (the replays leave it out too, replay.calls_from_trace)."""
    return [c for c in t["tool_calls"] if not (c.get("command") or "").strip().startswith(_SUBMIT)]


def _session_shape(T):
    """Time and commands of live sessions (any policy)."""
    shares = []
    for t in T:
        steps = [x for x in t["steps"] if x.get("model_call")]
        a, b, c = (sum(x[k] for x in steps) for k in ("llm_s", "tool_s", "harness_s"))
        if a + b + c:
            shares.append(a / (a + b + c))
    keys = ("start_s", "state_restore_s", "state_save_s")       # what a stateless policy adds to a command
    over = [sum(c.get(k) or 0.0 for k in keys) for t in T for c in _tool_calls(t) if any(c.get(k) for k in keys)]
    ratio, peak = [], []                                        # per session: largest command over median command
    for t in T:
        mem = [c["mem_peak_bytes"] for c in _tool_calls(t) if (c.get("mem_peak_bytes") or 0) > 0]
        if mem:
            ratio.append(max(mem) / st.median(mem)); peak.append(max(mem) / 2**20)
    return {"sessions": len(T), "tasks": len({t["instance_id"] for t in T}),
            "exec": [c["guest_wall_s"] for t in T for c in _tool_calls(t) if "guest_wall_s" in c],
            "ratio": ratio, "peak_over_typical": summ(ratio) if ratio else None,
            "session_peak_mb": summ(peak) if peak else None,
            "commands": summ(len(_tool_calls(t)) for t in T), "calls": sum(len(_tool_calls(t)) for t in T),
            "session_s": summ(t["t_end"] - t["t_begin"] for t in T),
            "over_limit": sum((t["t_end"] - t["t_begin"]) > 900 for t in T),
            "share_llm": summ(shares),
            "reply_s": summ(x["llm_s"] for t in T for x in t["steps"] if x.get("model_call")),
            "harness_s": summ(x["harness_s"] for t in T for x in t["steps"] if x.get("model_call") and x.get("tool_call")),
            "replies": [x["llm_s"] for t in T for x in t["steps"] if x.get("model_call")],
            "exec_s": summ(c["guest_wall_s"] for t in T for c in _tool_calls(t) if "guest_wall_s" in c),
            "overhead_s": summ(over) if over else None,
            "parts": {k: summ(c[k] for t in T for c in _tool_calls(t) if c.get(k)) for k in keys
                      if any(c.get(k) for t in T for c in _tool_calls(t))},
            "state_bytes": summ(c["state_bytes"] for t in T for c in _tool_calls(t) if c.get("state_bytes") is not None)
            if any(c.get("state_bytes") is not None for t in T for c in _tool_calls(t)) else None,
            "installs": sum(any(is_install(c.get("command")) for c in _tool_calls(t)) for t in T),
            "exit": collections.Counter(t.get("exit_status") for t in T),
            # replies that the provider's safety filter cut, and sessions that ended because of it
            "replies_n": sum(len(t["model_calls"]) for t in T),
            "filtered_replies": sum(c.get("finish_reason") == "content_filter" for t in T for c in t["model_calls"]),
            "filter_stopped": sum(_filter_stopped(t) for t in T),
            "usd": sum(t.get("usd_list") or 0.0 for t in T)}


@functools.lru_cache(None)
def hosted():
    """The sessions with one microVM each (both environments): the agent side of the paper's comparison."""
    T = hosted_sessions("session") + hosted_sessions("session_img")
    out = _session_shape(T)
    out["ran"] = len(_hosted_all("session")) + len(_hosted_all("session_img"))      # with the sessions set aside
    idle, peak, end = [], [], []
    for t in T:
        busy = [(c["t_start"], c["t_end"]) for c in t["tool_calls"] if "t_end" in c]
        u = [x["guest_used_kb"] / 1024 for x in t.get("samples", [])
             if "guest_used_kb" in x and not any(a <= x["t"] <= b for a, b in busy)]
        if u:
            idle.append(st.median(u))
        r = [x["vmm_rss_kb"] / 1024 for x in t.get("samples", []) if x.get("vmm_rss_kb")]
        if r:
            peak.append(max(r)); end.append(r[-1])
    S = serverless()
    save = S["snapshot_s"]["p50"] + S["restore_s"]["p50"]         # stop the sandbox and bring it back
    out.update(vm_boot_s=summ(t["boot"]["total_s"] for t in T if isinstance(t.get("boot"), dict)),
               guest_idle_mb=summ(idle), vmm_peak_mb=summ(peak), vmm_end_mb=summ(end),
               save_resume_s=save, replies_under_save=sum(w < save for w in out["replies"]) / len(out["replies"]),
               replies_under_min=sum(w < 60 for w in out["replies"]) / len(out["replies"]),
               by_env={k: _session_shape(hosted_sessions(c)) for k, c in (("prepared", "session"), ("image", "session_img"))})
    return out


@functools.lru_cache(None)
def hosted_stateless():
    """The agent run live under a stateless policy: what it costs, per environment and pooled."""
    return {"files": _session_shape(hosted_sessions("ffiles") + hosted_sessions("ffiles_img")),
            "files_prepared": _session_shape(hosted_sessions("ffiles")), "files_image": _session_shape(hosted_sessions("ffiles_img")),
            "session_prepared": _session_shape(hosted_sessions("session")), "nothing": _session_shape(hosted_sessions("fresh"))}


@functools.lru_cache(None)
def hosted_replays():
    """{(configuration, repetition, instance): {policy: record}} for the replays of the one-microVM sessions."""
    by = collections.defaultdict(dict)
    for f in sorted(glob.glob(str(RES / f"replay_live_{HOSTED}_session*_r[0-9].jsonl"))):
        run = Path(f).stem[len("replay_live_") + len(HOSTED) + 1:]
        cfg, rep = run.rsplit("_r", 1)
        for r in jsonl(f):
            if (f"{HOSTED}_{run}", r["instance_id"]) in _hosted_aside():      # no replay of a session that is set aside
                continue
            by[(cfg, int(rep), r["instance_id"])][r["policy"]] = r
    return by


@functools.lru_cache(None)
def hosted_policies():
    """The one-microVM sessions replayed under the FaaS policies; broken, failed and census as for the published
    sessions (policies(), memcap(), census()). 'env' splits the two environments."""
    by = hosted_replays()

    def one(keys):
        agg = collections.defaultdict(collections.Counter)
        caps = {}
        ctrl_n = ctrl_ok = 0
        ratios, peaks, cen = [], [], []
        for k in keys:
            d = by[k]
            ctrl = d["stateful_census"]["calls"]
            ok = {c["idx"]: not c["diverged"] for c in ctrl}
            ctrl_n += len(ctrl); ctrl_ok += sum(ok.values())
            mem = [c["mem_peak_bytes"] for c in ctrl if (c.get("mem_peak_bytes") or 0) > 0]
            if mem:
                ratios.append(max(mem) / st.median(mem)); peaks.append(max(mem) / 2**20)
            cs = [c["census"] for c in ctrl if c.get("census")]
            if cs:                                             # minus /etc/resolv.conf, written by the harness
                cen.append({"outside": max(0, max(c.get("changed_outside_no_pyc") if c.get("changed_outside_no_pyc") is not None
                                                  else c["changed_outside_testbed"] for c in cs) - 1),
                            "tmp": max(c["tmp_entries"] for c in cs), "procs": max(c["leftover_procs"] for c in cs)})
            for p in ("fresh", "fresh_extstate", "reset"):
                if p in d:
                    n = sum(1 for c in d[p]["calls"] if ok.get(c["idx"], False))
                    br = sum(1 for c in d[p]["calls"] if ok.get(c["idx"], False) and c["diverged"])
                    agg[p].update(calls=n, broken=br, sessions=1, sessions_broken=int(br > 0))
            for cap in (128, 256, 512, 1024):
                if f"memcap:{cap}" in d:
                    o = caps.setdefault(cap, {"calls": 0, "fail": 0, "sessions": 0})
                    hit = False
                    for c in d[f"memcap:{cap}"]["calls"]:
                        failed = (c.get("oom_kills") or 0) > 0 or (ok.get(c["idx"], False) and bool(c["diverged"]))
                        o["calls"] += 1; o["fail"] += failed; hit = hit or failed
                    o["sessions"] += hit
        for o in caps.values():
            o["fail_frac"] = o["fail"] / o["calls"]
        return {"sessions": len(keys), "control_calls": ctrl_n, "control_ok": ctrl_ok,
                "agg": {p: dict(a) for p, a in agg.items()},
                "rate": {p: a["broken"] / a["calls"] for p, a in agg.items() if a["calls"]}, "memcap": caps,
                "peak_over_typical": summ(ratios), "session_peak_mb": summ(peaks),
                "n_outside": sum(c["outside"] > 0 for c in cen), "outside": summ(c["outside"] for c in cen),
                "n_tmp": sum(c["tmp"] > 0 for c in cen), "n_procs": sum(c["procs"] > 0 for c in cen)}

    keys = sorted(by)
    out = one(keys)
    out["env"] = {"prepared": one([k for k in keys if k[0] == "session"]), "image": one([k for k in keys if k[0] == "session_img"])}
    return out


# ----------------------------------------------------------------------------- Terminal-Bench 2.0, hosted model
# Harder tasks than SWE-bench: the agent installs software, compiles, starts servers and trains models, in the
# task's own Docker image, and the task's test script grades the state it leaves (bench/tb_prepare.py, tb_run.py).
# Policies: "session" (one microVM per session), "fresh_disk" (a new microVM per command that boots from the disk
# the previous command left), "fresh_files" (a new microVM per command; the working directory and /tmp are carried
# over); "_told" when the agent is told what the sandbox keeps; "session_cap<N>" with N MiB per command.
TB_LADDER = ("session", "fresh_disk", "fresh_files")


@functools.lru_cache(None)
def tb_tasks():
    """The tasks that fit the testbed's microVM, in the order of the seeded draw, and how many the benchmark has."""
    return json.load(open(STUDY / "tasks" / "tb_all.json"))


@functools.lru_cache(None)
def tb_rows():
    """One row per session of every policy and repetition (bench/analyze_tb.py: session())."""
    import sys
    sys.path.insert(0, str(STUDY / "bench"))
    import analyze_tb as A
    rows = []
    for f in sorted(glob.glob(str(RES / "agent" / f"tb_{HOSTED}_*_r[0-9]" / "*.json"))):
        r = A.session(json.load(open(f)))
        r["run"] = Path(f).parent.name
        rows.append(r)
    # sessions that were set aside and later repeated stay on record: they count as run and as set aside
    for f in sorted(glob.glob(str(RES / "superseded" / f"tb_{HOSTED}_*_r[0-9]" / "*.json"))):
        r = A.session(json.load(open(f)))
        r["run"] = Path(f).parent.name
        if not r["stopped"]:
            r.update(stopped=True, why="superseded", reward=None)
        rows.append(r)
    return rows


@functools.lru_cache(None)
def tb():
    rows = tb_rows()
    by = collections.defaultdict(lambda: collections.defaultdict(list))      # policy -> task -> its sessions
    for r in rows:
        by[r["policy"]][r["name"]].append(r)
    graded = lambda p, n: [r for r in by[p].get(n, []) if not r["stopped"] and r["reward"] is not None]
    rate = lambda p, n: sum(r["reward"] == 1 for r in graded(p, n)) / len(graded(p, n))
    names = sorted({r["name"] for r in rows})

    def shape(R):
        """What the graded sessions of one policy look like."""
        ok = [r for r in R if not r["stopped"]]
        ratio = [r["peak_max"] / r["peak_med"] for r in ok if r["peak_med"] and r["peak_med"] == r["peak_med"]]
        cen = [r for r in ok if r["procs"] is not None]
        return {"sessions": len(ok), "stopped": sum(r["stopped"] for r in R), "tasks": len({r["name"] for r in ok}),
                "set_aside": dict(collections.Counter(r["why"] for r in R if r["stopped"])),   # by reason (analyze_tb.py)
                "ran": len(R),
                "solved": sum(r["reward"] == 1 for r in ok),
                "commands": summ(r["cmds"] for r in ok), "calls": sum(r["cmds"] for r in ok),
                "session_s": summ(r["wall_s"] for r in ok), "over_limit": sum(r["wall_s"] > 900 for r in ok),
                "time_exceeded": sum(r["status"] == "TimeExceeded" for r in ok),
                "share_llm": summ(r["wait_share"] for r in ok), "reply_s": summ(r["reply_s"] for r in ok),
                "exec": [x for r in ok for x in r["run_s"]], "exec_s": summ(x for r in ok for x in r["run_s"]),
                "replies": [x for r in ok for x in r["replies"]],
                "ratio": ratio,
                # sessions in which the sandbox runs commands for more than half of the time
                "busy_sessions": sum(r["tool_s"] > 0.5 * r["wall_s"] for r in ok),
                "share_llm_time_weighted": sum(r["llm_s"] for r in ok) / sum(r["wall_s"] for r in ok) if ok else float("nan"),
                "sandbox_hours": sum(r["wall_s"] for r in ok) / 3600,
                "share_tool": summ(r["tool_s"] / r["wall_s"] for r in ok if r["wall_s"] > 0),
                "cmd_max_s": summ(r["cmd_max_s"] for r in ok), "long_cmd_sessions": sum(r["cmd_over_60"] > 0 for r in ok),
                "cmd_timeouts": sum(r["cmd_timeouts"] for r in ok),
                "cmd_at_limit": sum(r["cmd_at_limit"] for r in ok), "at_limit_sessions": sum(r["cmd_at_limit"] > 0 for r in ok),
                "install_sessions": sum(r["installs"] > 0 for r in ok), "install_cmds": sum(r["installs"] for r in ok),
                "background_sessions": sum(r["background"] > 0 for r in ok),
                "proc_sessions": sum((r["procs"] or 0) > 0 for r in cen), "census_sessions": len(cen),
                "outside_sessions": sum((r["files_outside"] or 0) > 0 for r in cen),
                "outside": summ((r["files_outside"] or 0) for r in cen) if cen else None,
                "peak_max_mb": summ(r["peak_max"] / 2**20 for r in ok), "peak_med_mb": summ(r["peak_med"] / 2**20 for r in ok if r["peak_med"] == r["peak_med"]),
                "peak_over_typical": summ(ratio) if ratio else None,
                "over_mb": {c: sum(r["peak_max"] > c * 2**20 for r in ok) for c in (128, 256, 512, 1024, 2048)},
                "oom_sessions": sum(r["ooms"] > 0 for r in ok), "ooms": sum(r["ooms"] for r in ok),
                "guest_mb": summ(r["guest_mb"] for r in ok if r["guest_mb"] == r["guest_mb"]) if any(r["guest_mb"] == r["guest_mb"] for r in ok) else None,
                "vmm_peak_mb": summ(r["vmm_peak_mb"] for r in ok if r["vmm_peak_mb"] == r["vmm_peak_mb"]) if any(r["vmm_peak_mb"] == r["vmm_peak_mb"] for r in ok) else None,
                "overhead_s": summ(r["overhead_med"] for r in ok if r["overhead_med"] is not None) if any(r["overhead_med"] is not None for r in ok) else None,
                "usd": sum(r["usd"] for r in R)}

    out = {"eligible": len(tb_tasks()["tasks"]), "benchmark": tb_tasks()["of"], "policies": sorted(by),
           "shape": {p: shape([r for n in names for r in by[p].get(n, [])]) for p in by},
           "runs": {p: len({r["run"] for n in by[p] for r in by[p][n]}) for p in by}}

    def compare(pols):
        """The policies side by side, on the tasks that each of them graded at least once."""
        pols = [p for p in pols if p in by]
        common = [n for n in names if all(graded(p, n) for p in pols)]
        base = [n for n in common if rate(pols[0], n) == 1] if pols else []          # the first policy always solves them
        allsolved = [n for n in common if all(rate(p, n) == 1 for p in pols)]
        res = {"policies": pols, "tasks": len(common), "base": len(base), "all_solved": len(allsolved), "per": {}}
        lost = {p: {n for n in base if rate(p, n) == 0} for p in pols[1:]}
        if len(pols) == 3:                                       # session, then two stateless policies
            a, b = pols[1], pols[2]
            res["lost_both"], res["lost_only"] = len(lost[a] & lost[b]), {a: len(lost[a] - lost[b]), b: len(lost[b] - lost[a])}
        for p in pols:
            g = [r for n in common for r in graded(p, n)]
            rs = [r for n in allsolved for r in graded(p, n)]
            res["per"][p] = {"sessions": len(g), "solved": sum(r["reward"] == 1 for r in g),
                             "mean_rate": sum(rate(p, n) for n in common) / len(common) if common else float("nan"),
                             "always": sum(rate(p, n) == 1 for n in common), "never": sum(rate(p, n) == 0 for n in common),
                             "lost": sorted(n for n in base if rate(p, n) == 0),
                             # of the lost tasks: those in which the session sandbox ends with a process still
                             # running, and those in which it changed files outside the working directory
                             "lost_procs": sum(1 for n in base if rate(p, n) == 0
                                               and any((r["procs"] or 0) > 0 for r in graded(pols[0], n))),
                             "lost_outside": sum(1 for n in base if rate(p, n) == 0
                                                 and any((r["files_outside"] or 0) > 0 for r in graded(pols[0], n))),
                             "sometimes": sorted(n for n in base if 0 < rate(p, n) < 1),
                             "kept": sum(rate(p, n) == 1 for n in base),
                             "price": {"commands": summ(r["cmds"] for r in rs), "session_s": summ(r["wall_s"] for r in rs),
                                       "installs": sum(r["installs"] for r in rs), "sessions": len(rs),
                                       "usd": sum(r["usd"] for r in rs) / len(rs)} if rs else None}
        return res

    out["ladder"] = compare(TB_LADDER)
    out["told"] = compare(("session", "fresh_files", "fresh_files_told"))
    caps = sorted((p for p in by if p.startswith("session_cap")), key=lambda p: -int(p[11:]))
    out["caps"] = compare(("session", *caps))
    return out


@functools.lru_cache(None)
def tb_memcap():
    """The first-pass Terminal-Bench sessions (one microVM each) replayed without the model, every command under
    one fixed memory size (bench/tb_replay_mem.py). Per size in MiB: sessions replayed, and sessions in which a
    command fails, because the OOM killer kills one of its processes ("oom") or because it does not finish in 20
    times its live time ("slow"). A session's replay stops at its first failed command. A slow command counts
    only when it needed more memory live than the limit allows (page cache included): then the limit starves it.
    A command that is slow below its live peak is slow for another reason, such as a download, and what follows
    it under that size is unknown, so the session is left out at that size ("unknown"). Size 0 is the control,
    the same replay without a limit: a session in which the control itself fails is left out at every size."""
    rows = [r for f in sorted(glob.glob(str(RES / f"tb_memcap_tb_{HOSTED}_session_r[0-9].jsonl"))) for r in jsonl(f)
            if not r.get("error")]
    control = {r["instance_id"]: r for r in rows if r["cap_mib"] == 0}
    bad = {n for n, r in control.items() if r.get("fail_kind")}
    names = {r["instance_id"] for r in rows if r["cap_mib"] != 0}
    out = {"control": {"sessions": len(control), "fail": len(bad), "tasks": sorted(bad),
                       "complete": names <= set(control)}, "caps": {}}       # a control still running covers fewer
    for r in rows:
        if r["cap_mib"] == 0 or r["instance_id"] in bad:
            continue
        o = out["caps"].setdefault(r["cap_mib"], {"sessions": 0, "fail": 0, "oom": 0, "slow": 0, "unknown": 0, "tasks": []})
        if r.get("fail_kind") == "slow" and (r["calls"][-1].get("live_mem_peak_bytes") or 0) < r["cap_mib"] * 2**20:
            o["unknown"] += 1
            continue
        o["sessions"] += 1
        if r.get("fail_kind"):
            o["fail"] += 1; o[r["fail_kind"]] += 1; o["tasks"].append(r["instance_id"])
    for o in out["caps"].values():
        o["fail_frac"] = o["fail"] / o["sessions"]
    return out


# ----------------------------------------------------------------------------- M1: versions after every command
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
