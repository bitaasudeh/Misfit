"""Download published mini-SWE-agent trajectories (SWE-bench/experiments, bash-only track) for our task sample
and convert them to replay rows: command, return code, full raw output, timestamp."""
import json, os, sys, urllib.request
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = ["20260217_mini-v2.0.0_claude-4-5-sonnet-high", "20260217_mini-v2.0.0_gpt-5-mini", "20260217_mini-v2.0.0_glm-5-high"]
BASE = "https://swe-bench-submissions.s3.amazonaws.com/bash-only/{run}/trajs/{iid}/{iid}.traj.json"
tasks = [t["instance_id"] for t in json.load(open(os.path.join(ROOT, "tasks", "verified_sample.json")))]
for run in RUNS:
    out = os.path.join(ROOT, "traces", "published", run); os.makedirs(out, exist_ok=True)
    for iid in tasks:
        dst = os.path.join(out, iid + ".json")
        if os.path.exists(dst):
            continue
        try:
            t = json.load(urllib.request.urlopen(BASE.format(run=run, iid=iid), timeout=60))
        except Exception as e:
            print("MISSING", run, iid, e); continue
        rows = []; llm = []; pending = []
        for m in t["messages"]:
            ex = m.get("extra") or {}
            if "actions" in ex:                       # model turn (chat or responses-API layout)
                llm.append({"timestamp": ex.get("timestamp"), "n_actions": len(ex["actions"])})
                pending += [a["command"] for a in ex["actions"]]
            elif "raw_output" in ex:                  # command result
                cmd = pending.pop(0) if pending else ""
                rows.append({"command": cmd, "rc": ex.get("returncode"), "output": ex.get("raw_output", ""),
                             "timestamp": ex.get("timestamp")})
        json.dump({"instance_id": iid, "run": run, "exit_status": t["info"].get("exit_status"),
                   "rows": rows, "llm": llm}, open(dst, "w"))
        print(run, iid, len(rows), "calls", t["info"].get("exit_status"))
