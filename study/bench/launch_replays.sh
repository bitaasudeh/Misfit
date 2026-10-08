#!/bin/bash
# Re-runs replay.py until all 12 r0 traces are replayed under every policy (it skips finished pairs).
cd /home/bita/Misfit/study
export FC_RUN=/tmp/fcxfs/run
POL="stateful_census fresh fresh_extstate reset memcap:128 memcap:256 memcap:512 memcap:1024 memcap:2048"
while true; do
  python3 bench/replay.py --policies $POL --out results/replay.jsonl
  n=$(ls results/agent/baseline/*.r0.json 2>/dev/null | wc -l)
  done_pairs=$(wc -l < results/replay.jsonl 2>/dev/null || echo 0)
  if [ "$n" -ge 12 ] && [ "$done_pairs" -ge 108 ]; then echo REPLAYS_DONE; break; fi
  sleep 120
done
