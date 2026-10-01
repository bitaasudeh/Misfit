#!/usr/bin/env python3
"""Figure: lifecycle and the second cold start. (a) the share of calls that find no warm sandbox under
the same keep-alive policies, serverless (Azure 2019 trace) vs agents; (b) GPU prefix-cache hits and
prefill latency as more agent sessions share one GPU (trace-driven replay)."""
import numpy as np
import matplotlib.pyplot as plt

import misfit_data as D
from misfit_style import (COL, SIZE, SIDE_C, PART_C, TXT, TXT_MID, EDGE, SB, RED, chart_axes, titles,
                          framed_legend, line, patch, note, bar, panel, save)

K, E, H, S = D.keepalive(), D.e6b(), D.host(), D.serverless()

fig = plt.figure(figsize=(COL, 1.3))
gs = fig.add_gridspec(1, 2, width_ratios=[1, 1.05], wspace=0.62, left=0.0, right=1.0, bottom=0.21, top=0.8)

# (a) keep-alive ------------------------------------------------------------------------------------
ax = fig.add_subplot(gs[0])
pols = ["ttl:10", "ttl:60", "ttl:300", "ttl:600", "ttl:900", "hybrid"]
labels = ["10 s", "1 m", "5 m", "10 m", "15 m", "hist."]
x = np.arange(len(pols))
for side, key, ls, mk in (("serverless", "serverless", "-", "o"), ("agent", "agent-published", "-", "s"),
                          ("agent", "agent", (0, (2.2, 1.2)), "^")):
    ax.plot(x, [100 * K[(key, p)]["cold_frac"] for p in pols], color=SIDE_C[side], ls=ls, marker=mk, ms=2.4,
            mec=EDGE, mew=0.3, lw=1.0, zorder=4)
ax.set_yscale("log"); ax.set_ylim(1, 150)
ax.set_xticks(x); ax.set_xticklabels(labels)
chart_axes(ax, grid="y")
from matplotlib.ticker import FixedLocator, FuncFormatter
ax.yaxis.set_major_locator(FixedLocator([1, 2, 5, 10, 20, 50, 100]))
ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
titles(ax, x="keep-alive (TTL or histogram)", y="cold starts (% of calls)")
framed_legend(ax, [line(SIDE_C["serverless"], "functions (Azure)", marker="o"),
                   line(SIDE_C["agent"], "agents, published", marker="s"),
                   line(SIDE_C["agent"], "agents, live", ls=(0, (2.2, 1.2)), marker="^")],
              loc="upper right", size=4.4)
panel(ax, "a", "same cold-start rate", x=-0.3, y=1.05)

# (b) KV cache under concurrency ------------------------------------------------------------------
ax = fig.add_subplot(gs[1])
ns = sorted(E)
xs = np.arange(len(ns))
bar(ax, xs, [100 * E[n]["hit"] for n in ns], 0.6, PART_C["model"], "xxx")
ax.set_ylim(0, 112); ax.set_xticks(xs); ax.set_xticklabels([str(n) for n in ns])
chart_axes(ax, grid="y")
titles(ax, x="agent sessions sharing the GPU", y="cache hits (% of prompt)")
ax2 = ax.twinx()
ax2.plot(xs, [E[n]["lat_s"]["p50"] for n in ns], color=RED, marker="D", ms=2.4, mec=EDGE, mew=0.3, lw=1.0, zorder=6)
ax2.set_yscale("log"); ax2.set_ylim(0.05, 60)
for s in ("top",):
    ax2.spines[s].set_visible(False)
ax2.spines["right"].set_color("#9CA3AF"); ax2.spines["right"].set_linewidth(0.6)
ax2.tick_params(colors="#9CA3AF", labelcolor=RED, labelsize=SIZE["tick"], width=0.5, length=2.2, pad=1.5)
ax2.yaxis.set_major_locator(FixedLocator([0.1, 1, 10]))
ax2.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g} s"))
ax2.set_ylabel("prefill latency, median", fontproperties=SB, fontsize=SIZE["label"], color=RED, labelpad=2)
for xi, n in zip(xs, ns):
    note(ax, xi, 103, f"{E[n]['ctx_sum'] / H['kv_capacity_tokens']:.1f}×", ha="center", va="bottom", size=4.5,
         color=TXT_MID)
panel(ax, "b", "a second cold start, on the GPU", x=-0.33, y=1.05)

save(fig, D.ROOT / "figures" / "lifecycle.pdf")
print("wrote lifecycle.pdf")
