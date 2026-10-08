#!/usr/bin/env python3
"""Real measurements of the session mechanisms on the published sessions (run as root).

m1  versioned state. Each published session runs in one microVM with dirty-page tracking. After every
    command the session is versioned: the VM is paused, a Diff snapshot writes the memory pages dirtied
    since the previous version, the disk is reflink-copied, and the VM resumes (time and bytes recorded;
    the version is then discarded). At the middle command a Full snapshot and disk copy are kept. After
    the session, we undo to that middle version two ways and time both: (a) restore the snapshot and
    disk, (b) boot a fresh microVM and re-run every command up to it. Each way is checked by running the
    next command and comparing its output (digits masked) with the original run's.

Usage (root):  cd /home/bita/Misfit/study && FC_RUN=/tmp/fcxfs/run python3 bench/mechanisms.py m1
Output: results/m1_versioned.jsonl, one record per session.
"""
import argparse, concurrent.futures as cf, json, os, shutil, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "fc")); sys.path.insert(0, os.path.join(ROOT, "bench"))
import fcvm  # noqa: E402
from replay import SUBMIT, image_env_prefix, similarity  # noqa: E402

RUNS = ["20260217_mini-v2.0.0_claude-4-5-sonnet-high", "20260217_mini-v2.0.0_gpt-5-mini",
        "20260217_mini-v2.0.0_glm-5-high"]


def sessions():
    for run in RUNS:
        d = os.path.join(ROOT, "traces", "published", run)
        for fn in sorted(os.listdir(d)):
            tr = json.load(open(os.path.join(d, fn)))
            yield run, tr["instance_id"], [r["command"] for r in tr["rows"] if SUBMIT not in r["command"]]


def rootfs_for(iid):
    """The task's ext4 image on the reflink-capable store (as replay.run_policy prepares it)."""
    import fcntl
    src = os.path.join(ROOT, "fc", "images", f"{iid}.ext4")
    dst = os.path.join(fcvm.RUN, "images", f"{iid}.ext4")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(os.path.join(fcvm.RUN, "images", f".{iid}.lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        if not os.path.exists(dst):
            fcvm.sh(f"cp --sparse=always {src} {dst}.part && mv {dst}.part {dst}")
    return dst


def same(a, b):
    """Same rc and the same output once digits are masked (replay.py's test for an unchanged command)."""
    return a[0] == b[0] and similarity(a[1], b[1]) >= 0.9


def m1(run, iid, cmds, timeout=60):
    env = image_env_prefix(iid)
    rootfs = rootfs_for(iid)
    tag = f"{run[-12:]}-{iid[:28]}-{os.getpid()}"
    vdir = os.path.join(fcvm.RUN, f"m1v-{tag}"); os.makedirs(vdir, exist_ok=True)
    n = len(cmds); mid = n // 2
    rec = {"run": run, "instance_id": iid, "n": n, "mid": mid, "steps": []}
    outs = []
    vm = fcvm.VM(rootfs, name=f"m1-{tag}"); vm.track_dirty = True
    slot = vm.slot
    try:
        rec["boot_s"] = vm.boot()["total_s"]
        t_sess = time.perf_counter()
        for k, cmd in enumerate(cmds):
            r = vm.exec(env + cmd, cwd="/testbed", timeout=timeout, keep=True)
            outs.append((r["rc"], r["output"]))
            st = {"k": k, "cmd_s": r["guest_wall_s"]}
            pre = os.path.join(vdir, f"v{k}")
            t0 = time.perf_counter()
            vm.snapshot(pre, kind="Diff")                                  # pause + dirty pages
            t1 = time.perf_counter()
            fcvm.sh(f"cp --reflink=always {vm.rootfs} {pre}.disk")         # disk, while paused
            t2 = time.perf_counter()
            vm.resume()
            t3 = time.perf_counter()
            st.update(mem_s=t1 - t0, disk_s=t2 - t1, resume_s=t3 - t2, version_s=t3 - t0,
                      diff_bytes=os.stat(pre + ".mem").st_blocks * 512)
            for ext in (".mem", ".vmstate", ".disk"):
                os.remove(pre + ext)
            if k == mid:                                                   # keep one full version for undo
                full = os.path.join(vdir, "full")
                t0 = time.perf_counter()
                vm.snapshot(full, kind="Full")
                fcvm.sh(f"cp --reflink=always {vm.rootfs} {full}.disk")
                vm.resume()
                st["full_version_s"] = time.perf_counter() - t0
                json.dump({"slot": vm.slot, "rootfs": vm.rootfs}, open(full + ".json", "w"))
            rec["steps"].append(st)
        rec["session_s"] = time.perf_counter() - t_sess
        vm.stop(keep_dir=True, keep_slot=True)        # the full version restores into this slot and disk path
        vm = None
        if mid + 1 < n:
            # (a) undo by restoring the middle version
            full = os.path.join(vdir, "full")
            meta = json.load(open(full + ".json"))
            t0 = time.perf_counter()
            fcvm.sh(f"cp --reflink=always {full}.disk {meta['rootfs']}")
            t1 = time.perf_counter()
            rv = fcvm.VM.restore(full, None, name=f"m1r-{tag}")
            t2 = time.perf_counter()
            r = rv.exec(env + cmds[mid + 1], cwd="/testbed", timeout=timeout, keep=True)
            rv.stop()
            rec["undo_restore"] = {"disk_s": t1 - t0, "restore_s": t2 - t1, "total_s": t2 - t0,
                                   "next_ok": same((r["rc"], r["output"]), outs[mid + 1])}
            # (b) undo by re-running every command up to the middle version in a fresh microVM
            t0 = time.perf_counter()
            fv = fcvm.VM(rootfs, name=f"m1f-{tag}")
            fv.boot()
            for c in cmds[:mid + 1]:
                fv.exec(env + c, cwd="/testbed", timeout=timeout, keep=True)
            t1 = time.perf_counter()
            r = fv.exec(env + cmds[mid + 1], cwd="/testbed", timeout=timeout, keep=True)
            fv.stop()
            rec["undo_rerun"] = {"total_s": t1 - t0, "next_ok": same((r["rc"], r["output"]), outs[mid + 1])}
    finally:
        if vm is not None:
            vm.stop()
        fcvm.release_held(slot)
        shutil.rmtree(vdir, ignore_errors=True)
        for name in (f"m1-{tag}", f"m1r-{tag}", f"m1f-{tag}"):
            shutil.rmtree(os.path.join(fcvm.RUN, name), ignore_errors=True)
    return rec


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("exp", choices=["m1"])
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="only the first N sessions (smoke test)")
    a = ap.parse_args()
    out_path = os.path.join(ROOT, "results", "m1_versioned.jsonl")
    done = set()
    if os.path.exists(out_path):
        done = {(d["run"], d["instance_id"]) for d in map(json.loads, open(out_path))}
    todo = [s for s in sessions() if (s[0], s[1]) not in done]
    if a.limit:
        todo = todo[:a.limit]
    with cf.ProcessPoolExecutor(a.workers) as ex, open(out_path, "a") as out:
        futs = {ex.submit(m1, *s): s for s in todo}
        for f in cf.as_completed(futs):
            run, iid, _ = futs[f]
            try:
                rec = f.result()
            except Exception as e:                                         # keep going; report the failure
                rec = {"run": run, "instance_id": iid, "error": repr(e)}
            out.write(json.dumps(rec) + "\n"); out.flush()
            u = rec.get("undo_restore", {}); v = rec.get("undo_rerun", {})
            print(f"{run[-12:]} {iid}: n={rec.get('n')} restore={u.get('total_s', float('nan')):.3f}s "
                  f"ok={u.get('next_ok')} rerun={v.get('total_s', float('nan')):.1f}s ok={v.get('next_ok')} "
                  f"{rec.get('error', '')}", flush=True)
