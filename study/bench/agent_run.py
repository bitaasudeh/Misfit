"""Agent side: mini-SWE-agent + local Qwen3-4B (vLLM) solving SWE-bench Verified tasks
inside a Firecracker microVM, with per-step instrumentation.

Per task run it records:
  steps[]      one row per agent step: LLM call (start, end, prompt/cached/completion tokens),
               harness time, tool call (guest wall, cgroup memory peak, cpu, output size, rc)
  samples[]    0.5 s timeline: guest memory in use, VMM RSS, vLLM KV-cache usage, running/waiting
               requests, preemptions, prefix-cache hits
  boot         microVM boot breakdown
  exit         exit status and submitted patch
Output: results/agent/<run_id>/<instance_id>.json
"""
import argparse, json, os, re, sys, threading, time, traceback, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "fc"))
import fcvm  # noqa: E402
import yaml  # noqa: E402
import litellm  # noqa: E402
from minisweagent.agents.default import DefaultAgent  # noqa: E402
from minisweagent.models.litellm_textbased_model import LitellmTextbasedModel  # noqa: E402
from minisweagent.exceptions import Submitted  # noqa: E402
import minisweagent  # noqa: E402

VLLM = "http://127.0.0.1:8000"
CFG = yaml.safe_load(open(os.path.join(os.path.dirname(minisweagent.__file__), "config", "benchmarks", "swebench_backticks.yaml")))


def image_for(iid):
    return f"swebench/sweb.eval.x86_64.{iid.replace('__', '_1776_').lower()}:latest"


def rootfs_for(iid):
    import fcntl
    out = os.path.join(ROOT, "fc", "images", f"{iid}.ext4")
    with open(os.path.join(ROOT, "fc", "images", f".{iid}.lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        return fcvm.build_rootfs(image_for(iid), out, extra_mb=3072)


def vllm_metrics():
    txt = urllib.request.urlopen(VLLM + "/metrics", timeout=2).read().decode()
    want = {"vllm:kv_cache_usage_perc": "kv_usage", "vllm:num_requests_running": "running",
            "vllm:num_requests_waiting": "waiting", "vllm:num_preemptions_total": "preemptions",
            "vllm:prefix_cache_hits_total": "pc_hits", "vllm:prefix_cache_queries_total": "pc_queries"}
    out = {}
    for line in txt.splitlines():
        for k, v in want.items():
            if line.startswith(k + "{"):
                out[v] = float(line.rsplit(" ", 1)[1])
    return out


class FirecrackerEnvironment:
    """mini-SWE-agent environment that runs each command inside a Firecracker microVM."""

    def __init__(self, vm, cwd="/testbed", timeout=60, env=None, keep_leftovers=True):
        self.vm, self.cwd, self.timeout, self.env = vm, cwd, timeout, env or {}
        self.keep = keep_leftovers
        self.calls = []

    def get_template_vars(self, **kw):
        return {"cwd": self.cwd, "timeout": self.timeout, "system": "Linux", "release": "", "version": "",
                "machine": "x86_64", **kw}

    def serialize(self):
        return {"info": {"config": {"environment_type": "FirecrackerEnvironment"}}}

    def execute(self, action, cwd="", *, timeout=None):
        cmd = action.get("command", "")
        prefix = "".join(f"export {k}={json.dumps(v)}; " for k, v in self.env.items())
        t0 = time.time()
        try:
            r = self.vm.exec(prefix + cmd, cwd=cwd or self.cwd, timeout=timeout or self.timeout, keep=self.keep)
            out = {"output": r["output"], "returncode": r["rc"], "exception_info": ""}
            if r["rc"] == 124:
                out["exception_info"] = f"Command timed out after {timeout or self.timeout} seconds"
            rec = dict(t_start=t0, t_end=time.time(), command=cmd[:2000], rc=r["rc"], guest_wall_s=r["guest_wall_s"],
                       mem_peak_bytes=r["mem_peak_bytes"], cpu_s=r["cpu_s"], out_bytes=len(r["output"]),
                       roundtrip_s=r["roundtrip_s"])
        except Exception as e:
            out = {"output": "", "returncode": -1, "exception_info": f"environment error: {e}"}
            rec = dict(t_start=t0, t_end=time.time(), command=cmd[:2000], rc=-1, error=str(e))
        self.calls.append(rec)
        lines = out.get("output", "").lstrip().splitlines(keepends=True)
        if lines and lines[0].strip() == "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT" and out["returncode"] == 0:
            sub = "".join(lines[1:])
            raise Submitted({"role": "exit", "content": sub, "extra": {"exit_status": "Submitted", "submission": sub}})
        return out


class TimedModel(LitellmTextbasedModel):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.calls = []

    def _query(self, messages, **kw):
        t0 = time.time()
        resp = super()._query(messages, **kw)
        u = resp.usage
        cached = 0
        try:
            cached = (u.prompt_tokens_details or {}).get("cached_tokens", 0) if isinstance(u.prompt_tokens_details, dict) \
                else getattr(u.prompt_tokens_details, "cached_tokens", 0) or 0
        except Exception:
            pass
        self.calls.append(dict(t_start=t0, t_end=time.time(), prompt_tokens=u.prompt_tokens,
                               completion_tokens=u.completion_tokens, cached_tokens=cached,
                               finish_reason=resp.choices[0].finish_reason))
        return resp


class TimedAgent(DefaultAgent):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.steps = []

    def step(self):
        t0 = time.time()
        nm, ne = len(self.model.calls), len(self.env.calls)
        try:
            return super().step()
        finally:
            t1 = time.time()
            llm = sum(c["t_end"] - c["t_start"] for c in self.model.calls[nm:])
            tool = sum(c["t_end"] - c["t_start"] for c in self.env.calls[ne:])
            self.steps.append(dict(t_start=t0, t_end=t1, total_s=t1 - t0, llm_s=llm, tool_s=tool,
                                   harness_s=(t1 - t0) - llm - tool,
                                   model_call=self.model.calls[nm] if len(self.model.calls) > nm else None,
                                   tool_call=self.env.calls[ne] if len(self.env.calls) > ne else None))


class Sampler(threading.Thread):
    def __init__(self, vm, period=0.5):
        super().__init__(daemon=True)
        self.vm, self.period, self.rows, self.stop_ = vm, period, [], threading.Event()

    def run(self):
        while not self.stop_.is_set():
            row = {"t": time.time()}
            try:
                st = self.vm.stat()
                row["guest_used_kb"] = st["mem_total_kb"] - st["mem_avail_kb"]
            except Exception:
                pass
            row["vmm_rss_kb"] = self.vm.vmm_rss_kb()
            try:
                row.update(vllm_metrics())
            except Exception:
                pass
            self.rows.append(row)
            self.stop_.wait(self.period)


def run_task(inst, out_dir, step_limit, wall_limit, vcpus, mem_mib, keep_leftovers=True, tag=""):
    iid = inst["instance_id"]
    rootfs = rootfs_for(iid)
    vm = fcvm.VM(rootfs, vcpus=vcpus, mem_mib=mem_mib, name=f"ag-{iid[:40]}{tag}")
    rec = {"instance_id": iid, "repo": inst["repo"], "t_begin": time.time()}
    sampler = None
    try:
        rec["boot"] = vm.boot()
        env = FirecrackerEnvironment(vm, cwd=CFG["environment"]["cwd"], timeout=CFG["environment"]["timeout"],
                                     env=CFG["environment"].get("env", {}), keep_leftovers=keep_leftovers)
        model = TimedModel(model_name="openai/qwen3-4b",
                           # Qwen3 model card, thinking mode: T=0.6, top_p=0.95, top_k=20, min_p=0.
                           # Greedy decoding and non-thinking mode made the 4B model loop on a single command.
                           model_kwargs={"api_base": VLLM + "/v1", "api_key": "none", "temperature": 0.6,
                                         "top_p": 0.95, "max_tokens": 6144,
                                         "extra_body": {"top_k": 20, "min_p": 0.0,
                                                        "chat_template_kwargs": {"enable_thinking": True}}},
                           cost_tracking="ignore_errors", observation_template=CFG["model"]["observation_template"])
        acfg = dict(CFG["agent"]); acfg["step_limit"] = step_limit; acfg["cost_limit"] = 0
        acfg["wall_time_limit_seconds"] = wall_limit
        agent = TimedAgent(model, env, **acfg)
        sampler = Sampler(vm); sampler.start()
        try:
            res = agent.run(inst["problem_statement"])
            rec["exit_status"] = res.get("exit_status", "")
            rec["submission"] = res.get("submission", "")
        except litellm.exceptions.ContextWindowExceededError:
            rec["exit_status"] = "ContextWindowExceeded"
        except Exception as e:
            rec["exit_status"] = f"Error:{type(e).__name__}"
            rec["error"] = traceback.format_exc()[-2000:]
        if not rec.get("submission"):
            try:
                rec["diff_at_end"] = vm.exec("git -c core.fileMode=false diff", cwd="/testbed", timeout=60)["output"]
            except Exception:
                pass
        rec["steps"], rec["model_calls"], rec["tool_calls"] = agent.steps, model.calls, env.calls
        rec["n_messages"] = len(agent.messages)
        rec["messages"] = [{"role": m.get("role"), "content": m.get("content") if isinstance(m.get("content"), str) else ""}
                           for m in agent.messages]
    finally:
        if sampler:
            sampler.stop_.set(); sampler.join(2); rec["samples"] = sampler.rows
        rec["t_end"] = time.time()
        vm.stop()
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, f"{iid}{tag}.json"), "w") as f:
        json.dump(rec, f)
    return rec


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--tasks", default=os.path.join(ROOT, "tasks", "verified_sample.json"))
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--step-limit", type=int, default=60)
    ap.add_argument("--wall-limit", type=int, default=1800)
    ap.add_argument("--vcpus", type=int, default=2)
    ap.add_argument("--mem", type=int, default=4096)
    ap.add_argument("--reps", type=int, default=1)
    a = ap.parse_args()
    tasks = json.load(open(a.tasks))
    if a.only:
        tasks = [t for t in tasks if t["instance_id"] in a.only]
    out = os.path.join(ROOT, "results", "agent", a.run_id)
    for rep in range(a.reps):
        for t in tasks:
            tag = f".r{rep}" if a.reps > 1 else ""
            if os.path.exists(os.path.join(out, f"{t['instance_id']}{tag}.json")):
                continue
            t0 = time.time()
            r = run_task(t, out, a.step_limit, a.wall_limit, a.vcpus, a.mem, tag=tag)
            print(f"{t['instance_id']}{tag}: {r.get('exit_status')} steps={len(r.get('steps', []))} "
                  f"{time.time()-t0:.0f}s", flush=True)
