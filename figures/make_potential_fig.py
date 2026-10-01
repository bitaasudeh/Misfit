#!/usr/bin/env python3
"""Figure: what a session-aware OS could gain, estimated from our traces (what-if upper bounds, see
misfit_data.whatif_*). (a) memory reserved per session under three sizing rules; (b) suspending an idle
sandbox: memory released vs latency added; (c) bringing back evicted GPU context: recompute vs reload
from host DRAM; (d) undoing and resuming a session: today vs with session snapshots."""
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.ticker import FixedLocator, FuncFormatter

import misfit_data as D
from misfit_style import (FULL, SIZE, TXT, TXT_MID, EDGE, SB, R, RED, TEAL, GRAY, ORANGE, PURPLE, chart_axes,
                          titles, framed_legend, line, patch, note, bar, panel, cdf, plain_log_ticks, seconds_fmt,
                          save)

WM, WS, WK, WR, WC = D.whatif_memory(), D.whatif_suspend(), D.whatif_kv(), D.whatif_rollback(), D.whatif_coldstart()

fig = plt.figure(figsize=(FULL, 1.22))
gs = fig.add_gridspec(1, 4, width_ratios=[0.8, 1, 1, 1.3], wspace=0.5, left=0.0, right=1.0, bottom=0.21, top=0.84)

# (a) memory reserved -------------------------------------------------------------------------------
ax = fig.add_subplot(gs[0])
span = sum(r["span"] for r in WM["rows"])
avg = {k: sum(r[k] for r in WM["rows"]) / span / 1024 for k in ("fixed_vm", "fixed_peak", "elastic")}
labels = [("fixed_vm", "4 GiB\nVM", GRAY, "///"), ("fixed_peak", "fixed\nat peak", ORANGE, "..."),
          ("elastic", "elastic", TEAL, "")]
for i, (k, lab, c, h) in enumerate(labels):
    bar(ax, i, avg[k], 0.62, c, h, ours=(k == "elastic"))
    note(ax, i, avg[k] * 1.12, f"{avg[k]:.2f}" if avg[k] < 1 else f"{avg[k]:.1f}", ha="center", va="bottom",
         size=4.8, color=TXT, fp=SB if k == "elastic" else R)
ax.set_yscale("log"); ax.set_ylim(0.05, 9)
ax.set_xticks(range(3)); ax.set_xticklabels([l[1] for l in labels])
chart_axes(ax, grid="y"); ax.yaxis.set_major_locator(FixedLocator([0.1, 1]))
ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
titles(ax, y="reserved (GiB, mean)")
panel(ax, "a", "elastic memory", x=-0.42)

# (b) suspend during think time ---------------------------------------------------------------------
ax = fig.add_subplot(gs[1])
T = [r["T"] for r in WS["rows"]]
rel = [100 * r["released_frac"] for r in WS["rows"]]
add = [1e3 * r["added_per_step_s"] for r in WS["rows"]]
ax.plot(T, rel, color=TEAL, marker="o", ms=2.4, mec=EDGE, mew=0.3, lw=1.1, zorder=4)
ax.set_xscale("log"); ax.set_ylim(0, 80); ax.set_xlim(0.4, 75)
chart_axes(ax, grid="y"); plain_log_ticks(ax, "x", (1, 10), fmt=lambda v, _: f"{v:g} s")
titles(ax, x="suspend after idle for", y="memory freed (% of time)")
ax2 = ax.twinx()
ax2.plot(T, add, color=RED, ls=(0, (2.2, 1.2)), marker="D", ms=2.2, mec=EDGE, mew=0.3, lw=1.0, zorder=4)
ax2.set_ylim(0, 16)
ax2.spines["top"].set_visible(False); ax2.spines["right"].set_color("#9CA3AF"); ax2.spines["right"].set_linewidth(0.6)
ax2.tick_params(colors="#9CA3AF", labelcolor=RED, labelsize=SIZE["tick"], width=0.5, length=2.2, pad=1.5)
ax2.set_ylabel("added per step (ms)", fontproperties=SB, fontsize=SIZE["label"], color=RED, labelpad=2)
framed_legend(ax, [line(TEAL, "memory freed", marker="o"), line(RED, "latency added", ls=(0, (2.2, 1.2)), marker="D")],
              loc="upper right", size=4.5)
panel(ax, "b", "suspend while the model thinks", x=-0.3)

# (c) evicted GPU context -------------------------------------------------------------------------
ax = fig.add_subplot(gs[2])
import statistics as st
N = 8                                                   # the worst case of the replay
rec = [u / WK["rate"] for u in D.e6b()[N]["uncached"] if u > 0]
rel_ = [u * D.host()["kv_bytes_per_token"] / (D.host()["h2d_gbps"] * 1e9) for u in D.e6b()[N]["uncached"] if u > 0]
cdf(ax, rec, RED); cdf(ax, rel_, TEAL)
ax.set_xscale("log"); ax.set_xlim(1e-4, 10); ax.set_ylim(0, 1)
chart_axes(ax, grid="both"); plain_log_ticks(ax, "x", (1,), fmt=seconds_fmt)
titles(ax, x=f"recovery time per turn, {N} sessions", y="CDF")
for xs_, c, nm in ((rec, RED, "recompute"), (rel_, TEAL, "reload")):
    m = st.median(xs_)
    ax.plot([m], [0.5], "o", ms=2.6, mfc=c, mec=EDGE, mew=0.35, zorder=6)
    note(ax, m * 0.75, 0.5, f"{nm}\n{seconds_fmt(round(m, 2) if m >= 0.1 else round(m, 3))}", ha="right", va="center",
         size=4.6, color=c, fp=SB)
framed_legend(ax, [line(RED, "recompute on GPU (today)"), line(TEAL, "reload from host DRAM")],
              loc="upper left", size=4.4)
panel(ax, "c", "keep GPU context in host DRAM", x=-0.24)

# (d) undo and resume -----------------------------------------------------------------------------
ax = fig.add_subplot(gs[3])
items = [("undo", "re-run", WR["replay_s"]["p50"], RED, "///", False),
         ("undo", "snapshot", WR["snapshot_s"], TEAL, "", True),
         ("resume", "lost", WC["lost_s"], RED, "///", False),
         ("resume", "serial", WC["separate_s"], ORANGE, "...", False),
         ("resume", "joint", WC["coordinated_s"], TEAL, "", True)]
xs = [0, 1.25, 2.95, 4.2, 5.45]
for x, (grp, lab, v, c, h, ours) in zip(xs, items):
    bar(ax, x, v, 0.72, c, h, ours=ours)
    note(ax, x, v * 1.25, seconds_fmt(round(v, 3) if v < 1 else round(v, 1)), ha="center", va="bottom", size=4.6,
         color=TXT, fp=SB if ours else R)
ax.set_yscale("log"); ax.set_ylim(5e-3, 60)
ax.set_xticks(xs); ax.set_xticklabels([i[1] for i in items], fontsize=4.6)
for lab in ax.get_xticklabels():
    lab.set_fontsize(4.5)
chart_axes(ax, grid="y"); ax.yaxis.set_major_locator(FixedLocator([0.01, 0.1, 1, 10]))
ax.yaxis.set_major_formatter(FuncFormatter(seconds_fmt))
titles(ax, y="latency, median")
note(ax, 0.62, 40, "undo a call", ha="center", va="center", size=4.8, color=TXT_MID, fp=SB)
note(ax, 4.2, 40, "resume after a pause", ha="center", va="center", size=4.8, color=TXT_MID, fp=SB)
ax.axvline(2.1, color="#E5E7EB", lw=0.6, zorder=1)
panel(ax, "d", "session snapshots", x=-0.18)

save(fig, D.ROOT / "figures" / "potential.pdf")
print("wrote potential.pdf", {k: round(v, 3) for k, v in avg.items()})
