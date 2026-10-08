#!/bin/bash
# Replays the published strong-model trajectories (3 models x 12 tasks) under every policy, one process per model.
cd /home/bita/Misfit/study
export FC_RUN=/tmp/fcxfs/run
POL="stateful_census fresh fresh_extstate reset memcap:128 memcap:256 memcap:512 memcap:1024 memcap:2048"
for run in 20260217_mini-v2.0.0_claude-4-5-sonnet-high 20260217_mini-v2.0.0_gpt-5-mini 20260217_mini-v2.0.0_glm-5-high; do
  python3 bench/replay.py --published-run $run --policies $POL --out results/replay_published_${run#20260217_mini-v2.0.0_}.jsonl > logs/replay_pub_${run#20260217_mini-v2.0.0_}.log 2>&1 &
done
wait
echo PUBLISHED_DONE
