#!/usr/bin/env python3
"""Figure: state. (a) calls broken when the published trajectories run under serverless state policies,
per model; (b) per session, files changed outside the workspace in one shared sandbox."""
import numpy as np
import matplotlib.pyplot as plt

import misfit_data as D
from misfit_style import (COL, SIZE, POL_C, POL_H, MODEL_NAME, TXT, TXT_MID, EDGE, SB, chart_axes, titles,
                          framed_legend, patch, note, bar, panel, plain_log_ticks, save, ORANGE, BLUE, GRAY)

POL, C = D.policies(), D.census()
models = ["claude-4-5-sonnet-high", "glm-5-high", "gpt-5-mini"]
pols = [("fresh", "fresh sandbox per call"), ("fresh_extstate", "+ workspace saved, restored"),
        ("reset", "reset to snapshot per call")]

fig = plt.figure(figsize=(COL, 1.42))
gs = fig.add_gridspec(1, 2, width_ratios=[1.25, 1], wspace=0.45, left=0.0, right=1.0, bottom=0.2, top=0.72)

ax = fig.add_subplot(gs[0])
groups = models + ["all"]
w = 0.26
for gi, m in enumerate(groups):
    for pi, (p, _) in enumerate(pols):
        v = 100 * (POL["rate"][p] if m == "all" else POL["rate_model"][(p, m)])
        bar(ax, gi + (pi - 1) * w, v, w * 0.92, POL_C[p], POL_H[p])
        if m == "all":
            note(ax, gi + (pi - 1) * w, v + 1.2, f"{v:.0f}", ha="center", va="bottom", size=4.7, color=TXT)
ax.set_xticks(range(len(groups)))
ax.set_xticklabels(["Claude 4.5\nSonnet", "GLM-5", "GPT-5\nmini", "all 36"])
ax.set_ylim(0, 50)
chart_axes(ax, grid="y")
titles(ax, y="calls broken (%)")
framed_legend(fig, [patch(POL_C[p], POL_H[p], lab) for p, lab in pols], loc="upper center", size=4.6, ncol=3,
              bbox_to_anchor=(0.5, 1.03), columnspacing=0.8, handlelength=1.2)
panel(ax, "a", "serverless state policies", x=-0.2, y=1.04)

ax = fig.add_subplot(gs[1])
rows = sorted(C["rows"], key=lambda r: r["outside"])
x = np.arange(len(rows))
bar(ax, x, [max(r["outside"], 0.8) for r in rows], 0.8, ORANGE, "")
for xi, r in zip(x, rows):
    if r["tmp"] > 0:
        ax.plot(xi, 1.6e4, "v", ms=1.9, mfc=BLUE, mec="none", zorder=5)
ax.set_yscale("log"); ax.set_ylim(0.8, 6e4); ax.set_xlim(-0.8, len(rows) - 0.2)
chart_axes(ax, grid="y"); plain_log_ticks(ax, "y", (1,))
ax.set_xticks([])
titles(ax, x=f"{C['sessions']} sessions, sorted", y="files changed\noutside the workspace")
note(ax, 0.03, 0.62, f"median {C['outside']['p50']:.0f}\nmax {C['outside']['max']:,.0f}", ha="left", va="center",
     transform=ax.transAxes, size=4.7, color=TXT)
ax.plot([0.6], [3.1e4], "v", ms=1.9, mfc=BLUE, mec="none", zorder=5)
note(ax, 1.4, 3.1e4, f"left files in /tmp ({C['n_tmp']} sessions)", ha="left", va="center", size=4.5, color=BLUE)
panel(ax, "b", "one shared sandbox", x=-0.36, y=1.04)

save(fig, D.ROOT / "figures" / "state.pdf")
print("wrote state.pdf")
