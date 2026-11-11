"""Replay a recorded agent trajectory's tool calls under different execution policies.

The LLM is taken out of the loop: the exact command sequence from a baseline run is re-executed,
so any difference comes from the environment policy, not from model randomness.

Policies
  stateful          same VM for all calls, leftovers kept (the normal agent setup; control)
  fresh             every call in a brand-new VM from the pristine rootfs (stateless FaaS, E2)
  fresh_extstate    every call in a new VM, but the workspace is saved to / restored from an
                    external store around each call (the AgentX/FAME workaround, E2)
  reset             every call starts from a snapshot of the pristine booted VM (Groundhog-style
                    rollback, E5): memory restored from snapshot, disk reverted to pristine
  memcap:<MB>       same VM, each call capped at <MB> via cgroup memory.max (fixed function size, E4)

For every call we record rc, output, timing, and whether it diverges from the baseline recording.
"""
import argparse, difflib, hashlib, json, os, shutil, sys, time
ROOT = os.environ.get("MISFIT_STUDY") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "fc"))
import fcvm  # noqa: E402

SAVE_CMD = ("cd /testbed && git add -A . >/dev/null 2>&1; git diff --cached --binary > /tmp/.ws.patch; "
            "git reset -q >/dev/null 2>&1; tar czf - -C / tmp/.ws.patch $(cd / && find tmp -xdev -mindepth 1 -maxdepth 1 "
            "! -name '.ws.patch' ! -name 'svc.log' -printf '%p ' 2>/dev/null) 2>/dev/null | base64 -w0")
RESTORE_TMPL = ("echo '{b64}' | base64 -d | tar xzf - -C / 2>/dev/null; cd /testbed && "
                "[ -s /tmp/.ws.patch ] && git apply --binary --whitespace=nowarn /tmp/.ws.patch 2>/dev/null; true")
# Linux passes at most 131,071 bytes in one argument of a command, and the guest agent runs `bash -c <command>`.
# A saved workspace longer than that (never the case for the published sessions, whose largest is 24 KB) is
# written to a file in pieces and restored from there; without this the restore fails without a message.
RESTORE_BIG = ("base64 -d /tmp/.ws.b64 | tar xzf - -C / 2>/dev/null; rm -f /tmp/.ws.b64; cd /testbed && "
               "[ -s /tmp/.ws.patch ] && git apply --binary --whitespace=nowarn /tmp/.ws.patch 2>/dev/null; true")
ARG_MAX = 120_000


def restore_state(vm, b64):
    """Put the saved workspace (base64 text from SAVE_CMD) back into a fresh microVM."""
    if len(b64) + len(RESTORE_TMPL) < ARG_MAX:
        return vm.exec(RESTORE_TMPL.format(b64=b64), cwd="/", timeout=120)
    vm.exec(": > /tmp/.ws.b64", cwd="/", timeout=60)
    for i in range(0, len(b64), 100_000):
        vm.exec(f"printf %s '{b64[i:i + 100_000]}' >> /tmp/.ws.b64", cwd="/", timeout=60)
    return vm.exec(RESTORE_BIG, cwd="/", timeout=120)


SUBMIT = "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"
# E5 leakage census inside the shared session sandbox: state a later call can see that no-one declared
CENSUS = ("cat /sys/fs/cgroup/leftover/cgroup.procs 2>/dev/null | wc -l; "
          "find /tmp -xdev -mindepth 1 2>/dev/null | wc -l; "
          "find / -xdev \\( -path /testbed -o -path /proc -o -path /sys -o -path /dev -o -path /tmp \\) -prune -o "
          "-newer /sbin/fc-agent -type f -mmin -600 -print 2>/dev/null | wc -l; "
          "find /root -xdev -mindepth 1 2>/dev/null | wc -l; "
          "find / -xdev \\( -path /testbed -o -path /proc -o -path /sys -o -path /dev -o -path /tmp \\) -prune -o "
          "-newer /sbin/fc-agent -type f -mmin -600 ! -name '*.pyc' ! -path '*/__pycache__/*' -print 2>/dev/null | wc -l")


import re as _re
_DIG = _re.compile(r"\d+")


def norm(s):
    """Whitespace-trimmed, digits masked: removes timestamps, durations, pids and addresses
    while keeping structural differences (missing files, different errors, different text)."""
    return _DIG.sub("0", "\n".join(l.rstrip() for l in s.strip().splitlines()))


def similarity(a, b):
    a, b = norm(a), norm(b)
    if a == b:
        return 1.0
    if len(a) + len(b) > 200_000:
        return 1.0 if hashlib.sha1(a.encode()).digest() == hashlib.sha1(b.encode()).digest() else 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).quick_ratio()


def _field(o, tag):
    a = o.find(f"<{tag}>"); b = o.rfind(f"</{tag}>")
    return o[a + len(tag) + 2:b].strip("\n") if a >= 0 and b > a else None


def recorded_view(o):
    """What the agent saw: full output if < 10,000 chars, else head[:5000] + tail[-5000:] (mini-SWE-agent template)."""
    full = _field(o, "output")
    if full is not None:
        return ("full", full)
    return ("cut", (_field(o, "output_head") or "") + "\n" + (_field(o, "output_tail") or ""))


def replay_view(kind, out):
    if kind == "full" or len(out) < 10000:
        return out
    return out[:5000] + "\n" + out[-5000:]


def calls_from_trace(trace):
    """(command, recorded_rc, (view_kind, recorded_view), recorded_mem_peak) per executed tool call, minus the submit."""
    obs = [m["content"] for m in trace.get("messages", []) if m["role"] == "user" and "<returncode>" in m["content"]]
    rows = []
    for i, tc in enumerate(trace.get("tool_calls", [])):
        cmd = tc.get("command", "")
        if SUBMIT in cmd or i >= len(obs):
            continue
        rows.append((cmd, tc.get("rc"), recorded_view(obs[i]), tc.get("mem_peak_bytes")))
    return rows


def image_env_prefix(iid):
    """Export the docker image's own ENV (as `docker run` would), so replays see the same PATH/python."""
    import subprocess
    img = f"swebench/sweb.eval.x86_64.{iid.replace('__', '_1776_').lower()}:latest"
    try:
        env = json.loads(subprocess.run(["docker", "inspect", img, "--format", "{{json .Config.Env}}"],
                                        capture_output=True, text=True, check=True).stdout)
    except Exception:
        return ""
    # published runs had internet access (e.g. `pip install -e .`); give the guest a resolver for them
    net = "[ -s /etc/resolv.conf ] || echo 'nameserver 1.1.1.1' > /etc/resolv.conf; "
    return net + "".join(f"export {e.split('=',1)[0]}={json.dumps(e.split('=',1)[1])}; " for e in env if "=" in e)


def run_policy(iid, rows, policy, timeout=60, vcpus=2, mem=4096, env_prefix=""):
    rootfs = os.path.join(ROOT, "fc", "images", f"{iid}.ext4")
    xfs_copy = os.path.join(fcvm.RUN, "images", f"{iid}.ext4")   # reflink-capable store, if FC_RUN points to XFS
    import fcntl
    os.makedirs(os.path.join(fcvm.RUN, "images"), exist_ok=True)
    with open(os.path.join(fcvm.RUN, "images", f".{iid}.lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)            # one builder/copier per image across processes
        if not os.path.exists(rootfs):
            img = f"swebench/sweb.eval.x86_64.{iid.replace('__', '_1776_').lower()}:latest"
            fcvm.build_rootfs(img, rootfs, extra_mb=3072)
        if fcvm.RUN != "/tmp/fcstudy" and not os.path.exists(xfs_copy):
            fcvm.sh(f"cp --sparse=always {rootfs} {xfs_copy}.part && mv {xfs_copy}.part {xfs_copy}")
    if fcvm.RUN != "/tmp/fcstudy":
        rootfs = xfs_copy
    res = []
    vm = None
    ext_state = None
    snap = None; reset_slot = None
    t_policy0 = time.perf_counter()
    try:
        if policy in ("stateful", "stateful_census") or policy.startswith("memcap:"):
            vm = fcvm.VM(rootfs, vcpus=vcpus, mem_mib=mem, name=f"rp-{policy.replace(':','')}-{iid[:30]}-{os.getpid()}"); vm.boot()
        if policy == "reset":
            base = fcvm.VM(rootfs, vcpus=vcpus, mem_mib=mem, name=f"rp-base-{iid[:30]}-{os.getpid()}"); base.boot()
            base.sync()
            snap = os.path.join(fcvm.RUN, f"snap-reset-{iid[:30]}-{os.getpid()}")
            base.save_snapshot(snap)
            pristine = snap + ".rootfs"
            fcvm.sh(f"cp --reflink=auto --sparse=always {base.rootfs} {pristine}")   # disk as it was at snapshot time
            base.stop(keep_dir=True, keep_slot=True); reset_slot = base.slot
        mem_max = int(policy.split(":")[1]) * 2**20 if policy.startswith("memcap:") else 0
        for idx, (cmd, rrc, rout, rpeak) in enumerate(rows):
            rec = {"idx": idx}
            t0 = time.perf_counter()
            if policy in ("fresh", "fresh_extstate"):
                vm = fcvm.VM(rootfs, vcpus=vcpus, mem_mib=mem, name=f"rp-{policy}-{iid[:30]}-{os.getpid()}")
                b = vm.boot(); rec["start_s"] = b["total_s"] + 0.0
                rec["copy_disk_s"] = 0.0
                if policy == "fresh_extstate" and ext_state:
                    t1 = time.perf_counter()
                    restore_state(vm, ext_state)
                    rec["state_restore_s"] = time.perf_counter() - t1
            elif policy == "reset":
                t1 = time.perf_counter()
                meta = json.load(open(snap + ".json"))
                fcvm.sh(f"cp --reflink=auto --sparse=always {pristine} {meta['rootfs']}")   # revert disk
                t2 = time.perf_counter()
                vm = fcvm.VM.restore(snap, None, name=f"rp-reset-{iid[:30]}-{os.getpid()}", vcpus=vcpus, mem_mib=mem)
                rec["copy_disk_s"] = t2 - t1; rec["start_s"] = vm.timings["total_s"]
            r = vm.exec(env_prefix + cmd, cwd="/testbed", timeout=timeout, keep=True, mem_max=mem_max)
            rec.update(rc=r["rc"], guest_wall_s=r["guest_wall_s"], mem_peak_bytes=r["mem_peak_bytes"],
                       oom_kills=r["oom_kills"], rec_rc=rrc, rec_mem_peak=rpeak,
                       similarity=similarity(replay_view(rout[0], r["output"]), rout[1]))
            rec["diverged"] = (r["rc"] != rrc) or rec["similarity"] < 0.9
            if policy == "stateful_census" and (idx == 0 or idx % 10 == 9 or idx == len(rows) - 1):
                c = vm.exec(CENSUS, cwd="/", timeout=120)["output"].split()
                if len(c) >= 4:
                    rec["census"] = {"leftover_procs": int(c[0]), "tmp_entries": int(c[1]),
                                     "changed_outside_testbed": int(c[2]), "home_entries": int(c[3]),
                                     "changed_outside_no_pyc": int(c[4]) if len(c) > 4 else None}
            if policy == "fresh_extstate":
                t1 = time.perf_counter()
                s = vm.exec(SAVE_CMD, cwd="/", timeout=120)
                ext_state = s["output"].strip()
                rec["state_save_s"] = time.perf_counter() - t1
                rec["state_bytes"] = len(ext_state) * 3 // 4
            if policy in ("fresh", "fresh_extstate"):
                vm.stop(); vm = None
            elif policy == "reset":
                vm.stop(keep_dir=True, keep_slot=True); vm = None
            rec["call_total_s"] = time.perf_counter() - t0
            res.append(rec)
        final = None
        if vm is not None:
            final = vm.exec("git -c core.fileMode=false diff", cwd="/testbed", timeout=60)["output"]
    finally:
        if vm is not None:
            vm.stop()
        if snap:
            fcvm.release_held(reset_slot)
            for ext in (".mem", ".vmstate", ".json", ".rootfs"):
                try: os.remove(snap + ext)
                except OSError: pass
            shutil.rmtree(os.path.join(fcvm.RUN, f"rp-base-{iid[:30]}-{os.getpid()}"), ignore_errors=True)
            shutil.rmtree(os.path.join(fcvm.RUN, f"rp-reset-{iid[:30]}-{os.getpid()}"), ignore_errors=True)
    return {"instance_id": iid, "policy": policy, "calls": res, "final_diff": final,
            "policy_total_s": time.perf_counter() - t_policy0}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--trace-dir", default=os.path.join(ROOT, "results", "agent", "baseline"))
    ap.add_argument("--policies", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rep-tag", default=".r0")
    ap.add_argument("--max-calls", type=int, default=0)
    ap.add_argument("--published-run", default="", help="replay a published trajectory set from traces/published/<run>")
    a = ap.parse_args()
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    done = set()
    if os.path.exists(a.out):
        for l in open(a.out):
            d = json.loads(l); done.add((d["instance_id"], d["policy"]))
    if a.published_run:
        a.trace_dir = os.path.join(ROOT, "traces", "published", a.published_run); a.rep_tag = ""
    if not os.path.isdir(a.trace_dir):
        sys.exit(0)
    for fn in sorted(os.listdir(a.trace_dir)):
        if not fn.endswith(a.rep_tag + ".json"):
            continue
        tr = json.load(open(os.path.join(a.trace_dir, fn)))
        if a.published_run:
            rows = [(r["command"], r["rc"], ("full", r["output"]), None) for r in tr["rows"] if SUBMIT not in r["command"]]
        else:
            rows = calls_from_trace(tr)
        if a.max_calls:
            rows = rows[:a.max_calls]
        for pol in a.policies:
            if (tr["instance_id"], pol) in done:
                continue
            r = run_policy(tr["instance_id"], rows, pol,
                           env_prefix=image_env_prefix(tr["instance_id"]) if a.published_run else "")
            r["source"] = a.published_run or "local-qwen3-4b"
            with open(a.out, "a") as f:
                f.write(json.dumps(r) + "\n")
            dv = sum(c["diverged"] for c in r["calls"])
            print(f"{tr['instance_id']} {pol}: {len(r['calls'])} calls, diverged {dv}, {r['policy_total_s']:.0f}s", flush=True)
