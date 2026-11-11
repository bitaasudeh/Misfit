#!/usr/bin/env python3
"""Grade the patches that live sessions submitted (agent_run_api.py) with the official SWE-bench harness.

For every session of a run it takes the submitted patch (empty when the session did not submit), lets the
harness apply it in the task's Docker image and run the task's tests, and writes
<out>/grade_<run>.json: {instance_id: {"submitted": bool, "resolved": bool}}.

The harness (swebench 5) needs each task's image name and grading script, which the current SWE-bench Verified
dataset carries; tasks/verified_sample_eval.json holds those records for the 12 tasks.

    python3 bench/grade_live.py opus55_session_r0 [more run ids]
"""
import argparse, glob, json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.environ.get("MISFIT_STUDY") or os.path.dirname(HERE)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--traces", default=os.path.join(STUDY, "results", "agent"))
    ap.add_argument("--out", default=os.path.join(STUDY, "results"))
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--dataset", default=os.path.join(STUDY, "tasks", "verified_sample_eval.json"))
    a = ap.parse_args()
    tasks = os.path.abspath(a.dataset)                     # the harness runs in its own working directory
    for run in a.runs:
        sess = {os.path.basename(f)[:-5]: json.load(open(f)) for f in sorted(glob.glob(os.path.join(a.traces, run, "*.json")))}
        preds = [{"instance_id": iid, "model_name_or_path": run, "model_patch": s.get("submission") or ""} for iid, s in sess.items()]
        work = tempfile.mkdtemp(prefix=f"grade-{run}-")
        json.dump(preds, open(os.path.join(work, "preds.json"), "w"))
        with open(os.path.join(work, "harness.log"), "w") as log:
            subprocess.run([sys.executable, "-m", "swebench.harness.run_evaluation", "-d", tasks, "-p", "preds.json", "-id", run,
                            "--max_workers", str(a.workers), "-i", *sess], cwd=work, check=False, stdout=log,
                           stderr=subprocess.STDOUT)
        rep = glob.glob(os.path.join(work, f"*{run}*.json"))
        rep = [r for r in rep if not r.endswith("preds.json")]
        if not rep:                                        # no report means the harness failed, not that nothing resolved
            print(f"{run}: the harness wrote no report; see {work}/harness.log", flush=True)
            continue
        report = json.load(open(rep[0]))
        resolved = set(report.get("resolved_ids", []))
        res = {iid: {"submitted": bool(s.get("submission")), "resolved": iid in resolved} for iid, s in sess.items()}
        json.dump({"run": run, "sessions": res, "harness": {k: v for k, v in report.items() if k.endswith("_instances")}},
                  open(os.path.join(a.out, f"grade_{run}.json"), "w"), indent=1)
        print(f"{run}: submitted {sum(r['submitted'] for r in res.values())} of {len(res)}, resolved {len(resolved)} | "
              f"unresolved: {sorted(set(sess) - resolved)} | harness log: {work}", flush=True)
