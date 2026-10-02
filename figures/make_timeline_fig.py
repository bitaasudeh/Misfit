#!/usr/bin/env python3
"""Figure 3: one live agent session on a timeline. The model decodes for almost the whole session; the
sandbox runs a command for a sliver of it, yet the host memory its microVM touched stays held.
Print-first (paper_style): model time light gray, commands black, curves labelled directly."""
import json
import numpy as np
import matplotlib.pyplot as plt

import paper_data as D
from paper_style import COL, SIZE, INK, MID, LIGHT, DASH, AG, AG_INK, GPU, EDGE, R, SB, chart_axes, titles, note, save

SESSION = "sympy__sympy-19346.r0"
t = json.load(open(D.RES / "agent" / "baseline" / f"{SESSION}.json"))
t0 = t["t_begin"]
tc = [c for c in t["tool_calls"] if "t_end" in c]
mc = t["model_calls"]
busy = sum(c["t_end"] - c["t_start"] for c in tc)
span = tc[-1]["t_end"] - tc[0]["t_start"]
end = t["t_end"] - t0

# margins in inches, so the labels keep their size; only the memory panel is shorter
BOT, MEM, GAP, LANE, TOP = 0.36, 0.40, 0.09, 0.255, 0.255
FH = BOT + MEM + GAP + LANE + TOP
fig = plt.figure(figsize=(COL, FH))
gl = fig.add_axes([0.17, (BOT + MEM + GAP) / FH, 0.80, LANE / FH])        # lanes
gm = fig.add_axes([0.17, BOT / FH, 0.80, MEM / FH], sharex=gl)

for c in mc:
    gl.barh(1, c["t_end"] - c["t_start"], left=c["t_start"] - t0, height=0.62, color=GPU, alpha=0.55, edgecolor="none")
for c in tc:                                       # at least 1.8 s wide so a 20 ms command is visible
    gl.barh(0, max(c["t_end"] - c["t_start"], 1.8), left=c["t_start"] - t0, height=0.62, color=AG, edgecolor="none")
gl.set_yticks([0, 1]); gl.set_yticklabels(["sandbox", "model"])
gl.set_ylim(-0.55, 1.55)
for s in ("left", "bottom", "top", "right"):
    gl.spines[s].set_visible(False)
gl.tick_params(axis="y", length=0, pad=3)
gl.tick_params(axis="x", length=0, labelbottom=False)
for lab in gl.get_yticklabels():
    lab.set_fontproperties(R); lab.set_fontsize(SIZE["tick"])
note(gl, 0.0, 1.32, f"sandbox busy {D.rnd(100 * busy / span, 1)}% of the session ({len(tc)} commands)",
     ha="left", va="bottom", fp=SB, transform=gl.transAxes)

ts = np.array([s["t"] - t0 for s in t["samples"]])
gu = np.array([s["guest_used_kb"] * 1.024e-3 for s in t["samples"]])      # KiB -> MB
rss = np.array([s["vmm_rss_kb"] * 1.024e-3 for s in t["samples"]])
gm.plot(ts, rss, color=AG, lw=1.2, zorder=4)
gm.plot(ts, gu, color=EDGE, lw=1.0, ls=DASH, zorder=4)
gm.set_xlim(0, end); gm.set_ylim(0, 420)
gm.set_xticks(list(range(0, int(end) + 1, 100))); gm.set_yticks([0, 200, 400])
chart_axes(gm, grid="y")
note(gm, end * 0.98, rss[-1] + 18, "host memory held by the microVM", AG_INK, ha="right", va="bottom", fp=SB, bg=True)
note(gm, end * 0.98, gu[-1] - 22, "memory in use in the guest", EDGE, ha="right", va="top", fp=SB, bg=True)
titles(gm, x="time in session (s)", y="memory (MB)")
gm.yaxis.label.set_y(0.38)                         # the label is longer than the panel: keep it clear of "sandbox"
save(fig, D.ROOT / "figures" / "timeline.pdf")
print("wrote timeline.pdf", f"busy={100 * busy / span:.2f}%")
