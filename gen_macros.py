#!/usr/bin/env python3
"""Single source of truth: writes macros.tex from the study's raw data (via figures/paper_data.py).
Every number in the paper's text MUST come from here. Rerun after any data refresh:
    python3 gen_macros.py && python3 figures/make_all_figs.py && ./build.sh
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "figures"))
import paper_data as D                                    # noqa: E402

r = D.rnd
# Measurements only: no keep-alive simulation and no what-if model feeds the paper.
S, L, P, POL, C, E, H, MC = (D.serverless(), D.live(), D.published(), D.policies(), D.census(),
                             D.e6b(), D.host(), D.memcap())
M = {}


def pct(x, nd=1):
    return r(100 * x, nd)


def ms(x, nd=0):
    return r(1e3 * x, nd)


# ------------------------------------------------------------------ setup and workloads
M.update(NumFn=r(S["functions"]), NumFnFB=r(S["n_fb"]), NumFnVS=r(S["n_vs"]), NumInv=r(S["invocations"]),
         NumSvColdPer=r(S["cold_runs"] / S["functions"]), NumSvWarmPer=r(S["warm_runs"] / S["functions"]),
         NumSvRestorePer=r(S["restore_runs"] / S["functions"]),
         NumLiveSess=r(L["sessions"]), NumLiveSteps=r(L["steps"]), NumTasks=r(L["tasks"]), NumRepos=r(L["repos"]),
         NumPubSess=r(P["sessions"]), NumPubCalls=r(P["calls_total"]), NumPubComparable=r(P["calls"]),
         NumModels=r(len(P["models"])), NumSubmitted=r(L["exit"]["Submitted"]))
MB = 1.048576                                         # one MiB in decimal MB; the paper uses MB and GB
M.update(KVKiBTok=r(H["kv_bytes_per_token"] / 1024), KVCapTok=r(H["kv_capacity_tokens"]), KVMemGiB=r(H["kv_mem_gib"], 2),
         HtoD=r(H["h2d_gbps"], 1),
         SnapMemMB=r(S["snap_mem_mb"] * MB), SnapMemGB=r(S["snap_mem_mb"] * MB / 1000, 1))

# ------------------------------------------------------------------ E1: one call
M.update(SvBoot=r(S["vm_boot_s"]["p50"], 2), AgBoot=r(L["vm_boot_s"]["p50"], 2),
         SvBootMs=ms(S["vm_boot_s"]["p50"]), AgBootMs=ms(L["vm_boot_s"]["p50"]),
         SvRuntimeMs=ms(S["runtime_ready_s"]["p50"]), SvOverheadMs=ms(S["overhead_s"]["p50"], 1),
         SvExecMs=ms(S["warm_exec_s"]["p50"]), SvExecPnn=r(S["warm_exec_s"]["p99"], 1),
         SvColdCost=r(S["cold_start_s"]["p50"], 2), SvColdTotal=r(S["cold_total_s"]["p50"], 2),
         SvColdExecMs=ms(S["cold_exec_s"]["p50"]),
         AgDecode=r(L["step_llm_s"]["p50"], 1), AgDecodePnn=r(L["step_llm_s"]["p90"], 1),
         AgHarnessMs=ms(L["step_harness_s"]["p50"], 1), AgTransportMs=ms(L["tool_transport_s"]["p50"], 1),
         AgToolLiveMs=ms(L["tool_guest_s"]["p50"]), AgExecMs=ms(P["exec_s"]["p50"]), AgExecPnn=r(P["exec_s"]["p99"], 1),
         AgGap=r(P["gap_s"]["p50"], 1), AgGapPnn=r(P["gap_s"]["p99"]), AgGapPten=r(P["gap_s"]["p10"], 1),
         AgGapUnderMin=pct(sum(x < 60 for x in P["gaps"]) / len(P["gaps"])), AgGapMax=r(P["gap_s"]["max"]),
         AgShareLLM=pct(L["share_llm"]["p50"]), AgShareTool=pct(L["share_tool"]["p50"]),
         AgShareHarness=pct(L["share_harness"]["p50"], 2), AgIdle=pct(L["sandbox_idle"]["p50"]),
         AgBusy=pct(1 - L["sandbox_idle"]["p50"]),
         AgStepsPub=r(P["steps"]["p50"]), AgStepsPubMax=r(P["steps"]["max"]), AgStepsLive=r(L["steps_per_session"]["p50"]),
         AgSessMin=r(P["span_s"]["p50"] / 60, 1), AgSessMaxMin=r(P["span_s"]["max"] / 60),
         AgSessOverLimit=r(sum(s["ts"][-1] - s["ts"][0] > 900 for s in P["per_session"])),   # past Lambda's 15 min
         AgSessLiveMin=r(L["session_s"]["p50"] / 60, 1),
         AgPromptTok=r(L["prompt_tokens"]["p50"]), AgPromptTokMax=r(L["prompt_tokens"]["max"]),
         AgCacheHit=pct(L["cache_hit"]["p50"]))
# memory
M.update(SvPeakTyp=r(S["peak_over_mean"]["p50"], 1), SvPeakTypMax=r(S["peak_over_mean"]["max"], 1),
         AgPeakTyp=r(P["peak_over_typical"]["p50"]), AgPeakTypMax=r(P["peak_over_typical"]["max"]),
         AgCallMemMB=r(P["mem_peak_mb"]["p50"] * MB, 1), SafeOverTyp=r(1024 / P["mem_peak_mb"]["p50"]),
         SafeOverFloor=r(1024 / L["guest_floor_mb"]["p50"], 1),   # 1 GiB over the guest's idle floor
         AgGapUnderSave=pct(sum(g < S["snapshot_s"]["p50"] for g in P["gaps"]) / len(P["gaps"])),
         AgSessPeakMB=r(P["session_peak_mb"]["p50"]), SvMemMaxMB=r(S["mem_peak_mb"]["max"]),
         SvMemMedMB=r(S["mem_peak_mb"]["p50"]), GuestFloorMB=r(L["guest_floor_mb"]["p50"] * MB),
         LiveRSSMax=r(max(max(s["vmm_rss_kb"] for s in t["samples"]) for t in D.live_sessions()) / 1024))
for c, tag in ((128, "A"), (256, "B"), (512, "C"), (1024, "D")):     # fixed memory limits (MiB)
    M[f"Cap{tag}Fail"] = pct(MC[c]["fail_frac"])
    M[f"Cap{tag}FailN"] = r(MC[c]["fail"])
    M[f"Cap{tag}MB"] = r(c * MB)                                      # the same limit in decimal MB
M.update(CapCalls=r(MC[128]["calls"]))
assert MC[1024]["fail"] == 0                              # rerun() relies on the 1 GiB replay failing nothing
M.update(RerunS=r(D.rerun()["p50"], 1))
# the timeline session (figures/make_timeline_fig.py)
import json                                                # noqa: E402
_t = json.load(open(D.RES / "agent" / "baseline" / "sympy__sympy-19346.r0.json"))
_tc = [c for c in _t["tool_calls"] if "t_end" in c]
M.update(TLBusy=r(100 * sum(c["t_end"] - c["t_start"] for c in _tc) / (_tc[-1]["t_end"] - _tc[0]["t_start"]), 1),
         TLCalls=r(len(_tc)), TLMin=r((_t["t_end"] - _t["t_begin"]) / 60, 1),
         TLHostMB=r(max(s["vmm_rss_kb"] for s in _t["samples"]) / 1024 * MB))
_rss = [(x["t"] - _t["t_begin"], x["vmm_rss_kb"] / 1024 * MB) for x in _t["samples"]]
_i = next(i for i, (_, v) in enumerate(_rss) if v >= 0.95 * max(v for _, v in _rss))   # 95% of the peak
M.update(TLHostRiseS=r(_rss[_i][0], 1), TLHostLowMB=r(min(v for _, v in _rss[_i:])))

# ------------------------------------------------------------------ E2/E5: state
M.update(BrokenFresh=pct(POL["rate"]["fresh"]), BrokenWs=pct(POL["rate"]["fresh_extstate"]),
         BrokenReset=pct(POL["rate"]["reset"]),
         SessFresh=r(POL["agg"]["fresh"]["sessions_broken"]), SessWs=r(POL["agg"]["fresh_extstate"]["sessions_broken"]),
         SessReset=r(POL["agg"]["reset"]["sessions_broken"]),
         BrokenFreshN=r(POL["agg"]["fresh"]["broken"]), BrokenResetN=r(POL["agg"]["reset"]["broken"]))
LP = D.local_policies()                                  # the local model's sessions, replayed the same way
M.update(LocalSess=r(LP["sessions"]), LocalBrokenFresh=pct(LP["rate"]["fresh"]),
         LocalBrokenWs=pct(LP["rate"]["fresh_extstate"]))
for p, tag in (("fresh", "Fresh"), ("fresh_extstate", "Ws")):
    vals = [POL["rate_model"][(p, m)] for m in P["models"]]
    M[f"Broken{tag}Lo"] = pct(min(vals), 0); M[f"Broken{tag}Hi"] = pct(max(vals), 0)
M.update(CenSess=r(C["sessions"]), CenOutside=r(C["n_outside"]), CenOutsideMed=r(C["outside"]["p50"]),
         CenOutsideMax=r(C["outside"]["max"]), CenTmp=r(C["n_tmp"]), CenHome=r(C["n_home"]), CenProcs=r(C["n_procs"]))
ex = D.example_break()
M.update(ExIdx=r(ex["idx"]), ExRc=r(ex["rc"]))
cost = POL["cost"]
M.update(WsSaveMs=ms(cost[("fresh_extstate", "state_save_s")]["p50"]),
         WsRestoreMs=ms(cost[("fresh_extstate", "state_restore_s")]["p50"]),
         WsStateKB=r(cost[("fresh_extstate", "state_bytes")]["p50"] / 1024, 1),
         ResetRestoreMs=ms(cost[("reset", "start_s")]["p50"]), ResetRevertMs=ms(cost[("reset", "copy_disk_s")]["p50"], 1),
         FreshStartMs=ms(cost[("fresh", "start_s")]["p50"]))

# ------------------------------------------------------------------ cold start: snapshot of a 4 GiB microVM
M.update(SnapSave=r(S["snapshot_s"]["p50"], 2), SnapRestoreMs=ms(S["restore_s"]["p50"]))

# ------------------------------------------------------------------ E6/E6b: GPU context
names = {1: "One", 2: "Two", 4: "Four", 6: "Six", 8: "Eight"}
for n, d in E.items():
    M[f"Hit{names[n]}"] = pct(d["hit"]); M[f"Lat{names[n]}"] = r(d["lat_s"]["p50"], 2 if d["lat_s"]["p50"] < 1 else 1)
    M[f"CtxCap{names[n]}"] = r(d["ctx_sum"] / H["kv_capacity_tokens"], 1)
_e6 = {x["config"]: x for x in D.e6_live()}
M.update(LiveHitLo=pct(min(x["cache_hit_mean"] for x in _e6.values()), 0),
         LiveHitHi=pct(max(x["cache_hit_mean"] for x in _e6.values()), 0))

# ------------------------------------------------------------------ M4 measured: CPU KV offloading in vLLM
import re as _re2                                          # noqa: E402
def _kv_tokens(log):
    m = _re2.findall(r"GPU KV cache size: ([\d,]+) tokens", (D.STUDY / "logs" / log).read_text(errors="replace"))
    return m[-1] if m else None
_m4 = D.m4_offload()
if _m4["base"] and _m4["offload"]:
    M.update(MFourBaseLat=r(_m4["base"]["lat_s"]["p50"], 1), MFourOffLat=r(_m4["offload"]["lat_s"]["p50"], 2),
             MFourBaseHit=pct(_m4["base"]["hit"]), MFourOffHit=pct(_m4["offload"]["hit"]),
             MFourSpeedup=r(_m4["base"]["lat_s"]["p50"] / _m4["offload"]["lat_s"]["p50"]),
             MFourBaseKV=_kv_tokens("vllm_e6b_reset.log"), MFourOffKV=_kv_tokens("vllm_offload.log"),
             MFourTurns=r(_m4["offload"]["turns"]), MFourOffGiB="32", MFourOffGB=r(32 * 2**30 / 1e9, 1),
             MFourOffPerSessGB=r(32 * 2**30 / 1e9 / 8, 1))                                   # per session of 8
# ------------------------------------------------------------------ M1 measured: versions after every command
_m1 = D.m1_versioned()
if _m1 and _m1["undo_n"]:
    M.update(MOneSess=r(_m1["sessions"]), MOneUndoN=r(_m1["undo_n"]), MOneVersions=r(_m1["versions"]),
             MOneVersionMs=ms(_m1["version_s"]["p50"]), MOneVersionPnn=ms(_m1["version_s"]["p90"]),
             MOneDiffMB=r(_m1["diff_mb"]["p50"], 1), MOneFullS=r(_m1["full_s"]["p50"], 2),
             MOneRestoreMs=ms(_m1["restore_s"]["p50"]), MOneRerunS=r(_m1["rerun_s"]["p50"], 1),
             MOneRestoreOk=r(_m1["restore_ok"]), MOneRerunOk=r(_m1["rerun_ok"]),
             MOneRatio=r(_m1["rerun_s"]["p50"] / _m1["restore_s"]["p50"]))

# the literature survey's counts come from gen_tables.py (tables/practice-macros.tex)

out = ["% AUTO-GENERATED by gen_macros.py from study/ data -- DO NOT EDIT BY HAND"]
for k in sorted(M):
    assert k.isalpha(), k
    out.append("\\newcommand{\\%s}{%s}" % (k, M[k]))
(Path(__file__).resolve().parent / "macros.tex").write_text("\n".join(out) + "\n")
print(len(M), "macros written")
