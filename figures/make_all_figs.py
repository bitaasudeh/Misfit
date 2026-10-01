#!/usr/bin/env python3
"""Regenerate every figure of the paper from the study's data (run from anywhere)."""
import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
for script in ("make_anatomy_fig.py", "make_char_fig.py", "make_timeline_fig.py", "make_state_fig.py",
               "make_lifecycle_fig.py", "make_potential_fig.py"):
    runpy.run_path(str(HERE / script), run_name="__main__")
