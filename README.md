# Is Serverless a Misfit for Agentic AI?

Paper and artifact for **WoAIS2 '26**, the Second International Workshop on AI and Serverless (co-located with
ACM/IFIP Middleware 2026, Tarragona), where the paper was accepted.

**In one sentence.** Cloud providers run AI agents' commands in the same sandboxes they built for serverless
functions, and the sandbox carries over fine, but the serverless *contract* does not. Agents keep state between
commands, need very different memory from one command to the next, lose their cached context on a shared GPU, and
are owned by three parties with three timers. We argue that the operating system should manage the **agent
session**, not the function.

We test this on one host, in the same Firecracker microVM, with
- **14 serverless functions** from FunctionBench and vSwarm, and
- **coding agents on 12 SWE-bench Verified tasks**: 24 live sessions with a local Qwen3-4B model, plus 36 sessions
  replayed from the published traces of Claude Sonnet 4.5, GPT-5 mini and GLM-5.

## Repository map

| Path | What it is |
|---|---|
| `main.tex`, `sections/` | The paper (ACM SIGPLAN, 10 pt). One file per section. `main.tex` builds `main.pdf`, which marks every camera-ready change (added text blue, deleted text red and struck). |
| `main-clean.tex` | Builds `main-clean.pdf`, the same paper without the marks (the camera-ready version). |
| `references.bib`, `survey.bib`, `camera.bib` | Bibliography. `survey.bib` is generated from `study/lit/`, and `gen_camera_bib.py` merges both files into the shorter `camera.bib` that the paper reads (do not edit the generated files by hand). |
| `macros.tex`, `gen_macros.py` | Every number in the text is a macro computed from the data by `gen_macros.py`. |
| `tables/`, `gen_tables.py` | Table 1 (isolation survey), generated from `study/lit/`. |
| `figures/` | Figure scripts (`make_*.py`), shared style (`paper_style.py`) and data access (`paper_data.py`). |
| `build.sh`, `pack.py` | Build `main.pdf` and `main-clean.pdf`; make a zip to upload to Overleaf. |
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
./build.sh                         # paper        -> main.pdf (changes marked) and main-clean.pdf
python3 pack.py                    # optional: misfit-overleaf.zip to upload to Overleaf
```

The first four steps read only files in this repository, so both PDFs can be rebuilt from it alone.

## Rerun the experiments

Needs a Linux host with KVM, Firecracker v1.16, Docker, an NVIDIA GPU (we used an 8 GB RTX 3070) and two Python
environments: vLLM 0.30.0 for the model and mini-SWE-agent 2.4.6 for the agent. All commands run from `study/`;
`AGENT_GUIDE.md` has the full setup and options.

| Experiment | Command | Output in `results/` |
|---|---|---|
| Serverless functions (cold, warm, snapshot) | `python3 bench/serverless_run.py` | `serverless.jsonl` |
| Live agent sessions | `./run_vllm.sh`, then `bench/agent_run.py` (see `launch_baseline.sh`) | `agent/` |
| Published traces | `python3 bench/fetch_published.py` | `../traces/published/` |
| Replay under serverless policies (fresh, fresh+files, reset, memory limits) | `bench/launch_published.sh`, `bench/launch_replays.sh` | `replay_published_*.jsonl`, `replay.jsonl` |
| Shared-sandbox census | `bench/launch_census.sh` | `census2_*.jsonl` |
| Keep-alive policies | `python3 bench/keepalive_sim.py` | `e3_keepalive.jsonl` |
| GPU cache with 1 to 8 sessions | `python3 bench/e6b_kvpressure.py --reset` | `e6b_reset.jsonl` |
| M1, versioned state (built) | `FC_RUN=/tmp/fcxfs/run python3 bench/mechanisms.py m1` (root) | `m1_versioned.jsonl` |
| M4, KV cache in host DRAM (built) | `./run_vllm.sh --kv-offloading-size 32`, then `e6b_kvpressure.py --reset --n 8 --out results/m4_offload.jsonl` | `m4_offload.jsonl` |
| Host-to-GPU copy bandwidth | `python3 bench/pcie_bw.py` | `pcie_bw.json` |

`bench/analyze_*.py` print summary tables (also saved in `results/analysis/`).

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
