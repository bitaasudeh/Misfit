#!/usr/bin/env python3
"""Figure 4: the share of prompt tokens that hit the GPU prefix cache as more live agent sessions share one GPU
(E6b, measured on vLLM), with the median time to first token (including waiting for the GPU) printed above each bar.
Print-first (paper_style): one y-axis, bars hatched so print keeps them apart."""
import matplotlib.pyplot as plt

import paper_data as D
from paper_style import COL, GPU, SB, chart_axes, titles, note, bar, fit, save

E = D.e6b()
fig = plt.figure(figsize=(COL, 1.15))
gs = fig.add_gridspec(1, 1, left=0.0, right=1.0, bottom=0.0, top=1.0)

ax = fig.add_subplot(gs[0])
ns = sorted(E)
bar(ax, range(len(ns)), [100 * E[n]["hit"] for n in ns], 0.55, GPU, "xxx")
for i, n in enumerate(ns):
    lat = E[n]["lat_s"]["p50"]
    note(ax, i, 100 * E[n]["hit"] + 3, f"{D.rnd(lat, 1) if lat >= 1 else D.rnd(lat, 2)} s", ha="center", va="bottom", fp=SB)
ax.set_xticks(range(len(ns))); ax.set_xticklabels([str(n) for n in ns])
ax.set_ylim(0, 128); ax.set_yticks([0, 50, 100])
chart_axes(ax, grid="y")
# two lines: on one line (70 pt) the label outruns the 54 pt axis and leaves the canvas, and fit() cannot see it,
# since matplotlib ignores a y label's height when it lays out the figure
titles(ax, x="sessions sharing one GPU", y="prompt tokens\nhit (%)")

fit(fig, gs)
save(fig, D.ROOT / "figures" / "lifecycle.pdf")
print("wrote lifecycle.pdf")
