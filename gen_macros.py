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
S, L, P, POL, C, K, E, H = (D.serverless(), D.live(), D.published(), D.policies(), D.census(),
                            D.keepalive(), D.e6b(), D.host())
WM, WS, WK, WR, WC = D.whatif_memory(), D.whatif_suspend(), D.whatif_kv(), D.whatif_rollback(), D.whatif_coldstart()
rate, _ = D.prefill_rate()
M = {}


def pct(x, nd=1):
    return r(100 * x, nd)


def ms(x, nd=0):
    return r(1e3 * x, nd)


# ------------------------------------------------------------------ setup and workloads
M.update(NumFn=r(S["functions"]), NumFnFB=r(S["n_fb"]), NumFnVS=r(S["n_vs"]), NumInv=r(S["invocations"]),
         NumApps=r(K[("serverless", "ttl:600")]["units"]), NumAzureCalls=r(K[("serverless", "ttl:600")]["calls"]),
         NumLiveSess=r(L["sessions"]), NumLiveSteps=r(L["steps"]), NumTasks=r(L["tasks"]), NumRepos=r(L["repos"]),
         NumPubSess=r(P["sessions"]), NumPubCalls=r(P["calls_total"]), NumPubComparable=r(P["calls"]),
         NumModels=r(len(P["models"])), NumSubmitted=r(L["exit"]["Submitted"]))
MB = 1.048576                                         # one MiB in decimal MB; the paper uses MB and GB
M.update(KVKiBTok=r(H["kv_bytes_per_token"] / 1024), KVCapTok=r(H["kv_capacity_tokens"]), KVMemGiB=r(H["kv_mem_gib"], 2),
         HtoD=r(H["h2d_gbps"], 1), PrefillRate=r(rate, -2) if False else r(round(rate, -2)),
         SnapMemMB=r(S["snap_mem_mb"] * MB), SnapMemGB=r(S["snap_mem_mb"] * MB / 1000, 1))

# ------------------------------------------------------------------ E1: one call
M.update(SvBoot=r(S["vm_boot_s"]["p50"], 2), AgBoot=r(L["vm_boot_s"]["p50"], 2),
         SvBootMs=ms(S["vm_boot_s"]["p50"]), AgBootMs=ms(L["vm_boot_s"]["p50"]),
         SvRuntimeMs=ms(S["runtime_ready_s"]["p50"]), SvOverheadMs=ms(S["overhead_s"]["p50"], 1),
         SvExecMs=ms(S["warm_exec_s"]["p50"]), SvExecPnn=r(S["warm_exec_s"]["p99"], 1),
         SvColdCost=r(S["vm_boot_s"]["p50"] + S["runtime_ready_s"]["p50"], 2),
         AgDecode=r(L["step_llm_s"]["p50"], 1), AgDecodePnn=r(L["step_llm_s"]["p90"], 1),
         AgHarnessMs=ms(L["step_harness_s"]["p50"], 1), AgTransportMs=ms(L["tool_transport_s"]["p50"], 1),
         AgToolLiveMs=ms(L["tool_guest_s"]["p50"]), AgExecMs=ms(P["exec_s"]["p50"]), AgExecPnn=r(P["exec_s"]["p99"], 1),
         AgGap=r(P["gap_s"]["p50"], 1), AgGapPnn=r(P["gap_s"]["p99"]), AgGapPten=r(P["gap_s"]["p10"], 1),
         AgGapUnderMin=pct(sum(x < 60 for x in P["gaps"]) / len(P["gaps"])), AgGapMax=r(P["gap_s"]["max"]),
         AgShareLLM=pct(L["share_llm"]["p50"]), AgShareTool=pct(L["share_tool"]["p50"]),
         AgShareHarness=pct(L["share_harness"]["p50"], 2), AgIdle=pct(L["sandbox_idle"]["p50"]),
         AgStepsPub=r(P["steps"]["p50"]), AgStepsPubMax=r(P["steps"]["max"]), AgStepsLive=r(L["steps_per_session"]["p50"]),
         AgSessMin=r(P["span_s"]["p50"] / 60, 1), AgSessMaxMin=r(P["span_s"]["max"] / 60),
         AgSessLiveMin=r(L["session_s"]["p50"] / 60, 1),
         AgPromptTok=r(L["prompt_tokens"]["p50"]), AgPromptTokMax=r(L["prompt_tokens"]["max"]),
         AgCacheHit=pct(L["cache_hit"]["p50"]))
# memory
M.update(SvPeakTyp=r(S["peak_over_mean"]["p50"], 1), SvPeakTypMax=r(S["peak_over_mean"]["max"], 1),
         AgPeakTyp=r(P["peak_over_typical"]["p50"]), AgPeakTypMax=r(P["peak_over_typical"]["max"]),
         AgCallMemMB=r(P["mem_peak_mb"]["p50"] * MB, 1), SafeOverTyp=r(512 / P["mem_peak_mb"]["p50"]), AgCallMemMaxGB=r(P["mem_peak_mb"]["max"] * MB / 1000, 1),
         AgSessPeakMB=r(P["session_peak_mb"]["p50"]), SvMemMaxMB=r(S["mem_peak_mb"]["max"]),
         SvMemMedMB=r(S["mem_peak_mb"]["p50"]), GuestFloorMB=r(L["guest_floor_mb"]["p50"] * MB),
         LiveRSSMax=r(max(max(s["vmm_rss_kb"] for s in t["samples"]) for t in D.live_sessions()) / 1024))
for c in (128, 256, 512, 1024):
    M[f"Cap{ {128: 'A', 256: 'B', 512: 'C', 1024: 'D'}[c]}Broken"] = pct(POL["rate"][f"memcap:{c}"])
    M[f"Cap{ {128: 'A', 256: 'B', 512: 'C', 1024: 'D'}[c]}OOM"] = r(POL["agg"][f"memcap:{c}"]["oom"])
# the timeline session (figures/make_timeline_fig.py)
import json                                                # noqa: E402
_t = json.load(open(D.RES / "agent" / "baseline" / "sympy__sympy-19346.r0.json"))
_tc = [c for c in _t["tool_calls"] if "t_end" in c]
M.update(TLBusy=r(100 * sum(c["t_end"] - c["t_start"] for c in _tc) / (_tc[-1]["t_end"] - _tc[0]["t_start"]), 1),
         TLCalls=r(len(_tc)), TLMin=r((_t["t_end"] - _t["t_begin"]) / 60, 1),
         TLHostMB=r(max(s["vmm_rss_kb"] for s in _t["samples"]) / 1024 * MB))

# ------------------------------------------------------------------ E2/E5: state
M.update(BrokenFresh=pct(POL["rate"]["fresh"]), BrokenWs=pct(POL["rate"]["fresh_extstate"]),
         BrokenReset=pct(POL["rate"]["reset"]),
         SessFresh=r(POL["agg"]["fresh"]["sessions_broken"]), SessWs=r(POL["agg"]["fresh_extstate"]["sessions_broken"]),
         SessReset=r(POL["agg"]["reset"]["sessions_broken"]))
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

# ------------------------------------------------------------------ E3: keep-alive
ka = lambda side, p: pct(K[(side, p)]["cold_frac"])        # noqa: E731
M.update(KASvTenMin=ka("serverless", "ttl:600"), KAAgTenMin=ka("agent-published", "ttl:600"),
         KASvHybrid=ka("serverless", "hybrid"), KAAgHybrid=ka("agent-published", "hybrid"),
         KAAgLiveTenMin=ka("agent", "ttl:600"), KASvTenSec=pct(K[("serverless", "ttl:10")]["cold_frac"], 0),
         KAAgTenSec=pct(K[("agent-published", "ttl:10")]["cold_frac"], 0),
         KASvOneMin=pct(K[("serverless", "ttl:60")]["cold_frac"], 0), KAAgOneMin=ka("agent-published", "ttl:60"),
         SnapSave=r(S["snapshot_s"]["p50"], 2), SnapRestoreMs=ms(S["restore_s"]["p50"]))

# ------------------------------------------------------------------ E6/E6b: GPU context
names = {1: "One", 2: "Two", 4: "Four", 6: "Six", 8: "Eight"}
for n, d in E.items():
    M[f"Hit{names[n]}"] = pct(d["hit"]); M[f"Lat{names[n]}"] = r(d["lat_s"]["p50"], 2 if d["lat_s"]["p50"] < 1 else 1)
    M[f"CtxCap{names[n]}"] = r(d["ctx_sum"] / H["kv_capacity_tokens"], 1)
_e6 = {x["config"]: x for x in D.e6_live()}
M.update(LiveHitLo=pct(min(x["cache_hit_mean"] for x in _e6.values()), 0),
         LiveHitHi=pct(max(x["cache_hit_mean"] for x in _e6.values()), 0))

# ------------------------------------------------------------------ what-if (Potential)
span = sum(x["span"] for x in WM["rows"])
M.update(WMSavePeak=pct(WM["save_vs_peak"], 0), WMDensityPeak=r(WM["density_vs_peak"], 1),
         WMSaveVM=pct(WM["save_vs_vm"], 0), WMDensityVM=r(WM["density_vs_vm"]),
         WMFixedPeakGB=r(sum(x["fixed_peak"] for x in WM["rows"]) / span * MB / 1000, 2),
         WMElasticGB=r(sum(x["elastic"] for x in WM["rows"]) / span * MB / 1000, 2),
         WMSessSaveMed=pct(WM["per_session_save"]["p50"], 0))
sus = {x["T"]: x for x in WS["rows"]}
for T, tag in ((1, "One"), (5, "Five"), (10, "Ten")):
    M[f"SusFree{tag}"] = pct(sus[T]["released_frac"], 0)
    M[f"SusAdd{tag}"] = ms(sus[T]["added_per_step_s"], 1)
    M[f"SusResume{tag}"] = pct(sus[T]["resume_frac"], 0)
k8, k6 = WK["rows"][8], WK["rows"][6]
M.update(KVRecompEight=r(k8["recompute_total"]), KVReloadEight=r(k8["reload_total"], 1),
         KVRecompTurn=r(k8["recompute_s"]["p50"], 2), KVReloadTurnMs=ms(k8["reload_s"]["p50"]),
         KVHostGB=r(k8["host_gb"], 1), KVSpeedup=r(WK["speedup"]))
M.update(RBReplay=r(WR["replay_s"]["p50"], 1), RBReplayPnn=r(WR["replay_s"]["p90"]), RBSnapMs=ms(WR["snapshot_s"]),
         RBRatio=r(WR["replay_s"]["p50"] / WR["snapshot_s"], -1) if False else r(round(WR["replay_s"]["p50"] / WR["snapshot_s"], -1)))
M.update(CSLost=r(WC["lost_s"], 1), CSSerial=r(WC["separate_s"], 2), CSJointMs=ms(WC["coordinated_s"]),
         CSReprefill=r(WC["reprefill_s"], 2), CSKVReloadMs=ms(WC["kv_reload_s"]),
         CSRatio=r(WC["separate_s"] / WC["coordinated_s"]))

# the literature survey's counts come from gen_tables.py (tables/practice-macros.tex)

out = ["% AUTO-GENERATED by gen_macros.py from study/ data -- DO NOT EDIT BY HAND"]
for k in sorted(M):
    assert k.isalpha(), k
    out.append("\\newcommand{\\%s}{%s}" % (k, M[k]))
(Path(__file__).resolve().parent / "macros.tex").write_text("\n".join(out) + "\n")
print(len(M), "macros written")
