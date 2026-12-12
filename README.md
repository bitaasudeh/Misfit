# Is Serverless a Misfit for Agentic AI?

Paper and artifact for **WoAIS2 '26**, the Second International Workshop on AI and Serverless (co-located with
ACM/IFIP Middleware 2026, Tarragona), where the paper was accepted.

**In one sentence.** Cloud providers run AI agents' commands in the same sandboxes they built for serverless
functions, and the sandbox carries over fine, but the serverless *contract* does not. An agent's state is its whole
sandbox (its disk and its running processes), its commands need very different memory, and its sandbox idles while
the model thinks but cannot be discarded. We argue that the operating system should manage the **agent session**,
not the function.

We state the contract as five properties (P1 to P5) and test each on one host, in the same Firecracker microVM, with
- **14 serverless functions** from FunctionBench and vSwarm,
- **a coding agent run live with a hosted frontier model** (Claude Opus 5.5) on 12 SWE-bench Verified tasks and on
  the 80 Terminal-Bench 2.0 tasks that fit the microVM, under four policies for what survives a command (the session
  sandbox, the whole disk, the working directory, nothing), graded by each benchmark's own tests, and
- **36 sessions replayed** from the published traces of Claude Sonnet 4.5, GPT-5 mini and GLM-5.

Earlier versions of the paper also used live sessions with a local model and a GPU cache experiment. Their scripts
and results are still in `study/` and in `study/FINDINGS.md`, but the paper no longer reports them.

## Repository map

| Path | What it is |
|---|---|
| `main.tex`, `sections/` | The paper (ACM SIGPLAN, 10 pt, 6 pages with references). One file per section. `main.tex` builds `main.pdf`. |
| `references.bib`, `survey.bib`, `camera.bib` | Bibliography. `survey.bib` is generated from `study/lit/`, and `gen_camera_bib.py` merges both files into the shorter `camera.bib` that the paper reads (do not edit the generated files by hand). |
| `macros.tex`, `gen_macros.py` | Every number in the text is a macro computed from the data by `gen_macros.py`. |
| `tables/`, `gen_tables.py` | Table 1 (isolation survey), generated from `study/lit/`. |
| `figures/` | Figure scripts (`make_*.py`), shared style (`paper_style.py`) and data access (`paper_data.py`). |
| `build.sh`, `pack.py` | Build `main.pdf`; make a zip to upload to Overleaf. |
| `hotcrp/` | The camera-ready bundle for HotCRP: PDF, minimal source zip, `.bbl`/`.aux`, abstract, references, CCS concepts, keywords. `hotcrp/make.sh` rebuilds it from the paper. |
| `study/bench/` | Experiment and analysis scripts. |
| `study/fc/` | Firecracker driver (`fcvm.py`) and the guest agent that runs each command (`fc-agent.c`). |
| `study/serverless/` | The 14 functions, their HTTP handler and Dockerfile. |
| `study/tasks/` | The 12 SWE-bench Verified tasks used. |
| `study/traces/published/` | Published agent traces of the three frontier models. |
| `study/results/`, `study/logs/` | Raw results and run logs that the paper's numbers come from. |
| `study/lit/` | Literature survey: one row per system, with the quote and URL that state its isolation. |
| `study/FINDINGS.md` | Plain summary of every experiment and its limitations. |
| `AGENT_GUIDE.md` | Detailed how-to for the whole study (host setup, data formats, lessons learned). |
| `deck/` | HTML slides (open in a browser). |

## Build the paper

Needs TeX Live (pdflatex, bibtex) and Python 3 with matplotlib.

```bash
python3 gen_macros.py              # numbers      -> macros.tex
python3 gen_tables.py              # Table 1      -> tables/, survey.bib
python3 gen_camera_bib.py          # bibliography -> camera.bib
python3 figures/make_all_figs.py   # figures      -> figures/*.pdf
./build.sh                         # paper        -> main.pdf (warns above 6 pages)
python3 pack.py                    # optional: misfit-overleaf.zip to upload to Overleaf
hotcrp/make.sh                     # the HotCRP bundle in hotcrp/ (rerun after any change to the paper)
```

The first four steps read only files in this repository, so the paper can be rebuilt from it alone.

## Rerun the experiments

Needs a Linux host with KVM, Firecracker v1.16, Docker and a Python environment with mini-SWE-agent 2.4.6. The
live sessions of the paper need an API key for a hosted model (`MISFIT_API_KEY`, see below). The older experiments
with a local model also need an NVIDIA GPU (we used an 8 GB RTX 3070) and vLLM 0.30.0. All commands run from
`study/`; `AGENT_GUIDE.md` has the full setup and options, and each script's docstring describes its policies.

| Experiment | Command | Output in `results/` |
|---|---|---|
| Serverless functions (cold, warm, snapshot) | `python3 bench/serverless_run.py` | `serverless.jsonl` |
| Live SWE-bench sessions with a hosted model, per policy | `MISFIT_API_KEY=... python3 bench/agent_run_api.py --run-id <id> --policy session\|fresh_files\|fresh` | `agent/opus55_*` |
| Grade those sessions (official SWE-bench harness); replay them under the policies | `bench/grade_live.py`, `bench/replay_live.py` | `grade_opus55_*.json`, `replay_live_opus55_*.jsonl` |
| Terminal-Bench 2.0: prepare the task images, then run live sessions per policy | `bench/tb_prepare.py`, then `MISFIT_API_KEY=... python3 bench/tb_run.py --run-id <id> --policy session\|fresh_disk\|fresh_files` | `agent/tb_opus55_*`, `superseded/` |
| Terminal-Bench sessions replayed under one memory limit per command (no model) | `python3 bench/tb_replay_mem.py --run-id tb_opus55_session_r0` | `tb_memcap_*.jsonl` |
| Summaries of the live runs | `bench/analyze_live.py`, `bench/analyze_tb.py`, `bench/findings_live.py` | section "Live sessions" of `FINDINGS.md` |
| Live agent sessions with a local model (not in the paper) | `./run_vllm.sh`, then `bench/agent_run.py` (see `launch_baseline.sh`) | `agent/baseline` |
| Published traces | `python3 bench/fetch_published.py` | `../traces/published/` |
| Replay under serverless policies (fresh, fresh+files, reset, memory limits) | `bench/launch_published.sh`, `bench/launch_replays.sh` | `replay_published_*.jsonl`, `replay.jsonl` |
| Shared-sandbox census | `bench/launch_census.sh` | `census2_*.jsonl` |
| Keep-alive policies (not in the paper) | `python3 bench/keepalive_sim.py` | `e3_keepalive.jsonl` |
| GPU cache with 1 to 8 sessions (not in the paper) | `python3 bench/e6b_kvpressure.py --reset` | `e6b_reset.jsonl` |
| M1, versioned state (built) | `FC_RUN=/tmp/fcxfs/run python3 bench/mechanisms.py m1` (root) | `m1_versioned.jsonl` |
| M4, KV cache in host DRAM (not in the paper) | `./run_vllm.sh --kv-offloading-size 32`, then `e6b_kvpressure.py --reset --n 8 --out results/m4_offload.jsonl` | `m4_offload.jsonl` |
| Host-to-GPU copy bandwidth (not in the paper) | `python3 bench/pcie_bw.py` | `pcie_bw.json` |

`bench/analyze_*.py` print summary tables (also saved in `results/analysis/`).

**Hosted model.** `agent_run_api.py` and `tb_run.py` read the API key from `MISFIT_API_KEY` (or
`ANTHROPIC_API_KEY`) and never write it to disk. `MISFIT_API_BASE` selects another Anthropic-compatible endpoint and
`MISFIT_MODEL` another model. A session that the model provider's safety filter ends says nothing about the sandbox:
the runner stops such a session, bars its task, and stops every run at the third filtered reply, and the analysis
sets these sessions aside. Several Terminal-Bench tasks (security, cryptanalysis, biology) trigger the filter, so
leave them out before running the benchmark through a hosted model.

**Note:** the setup adds one NAT rule so microVMs reach the internet; `UNDO_NAT.sh` removes it.

## Not in the repository

These are too large for GitHub or can be rebuilt or downloaded:

- **VM images** (`study/fc/images/`, about 43 GB) and the reflink disk image (`study/xfs.img`). Rebuild them with
  `fcvm.build_rootfs()` from the SWE-bench and `serverless/` Docker images.
- **Guest kernel and agent binary.** Use the Firecracker CI 6.1 kernel; build the agent with
  `gcc -O2 -static -o fc/fc-agent fc/fc-agent.c`.
- **Azure Functions 2019 trace.** Download from the
  [Azure Public Dataset](https://github.com/Azure/AzurePublicDataset) into `study/traces/`.
- **FunctionBench and vSwarm.** Clone the upstream repositories into `study/functionbench/` and `study/vSwarm/`.
- **Python environments** (`study/.venv-llm`, `study/.venv-agent`).

## Status and citation

Accepted at WoAIS2 '26. Citation details will be added when the proceedings are published.
