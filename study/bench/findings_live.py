#!/usr/bin/env python3
"""Write the section of FINDINGS.md on the live sessions with a hosted model (E7, E8).

Every number comes from figures/paper_data.py, the module the paper's macros come from, so the section and the
paper cannot disagree. Run it after new results arrive:

    python3 bench/findings_live.py            # print the section
    python3 bench/findings_live.py --write    # replace it in FINDINGS.md (between the two marker lines)
"""
import glob
import json
import sys
from pathlib import Path

STUDY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDY.parent / "figures"))
import paper_data as D  # noqa: E402
H, G, HP, HS, T, TM = D.hosted(), D.hosted_grades(), D.hosted_policies(), D.hosted_stateless(), D.tb(), D.tb_memcap()
s, L, told = T["shape"]["session"], T["ladder"], T["told"]
g = lambda *c: f"{sum(G[x]['resolved'] for x in c)} of {sum(G[x]['sessions'] for x in c)}"
aside = lambda p: ", ".join(f"{v} {k}" for k, v in sorted(T["shape"][p]["set_aside"].items()))
pol = {"session": "session", "fresh_disk": "disk", "fresh_files": "directory"}
out = []
P = out.append
P("## Live sessions with a hosted model (added 2026-11-10)\n")
P("The live sessions above used a small local model. These use Claude Opus 5.5 through its hosted API, in the same microVMs "
  "(2 vCPU, 4 GiB), with mini-SWE-agent 2.4.6. The agent runs *under* a policy and the benchmark's own tests grade the result, "
  "so the question is no longer which commands break but which tasks still get solved.\n")
P("| Script (`bench/`) | What it does |\n|---|---|")
P("| `agent_run_api.py` | SWE-bench Verified sessions: `--policy session` (one microVM), `fresh` (new microVM per command, nothing kept), `fresh_files` (new microVM per command, repository changes and /tmp kept); `--env testbed` or `image` |")
P("| `grade_live.py`, `replay_live.py`, `analyze_live.py` | official SWE-bench grading; replays of the session runs under the policies of `replay.py`; summary |")
P("| `tb_prepare.py` | Terminal-Bench 2.0 tasks that fit the microVM (at most 4 GiB, 2 CPUs, no GPU, image at most 1.5 GB): pull the task image, export it to an ext4 root file system |")
P("| `tb_run.py` | Terminal-Bench sessions: `session`, `fresh_disk` (new microVM per command booted from the previous command's disk), `fresh_files` (working directory and /tmp kept), `--tell` (the task text says what the sandbox keeps); 900 s per command, the task's own time limit per session; the task's `tests/test.sh` grades the state left behind |")
P("| `tb_replay_mem.py` | replays the session runs without the model, every command under one memory limit (size 0: no limit, the control) |")
P("| `analyze_tb.py` | per run and pooled summaries; the paper's numbers come from `figures/paper_data.py` (`hosted*()`, `tb()`, `tb_memcap()`) |")
P("| `redact_results.py` | prepares the session files for publication: removes account details that an API error or a filtered reply left in them, and adds Terminal-Bench's canary string to its sessions |")
P("| `restore_cmds.py` | one-off repair of the first SWE-bench run, whose recorder had cut commands at 2,000 characters (the model's message holds the whole command) |\n")
P("Results are in `results/agent/opus55_*` and `results/agent/tb_opus55_*` (sessions), `results/grade_opus55_*.json`, "
  "`results/replay_live_opus55_*.jsonl` and `results/tb_memcap_*.jsonl`; task lists in `tasks/`.\n")
P("### E7 - SWE-bench Verified, 12 tasks, three repetitions, two environments\n")
P("| Policy | Tasks solved | Commands per session (p50) | Minutes (p50) |\n|---|---|---|---|")
P(f"| one microVM per session | {g('session', 'session_img')} | {H['commands']['p50']:.0f} | {H['session_s']['p50'] / 60:.1f} |")
P(f"| new microVM per command, repository and /tmp kept | {g('ffiles', 'ffiles_img')} | {HS['files']['commands']['p50']:.0f} | {HS['files']['session_s']['p50'] / 60:.1f} |")
P(f"| new microVM per command, nothing kept (one repetition, 80-step limit) | {g('fresh')} | {HS['nothing']['commands']['p50']:.0f} | {HS['nothing']['session_s']['p50'] / 60:.1f} |\n")
P(f"- One microVM per session ({H['sessions']} sessions): the sandbox waits for the model {100 * H['share_llm']['p50']:.0f}% of a session (p50), "
  f"{H['reply_s']['p50']:.1f} s per reply; commands run {1e3 * H['exec_s']['p50']:.0f} ms (p50); largest command over median command "
  f"{H['peak_over_typical']['p50']:.0f}x (p50); no session passes 15 minutes (longest {H['session_s']['max'] / 60:.1f}).")
P(f"- Replays of those sessions: the control reproduces {HP['control_ok']} of {HP['control_calls']} commands; a new microVM per command breaks "
  f"{100 * HP['rate']['fresh']:.1f}% (in {HP['agg']['fresh']['sessions_broken']} of {HP['sessions']} sessions); with the repository and /tmp kept "
  f"{100 * HP['rate']['fresh_extstate']:.1f}%; a 128 MiB limit fails a command in {HP['memcap'][128]['sessions']} sessions, 256 MiB in "
  f"{HP['memcap'][256]['sessions']}, 512 MiB in {HP['memcap'][512]['sessions']}, 1 GiB in {HP['memcap'][1024]['sessions']}.")
P(f"- Keeping the repository costs {1e3 * HS['files']['overhead_s']['p50']:.0f} ms per command (boot, restore, save; p50).")
P(f"- Set aside, as on Terminal-Bench: {H['ran'] - H['sessions']} of the {H['ran']} sessions with one microVM, which the model provider's "
  "safety filter ended; it is in none of the numbers above.")
_local = [json.load(open(f)) for f in sorted(glob.glob(str(D.RES / "grade_qwen_local_r[0-9].json")))]
if _local:
    _n = sum(len(g["sessions"]) for g in _local); _ok = sum(bool(v.get("resolved")) for g in _local for v in g["sessions"].values())
    _sub = sum(bool(v.get("submitted")) for g in _local for v in g["sessions"].values())
    P(f"- For comparison, the same harness graded the {_n} sessions of the local model (`results/agent/baseline`, E1): "
      f"{_ok} resolved, {_sub} submitted a patch (`results/grade_qwen_local_r*.json`; for grading, `baseline/<task>.r<k>.json` "
      "was copied to `agent/qwen_local_r<k>/<task>.json`). This is why the paper no longer uses them.\n")
else:
    P("")
P("### E8 - Terminal-Bench 2.0, 80 of 89 tasks, two repetitions\n")
P("Sessions that say nothing about a policy are set aside, with the reason (`analyze_tb.py`): `filter` (the model provider's safety "
  "filter cut the model's replies and the session ended), `api` (the API refused the session), `disk` (the task's tests could not be "
  "installed: the first pass ran on images with 4 GiB free where the tasks declare 10 GiB), `dns` (a harness fault under `fresh_disk`, "
  "fixed afterwards). The second repetition lost many sessions to the filter, so some tasks rest on one session per policy.\n")
P("| Policy | Sessions run | Set aside | Graded | Solved |\n|---|---|---|---|---|")
for p in ("session", "fresh_disk", "fresh_files", "fresh_files_told"):
    v = T["shape"][p]
    P(f"| {p} | {v['ran']} | {v['stopped']} ({aside(p)}) | {v['sessions']} | {v['solved']} |")
P("")
P(f"Tasks graded under all three policies: {L['tasks']}; the session sandbox solves {L['base']} of them in every graded repetition. Of those:\n")
P("| Policy | Never solved | Why |\n|---|---|---|")
P(f"| new microVM per command, disk kept | {len(L['per']['fresh_disk']['lost'])}: {', '.join(L['per']['fresh_disk']['lost'])} | in {L['per']['fresh_disk']['lost_procs']} the session sandbox ends with a server or emulator still running, which the tests contact |")
P(f"| new microVM per command, working directory and /tmp kept | {len(L['per']['fresh_files']['lost'])}: {', '.join(L['per']['fresh_files']['lost'])} | the {L['lost_both']} above, plus tasks whose tools or results are installed outside the directory |\n")
P(f"- On the {L['all_solved']} tasks that every policy solves, install commands per session: "
  + ", ".join(f"{pol[p]} {L['per'][p]['price']['installs'] / L['per'][p]['price']['sessions']:.2f}" for p in L["policies"])
  + "; mean session minutes: " + ", ".join(f"{pol[p]} {L['per'][p]['price']['session_s']['mean'] / 60:.1f}" for p in L["policies"]) + ".")
P(f"- Telling the agent what its sandbox keeps (one run, {told['tasks']} comparable tasks): {len(told['per']['fresh_files_told']['lost'])} of the "
  f"{len(told['per']['fresh_files']['lost'])} tasks lost with the directory kept stay lost.")
P(f"- One microVM per session ({s['sessions']} graded sessions): {s['commands']['p50']:.0f} commands and {s['session_s']['p50'] / 60:.1f} minutes (p50), "
  f"{s['session_s']['p90'] / 60:.1f} minutes at p90, {s['session_s']['max'] / 60:.0f} at most; {s['over_limit']} sessions pass 15 minutes and "
  f"{s['cmd_at_limit']} commands run into the 900 s limit of a command; the sandbox waits for the model {100 * s['share_llm']['p50']:.0f}% of a session "
  f"(p50) but {100 * s['share_llm_time_weighted']:.0f}% of all sandbox time; {s['install_sessions']} sessions install software, "
  f"{s['outside_sessions']} change files outside the working directory, {s['proc_sessions']} end with a process still running.")
c = TM["caps"]
P(f"- Memory: largest command over median command {s['peak_over_typical']['p50']:.0f}x (p50); largest command up to {s['peak_max_mb']['max'] / 1024:.1f} GiB. "
  f"Replayed under one limit per command ({max(o['sessions'] for o in c.values())} first-pass sessions; the no-limit control fails in "
  f"{TM['control']['fail']} of {TM['control']['sessions']}, which are left out): a command fails in "
  + ", ".join(f"{c[k]['fail']} of {c[k]['sessions']} sessions at {k} MiB" for k in sorted(c)) + ".\n")
P("### What the live sessions change\n")
P("1. Pure statelessness fails at the task level, not only at the command level.")
P("2. Keeping the working directory is enough for tasks that only edit code and not for tasks that install, build or serve.")
P("3. Keeping the whole disk still fails tasks that need a process to outlive its command: the state is the whole sandbox, memory included.")
P("4. Session length and idle share depend on the task; they are not general properties of agents.")
text = "\n".join(out).rstrip() + "\n"
if "--write" in sys.argv:
    B = "<!-- live sessions: generated by bench/findings_live.py from figures/paper_data.py, do not edit by hand -->\n"
    OLD = "<!-- live sessions: generated from figures/paper_data.py, do not edit by hand -->\n"
    E = "<!-- end of live sessions -->\n"
    p = STUDY / "FINDINGS.md"
    s = p.read_text().replace(OLD, B)
    block = B + text + E
    s = s[:s.index(B)] + block + s[s.index(E) + len(E):] if B in s else s.rstrip("\n") + "\n\n" + block
    p.write_text(s)
    print(f"FINDINGS.md: {len(text.splitlines())} lines in the live section")
else:
    print(text, end="")
