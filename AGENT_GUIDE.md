# Agent guide: the Misfit project

Read this first. It explains what the project is, where everything is, how to run each piece, what the data
files contain, what has already been learned the hard way, and what is still open.

## 0. Current state (10 November 2026): read this before the rest

The paper was rewritten after acceptance, and Sections 1 to 7 below describe the project as it was before.
What changed:

- **Story.** The paper states the FaaS contract as five properties (P1 to P5) and tests each one. Section 4 of
  the paper has one subsection per property, in this order, and every other section follows the same order.
- **Evidence.** The agent side is now a coding agent run live with a hosted model (Claude Opus 5.5) on SWE-bench
  Verified and Terminal-Bench 2.0, under policies for what survives a command (`session`, `fresh_disk`,
  `fresh_files`, `fresh`), graded by each benchmark's own tests. The published traces of three other models remain
  as replays. The local-model sessions, the GPU cache experiment (E6), the keep-alive simulation (E3) and M4 are
  no longer in the paper; their scripts and results stay in `study/`.
- **Where to look.** `study/FINDINGS.md`, section "Live sessions with a hosted model", has the numbers and the
  list of scripts (`bench/agent_run_api.py`, `grade_live.py`, `replay_live.py`, `tb_prepare.py`, `tb_run.py`,
  `tb_replay_mem.py`, `analyze_tb.py`, `findings_live.py`). Each script's docstring is its documentation.
  `figures/paper_data.py` (`hosted*()`, `tb*()`) is where the paper's numbers come from.
- **Hosted model.** The API key comes from `MISFIT_API_KEY` and is never written to disk. A model provider's safety
  filter can end sessions and, when it fires often, block the account. `tb_run.py` therefore stops a session at its
  first filtered reply and every run at the third. Leave the security, cryptanalysis and biology tasks of
  Terminal-Bench out before running it through a hosted model.
- **Writing rules for the paper.** Every number is a macro from `gen_macros.py`. No colon or semicolon inside a
  sentence of running text. Short, plain sentences, each term defined before its first use, 6 pages with references.

## 1. What the project is

A paper (working name **Misfit**) on the *characterization gap between serverless computing and agentic AI,
from an operating-systems point of view*. The claim under test: serverless infrastructure (sandboxes, keep-alive,
snapshots, stateless functions) is a misfit for AI agents' tool calls. The claim was framed as falsifiable
hypotheses and measured on one host with the same sandbox for both workloads.

Headline result so far: **the sandbox carries over, the serverless contract does not.** Full numbers are in
`study/FINDINGS.md` (read it second).

The user is a PhD student working with a supervisor. They want answers grounded in measured data or primary
sources, presented as clean tables, in simple language. Do not guess; mark inference as inference.

## 2. Folder layout

```
/home/bita/Misfit/
├── main.tex, sections/, references.bib, acmart.cls, figures/   ← the paper (ACM format, mostly TODOs)
├── main.pdf, misfit-overleaf.zip                                ← built paper / Overleaf export
├── deck/                                                        ← HTML presentations (open in a browser)
│   ├── slides-short.html        5 simple slides (latest, what the user prefers)
│   ├── slides.html              17-slide detailed deck
│   └── serverless-vs-agents.html long reference page with every table and source
├── AGENT_GUIDE.md                                               ← this file
└── study/                                                       ← all experiments, code, data (~268 GB on disk)
    ├── FINDINGS.md          results summary, per experiment, with limitations
    ├── bench/               experiment and analysis scripts (Python + launch_*.sh)
    ├── fc/                  Firecracker driver, guest agent, kernel, rootfs images
    ├── serverless/          the 14 serverless functions + HTTP handler + Dockerfile
    ├── tasks/               verified_sample.json: the 12 SWE-bench Verified tasks
    ├── traces/              Azure Functions 2019 trace (day 1) + published agent trajectories
    ├── results/             all raw data and analysis outputs (see §6)
    ├── logs/                run logs
    ├── functionbench/ vSwarm/   upstream benchmark repos (source of the function code)
    ├── .venv-llm/           Python venv with vLLM 0.30.0 (CUDA 13 torch)
    ├── .venv-agent/         Python venv with mini-swe-agent 2.4.6, litellm, swebench, datasets
    ├── run_vllm.sh          starts the local model server
    ├── UNDO_NAT.sh          removes the one host NAT rule this project added
    └── xfs.img              180 GB sparse XFS image, mounted at /tmp/fcxfs (reflink copies for replays)
```

The paper's `sections/main.tex` has an empty setup table and TODOs for Setup, Methodology and Workloads.
`study/FINDINGS.md` has the values for all of them.

## 3. Host and environment facts

| Item | Value |
|---|---|
| Machine | hostname ASHA, 2× AMD EPYC 9255 (96 threads), 629 GB RAM, Ubuntu, kernel 6.8.0-124 |
| GPU | 1× NVIDIA RTX 3070, **8 GB** — the main constraint on the model side |
| Sandbox | Firecracker v1.16.1 at `/root/.local/bin/firecracker`; guest kernel `study/fc/vmlinux` (6.1.141, Firecracker CI build) |
| VM shape used everywhere | 2 vCPU, 4096 MiB, one ext4 rootfs built from a Docker image |
| Model | `Qwen/Qwen3-4B-AWQ`, served as `qwen3-4b` on `127.0.0.1:8000`, 24,576-token context, 28,048-token KV cache |
| Disk | root filesystem ~85% full; SWE-bench Docker images are 4–7 GB each |
| The user runs as | `bita`; the agent sessions ran as root |

**Host changes left in place (tell the user if you change them):**
- NAT rule `iptables -t nat -I POSTROUTING 1 -s 172.30.0.0/16 ! -d 172.30.0.0/16 -j MASQUERADE` gives microVMs internet. Remove with `bash study/UNDO_NAT.sh`.
- `study/xfs.img` loop-mounted at `/tmp/fcxfs`. After a reboot, remount: `mkdir -p /tmp/fcxfs && mount -o loop /home/bita/Misfit/study/xfs.img /tmp/fcxfs`.
- vLLM is **stopped**. Start it with `setsid nohup study/run_vllm.sh > study/logs/vllm.log 2>&1 &` (about 60 s to come up).

The server is shared with other users. Do not kill processes you did not start.

## 4. The pieces, and how to run them

All commands assume `cd /home/bita/Misfit/study`. Long runs go in the background (`setsid nohup … &`).

### 4.1 Firecracker driver — `fc/fcvm.py`, `fc/fc-agent.c`
- `fc-agent` is a static C binary installed as `/sbin/fc-agent` (PID 1) in every rootfs. It serves a line protocol on TCP :7000: `EXEC` (run a command in a fresh cgroup, return rc, output, wall time, `memory.peak`, CPU, OOM kills), `EXECM` (same with a `memory.max` limit), `SPAWN` (background service), `STAT` (guest memory), `SYNC`. One handler process per connection, so sampling works during long commands. Rebuild with `gcc -O2 -static -w -o fc/fc-agent fc/fc-agent.c`; existing images keep their old copy until rebuilt or patched via loop mount.
- `fcvm.build_rootfs(docker_image, out.ext4)` exports an image to ext4 with fc-agent as init.
- `fcvm.VM(rootfs).boot()` → ~0.16 s. `vm.exec(cmd, cwd, timeout, keep, mem_max)`, `vm.save_snapshot(prefix)`, `VM.restore(prefix, …)` (~15 ms), `vm.stop()`.
- Network: each VM gets tap `fct<N>` and `172.30.<N>.1/.2`. Slots are claimed with `flock` files in `/tmp/fcstudy/slots`, so separate processes never collide.
- Env var `FC_RUN` selects the working dir for VM copies (default `/tmp/fcstudy`; replays use `/tmp/fcxfs/run` for instant reflink copies).

### 4.2 Serverless side
- `serverless/functions.py`: 14 functions. `fb_*` from FunctionBench `aws/cpu-memory`, `vs_*` from vSwarm Python. Bodies verbatim; S3/gRPC/Mongo replaced by local files in `serverless/data/`.
- `serverless/watchdog.py`: one warm Python process per function (of-watchdog style), `POST /invoke`.
- Image: `docker build -t study/serverless:1 serverless/`, rootfs `fc/images/serverless.ext4`.
- Run: `python3 bench/serverless_run.py --reps 5 --warm 20` → `results/serverless.jsonl`.

### 4.3 Agent side, live
- `bench/agent_run.py`: mini-swe-agent (`swebench_backticks.yaml` config) + local model + `FirecrackerEnvironment`. Records per step: model call timing and tokens (prompt, cached, completion), agent-program time, tool call (guest time, memory peak, CPU, rc), and a 0.5 s timeline of guest memory, VMM RSS and vLLM KV metrics.
- Run (vLLM must be up): `MSWEA_COST_TRACKING=ignore_errors .venv-agent/bin/python bench/agent_run.py --run-id <name> --step-limit 100 --reps 2` → `results/agent/<name>/<instance>.r<k>.json`.
- Sampling: Qwen3 thinking mode, T=0.6, top_p=0.95, top_k=20, max_tokens 6144.

### 4.4 Agent side, published trajectories (the strong-model evidence)
- `bench/fetch_published.py` downloads official SWE-bench "bash-only" mini-swe-agent trajectories for the 12 tasks from `s3://swe-bench-submissions` (public HTTPS) for Claude 4.5 Sonnet, GPT-5 mini and GLM-5, into `traces/published/<run>/<instance>.json` (command, rc, full raw output, timestamp per call).

### 4.5 Replay — `bench/replay.py` (E2, E4, E5)
Re-executes a recorded command sequence under a policy, without the model:
`stateful_census` (control: one sandbox, plus leakage census every 10 calls), `fresh` (new VM per call),
`fresh_extstate` (new VM + workspace saved/restored), `reset` (restore pristine snapshot per call), `memcap:<MB>`.
- Published: `FC_RUN=/tmp/fcxfs/run python3 bench/replay.py --published-run <run> --policies … --out results/replay_published_<x>.jsonl` (or `bench/launch_published.sh`).
- Published replays export the Docker image's own ENV and write a resolver (`1.1.1.1`), because those runs used the image PATH and had internet.
- Output comparison masks digits; a call is **broken** only if the control reproduced it and the policy did not.

### 4.6 Other experiments
| Script | Experiment | Output |
|---|---|---|
| `bench/keepalive_sim.py` | E3: fixed TTLs, Shahrad hybrid histogram, per-call teardown, on Azure trace + agent sessions (+ synthetic pauses, labeled) | `results/e3_keepalive.jsonl` |
| `bench/e6_concurrency.py` (`launch_e6.sh`) | E6: 1/2/4 live agents on one GPU, optional pauses | `results/agent/e6_c<N>_p<S>/` |
| `bench/e6b_kvpressure.py` | E6b: recorded conversations replayed against vLLM at 1–8 sessions, 1 output token | `results/e6b.jsonl` |

### 4.7 Analysis
`python3 bench/analyze_e1.py baseline`, `python3 bench/analyze_replay.py`, `python3 bench/analyze_e6.py`.
Printed tables are also saved in `results/analysis/*.txt`, and the full numbers in `*.json`.

## 5. Experiments and what they found (short)

| # | Question | Key number |
|---|---|---|
| E1 | Per-call breakdown on the same sandbox | boot 0.165 s both; agent memory peak÷typical 46× (median) vs 1.1× |
| E2 | Run agent calls as stateless functions | 33.6% calls broken; with workspace save/restore still 25.1% (`pip install` mutates `/opt/miniconda3`) |
| E3 | Serverless keep-alive on agents | similar cold% (≈2%); agent cold start costs 2.0 s restore vs 0.22 s |
| E4 | Fixed per-call memory | 128 MB: 2.7% broken; 256 MB: 1.3%; ≥512 MB: 0% |
| E5 | Reset vs share inside a session | reset breaks 33.6%; sharing: 36/36 sessions change files outside the workspace (median 667, bytecode caches excluded) |
| E6 | GPU context across tool calls | cache hits 95% at 4 sessions → 34.5% at 6 → 18% at 8; prefill 0.22 s → 11–16 s |

## 6. Data files

| File | One record per | Main fields |
|---|---|---|
| `results/serverless.jsonl` | invocation | `fn, rep, kind (cold/warm/restore), vm_boot_s, runtime_ready_s, exec_s, host_latency_s, svc_mem_peak, vmm_rss_kb` |
| `results/agent/baseline/*.json` | session | `boot, exit_status, steps[] (llm_s, tool_s, harness_s, model_call, tool_call), model_calls[], tool_calls[], samples[], messages[]` |
| `results/replay*.jsonl`, `results/census2_*.jsonl` | (session, policy) | `policy, source, calls[] (idx, rc, rec_rc, similarity, diverged, mem_peak_bytes, oom_kills, start_s, state_bytes, census…)` |
| `results/e3_keepalive.jsonl` | (unit, policy) | `side, policy, calls, cold, idle_loaded_s, loaded_s, busy_s` |
| `results/e6b.jsonl` | concurrency level | `n, sessions, rows[] (turn, prompt_tokens, cached_tokens, latency_s)` |
| `results/discarded/` | — | runs set aside (greedy-decoding loops, probes); not used in findings |

## 7. Lessons learned (avoid repeating these)
1. **Greedy decoding makes the 4B model loop** (~97 identical failing commands per task). Use thinking mode with the model card's sampling settings.
2. **The small model rarely builds state**, so state and memory claims rest on the published strong-model replays. Local runs are for timing and GPU data.
3. **Guest boot was ~1 s until the PS/2 keyboard probe was disabled** (`i8042.nokbd i8042.noaux`), now ~0.16 s. Readiness is detected from the serial console line `fc-agent: ready`, because a TCP probe before the guest network is up blocks on ARP.
4. **Network slots must be locked across processes**: a test VM once deleted a running VM's tap.
5. **FlashInfer JIT fails** (system nvcc 12.0 is older than torch's CUDA 13): `run_vllm.sh` uses `--attention-backend FLASH_ATTN` and `VLLM_USE_FLASHINFER_SAMPLER=0`. FP8 KV cache therefore isn't available; 16-bit KV is used.
6. **`pkill -f <pattern>` kills your own shell** if the pattern appears in the command line. Kill by PID.
7. **Published trajectories need the image ENV and internet** to replay faithfully; plain `python` there is the base conda Python, not the testbed env.
8. **mini-swe-agent truncates observations over 10,000 chars** to head[:5000] + tail[-5000:]; `replay.py` compares the same view.

## 8. Open items and suggested next steps
- Fill the paper's TODOs (setup table, methodology, workloads) from `study/FINDINGS.md`.
- Make figures (CDF of per-call memory, E2 broken-call bars by policy, E6b cliff) into `/home/bita/Misfit/figures/`.
- Strengthen E6 with a larger GPU or more live sessions; the live runs never crossed the cache cliff.
- Optionally measure agent recovery: run live agents under the `fresh` policy to see extra steps, not just broken calls.
- Decide paper type with the user: characterization, taxonomy, or mechanism (see `deck/slides-short.html`, last slide).
