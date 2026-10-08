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
