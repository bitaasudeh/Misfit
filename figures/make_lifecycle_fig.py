#!/usr/bin/env python3
"""Figure 4: lifecycle. (a) the share of calls that find no warm sandbox under the same keep-alive
policies, serverless (Azure 2019 trace) vs agents (published trajectories); (b) GPU prefix-cache hits as
more agent sessions share one GPU, with the median prefill time printed above each bar.
Print-first (paper_style): one y-axis per panel, functions black, agents gray and dashed."""
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

import paper_data as D
from paper_style import (COL, SIZE, INK, MID, LIGHT, DASH, SV, AG, GPU, EDGE, R, SB, chart_axes, titles, panel, note, bar, log_ticks,
                         fit, save)

K, E = D.keepalive(), D.e6b()
fig = plt.figure(figsize=(COL, 1.6))
gs = fig.add_gridspec(1, 2, width_ratios=[1, 1.05], wspace=0.55, left=0.0, right=1.0, bottom=0.0, top=1.0)

# (a) keep-alive -------------------------------------------------------------------------------------
ax = fig.add_subplot(gs[0])
pols = ["ttl:10", "ttl:60", "ttl:600", "hybrid"]
x = range(len(pols))
for key, st in (("serverless", dict(color=SV, ls="-", marker="o", mfc=SV)),
                ("agent-published", dict(color=AG, ls=DASH, marker="s", mfc=AG))):
    ax.plot(x, [100 * K[(key, p)]["cold_frac"] for p in pols], ms=3.6, mec=EDGE, mew=0.5, lw=1.2,
            **st, zorder=4)
ax.set_yscale("log"); ax.set_ylim(1, 600)            # headroom for the legend
log_ticks(ax, "y", [1, 10, 100], lambda v: f"{v:g}")
ax.set_xticks(list(x)); ax.set_xticklabels(["10 s", "1 min", "10 min", "hist."])
chart_axes(ax, grid="y")
ax.legend(handles=[Line2D([], [], color=SV, ls="-", marker="o", ms=3.6, mfc=SV, mec=EDGE, mew=0.5, label="functions"),
                   Line2D([], [], color=AG, ls=DASH, marker="s", ms=3.6, mfc=AG, mec=EDGE, mew=0.5, label="agents")],
          loc="upper right", frameon=False, handlelength=2.0, prop=R.copy().__class__(fname=R.get_file(), size=SIZE["note"]))
titles(ax, x="keep-alive policy", y="cold starts (% of calls)")
panel(ax, "a", "keep-alive", x=-0.42)

# (b) GPU context under concurrency ------------------------------------------------------------------
ax = fig.add_subplot(gs[1])
ns = sorted(E)
bar(ax, range(len(ns)), [100 * E[n]["hit"] for n in ns], 0.62, GPU, "xxx")
for i, n in enumerate(ns):
    lat = E[n]["lat_s"]["p50"]
    note(ax, i, 100 * E[n]["hit"] + 3, f"{D.rnd(lat, 1) if lat >= 1 else D.rnd(lat, 2)}", ha="center", va="bottom", fp=SB)
ax.set_xticks(range(len(ns))); ax.set_xticklabels([str(n) for n in ns])
ax.set_ylim(0, 128); ax.set_yticks([0, 50, 100])
chart_axes(ax, grid="y")
titles(ax, x="sessions on one GPU", y="cache hits (%)")
panel(ax, "b", "GPU cache", x=-0.42)

fit(fig, gs)
save(fig, D.ROOT / "figures" / "lifecycle.pdf")
print("wrote lifecycle.pdf")
