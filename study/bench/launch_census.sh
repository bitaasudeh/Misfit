#!/bin/bash
cd /home/bita/Misfit/study; export FC_RUN=/tmp/fcxfs/run
for run in 20260217_mini-v2.0.0_claude-4-5-sonnet-high 20260217_mini-v2.0.0_gpt-5-mini 20260217_mini-v2.0.0_glm-5-high; do
  python3 bench/replay.py --published-run $run --policies stateful_census --out results/census2_${run#20260217_mini-v2.0.0_}.jsonl &
done; wait; echo CENSUS_DONE
