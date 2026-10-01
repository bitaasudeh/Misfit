#!/usr/bin/env python3
"""Figure 6: what a session-aware OS could gain, estimated from our traces (what-if upper bounds, see
paper_data.whatif_*). (a) memory reserved per session under three sizing rules (M2); (b) suspending an
idle sandbox: memory freed against latency added, one point per idle threshold (M3); (c) bringing back
evicted GPU context at eight sessions: recompute vs reload from host DRAM (M4); (d) undoing a call and
resuming a session, today vs with session snapshots (M1, M4).
Colours follow paper_style: a fixed baseline gray, today's best orange, broken or lost red, ours teal."""
import statistics as st
import matplotlib.pyplot as plt

import paper_data as D
from paper_style import (FULL, SIZE, INK, MID, LIGHT, DASH, AG, OURS, BAD, BASE, EDGE, R, SB, chart_axes, titles, panel, note, bar, cdf,
                         log_ticks, seconds, fit, save)

WM, WS, WK, WR, WC = D.whatif_memory(), D.whatif_suspend(), D.whatif_kv(), D.whatif_rollback(), D.whatif_coldstart()
H = D.host()
fig = plt.figure(figsize=(FULL, 1.48))
gs = fig.add_gridspec(1, 4, width_ratios=[0.85, 1.0, 1.0, 1.3], wspace=0.55, left=0.0, right=1.0, bottom=0.0, top=1.0)


def value(v):
    return seconds(round(v, 3) if v < 1 else round(v, 1))


# (a) memory reserved ---------------------------------------------------------------------------------
ax = fig.add_subplot(gs[0])
span = sum(r["span"] for r in WM["rows"])
avg = {k: sum(r[k] for r in WM["rows"]) / span * 1.048576 / 1000 for k in ("fixed_vm", "fixed_peak", "elastic")}   # MiB -> GB
items = [("fixed_vm", "fixed\nVM", BASE, "///"), ("fixed_peak", "fixed\npeak", AG, "..."), ("elastic", "elastic", OURS, "")]
for i, (k, _, fc, h) in enumerate(items):
    bar(ax, i, avg[k], 0.62, fc, h)
    note(ax, i, avg[k] * 1.15, D.rnd(avg[k], 2) if avg[k] < 1 else D.rnd(avg[k], 1), ha="center", va="bottom", fp=SB)
ax.set_yscale("log"); ax.set_ylim(0.05, 12)
log_ticks(ax, "y", [0.1, 1, 10], lambda v: f"{v:g}")
ax.set_xticks(range(3)); ax.set_xticklabels([lab for _, lab, _, _ in items])
chart_axes(ax, grid="y")
titles(ax, y="memory (GB)")
panel(ax, "a", "elastic memory", x=-0.55)

# (b) suspend while the model thinks: the trade-off -----------------------------------------------------
ax = fig.add_subplot(gs[1])
rows = WS["rows"]
xs = [1e3 * r["added_per_step_s"] for r in rows]
ys = [100 * r["released_frac"] for r in rows]
ax.plot(xs, ys, color=OURS, lw=1.2, marker="o", ms=3.4, mfc=OURS, mec=EDGE, mew=0.5, zorder=4)
for r, x_, y_ in zip(rows, xs, ys):
    if r["T"] in (1, 5, 10):
        note(ax, x_ + 0.5, y_ - 2.5, f"{r['T']:g} s", ha="left", va="top", color=MID, fp=SB)
ax.set_xlim(-0.6, 14); ax.set_ylim(0, 80)
ax.set_xticks([0, 5, 10]); ax.set_yticks([0, 40, 80])
chart_axes(ax, grid="both")
note(ax, 13.6, 4, "idle\nperiod", ha="right", va="bottom", color=MID)
titles(ax, x="latency added per step (ms)", y="memory freed (%)")
panel(ax, "b", "suspend when idle", x=-0.25)

# (c) evicted GPU context ------------------------------------------------------------------------------
ax = fig.add_subplot(gs[2])
N = 8
rec = [u / WK["rate"] for u in D.e6b()[N]["uncached"] if u > 0]
rel = [u * H["kv_bytes_per_token"] / (H["h2d_gbps"] * 1e9) for u in D.e6b()[N]["uncached"] if u > 0]
cdf(ax, rec, BAD, ls=DASH)
cdf(ax, rel, OURS)
ax.set_xscale("log"); ax.set_xlim(1e-4, 10); ax.set_ylim(0, 1.38)
log_ticks(ax, "x", [1e-3, 1e-1, 10], seconds)
ax.set_yticks([0, 0.5, 1])
chart_axes(ax, grid="y")
note(ax, 0.008, 1.2, f"reload\n{value(st.median(rel))}", OURS, ha="center", fp=SB)
note(ax, 1.6, 1.2, f"recompute\n{value(st.median(rec))}", BAD, ha="center", fp=SB)
titles(ax, x=f"time to recover a turn ({N} sessions)", y="CDF")
panel(ax, "c", "GPU context", x=-0.3)

# (d) undo and resume ----------------------------------------------------------------------------------
ax = fig.add_subplot(gs[3])
items = [("re-run", WR["replay_s"]["p50"], (BAD, "///")), ("snap-\nshot", WR["snapshot_s"], (OURS, "")),
         ("lost", WC["lost_s"], (BAD, "///")), ("serial", WC["separate_s"], (AG, "...")),
         ("joint", WC["coordinated_s"], (OURS, ""))]
xs = [0, 1.3, 2.9, 4.2, 5.5]
for x_, (lab, v, style) in zip(xs, items):
    bar(ax, x_, v, 0.66, *style)
    note(ax, x_, v * 1.3, value(v), ha="center", va="bottom", fp=SB)
ax.set_yscale("log"); ax.set_ylim(5e-3, 200)
log_ticks(ax, "y", [0.01, 0.1, 1, 10], seconds)
ax.set_xticks(xs); ax.set_xticklabels([lab for lab, _, _ in items])
chart_axes(ax, grid="y")
note(ax, 0.65, 100, "undo a call", ha="center", va="center", color=MID, fp=SB)
note(ax, 4.2, 100, "resume a session", ha="center", va="center", color=MID, fp=SB)
ax.axvline(2.1, color=LIGHT, lw=0.6, zorder=1)
titles(ax, y="latency (median)")
panel(ax, "d", "session snapshots", x=-0.25)

fit(fig, gs)
save(fig, D.ROOT / "figures" / "potential.pdf")
print("wrote potential.pdf", {k: round(v, 3) for k, v in avg.items()})
