#!/usr/bin/env python3
"""Live agent sessions with a hosted model, in Firecracker microVMs, under an execution policy.

Same harness, prompts, tasks and microVM as agent_run.py (mini-SWE-agent 2.4.6 with its swebench_backticks
configuration, the 12 SWE-bench Verified tasks, 2 vCPUs and 4096 MiB), but the model is a hosted one, reached
through an Anthropic-compatible endpoint, instead of the local model. A session runs under one of three policies:

  session       one microVM for the whole session: what agent platforms do, and the control
  fresh         a new microVM for every command: each tool call as its own FaaS function
  fresh_files   a new microVM for every command; the repository's changes and /tmp are saved after each command
                and restored before the next (the same save and restore as replay.py): FaaS with the workspace
                in external storage

Under `fresh` and `fresh_files` the agent sees what a stateless platform would give it and reacts to it, which a
replay of recorded commands cannot show.

Per session it records what agent_run.py records (steps, model calls, tool calls, messages and, for `session`, a
0.5 s timeline of guest memory and the VMM's memory), the token usage of every model call (uncached input, cache
writes, cache reads, output), and for the two stateless policies the start, restore and save time of every command.

The sandbox can reach the internet, so a session can install packages, and it comes in two environments:

  testbed       the task's own Python environment is first on PATH, so its dependencies are installed (as in
                agent_run.py): a prepared environment
  image         the Docker image's default environment, as in the published SWE-bench runs: `python` is the base
                interpreter, which lacks some of the task's dependencies

The API key is read from the environment (MISFIT_API_KEY, else ANTHROPIC_API_KEY) and is never written to disk.
MISFIT_API_BASE names another Anthropic-compatible endpoint, such as a gateway, and MISFIT_MODEL another model.
Output: <out>/<run-id>/<instance_id>.json

    FC_RUN=/tmp/fcxfs/run MISFIT_API_KEY=... python3 bench/agent_run_api.py --run-id opus55_session --jobs 4
"""
import argparse, json, multiprocessing as mp, os, sys, threading, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.environ.get("MISFIT_STUDY") or os.path.dirname(HERE)      # the study/ folder: fc/, tasks/, bench/
for p in (os.path.join(STUDY, "bench"), os.path.join(STUDY, "fc"), HERE):   # this folder first
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

API_BASE = os.environ.get("MISFIT_API_BASE", "")      # empty: the provider's own endpoint
MODEL = os.environ.get("MISFIT_MODEL", "anthropic/claude-opus-5-5")
# List price of Claude Opus 5.5 in USD per million tokens: input, 5-minute cache write, cache read, output.
# Used only to stop a runaway session and to report an estimate; a gateway's own price may differ.
PRICE = {"input": 4.0, "cache_write": 5.0, "cache_read": 0.20, "output": 20.0}


def api_key():
    """The API key, from the environment only. It is never written to disk (see scrub())."""
    return os.environ.get("MISFIT_API_KEY") or os.environ.get("ANTHROPIC_API_KEY") or ""


def model_kwargs():
    """What every model call gets: the output limit and, when one is set, the endpoint."""
    kw = {"max_tokens": 16000, "drop_params": True}
    if API_BASE:
        kw["api_base"] = API_BASE
    return kw


def scrub(text):
    """A record as text, without the API key: the key must never reach the disk."""
    return text.replace(api_key(), "<key>") if api_key() else text
NET = "[ -s /etc/resolv.conf ] || echo 'nameserver 1.1.1.1' > /etc/resolv.conf; "   # the image has no resolver


def env_prefix(iid=None, kind="testbed"):
    """What every command of a session starts with: a resolver, for `image` the Docker image's own environment
    (replay.image_env_prefix, as for the published runs), and the harness's environment variables."""
    import agent_run as base
    import replay as rp
    first = rp.image_env_prefix(iid) if kind == "image" else NET
    if kind == "image" and "PATH=" not in first:
        raise RuntimeError(f"no Docker image environment for {iid}")
    return first + "".join(f"export {k}={json.dumps(v)}; " for k, v in base.CFG["environment"].get("env", {}).items())


def rootfs_for(iid):
    """The task's root file system: the copy in the reflink store when FC_RUN points to it, else the image."""
    import fcvm
    store = os.path.join(fcvm.RUN, "images", f"{iid}.ext4")
    return store if fcvm.RUN != "/tmp/fcstudy" and os.path.exists(store) else os.path.join(STUDY, "fc", "images", f"{iid}.ext4")


class BudgetExceeded(RuntimeError):
    pass


def make_classes():
    """Built after the imports, so that importing this module (replay_live.py does) stays cheap."""
    import fcvm
    import agent_run as base
    import replay as rp
    from minisweagent.exceptions import Submitted
    from minisweagent.models.litellm_textbased_model import LitellmTextbasedModel

    class ApiModel(LitellmTextbasedModel):
        """The hosted model, with the time and the token usage of every call."""

        def __init__(self, max_usd=0.0, **kw):
            super().__init__(**kw)
            self.calls, self.usd, self.max_usd = [], 0.0, max_usd

        def query(self, messages, **kw):
            if self.max_usd and self.usd >= self.max_usd:
                raise BudgetExceeded(f"session passed {self.max_usd} USD at list price")
            return super().query(messages, **kw)

        def _query(self, messages, **kw):
            t0 = time.time()
            resp = super()._query(messages, **kw)
            u = resp.usage
            read = getattr(u, "cache_read_input_tokens", 0) or 0
            write = getattr(u, "cache_creation_input_tokens", 0) or 0
            fresh = max(0, (u.prompt_tokens or 0) - read - write)      # litellm's prompt_tokens includes both
            out = u.completion_tokens or 0
            usd = (fresh * PRICE["input"] + write * PRICE["cache_write"] + read * PRICE["cache_read"]
                   + out * PRICE["output"]) / 1e6
            self.usd += usd
            self.calls.append(dict(t_start=t0, t_end=time.time(), prompt_tokens=u.prompt_tokens,
                                   completion_tokens=out, cached_tokens=read, cache_write_tokens=write,
                                   uncached_tokens=fresh, usd_list=usd, finish_reason=resp.choices[0].finish_reason))
            return resp

    class PolicyEnvironment(base.FirecrackerEnvironment):
        """session: one microVM. fresh and fresh_files: a new microVM for every command."""

        def __init__(self, policy, rootfs, vcpus, mem_mib, name, prefix, **kw):
            self.policy, self.rootfs, self.vcpus, self.mem_mib, self.name = policy, rootfs, vcpus, mem_mib, name
            self.state, self.boot, vm = None, None, None
            if policy == "session":
                vm = fcvm.VM(rootfs, vcpus=vcpus, mem_mib=mem_mib, name=name)
                self.boot = vm.boot()
            super().__init__(vm, **kw)
            self.prefix = prefix

        def close(self):
            if self.vm is not None:
                self.vm.stop(); self.vm = None

        def execute(self, action, cwd="", *, timeout=None):
            cmd = action.get("command", "")
            t0, cost = time.time(), {}
            try:
                if self.policy != "session":
                    self.vm = fcvm.VM(self.rootfs, vcpus=self.vcpus, mem_mib=self.mem_mib, name=self.name)
                    cost["start_s"] = self.vm.boot()["total_s"]
                    if self.policy == "fresh_files" and self.state:
                        t1 = time.perf_counter()
                        rp.restore_state(self.vm, self.state)
                        cost["state_restore_s"] = time.perf_counter() - t1
                r = self.vm.exec(self.prefix + cmd, cwd=cwd or self.cwd, timeout=timeout or self.timeout, keep=self.keep)
                out = {"output": r["output"], "returncode": r["rc"], "exception_info": ""}
                if r["rc"] == 124:
                    out["exception_info"] = f"Command timed out after {timeout or self.timeout} seconds"
                rec = dict(command=cmd, rc=r["rc"], guest_wall_s=r["guest_wall_s"],
                           mem_peak_bytes=r["mem_peak_bytes"], cpu_s=r["cpu_s"], out_bytes=len(r["output"]),
                           roundtrip_s=r["roundtrip_s"], oom_kills=r.get("oom_kills", 0))
                if self.policy == "fresh_files":
                    t1 = time.perf_counter()
                    self.state = self.vm.exec(rp.SAVE_CMD, cwd="/", timeout=120)["output"].strip()
                    cost["state_save_s"] = time.perf_counter() - t1
                    cost["state_bytes"] = len(self.state) * 3 // 4
            except Exception as e:
                out = {"output": "", "returncode": -1, "exception_info": f"environment error: {e}"}
                rec = dict(command=cmd, rc=-1, error=str(e))
            finally:
                if self.policy != "session":
                    self.close()
            self.calls.append(dict(t_start=t0, t_end=time.time(), **rec, **cost))
            lines = out.get("output", "").lstrip().splitlines(keepends=True)
            if lines and lines[0].strip() == rp.SUBMIT and out["returncode"] == 0:
                sub = "".join(lines[1:])
                raise Submitted({"role": "exit", "content": sub, "extra": {"exit_status": "Submitted", "submission": sub}})
            return out

    class Sampler(threading.Thread):
        """Guest memory in use and the VMM's resident memory, every half second (session policy)."""

        def __init__(self, env, period=0.5):
            super().__init__(daemon=True)
            self.env, self.period, self.rows, self.stop_ = env, period, [], threading.Event()

        def run(self):
            while not self.stop_.is_set():
                vm, row = self.env.vm, {"t": time.time()}
                try:
                    st = vm.stat()
                    row["guest_used_kb"] = st["mem_total_kb"] - st["mem_avail_kb"]
                    row["vmm_rss_kb"] = vm.vmm_rss_kb()
                    self.rows.append(row)
                except Exception:
                    pass
                self.stop_.wait(self.period)

    return base, ApiModel, PolicyEnvironment, Sampler


def run_task(job):
    inst, a = job
    iid = inst["instance_id"]
    out_dir = os.path.join(a["out"], a["run_id"])
    dst = os.path.join(out_dir, f"{iid}.json")
    if os.path.exists(dst):
        return iid, "done before", 0, 0.0
    import litellm
    os.environ.setdefault("ANTHROPIC_API_KEY", api_key())                      # litellm reads it from here
    litellm.suppress_debug_info = True
    base, ApiModel, PolicyEnvironment, Sampler = make_classes()
    cfg = base.CFG
    rec = {"instance_id": iid, "repo": inst["repo"], "policy": a["policy"], "env": a["env"], "model": MODEL,
           "t_begin": time.time()}
    env = sampler = model = None
    try:
        env = PolicyEnvironment(a["policy"], rootfs_for(iid), a["vcpus"], a["mem"],
                                f"api-{a['run_id'][-18:]}-{iid[:30]}", env_prefix(iid, a["env"]),
                                cwd=cfg["environment"]["cwd"], timeout=cfg["environment"]["timeout"], keep_leftovers=True)
        rec["boot"] = env.boot
        model = ApiModel(max_usd=a["max_usd"], model_name=MODEL,
                         model_kwargs=model_kwargs(),
                         set_cache_control="default_end", cost_tracking="ignore_errors",
                         observation_template=cfg["model"]["observation_template"],
                         format_error_template=cfg["model"]["format_error_template"])
        acfg = dict(cfg["agent"]); acfg["step_limit"] = a["step_limit"]; acfg["cost_limit"] = 0
        acfg["wall_time_limit_seconds"] = a["wall_limit"]
        agent = base.TimedAgent(model, env, **acfg)
        if a["policy"] == "session":
            sampler = Sampler(env); sampler.start()
        try:
            res = agent.run(inst["problem_statement"])
            rec["exit_status"] = res.get("exit_status", "")
            rec["submission"] = res.get("submission", "")
        except BudgetExceeded:
            rec["exit_status"] = "BudgetExceeded"
        except litellm.exceptions.ContextWindowExceededError:
            rec["exit_status"] = "ContextWindowExceeded"
        except Exception as e:
            rec["exit_status"] = f"Error:{type(e).__name__}"
            rec["error"] = traceback.format_exc()[-2000:]
        if a["policy"] == "session" and not rec.get("submission"):
            try:
                rec["diff_at_end"] = env.vm.exec("git -c core.fileMode=false diff", cwd="/testbed", timeout=60)["output"]
            except Exception:
                pass
        rec["steps"], rec["model_calls"], rec["tool_calls"] = agent.steps, model.calls, env.calls
        rec["messages"] = [{"role": m.get("role"), "content": m.get("content") if isinstance(m.get("content"), str) else ""}
                           for m in agent.messages]
        rec["usd_list"] = model.usd
    except Exception as e:                                   # boot or set-up failed
        rec["exit_status"] = f"Error:{type(e).__name__}"
        rec["error"] = traceback.format_exc()[-2000:]
    finally:
        if sampler:
            sampler.stop_.set(); sampler.join(2); rec["samples"] = sampler.rows
        rec["t_end"] = time.time()
        if env is not None:
            env.close()
    os.makedirs(out_dir, exist_ok=True)
    text = scrub(json.dumps(rec))
    with open(dst + ".part", "w") as f:
        f.write(text)
    os.rename(dst + ".part", dst)
    return iid, rec.get("exit_status"), len(rec.get("steps", [])), rec.get("usd_list", 0.0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--policy", default="session", choices=["session", "fresh", "fresh_files"])
    ap.add_argument("--env", default="testbed", choices=["testbed", "image"])
    ap.add_argument("--out", default=os.path.join(STUDY, "results", "agent"))
    ap.add_argument("--tasks", default=os.path.join(STUDY, "tasks", "verified_sample.json"))
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--step-limit", type=int, default=150)
    ap.add_argument("--wall-limit", type=int, default=3600)
    ap.add_argument("--max-usd", type=float, default=8.0, help="stop a session past this cost at list price")
    ap.add_argument("--vcpus", type=int, default=2)
    ap.add_argument("--mem", type=int, default=4096)
    a = ap.parse_args()
    if not api_key():
        sys.exit("set MISFIT_API_KEY (or ANTHROPIC_API_KEY) in the environment")
    tasks = json.load(open(a.tasks))
    if a.only:
        tasks = [t for t in tasks if t["instance_id"] in a.only]
    jobs = [(t, vars(a)) for t in tasks]
    t0, total = time.time(), 0.0
    with mp.get_context("spawn").Pool(a.jobs) as pool:
        for iid, status, steps, usd in pool.imap_unordered(run_task, jobs):
            total += usd
            print(f"{iid}: {status} steps={steps} usd_list={usd:.2f} total={total:.2f} t={time.time()-t0:.0f}s", flush=True)
