# Serverless vs. agentic AI: measured characterization gap

All numbers below were measured on one host (2× AMD EPYC 9255, 629 GB RAM, RTX 3070 8 GB, Linux 6.8)
with the same sandbox for both workloads: Firecracker v1.16.1 microVMs, guest kernel 6.1.141,
2 vCPU / 4 GiB per VM. Raw data is in `results/`; scripts are in `bench/`.

## Workloads

| Side | What ran | Size |
|---|---|---|
| Serverless | 14 functions: 8 from FunctionBench (aws/cpu-memory), 6 from vSwarm (Python). Function bodies verbatim; S3/gRPC/MongoDB transport replaced by local files and one of-watchdog-style HTTP handler | 1,484 invocations (5 cold starts × 20 warm calls × 14 functions, + 14 snapshot restores) |
| Serverless arrivals | Azure Functions 2019 trace, day 1 (Shahrad et al., ATC'20) | 15,485 apps |
| Agent, live | mini-SWE-agent 2.4.6 + Qwen3-4B-AWQ (thinking mode) on vLLM 0.30, SWE-bench Verified, 12 tasks from 10 repos | 24 sessions, 669 steps |
| Agent, published | Official SWE-bench bash-only trajectories of Claude 4.5 Sonnet, GPT-5 mini, GLM-5 (mini-SWE-agent 2.0) on the same 12 tasks, replayed command by command | 36 sessions, 1,753 comparable calls |

## Results

### E1 — one call, step by step
| | Serverless invocation | Agent tool call |
|---|---|---|
| microVM boot (p50) | 0.165 s | 0.164 s — identical sandbox |
| Decide what to run | fixed code | model decode: 8.4 s per step (p50, live) |
| Platform/harness overhead | 0.6 ms (p50) | 4.5 ms harness + 1.7 ms transport (p50) |
| Execution (p50 / p99) | 65 ms / 12.3 s | 17 ms / 3.5 s (published tool calls) |
| Time between calls | independent requests | 5.3 s p50, 51 s p99 (published) |
| Sandbox idle share of session | — | 99.6% (p50, live) |
| Memory peak / typical | 1.10× (p50 over functions) | 46× p50, up to 1,750× (max call ÷ median call, per session) |
| Largest single call | 434 MB | 2.97 GB |
| Prompt tokens served from cache | — | 97.7% (p50 per step, live) |

### E2 — run agent calls as stateless functions (published trajectories)
A call is counted as broken only when the same-sandbox control reproduced it and the policy did not.

| Policy | Calls broken | Sessions affected |
|---|---|---|
| Fresh sandbox per call (stateless FaaS) | 33.6% | 36 / 36 |
| Fresh sandbox + workspace saved/restored per call (AgentX/FAME style) | 25.1% | 33 / 36 |

Why the workaround fails: state lives outside the workspace. Example (pytest-dev__pytest-7432, Claude 4.5 Sonnet):
call 8 runs `pip install -e .`, which installs a `pytest` entry point into `/opt/miniconda3`; call 9 then fails with
return code 127 in a fresh sandbox. Of broken script/test runs, 148 of 162 stay broken with the workaround.

### E3 — keep-alive policies (same simulator for both sides)
| Policy | Serverless cold% | Agent cold% (published) | Cost per cold start |
|---|---|---|---|
| 10-min TTL | 2.5% | 2.0% | serverless 0.22 s (boot + runtime) vs agent 2.0 s (snapshot + restore of session state) |
| Hybrid histogram | 2.4% | 2.0% | same |
| Tear down after every call | 100% | 100% | agent: +2.0 s on every call |
Cold-start rates are similar; the consequence differs: a serverless cold start loses nothing, an agent cold start must restore
or lose the session (see E2). Serverless idle times come from 1-minute bins, so TTLs under 5 min are not meaningful on that side.

### E4 — fixed per-call memory size (published trajectories)
| Limit | Calls broken | OOM-killed calls |
|---|---|---|
| 128 MB | 2.7% | 25 |
| 256 MB | 1.3% | 24 |
| 512 MB | 0.0% | 1 |
| ≥ 1 GB | 0.0% | 0 |
Sizing at the typical call (≈1.4 MB p50) would fail; sizing at the peak (up to 3 GB) wastes most memory most of the time.

### E5 — isolation between calls of one session
| Policy | Result |
|---|---|
| Groundhog-style reset to pristine snapshot after each call | breaks 33.6% of calls (36/36 sessions); reset itself is cheap: 12 ms restore + 2 ms disk revert (reflink) |
| SAND-style shared sandbox (census every 10 calls) | 29/36 sessions changed files outside the workspace (median 665, max 4,204, excluding Python bytecode caches and the /etc/resolv.conf that bench/replay.py writes itself; corrected 2026-10-02); 17/36 left files in /tmp; 29/36 grew the home directory |

### E6 — GPU-side context across tool calls
Live agents (1, 2, 4 concurrent; +60 s pauses): 93–96% of prompt tokens from cache, no preemptions — sessions were too short to fill the cache.
Trace-driven replay of recorded conversations (1 generated token per turn, recorded gaps):

| Concurrent sessions | Prompt tokens from cache | Prefill latency p50 |
|---|---|---|
| 1 | 96.6% | 0.13 s |
| 2 | 98.2% | 0.10 s |
| 4 | 95.1% | 0.22 s |
| 6 | 34.5% | 11.3 s |
| 8 | 18.0% | 15.8 s |

## What this shows
1. The sandbox carries over unchanged: same microVM, same 0.16 s boot.
2. The serverless contract does not: stateless execution breaks a third of real agent calls, and the standard
   workaround still breaks a quarter, because agents mutate the environment, not only files.
3. Agents add a GPU-side cold start with no serverless counterpart; on this GPU it appears as a cliff beyond 4 concurrent sessions.
4. Fixed memory sizing does not fit: per-session peak-to-typical ratio is 46× (median), versus 1.1× for functions.

## Limitations
- One host, one GPU (8 GB), one small local model; live-agent timing is dominated by a slow model (99.7% of session time).
- Published trajectories are replayed without the model, so replay measures environment effects, not model adaptation;
  an agent seeing a broken call might recover, at the cost of extra steps.
- Replay compares outputs with digits masked; 41 of 1,794 published calls (2.3%) were not reproducible even in the same-sandbox control and are excluded.
- Snapshot cost is for a 4 GiB VM; smaller VMs snapshot faster.
- Serverless functions run behind a uniform HTTP handler, not their original gRPC/S3 transports.
- Azure 2019 trace has 1-minute resolution.

<!-- live sessions: generated by bench/findings_live.py from figures/paper_data.py, do not edit by hand -->
## Live sessions with a hosted model (added 2026-11-10)

The live sessions above used a small local model. These use Claude Opus 5.5 through its hosted API, in the same microVMs (2 vCPU, 4 GiB), with mini-SWE-agent 2.4.6. The agent runs *under* a policy and the benchmark's own tests grade the result, so the question is no longer which commands break but which tasks still get solved.

| Script (`bench/`) | What it does |
|---|---|
| `agent_run_api.py` | SWE-bench Verified sessions: `--policy session` (one microVM), `fresh` (new microVM per command, nothing kept), `fresh_files` (new microVM per command, repository changes and /tmp kept); `--env testbed` or `image` |
| `grade_live.py`, `replay_live.py`, `analyze_live.py` | official SWE-bench grading; replays of the session runs under the policies of `replay.py`; summary |
| `tb_prepare.py` | Terminal-Bench 2.0 tasks that fit the microVM (at most 4 GiB, 2 CPUs, no GPU, image at most 1.5 GB): pull the task image, export it to an ext4 root file system |
| `tb_run.py` | Terminal-Bench sessions: `session`, `fresh_disk` (new microVM per command booted from the previous command's disk), `fresh_files` (working directory and /tmp kept), `--tell` (the task text says what the sandbox keeps); 900 s per command, the task's own time limit per session; the task's `tests/test.sh` grades the state left behind |
| `tb_replay_mem.py` | replays the session runs without the model, every command under one memory limit (size 0: no limit, the control) |
| `analyze_tb.py` | per run and pooled summaries; the paper's numbers come from `figures/paper_data.py` (`hosted*()`, `tb()`, `tb_memcap()`) |
| `redact_results.py` | prepares the session files for publication: removes account details that an API error or a filtered reply left in them, and adds Terminal-Bench's canary string to its sessions |
| `restore_cmds.py` | one-off repair of the first SWE-bench run, whose recorder had cut commands at 2,000 characters (the model's message holds the whole command) |

Results are in `results/agent/opus55_*` and `results/agent/tb_opus55_*` (sessions), `results/grade_opus55_*.json`, `results/replay_live_opus55_*.jsonl` and `results/tb_memcap_*.jsonl`; task lists in `tasks/`.

### E7 - SWE-bench Verified, 12 tasks, three repetitions, two environments

| Policy | Tasks solved | Commands per session (p50) | Minutes (p50) |
|---|---|---|---|
| one microVM per session | 70 of 71 | 7 | 0.6 |
| new microVM per command, repository and /tmp kept | 68 of 72 | 7 | 0.7 |
| new microVM per command, nothing kept (one repetition, 80-step limit) | 5 of 12 | 77 | 4.1 |

- One microVM per session (71 sessions): the sandbox waits for the model 91% of a session (p50), 2.7 s per reply; commands run 47 ms (p50); largest command over median command 12x (p50); no session passes 15 minutes (longest 3.7).
- Replays of those sessions: the control reproduces 511 of 511 commands; a new microVM per command breaks 36.8% (in 71 of 71 sessions); with the repository and /tmp kept 0.8%; a 128 MiB limit fails a command in 16 sessions, 256 MiB in 4, 512 MiB in 1, 1 GiB in 0.
- Keeping the repository costs 382 ms per command (boot, restore, save; p50).
- Set aside, as on Terminal-Bench: 1 of the 72 sessions with one microVM, which the model provider's safety filter ended; it is in none of the numbers above.
- For comparison, the same harness graded the 24 sessions of the local model (`results/agent/baseline`, E1): 0 resolved, 2 submitted a patch (`results/grade_qwen_local_r*.json`; for grading, `baseline/<task>.r<k>.json` was copied to `agent/qwen_local_r<k>/<task>.json`). This is why the paper no longer uses them.

### E8 - Terminal-Bench 2.0, 80 of 89 tasks, two repetitions

Sessions that say nothing about a policy are set aside, with the reason (`analyze_tb.py`): `filter` (the model provider's safety filter cut the model's replies and the session ended), `api` (the API refused the session), `disk` (the task's tests could not be installed: the first pass ran on images with 4 GiB free where the tasks declare 10 GiB), `dns` (a harness fault under `fresh_disk`, fixed afterwards). The second repetition lost many sessions to the filter, so some tasks rest on one session per policy.

| Policy | Sessions run | Set aside | Graded | Solved |
|---|---|---|---|---|
| session | 166 | 49 (2 api, 1 disk, 46 filter) | 117 | 101 |
| fresh_disk | 171 | 68 (4 api, 2 disk, 2 dns, 60 filter) | 103 | 77 |
| fresh_files | 168 | 64 (2 api, 1 disk, 59 filter, 2 killed) | 104 | 72 |
| fresh_files_told | 84 | 36 (5 api, 31 filter) | 48 | 31 |

Tasks graded under all three policies: 59; the session sandbox solves 51 of them in every graded repetition. Of those:

| Policy | Never solved | Why |
|---|---|---|
| new microVM per command, disk kept | 8: git-multibranch, install-windows-3.11, kv-store-grpc, mailman, nginx-request-logging, pypi-server, raman-fitting, train-fasttext | in 6 the session sandbox ends with a server or emulator still running, which the tests contact |
| new microVM per command, working directory and /tmp kept | 12: build-cython-ext, build-pmars, chess-best-move, extract-moves-from-video, git-multibranch, install-windows-3.11, kv-store-grpc, mailman, nginx-request-logging, pypi-server, sqlite-with-gcov, train-fasttext | the 7 above, plus tasks whose tools or results are installed outside the directory |

- On the 38 tasks that every policy solves, install commands per session: session 0.20, disk 0.28, directory 0.84; mean session minutes: session 0.9, disk 1.1, directory 1.6.
- Telling the agent what its sandbox keeps (one run, 48 comparable tasks): 10 of the 11 tasks lost with the directory kept stay lost.
- One microVM per session (117 graded sessions): 6 commands and 0.8 minutes (p50), 9.2 minutes at p90, 40 at most; 9 sessions pass 15 minutes and 2 commands run into the 900 s limit of a command; the sandbox waits for the model 81% of a session (p50) but 33% of all sandbox time; 43 sessions install software, 47 change files outside the working directory, 21 end with a process still running.
- Memory: largest command over median command 5x (p50); largest command up to 3.0 GiB. Replayed under one limit per command (62 first-pass sessions; the no-limit control fails in 0 of 62, which are left out): a command fails in 21 of 62 sessions at 128 MiB, 12 of 62 sessions at 256 MiB, 6 of 62 sessions at 512 MiB, 4 of 61 sessions at 1024 MiB, 1 of 60 sessions at 2048 MiB.

### What the live sessions change

1. Pure statelessness fails at the task level, not only at the command level.
2. Keeping the working directory is enough for tasks that only edit code and not for tasks that install, build or serve.
3. Keeping the whole disk still fails tasks that need a process to outlive its command: the state is the whole sandbox, memory included.
4. Session length and idle share depend on the task; they are not general properties of agents.
<!-- end of live sessions -->
