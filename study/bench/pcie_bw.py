"""Host<->GPU copy bandwidth on this host (pinned memory, 1 GiB transfers).

Used by the paper's what-if estimate for keeping an agent's KV cache in host DRAM during a tool call
instead of recomputing it. Run with the vLLM venv while the GPU is idle:
    .venv-llm/bin/python bench/pcie_bw.py
Output: results/pcie_bw.json
"""
import json, os, time
import torch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N, REPS = 1 << 30, 10

h = torch.empty(N, dtype=torch.uint8).pin_memory()
d = torch.empty(N, dtype=torch.uint8, device="cuda")
for _ in range(3):                                  # warm-up; also wakes the PCIe link from its idle gen
    d.copy_(h, non_blocking=True)
torch.cuda.synchronize()


def gbps(fn):
    torch.cuda.synchronize(); t = time.perf_counter()
    for _ in range(REPS):
        fn()
    torch.cuda.synchronize()
    return REPS * N / (time.perf_counter() - t) / 1e9


res = {"device": torch.cuda.get_device_name(0), "bytes": N, "reps": REPS,
       "h2d_gbps": gbps(lambda: d.copy_(h, non_blocking=True)),
       "d2h_gbps": gbps(lambda: h.copy_(d, non_blocking=True)), "ts": time.time()}
json.dump(res, open(os.path.join(ROOT, "results", "pcie_bw.json"), "w"), indent=1)
print(res)
