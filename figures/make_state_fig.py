#!/usr/bin/env python3
"""Figure 3: state. (a) published tool calls broken under serverless state policies (bars: all sessions;
whiskers: the range across the three models); (b) per session, files changed outside the workspace
when all calls share one sandbox. Print-first (paper_style): grays, direct labels, no legend."""
import numpy as np
import matplotlib.pyplot as plt

import paper_data as D
from paper_style import COL, SIZE, INK, MID, LIGHT, AG, BAD, EDGE, R, SB, chart_axes, titles, panel, note, bar, log_ticks, fit, save

POL, C, P = D.policies(), D.census(), D.published()
fig = plt.figure(figsize=(COL, 1.42))
gs = fig.add_gridspec(1, 2, width_ratios=[0.85, 1.15], wspace=0.6, left=0.0, right=1.0, bottom=0.0, top=1.0)

# (a) broken calls per policy ------------------------------------------------------------------------
ax = fig.add_subplot(gs[0])
pols = [("fresh", "fresh"), ("fresh_extstate", "fresh\n+files"), ("reset", "reset")]
STYLE = {"fresh": (BAD, "///"), "fresh_extstate": (AG, "..."), "reset": (MID, "xxx")}   # purple stays the model's
for i, (p, _) in enumerate(pols):
    v = 100 * POL["rate"][p]
    per_model = [100 * POL["rate_model"][(p, m)] for m in P["models"]]
    bar(ax, i, v, 0.6, *STYLE[p])
    ax.plot([i, i], [min(per_model), max(per_model)], color=EDGE, lw=0.9, zorder=5)
    for yv in (min(per_model), max(per_model)):
        ax.plot([i - 0.12, i + 0.12], [yv, yv], color=EDGE, lw=0.9, zorder=5)
    note(ax, i, max(per_model) + 2, f"{D.rnd(v)}%", ha="center", va="bottom", fp=SB)
ax.set_xticks(range(len(pols))); ax.set_xticklabels([lab for _, lab in pols])
ax.set_ylim(0, 56); ax.set_yticks([0, 20, 40])
chart_axes(ax, grid="y")
titles(ax, y="calls broken (%)")
panel(ax, "a", "state policies", x=-0.45)

# (b) files changed outside the workspace --------------------------------------------------------------
ax = fig.add_subplot(gs[1])
rows = sorted(C["rows"], key=lambda r: r["outside"])
nz = C["sessions"] - C["n_outside"]                  # sessions that change no file outside the repository come
xs = np.arange(nz, len(rows))                        # first; a log axis cannot draw zero, so they get no bar
bar(ax, xs, [rows[i]["outside"] for i in xs], 0.8, AG, lw=0.3)
for xi, r in enumerate(rows):                        # dark triangles, so they stay visible in grayscale, in a row
    if r["tmp"] > 0:                                 # between the tallest bar (4,204) and the key at the top
        ax.plot(xi, 1.5e4, "v", ms=3.2, mfc=INK, mec="none", zorder=5)
XL = -2.4                                            # left x limit: room for the "none" label below
ax.set_yscale("log"); ax.set_ylim(0.8, 8e4); ax.set_xlim(XL, len(rows) - 0.2)
log_ticks(ax, "y", [1, 10, 100, 1000, 10000], lambda v: f"{v:,.0f}")
chart_axes(ax, grid="y"); ax.set_xticks([])
if nz:                                               # ...and one label at the baseline, centred in their slots
    note(ax, (XL + nz - 0.4) / 2, 1.0, "none", ha="center", va="bottom")
# the note's white box sits between the ~200-file bars and the triangle row, left of the first 604-file bar,
# so it hides no triangle and no bar; the key triangle lines up with the note's left edge
note(ax, XL + 0.6, 1.5e3, f"median {C['outside']['p50']:.0f}\nmax {C['outside']['max']:,.0f}", fp=SB, bg=True)
ax.plot([XL + 1.3], [5.2e4], "v", ms=3.2, mfc=INK, mec="none", zorder=5)
note(ax, XL + 2.6, 5.2e4, f"files left in /tmp ({C['n_tmp']} sessions)", ha="left", va="center")
titles(ax, x=f"{C['sessions']} sessions, sorted", y="files outside repo")
panel(ax, "b", "one shared sandbox", x=-0.3)

fit(fig, gs)
save(fig, D.ROOT / "figures" / "state.pdf")
print("wrote state.pdf")
