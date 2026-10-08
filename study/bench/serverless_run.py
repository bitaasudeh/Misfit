"""Serverless side: run every vSwarm / FunctionBench function inside a Firecracker microVM.

Per function and repetition:
  cold path   boot VM -> start watchdog (runtime + imports) -> first invocation (lazy function import)
  warm path   W further invocations in the same VM
  restore     snapshot the warm VM, restore it, invoke once (SnapStart-style start)
Memory: watchdog cgroup memory.peak inside the guest, and Firecracker VMM RSS on the host.
Output: results/serverless.jsonl (one record per invocation)
"""
import argparse, http.client, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fc"))
import fcvm  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOTFS = os.path.join(ROOT, "fc", "images", "serverless.ext4")
OUT = os.path.join(ROOT, "results", "serverless.jsonl")
VCPU, MEM = 2, 4096


def invoke(vm, fn, event=None, timeout=300):
    t0 = time.perf_counter()
    c = http.client.HTTPConnection(vm.guest_ip, 8080, timeout=timeout)
    c.request("POST", "/invoke", body=json.dumps({"fn": fn, "event": event or {}}),
              headers={"Content-Type": "application/json"})
    r = json.loads(c.getresponse().read()); c.close()
    r["host_latency_s"] = time.perf_counter() - t0
    return r


def wait_ready(vm, timeout=60):
    t0 = time.perf_counter(); dl = t0 + timeout
    while time.perf_counter() < dl:
        try:
            c = http.client.HTTPConnection(vm.guest_ip, 8080, timeout=1)
            c.request("GET", "/ready"); r = json.loads(c.getresponse().read()); c.close()
            return time.perf_counter() - t0, r["import_s"]
        except OSError:
            time.sleep(0.005)
    raise RuntimeError("watchdog not ready")


def run_function(fn, reps, warm, out):
    for rep in range(reps):
        vm = fcvm.VM(ROOTFS, vcpus=VCPU, mem_mib=MEM, name=f"sl-{fn}")
        try:
            boot = vm.boot()
            t0 = time.perf_counter()
            vm.spawn("cd /srv && exec python watchdog.py")
            ready_s, import_s = wait_ready(vm)
            first = invoke(vm, fn)
            st = vm.stat()
            rec = dict(side="serverless", fn=fn, rep=rep, kind="cold", vm_boot_s=boot["total_s"],
                       runtime_ready_s=ready_s, runtime_import_s=import_s, exec_s=first["exec_s"],
                       host_latency_s=first["host_latency_s"],
                       cold_total_s=boot["total_s"] + ready_s + first["host_latency_s"],
                       ok=first["ok"], svc_mem_peak=st["svc_mem_peak"], svc_mem_current=st["svc_mem_current"],
                       vmm_rss_kb=vm.vmm_rss_kb(), ts=time.time())
            out.write(json.dumps(rec) + "\n"); out.flush()
            for i in range(warm):
                r = invoke(vm, fn); st = vm.stat()
                out.write(json.dumps(dict(side="serverless", fn=fn, rep=rep, kind="warm", idx=i, exec_s=r["exec_s"],
                                          host_latency_s=r["host_latency_s"], ok=r["ok"],
                                          svc_mem_peak=st["svc_mem_peak"], svc_mem_current=st["svc_mem_current"],
                                          vmm_rss_kb=vm.vmm_rss_kb(), ts=time.time())) + "\n")
            out.flush()
            if rep == 0:
                pre = os.path.join(fcvm.RUN, f"snap-{fn}")
                vm.sync(); snap_s = vm.save_snapshot(pre)
                vm.stop(keep_dir=True)
                rv = fcvm.VM.restore(pre, None, name=f"rs-{fn}", vcpus=VCPU, mem_mib=MEM)
                r = invoke(rv, fn)
                out.write(json.dumps(dict(side="serverless", fn=fn, rep=rep, kind="restore", snapshot_s=snap_s,
                                          restore_s=rv.timings["total_s"], exec_s=r["exec_s"],
                                          host_latency_s=r["host_latency_s"],
                                          restore_total_s=rv.timings["total_s"] + r["host_latency_s"], ok=r["ok"],
                                          mem_file_mb=os.path.getsize(pre + ".mem") / 2**20, ts=time.time())) + "\n")
                out.flush()
                rv.stop()
                for ext in (".mem", ".vmstate", ".json"):
                    try: os.remove(pre + ext)
                    except OSError: pass
                import shutil; shutil.rmtree(vm.dir, ignore_errors=True)
                vm = None
        finally:
            if vm is not None:
                vm.stop()
        print(f"{fn} rep {rep} done", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--warm", type=int, default=20)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    sys.path.insert(0, os.path.join(ROOT, "serverless"))
    import functions
    fns = a.only or list(functions.FUNCTIONS)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "a") as out:
        for fn in fns:
            run_function(fn, a.reps, a.warm, out)
