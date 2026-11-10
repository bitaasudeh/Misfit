#!/usr/bin/env python3
"""Prepare Terminal-Bench 2.0 tasks for the Firecracker testbed.

Terminal-Bench 2.0 (Merrill et al., ICLR 2026; github.com/laude-institute/terminal-bench-2) has 89 terminal tasks,
each with an instruction, a published Docker image, and a test script that checks the state the agent leaves
behind. This script draws a seeded random sample of the tasks that fit the testbed's microVM (2 vCPUs, 4096 MiB,
no GPU) and, for each, pulls the image, records its environment and working directory, exports it to an ext4 root
file system with the guest agent as init (fcvm.build_rootfs), and removes the Docker image again.

Writes <out>/<name>.json (default tb_sample.json), the list of prepared tasks that tb_run.py reads. The draw is
sequential, so a larger --sample with the same seed starts with the same tasks; --sample 0 takes every task that
fits, in the order of the draw. Tasks prepared by an earlier call (listed in a JSON file of <out>) are reused.

    FC_RUN=/tmp/fcxfs/run python3 bench/tb_prepare.py --tb /root/misfit-live/tb2 --out /root/misfit-live --sample 24
"""
import argparse, concurrent.futures as cf, glob, json, os, random, subprocess, sys, tomllib, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.environ.get("MISFIT_STUDY") or os.path.dirname(HERE)
sys.path.insert(0, os.path.join(STUDY, "fc"))
import fcvm  # noqa: E402


def load_tasks(tb):
    rows = []
    for f in sorted(glob.glob(os.path.join(tb, "*", "task.toml"))):
        t = tomllib.load(open(f, "rb"))
        env, md = t.get("environment", {}), t.get("metadata", {})
        rows.append(dict(name=os.path.basename(os.path.dirname(f)), difficulty=md.get("difficulty"), category=md.get("category"),
                         expert_min=md.get("expert_time_estimate_min"), image=env.get("docker_image"),
                         cpus=env.get("cpus"), memory_mb=env.get("memory_mb"), gpus=env.get("gpus", 0),
                         agent_timeout=t.get("agent", {}).get("timeout_sec"), verifier_timeout=t.get("verifier", {}).get("timeout_sec")))
    return rows


def hub_size_mb(image):
    repo, tag = image.split(":")
    try:
        d = json.load(urllib.request.urlopen(f"https://hub.docker.com/v2/repositories/{repo}/tags/{tag}", timeout=30))
        return d["full_size"] / 2**20
    except Exception:
        return None


def prepare(task, extra_mb, known):
    img = task["image"]
    out = os.path.join(fcvm.RUN, "images", f"tb-{task['name']}.ext4")
    old = known.get(task["name"])
    if old and old.get("image") == img and os.path.exists(out):          # prepared by an earlier call
        task.update({k: old[k] for k in ("env", "workdir", "user", "cmd", "entrypoint", "rootfs", "rootfs_mb") if k in old})
        return task
    subprocess.run(["docker", "pull", "-q", img], check=True, capture_output=True)
    cfg = json.loads(subprocess.run(["docker", "inspect", img, "--format", "{{json .Config}}"], check=True,
                                    capture_output=True, text=True).stdout)
    task.update(env=cfg.get("Env") or [], workdir=cfg.get("WorkingDir") or "/", user=cfg.get("User") or "",
                cmd=cfg.get("Cmd"), entrypoint=cfg.get("Entrypoint"), rootfs=out)
    try:
        fcvm.build_rootfs(img, out, extra_mb=extra_mb)
    finally:
        subprocess.run(["docker", "rmi", img], capture_output=True)       # the image is no longer needed
    task["rootfs_mb"] = os.stat(out).st_blocks * 512 / 2**20               # what the sparse file really occupies
    return task


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tb", required=True, help="checkout of terminal-bench-2")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sample", type=int, default=24, help="0: every task that fits")
    ap.add_argument("--name", default="tb_sample", help="name of the JSON file written to --out")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--max-image-mb", type=float, default=1536, help="compressed size on Docker Hub")
    ap.add_argument("--extra-mb", type=int, default=10240, help="free space in each root file system (the tasks declare 10,240 MB)")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    tasks = load_tasks(a.tb)
    with cf.ThreadPoolExecutor(8) as ex:
        for t, mb in zip(tasks, ex.map(hub_size_mb, [t["image"] for t in tasks])):
            t["image_mb"] = mb
    fit = [t for t in tasks if (t["memory_mb"] or 0) <= 4096 and (t["cpus"] or 1) <= 2 and not t["gpus"]
           and t["image_mb"] is not None and t["image_mb"] <= a.max_image_mb and (t["agent_timeout"] or 0) <= 3600]
    sample = random.Random(a.seed).sample(sorted(fit, key=lambda t: t["name"]), min(a.sample or len(fit), len(fit)))
    known = {}
    for f in glob.glob(os.path.join(a.out, "tb_*.json")):
        try:
            known.update({t["name"]: t for t in json.load(open(f))["tasks"]})
        except Exception:
            pass
    print(f"{len(tasks)} tasks, {len(fit)} fit the microVM and the image limit, sampled {len(sample)} with seed {a.seed}", flush=True)
    os.makedirs(os.path.join(fcvm.RUN, "images"), exist_ok=True)
    done = []
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        futs = {ex.submit(prepare, t, a.extra_mb, known): t for t in sample}
        for f in cf.as_completed(futs):
            t = futs[f]
            try:
                t = f.result(); done.append(t)
                print(f"ready {t['name']}: workdir {t['workdir']}, user {t['user'] or 'root'}, image {t['image_mb']:.0f} MB, "
                      f"root file system {t['rootfs_mb']:.0f} MB", flush=True)
            except Exception as e:
                print(f"FAILED {t['name']}: {str(e)[:300]}", flush=True)
    done.sort(key=lambda t: [s["name"] for s in sample].index(t["name"]))
    json.dump({"seed": a.seed, "eligible": len(fit), "of": len(tasks), "tasks": done}, open(os.path.join(a.out, a.name + ".json"), "w"), indent=1)
    print(f"prepared {len(done)} of {len(sample)}", flush=True)
