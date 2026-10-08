#!/bin/bash
cd /home/bita/Misfit/study
export MSWEA_COST_TRACKING=ignore_errors
T="django__django-11099 sympy__sympy-20590 sphinx-doc__sphinx-9658 pydata__xarray-6744"
for cfg in "1 0" "2 0" "4 0" "4 60"; do
  set -- $cfg
  .venv-agent/bin/python bench/e6_concurrency.py --concurrency $1 --pause $2 --only $T --step-limit 40
done
echo E6_DONE
