#!/bin/bash
# Waits for the SWE-bench image pulls, then runs the agent baseline (12 tasks x 3 reps).
cd /home/bita/Misfit/study
until grep -q ALLDONE logs/pull.log; do sleep 20; done
export MSWEA_COST_TRACKING=ignore_errors
exec .venv-agent/bin/python bench/agent_run.py --run-id baseline --step-limit 100 --wall-limit 1800 --reps 2
