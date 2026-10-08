"""E6: GPU-side state across tool calls.

Runs N agents at the same time against the single vLLM server (8 GB GPU, 28,048-token KV cache),
each in its own Firecracker microVM. While a session waits on a tool, its KV blocks are only
kept by vLLM's prefix cache and can be evicted by the other sessions. For every LLM call we record
prompt tokens and how many were served from cache; misses are recomputation caused by eviction.

Also run with --pause S: a synthetic pause of S seconds is inserted before every 10th tool call,
standing in for human review or long tools, to see how cache reuse decays with idle time.
Output: results/agent/e6_c<N>_p<S>/*.json (same schema as agent_run.py)
"""
import argparse, json, os, sys, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "bench"))
import agent_run  # noqa: E402


class PausingEnv(agent_run.FirecrackerEnvironment):
    def __init__(self, *a, pause=0, **kw):
        super().__init__(*a, **kw); self.pause = pause; self.n = 0

    def execute(self, action, cwd="", *, timeout=None):
        self.n += 1
        if self.pause and self.n % 10 == 0:
            time.sleep(self.pause)
        return super().execute(action, cwd, timeout=timeout)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--concurrency", type=int, required=True)
    ap.add_argument("--pause", type=int, default=0)
    ap.add_argument("--only", nargs="+", required=True, help="instance ids; round-robin over agents")
    ap.add_argument("--step-limit", type=int, default=60)
    a = ap.parse_args()
    tasks = {t["instance_id"]: t for t in json.load(open(os.path.join(ROOT, "tasks", "verified_sample.json")))}
    run_id = f"e6_c{a.concurrency}_p{a.pause}"
    out = os.path.join(ROOT, "results", "agent", run_id)
    orig = agent_run.FirecrackerEnvironment
    agent_run.FirecrackerEnvironment = lambda *x, **k: PausingEnv(*x, pause=a.pause, **k)
    ids = [a.only[i % len(a.only)] for i in range(a.concurrency)]
    threads = []
    for i, iid in enumerate(ids):
        th = threading.Thread(target=agent_run.run_task,
                              args=(tasks[iid], out, a.step_limit, 1800, 2, 4096),
                              kwargs={"tag": f".s{i}"}, daemon=True)
        threads.append(th); th.start(); time.sleep(0.5)
    for th in threads:
        th.join()
    agent_run.FirecrackerEnvironment = orig
    print(f"{run_id} done", flush=True)


if __name__ == "__main__":
    main()
