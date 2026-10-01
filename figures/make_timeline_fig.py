#!/usr/bin/env python3
"""Figure: one live agent session on a timeline. The model decodes (purple) for almost the whole
session; the sandbox runs a command (orange) for a sliver of it, yet holds its memory throughout, and
the host memory the microVM has touched only grows."""
import json
import numpy as np
import matplotlib.pyplot as plt

import misfit_data as D
from misfit_style import (COL, SIZE, PART_C, SIDE_C, TXT, TXT_MID, GRAY, EDGE, SB, R, chart_axes, titles,
                          framed_legend, line, note, save)

SESSION = "sympy__sympy-19346.r0"
t = json.load(open(D.RES / "agent" / "baseline" / f"{SESSION}.json"))
t0 = t["t_begin"]
tc = [c for c in t["tool_calls"] if "t_end" in c]
mc = t["model_calls"]
busy = sum(c["t_end"] - c["t_start"] for c in tc)
span = tc[-1]["t_end"] - tc[0]["t_start"]

fig = plt.figure(figsize=(COL, 1.28))
gl = fig.add_axes([0.13, 0.70, 0.85, 0.20])        # lanes
gm = fig.add_axes([0.13, 0.20, 0.85, 0.44], sharex=gl)

for c in mc:
    gl.barh(1, c["t_end"] - c["t_start"], left=c["t_start"] - t0, height=0.62, color=PART_C["model"],
            alpha=0.85, edgecolor="none", zorder=3)
for c in tc:                                       # draw at least 1.6 s wide so a 20 ms call is visible
    w = max(c["t_end"] - c["t_start"], 1.6)
    gl.barh(0, w, left=c["t_start"] - t0, height=0.62, color=PART_C["tool"], edgecolor="none", zorder=3)
gl.set_yticks([0, 1]); gl.set_yticklabels(["sandbox", "model"])
gl.set_ylim(-0.55, 1.55)
for s in ("left", "bottom", "top", "right"):
    gl.spines[s].set_visible(False)
gl.tick_params(axis="y", length=0, pad=2, labelsize=SIZE["tick"], labelcolor=TXT_MID)
gl.tick_params(axis="x", length=0, labelbottom=False)
for lab in gl.get_yticklabels():
    lab.set_fontproperties(R); lab.set_fontsize(SIZE["tick"])
note(gl, 1.0, 1.25, f"sandbox busy {100 * busy / span:.1f}% of the session  ({len(tc)} commands)",
     ha="right", va="bottom", color=TXT, fp=SB, transform=gl.transAxes)

ts = np.array([s["t"] - t0 for s in t["samples"]])
gu = np.array([s["guest_used_kb"] / 1024 for s in t["samples"]])
rss = np.array([s["vmm_rss_kb"] / 1024 for s in t["samples"]])
gm.plot(ts, rss, color=GRAY, lw=1.0, zorder=3)
gm.plot(ts, gu, color=SIDE_C["agent"], lw=0.9, zorder=4)
gm.set_xlim(0, t["t_end"] - t0); gm.set_ylim(0, max(rss) * 1.25)
chart_axes(gm, grid="y")
titles(gm, x="time in session (s)", y="memory (MB)")
framed_legend(gm, [line(GRAY, "host memory held by the microVM"), line(SIDE_C["agent"], "memory in use in the guest")],
              loc="lower right", size=4.8, ncol=1)
save(fig, D.ROOT / "figures" / "timeline.pdf")
print("wrote timeline.pdf", f"busy={100 * busy / span:.2f}%", "span", span, "calls", len(tc))
