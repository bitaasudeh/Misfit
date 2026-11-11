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
# Measurements only: no simulation and no what-if model feeds the paper. The serverless side is S. The agent side
# is the live sessions of a hosted model (D.hosted*, D.tb*, below) and the published sessions of three other
# models (P, POL, C, MC). The sessions of the local model and the GPU experiments are no longer in the paper.
S, P, POL, C, MC = D.serverless(), D.published(), D.policies(), D.census(), D.memcap()
M = {}


def pct(x, nd=1):
    return r(100 * x, nd)


def ms(x, nd=0):
    return r(1e3 * x, nd)


# ------------------------------------------------------------------ setup and workloads
_inst = sorted({i for _, i in D.replays()})               # the tasks of the published sessions ("<org>__<repo>-<n>")
M.update(NumFn=r(S["functions"]), NumFnFB=r(S["n_fb"]), NumFnVS=r(S["n_vs"]), NumInv=r(S["invocations"]),
         NumSvColdPer=r(S["cold_runs"] / S["functions"]), NumSvWarmPer=r(S["warm_runs"] / S["functions"]),
         NumSvRestorePer=r(S["restore_runs"] / S["functions"]),
         NumTasks=r(len(_inst)), NumRepos=r(len({i.rsplit("-", 1)[0] for i in _inst})),
         NumPubSess=r(P["sessions"]), NumPubCalls=r(P["calls_total"]), NumPubComparable=r(P["calls"]),
         NumModels=r(len(P["models"])))
MB = 1.048576                                         # one MiB in decimal MB; the paper uses MB and GB
M.update(SnapMemMB=r(S["snap_mem_mb"] * MB), SnapMemGB=r(S["snap_mem_mb"] * MB / 1000, 1))

# ------------------------------------------------------------------ E1: one call
M.update(SvBoot=r(S["vm_boot_s"]["p50"], 2), SvBootMs=ms(S["vm_boot_s"]["p50"]),
         SvRuntimeMs=ms(S["runtime_ready_s"]["p50"]), SvOverheadMs=ms(S["overhead_s"]["p50"], 1),
         SvExecMs=ms(S["warm_exec_s"]["p50"]), SvExecPnn=r(S["warm_exec_s"]["p99"], 1),
         SvColdCost=r(S["cold_start_s"]["p50"], 2), SvColdTotal=r(S["cold_total_s"]["p50"], 2),
         SvColdExecMs=ms(S["cold_exec_s"]["p50"]),
         AgExecMs=ms(P["exec_s"]["p50"]), AgExecPnn=r(P["exec_s"]["p99"], 1),
         AgGap=r(P["gap_s"]["p50"], 1), AgGapPnn=r(P["gap_s"]["p99"]), AgGapPten=r(P["gap_s"]["p10"], 1),
         AgGapUnderMin=pct(sum(x < 60 for x in P["gaps"]) / len(P["gaps"])), AgGapMax=r(P["gap_s"]["max"]),
         AgStepsPub=r(P["steps"]["p50"]), AgStepsPubMax=r(P["steps"]["max"]),
         AgSessMin=r(P["span_s"]["p50"] / 60, 1), AgSessMaxMin=r(P["span_s"]["max"] / 60),
         AgSessOverLimit=r(sum(s["ts"][-1] - s["ts"][0] > 900 for s in P["per_session"])))   # past Lambda's 15 min
# memory
M.update(SvPeakTyp=r(S["peak_over_mean"]["p50"], 1), SvPeakTypMax=r(S["peak_over_mean"]["max"], 1),
         AgPeakTyp=r(P["peak_over_typical"]["p50"]), AgPeakTypMax=r(P["peak_over_typical"]["max"]),
         AgCallMemMB=r(P["mem_peak_mb"]["p50"] * MB, 1), SafeOverTyp=r(1024 / P["mem_peak_mb"]["p50"]),
         AgGapUnderSave=pct(sum(g < S["snapshot_s"]["p50"] for g in P["gaps"]) / len(P["gaps"])),
         AgSessPeakMB=r(P["session_peak_mb"]["p50"]), SvMemMaxMB=r(S["mem_peak_mb"]["max"]),
         SvMemMedMB=r(S["mem_peak_mb"]["p50"]))
for c, tag in ((128, "A"), (256, "B"), (512, "C"), (1024, "D")):     # fixed memory limits (MiB)
    M[f"Cap{tag}Fail"] = pct(MC[c]["fail_frac"])
    M[f"Cap{tag}FailN"] = r(MC[c]["fail"])
    M[f"Cap{tag}MB"] = r(c * MB)                                      # the same limit in decimal MB
    M[f"Cap{tag}Sess"] = r(MC[c]["sessions"])                         # sessions with at least one failed command
    M[f"Cap{tag}OomN"] = r(MC[c]["oom"])                              # failed commands that the OOM killer ended
M.update(CapCalls=r(MC[128]["calls"]))
assert MC[1024]["fail"] == 0                              # rerun() relies on the 1 GiB replay failing nothing
M.update(RerunS=r(D.rerun()["p50"], 1))

# ------------------------------------------------------------------ published sessions: where the time goes
# From the timestamps of the published frontier-model runs alone (D.turns()): no local model is involved.
# A "wait" is the time the sandbox has nothing to run, from a turn's last command result to the next model reply.
T = D.turns()
_models = [v["p50"] for v in T["share_model"].values()]
M.update(AgTurns=r(T["turns"]["p50"]), AgWait=r(T["wait_s"]["p50"], 1), AgWaitPninety=r(T["wait_s"]["p90"]),
         AgWaitPnn=r(T["wait_s"]["p99"]), AgWaitMax=r(T["wait_s"]["max"]),
         AgWaitUnderMin=pct(sum(w < 60 for w in T["waits"]) / len(T["waits"])),
         AgWaitUnderSave=pct(sum(w < S["snapshot_s"]["p50"] for w in T["waits"]) / len(T["waits"]), 0),
         AgToolRecMs=ms(T["tool_s"]["p50"]),
         AgWaitShare=pct(T["share"]["p50"], 0), AgWaitShareMin=pct(T["share"]["min"], 0),
         AgWaitShareMax=pct(T["share"]["max"], 0),
         AgWaitShareLo=pct(min(_models), 0), AgWaitShareHi=pct(max(_models), 0),   # per-model medians
         AgWaitShareOurs=pct(T["share_replay"]["p50"], 0))                         # commands timed in our microVM

# ------------------------------------------------------------------ E2/E5: state
M.update(BrokenFresh=pct(POL["rate"]["fresh"]), BrokenWs=pct(POL["rate"]["fresh_extstate"]),
         BrokenReset=pct(POL["rate"]["reset"]),
         SessFresh=r(POL["agg"]["fresh"]["sessions_broken"]), SessWs=r(POL["agg"]["fresh_extstate"]["sessions_broken"]),
         SessReset=r(POL["agg"]["reset"]["sessions_broken"]),
         BrokenFreshN=r(POL["agg"]["fresh"]["broken"]), BrokenResetN=r(POL["agg"]["reset"]["broken"]))
for p, tag in (("fresh", "Fresh"), ("fresh_extstate", "Ws")):
    vals = [POL["rate_model"][(p, m)] for m in P["models"]]
    M[f"Broken{tag}Lo"] = pct(min(vals), 0); M[f"Broken{tag}Hi"] = pct(max(vals), 0)
M.update(CenSess=r(C["sessions"]), CenOutside=r(C["n_outside"]), CenOutsideMed=r(C["outside"]["p50"]),
         CenOutsideMax=r(C["outside"]["max"]), CenTmp=r(C["n_tmp"]), CenHome=r(C["n_home"]), CenProcs=r(C["n_procs"]))
ex = D.example_break()
M.update(ExIdx=r(ex["idx"]), ExRc=r(ex["rc"]))
# where the breaks come from: commands up to a session's first install, after it, and in sessions without one
I = D.installs()
_z = lambda p, z: I["zones"].get((p, z), {"calls": 0, "broken": 0})
_ws = {z: _z("fresh_extstate", z) for z in ("before", "after", "none")}
_fr = {z: _z("fresh", z) for z in ("before", "after", "none")}
assert sum(v["broken"] for v in _ws.values()) == POL["agg"]["fresh_extstate"]["broken"]
M.update(InstSess=r(I["sessions"]), InstNoneSess=r(I["sessions_none"]), InstCmds=r(I["commands"]),
         InstFirst=r(I["first"]["p50"]),
         BrokenWsN=r(POL["agg"]["fresh_extstate"]["broken"]),
         WsPreInstN=r(_ws["before"]["calls"]), WsPreInstBroken=r(_ws["before"]["broken"]),
         WsPostInstN=r(_ws["after"]["calls"]), WsPostInstBroken=r(_ws["after"]["broken"]),
         WsPostInstRate=pct(_ws["after"]["broken"] / _ws["after"]["calls"], 0),
         WsPostInstShare=pct(_ws["after"]["broken"] / POL["agg"]["fresh_extstate"]["broken"], 0),
         WsNoInstN=r(_ws["none"]["calls"]), WsNoInstBroken=r(_ws["none"]["broken"]),
         FreshPreInstRate=pct(_fr["before"]["broken"] / _fr["before"]["calls"]),
         FreshPostInstRate=pct(_fr["after"]["broken"] / _fr["after"]["calls"], 0))
cost = POL["cost"]
M.update(WsSaveMs=ms(cost[("fresh_extstate", "state_save_s")]["p50"]),
         WsRestoreMs=ms(cost[("fresh_extstate", "state_restore_s")]["p50"]),
         WsStateKB=r(cost[("fresh_extstate", "state_bytes")]["p50"] / 1024, 1),
         ResetRestoreMs=ms(cost[("reset", "start_s")]["p50"]), ResetRevertMs=ms(cost[("reset", "copy_disk_s")]["p50"], 1),
         FreshStartMs=ms(cost[("fresh", "start_s")]["p50"]))

# ------------------------------------------------------------------ cold start: snapshot of a 4 GiB microVM
M.update(SnapSave=r(S["snapshot_s"]["p50"], 2), SnapRestoreMs=ms(S["restore_s"]["p50"]))

# ------------------------------------------------------------------ M1 measured: versions after every command
_m1 = D.m1_versioned()
if _m1 and _m1["undo_n"]:
    M.update(MOneSess=r(_m1["sessions"]), MOneUndoN=r(_m1["undo_n"]), MOneVersions=r(_m1["versions"]),
             MOneVersionMs=ms(_m1["version_s"]["p50"]), MOneVersionPnn=ms(_m1["version_s"]["p90"]),
             MOneDiffMB=r(_m1["diff_mb"]["p50"], 1), MOneFullS=r(_m1["full_s"]["p50"], 2),
             MOneRestoreMs=ms(_m1["restore_s"]["p50"]), MOneRerunS=r(_m1["rerun_s"]["p50"], 1),
             MOneRestoreOk=r(_m1["restore_ok"]), MOneRerunOk=r(_m1["rerun_ok"]),
             MOneRatio=r(_m1["rerun_s"]["p50"] / _m1["restore_s"]["p50"]))

# ------------------------------------------------------------------ live sessions of a hosted frontier model
# SWE-bench Verified tasks solved live by the hosted model in the testbed (D.hosted*): the one-microVM sessions,
# their replays under the FaaS policies, the same agent run live under a stateless policy, and official grades.
HM, HG, HP, HS = D.hosted(), D.hosted_grades(), D.hosted_policies(), D.hosted_stateless()
_g = lambda *cfgs: (sum(HG[c]["resolved"] for c in cfgs), sum(HG[c]["sessions"] for c in cfgs))
_envr = [HP["env"][e]["rate"] for e in ("prepared", "image")]
assert HM["sessions"] == HP["sessions"]                   # the sessions and their replays are the same set
# Section 4.6: "its microVM still occupies the ... MB of host memory of its peak" (the two medians agree)
assert round(HM["vmm_end_mb"]["p50"]) == round(HM["vmm_peak_mb"]["p50"])
assert HP["agg"]["fresh"]["sessions_broken"] == HP["sessions"]     # "in all \HmSess sessions" (Section 4.3)
M.update(HmName=D.HOSTED_NAME, HmSess=r(HM["sessions"]), HmTasks=r(HM["tasks"]), HmReps=r(HG["session"]["runs"]),
         HmRan=r(HM["ran"]), HmAside=r(HM["ran"] - HM["sessions"]),      # run, and set aside (ended by the safety filter)
         HmCalls=r(HM["calls"]), HmCmds=r(HM["commands"]["p50"]), HmCmdsMax=r(HM["commands"]["max"]),
         HmSessMin=r(HM["session_s"]["p50"] / 60, 1), HmSessMaxMin=r(HM["session_s"]["max"] / 60, 1),
         HmSessOverLimit=r(HM["over_limit"]),
         HmWaitShare=pct(HM["share_llm"]["p50"], 0), HmWaitShareMin=pct(HM["share_llm"]["min"], 0),
         HmReply=r(HM["reply_s"]["p50"], 1), HmReplyPninety=r(HM["reply_s"]["p90"], 1),
         HmReplyUnderMin=pct(HM["replies_under_min"]), HmReplyUnderSave=pct(HM["replies_under_save"], 0),
         HmSaveResume=r(HM["save_resume_s"], 1),
         HmBootMs=ms(HM["vm_boot_s"]["p50"]), HmExecMs=ms(HM["exec_s"]["p50"]),
         HmHarnessMs=ms(HM["harness_s"]["p50"], 1),          # the harness's own time per step, without model and command
         HmIdleMB=r(HM["guest_idle_mb"]["p50"] * MB), HmHostPeakMB=r(HM["vmm_peak_mb"]["p50"] * MB),
         HmHostEndMB=r(HM["vmm_end_mb"]["p50"] * MB), HmInstSess=r(HM["installs"]),
         HmFilteredReplies=r(HM["filtered_replies"]), HmFilterStopped=r(HM["filter_stopped"]))
# tasks resolved (official harness), per policy; the two environments pooled and apart
# "all \HmTasks" in the text: a session sandbox resolves every task in every graded session (prepared environment)
assert HG["session"]["tasks_always"] == HG["session"]["tasks"] == HM["tasks"]
M.update(HmOkSess=r(_g("session", "session_img")[0]), HmOkSessOf=r(_g("session", "session_img")[1]),
         HmOkSessPrep=r(_g("session")[0]), HmOkSessPrepOf=r(_g("session")[1]), HmOkSessImg=r(_g("session_img")[0]),
         HmOkWs=r(_g("ffiles", "ffiles_img")[0]), HmOkWsOf=r(_g("ffiles", "ffiles_img")[1]),
         HmOkWsPrep=r(_g("ffiles")[0]), HmOkWsImg=r(_g("ffiles_img")[0]), HmOkEnvOf=r(_g("ffiles")[1]),
         HmOkNone=r(_g("fresh")[0]), HmOkNoneOf=r(_g("fresh")[1]))
# replays of the one-microVM sessions
M.update(HmCtrlCalls=r(HP["control_calls"]), HmCtrlOk=r(HP["control_ok"]),
         HmBrokenFresh=pct(HP["rate"]["fresh"], 0), HmBrokenFreshN=r(HP["agg"]["fresh"]["broken"]),
         HmBrokenFreshLo=pct(min(x["fresh"] for x in _envr), 0), HmBrokenFreshHi=pct(max(x["fresh"] for x in _envr), 0),
         HmSessFresh=r(HP["agg"]["fresh"]["sessions_broken"]),      # the text says "in all \HmSess sessions"
         HmBrokenWs=pct(HP["rate"]["fresh_extstate"]), HmBrokenWsN=r(HP["agg"]["fresh_extstate"]["broken"]),
         HmSessWs=r(HP["agg"]["fresh_extstate"]["sessions_broken"]),
         HmPeakTyp=r(HM["peak_over_typical"]["p50"]), HmSessPeakMB=r(HM["session_peak_mb"]["p50"] * MB),
         HmSessPeakMaxMB=r(HM["session_peak_mb"]["max"] * MB),
         HmCenOutside=r(HP["n_outside"]), HmCenOutsideMax=r(HP["outside"]["max"]), HmCenTmp=r(HP["n_tmp"]),
         HmCenProcs=r(HP["n_procs"]))
for c, tag in ((128, "A"), (256, "B"), (512, "C"), (1024, "D")):
    M[f"HmCap{tag}Fail"] = pct(HP["memcap"][c]["fail_frac"]); M[f"HmCap{tag}FailN"] = r(HP["memcap"][c]["fail"])
    M[f"HmCap{tag}Sess"] = r(HP["memcap"][c]["sessions"])
# the same agent, live, with a new microVM for every command
M.update(HmWsOverheadMs=ms(HS["files"]["overhead_s"]["p50"]), HmWsStartMs=ms(HS["files"]["parts"]["start_s"]["p50"]),
         HmWsRestoreMs=ms(HS["files"]["parts"]["state_restore_s"]["p50"]),
         HmWsSaveMs=ms(HS["files"]["parts"]["state_save_s"]["p50"]),
         HmWsSessMin=r(HS["files"]["session_s"]["p50"] / 60, 1), HmWsWaitShare=pct(HS["files"]["share_llm"]["p50"], 0),
         HmNoneCmds=r(HS["nothing"]["commands"]["p50"]), HmNoneMin=r(HS["nothing"]["session_s"]["p50"] / 60, 1),
         HmNoneLimit=r(HS["nothing"]["exit"].get("LimitsExceeded", 0)),
         HmNoneSessCmds=r(HS["session_prepared"]["commands"]["p50"]),     # the same tasks with one microVM per session
         HmNoneStepLimit=r(max(len(t["model_calls"]) for t in D.hosted_sessions("fresh"))),   # that run's step limit
         HmSafeOverIdle=r(1024 / HM["guest_idle_mb"]["p50"], 1),          # 1 GiB over the guest's memory between commands
         HmLiveSess=r(sum(HG[c]["sessions"] for c in HG)))                 # every graded live session, all policies

# ------------------------------------------------------------------ Terminal-Bench 2.0 with the hosted model
# Harder tasks (installs, builds, servers, training), graded by each task's own tests (D.tb()). The comparison of
# policies counts only tasks that every policy graded; sessions that the provider's safety filter ended are left out.
TB = D.tb()
if "session" in TB["shape"]:
    _s = TB["shape"]["session"]
    M.update(TbAll=r(TB["benchmark"]), TbTasks=r(TB["eligible"]), TbReps=r(TB["runs"]["session"]),
             TbSess=r(_s["sessions"]), TbSessTasks=r(_s["tasks"]), TbStopped=r(_s["stopped"]), TbRan=r(_s["ran"]),
             TbFilterStopped=r(_s["set_aside"].get("filter", 0)),
             TbNeverGraded=r(TB["eligible"] - _s["tasks"]),               # tasks with no graded session-sandbox session
             TbWaitShareAll=pct(_s["share_llm_time_weighted"], 0),
             TbSolved=r(_s["solved"]), TbSolvedPct=pct(_s["solved"] / _s["sessions"], 0), TbCalls=r(_s["calls"]),
             TbCmds=r(_s["commands"]["p50"]), TbCmdsMax=r(_s["commands"]["max"]),
             TbSessMin=r(_s["session_s"]["p50"] / 60, 1), TbSessPninetyMin=r(_s["session_s"]["p90"] / 60, 1),
             TbSessMaxMin=r(_s["session_s"]["max"] / 60), TbSessOverLimit=r(_s["over_limit"]),
             TbTimeExceeded=r(_s["time_exceeded"]),
             TbWaitShare=pct(_s["share_llm"]["p50"], 0), TbWaitShareMin=pct(_s["share_llm"]["min"], 0),
             TbReply=r(_s["reply_s"]["p50"], 1), TbBusySess=r(_s["busy_sessions"]),
             TbReplyAll=r(D.pct(_s["replies"], 50), 1),
             TbReplyUnderMin=pct(sum(x < 60 for x in _s["replies"]) / len(_s["replies"])),
             TbExecMs=ms(_s["exec_s"]["p50"]), TbExecPninety=r(_s["exec_s"]["p90"]), TbExecPnn=r(_s["exec_s"]["p99"]),
             TbLiveSess=r(sum(v["sessions"] for v in TB["shape"].values())),      # graded, all policies
             TbLiveRan=r(sum(v["ran"] for v in TB["shape"].values())),
             TbLiveAside=r(sum(v["stopped"] for v in TB["shape"].values())),
             TbCmdMaxS=r(_s["cmd_max_s"]["max"]), TbLongCmdSess=r(_s["long_cmd_sessions"]), TbCmdTimeouts=r(_s["cmd_timeouts"]),
             TbCmdAtLimit=r(_s["cmd_at_limit"]), TbAtLimitSess=r(_s["at_limit_sessions"]),
             TbInstSess=r(_s["install_sessions"]), TbInstPct=pct(_s["install_sessions"] / _s["sessions"], 0),
             TbProcSess=r(_s["proc_sessions"]), TbProcPct=pct(_s["proc_sessions"] / _s["census_sessions"], 0),
             TbOutsideSess=r(_s["outside_sessions"]), TbOutsidePct=pct(_s["outside_sessions"] / _s["census_sessions"], 0),
             TbOutsideMax=r(_s["outside"]["max"]),
             TbPeakTyp=r(_s["peak_over_typical"]["p50"]), TbPeakTypMax=r(_s["peak_over_typical"]["max"]),
             TbCmdMedMB=r(_s["peak_med_mb"]["p50"] * MB), TbSessPeakMB=r(_s["peak_max_mb"]["p50"] * MB),
             TbSessPeakMaxMB=r(_s["peak_max_mb"]["max"] * MB), TbSessPeakMaxGB=r(_s["peak_max_mb"]["max"] * MB / 1000, 1),
             TbGuestMB=r(_s["guest_mb"]["p50"] * MB), TbHostPeakMB=r(_s["vmm_peak_mb"]["p50"] * MB),
             TbHostPeakMaxMB=r(_s["vmm_peak_mb"]["max"] * MB))
    for c, tag in ((128, "A"), (256, "B"), (512, "C"), (1024, "D"), (2048, "E")):
        M[f"TbOver{tag}Sess"] = r(_s["over_mb"][c])                     # sessions with a command above this size
    # Section 4.5 gives the SWE-bench share of replies under a minute for both benchmarks: it is the lower one
    assert sum(x < 60 for x in _s["replies"]) / len(_s["replies"]) >= HM["replies_under_min"]
    _l = TB["ladder"]                                                 # session, disk kept, working directory kept
    if len(_l["policies"]) == 3:
        _ps, _pd, _pw = (_l["per"][p] for p in D.TB_LADDER)
        M.update(TbLadderTasks=r(_l["tasks"]), TbLadderBase=r(_l["base"]), TbLadderAll=r(_l["all_solved"]),
                 TbOkSess=r(_ps["solved"]), TbOkDisk=r(_pd["solved"]), TbOkWs=r(_pw["solved"]), TbOkOf=r(_ps["sessions"]),
                 TbKeptDisk=r(_pd["kept"]), TbKeptWs=r(_pw["kept"]),
                 TbLostDisk=r(len(_pd["lost"])), TbLostWs=r(len(_pw["lost"])),
                 TbLostDiskProcs=r(_pd["lost_procs"]), TbLostWsProcs=r(_pw["lost_procs"]),
                 TbLostBoth=r(_l["lost_both"]), TbLostWsOnly=r(_l["lost_only"]["fresh_files"]),
                 TbLostDiskOnly=r(_l["lost_only"]["fresh_disk"]),
                 TbOkSessPct=pct(_ps["solved"] / _ps["sessions"], 0), TbOkDiskPct=pct(_pd["solved"] / _pd["sessions"], 0),
                 TbOkWsPct=pct(_pw["solved"] / _pw["sessions"], 0),
                 TbPriceDiskInst=r(_pd["price"]["installs"]) if _pd["price"] else "0",
                 # install commands per session with only the directory kept, over those in a session sandbox
                 TbInstRatio=r((_pw["price"]["installs"] / _pw["price"]["sessions"])
                               / (_ps["price"]["installs"] / _ps["price"]["sessions"])),
                 TbDiskOverheadMs=ms(TB["shape"]["fresh_disk"]["overhead_s"]["p50"]),
                 TbWsOverheadMs=ms(TB["shape"]["fresh_files"]["overhead_s"]["p50"]))
        if _pw["price"]:
            M.update(TbPriceSessCmds=r(_ps["price"]["commands"]["mean"], 1), TbPriceWsCmds=r(_pw["price"]["commands"]["mean"], 1),
                     TbPriceDiskCmds=r(_pd["price"]["commands"]["mean"], 1),
                     TbPriceSessMin=r(_ps["price"]["session_s"]["mean"] / 60, 1),
                     TbPriceWsMin=r(_pw["price"]["session_s"]["mean"] / 60, 1),
                     TbPriceDiskMin=r(_pd["price"]["session_s"]["mean"] / 60, 1),
                     TbPriceSessInst=r(_ps["price"]["installs"]), TbPriceWsInst=r(_pw["price"]["installs"]))

    _t = TB["told"]                                                   # the agent told what its sandbox keeps
    if "fresh_files_told" in _t["per"]:
        M.update(TbToldTasks=r(_t["tasks"]), TbToldBase=r(_t["base"]),
                 TbToldLostWs=r(len(_t["per"]["fresh_files"]["lost"])), TbToldLost=r(len(_t["per"]["fresh_files_told"]["lost"])),
                 TbToldInst=r(_t["per"]["fresh_files_told"]["price"]["installs"]),
                 TbToldWsInst=r(_t["per"]["fresh_files"]["price"]["installs"]),
                 TbToldSessInst=r(_t["per"]["session"]["price"]["installs"]))

    M.update(NumLiveAll=r(sum(HG[c]["sessions"] for c in HG) + sum(v["sessions"] for v in TB["shape"].values())))

# the first-pass Terminal-Bench sessions replayed, without the model, under one memory size per command
TM = D.tb_memcap()
if TM["caps"]:
    _c = TM["caps"]
    M.update(TbCapSess=r(max(o["sessions"] for o in _c.values())), TbCapCtlFail=r(TM["control"]["fail"]),
             TbCapEMB=r(2048 * MB))
    for c, tag in ((128, "A"), (256, "B"), (512, "C"), (1024, "D"), (2048, "E")):
        if c in _c:
            M[f"TbCap{tag}Fail"] = r(_c[c]["fail"]); M[f"TbCap{tag}Oom"] = r(_c[c]["oom"])
            M[f"TbCap{tag}Slow"] = r(_c[c]["slow"]); M[f"TbCap{tag}Of"] = r(_c[c]["sessions"])
            M[f"TbCap{tag}Pct"] = pct(_c[c]["fail_frac"], 0)

# the literature survey's counts come from gen_tables.py (tables/practice-macros.tex)

out = ["% AUTO-GENERATED by gen_macros.py from study/ data -- DO NOT EDIT BY HAND"]
for k in sorted(M):
    assert k.isalpha(), k
    out.append("\\newcommand{\\%s}{%s}" % (k, M[k]))
(Path(__file__).resolve().parent / "macros.tex").write_text("\n".join(out) + "\n")
print(len(M), "macros written")
