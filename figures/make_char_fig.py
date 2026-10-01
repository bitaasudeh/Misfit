#!/usr/bin/env python3
"""Figure: the same sandbox, a different call. (a) where one unit of work spends its time, per
component (median, p10-p90); (b) execution time of a function and of a tool call; (c) memory peak over
the typical call, per function and per agent session; (d) calls broken by a fixed per-call memory size."""
import numpy as np
import matplotlib.pyplot as plt

import misfit_data as D
from misfit_style import (FULL, SIZE, SIDE_C, PART_C, TXT, TXT_MID, EDGE, R, SB, chart_axes, titles, panel,
                          cdf, plain_log_ticks, seconds_fmt, framed_legend, line, note, bar, save, RED, TEAL)

S, L, P, POL = D.serverless(), D.live(), D.published(), D.policies()

fig = plt.figure(figsize=(FULL, 1.2))
gs = fig.add_gridspec(1, 4, width_ratios=[1.55, 1, 1, 0.95], wspace=0.42, left=0.0, right=1.0, bottom=0.2, top=0.86)

# (a) components ------------------------------------------------------------------------------------
ax = fig.add_subplot(gs[0])
rows = [  # label, summary, colour, side
    ("platform overhead", S["overhead_s"], PART_C["platform"], "serverless"),
    ("function runs (warm)", S["warm_exec_s"], PART_C["exec"], "serverless"),
    ("runtime start (cold)", S["runtime_ready_s"], PART_C["runtime"], "serverless"),
    ("microVM boot (cold)", S["vm_boot_s"], PART_C["boot"], "serverless"),
    ("harness", L["step_harness_s"], PART_C["harness"], "agent"),
    ("transport to sandbox", L["tool_transport_s"], PART_C["transport"], "agent"),
    ("tool runs", P["exec_s"], PART_C["tool"], "agent"),
    ("microVM boot", L["vm_boot_s"], PART_C["boot"], "agent"),
    ("time between calls", P["gap_s"], PART_C["model"], "agent"),
    ("model decodes a step", L["step_llm_s"], PART_C["model"], "agent"),
]
ys = []
y = 0
for i, (lab, s, c, side) in enumerate(rows):
    if i == 4:
        y += 0.7                                  # gap between the two sides
    ys.append(y)
    ax.plot([s["p10"], s["p90"]], [y, y], color=c, lw=1.6, alpha=0.55, solid_capstyle="butt", zorder=3)
    ax.plot(s["p50"], y, "o", ms=3.1, mfc=c, mec=EDGE, mew=0.35, zorder=4)
    y += 1
ax.set_yticks(ys); ax.set_yticklabels([r[0] for r in rows])
ax.invert_yaxis()
ax.set_xscale("log"); ax.set_xlim(1e-4, 100)
chart_axes(ax, grid="x")
plain_log_ticks(ax, "x", (1,), fmt=seconds_fmt)
for lab in ax.get_yticklabels():
    lab.set_fontsize(SIZE["tick"])
ax.tick_params(axis="y", length=0, pad=2)
for yy, side in ((ys[0] - 0.75, "serverless function"), (ys[4] - 0.75, "agent step")):
    note(ax, 1.3e-4, yy, side, color=SIDE_C["serverless" if side.startswith("s") else "agent"], fp=SB,
         size=SIZE["note"], va="center")
titles(ax, x="median, p10-p90")
panel(ax, "a", "where the time goes", x=-0.62)

# (b) execution time CDF ----------------------------------------------------------------------------
ax = fig.add_subplot(gs[1])
cdf(ax, S["warm_exec"], SIDE_C["serverless"])
cdf(ax, P["exec"], SIDE_C["agent"])
cdf(ax, L["tool_exec"], SIDE_C["agent"], ls=(0, (2.2, 1.2)))
ax.set_xscale("log"); ax.set_xlim(3e-4, 40); ax.set_ylim(0, 1.0)
chart_axes(ax, grid="both"); plain_log_ticks(ax, "x", (1,), fmt=seconds_fmt)
titles(ax, x="execution time", y="CDF")
framed_legend(ax, [line(SIDE_C["serverless"], "function"), line(SIDE_C["agent"], "tool, published"),
                   line(SIDE_C["agent"], "tool, live", ls=(0, (2.2, 1.2)))], loc="lower right", size=4.8)
panel(ax, "b", "a call is equally short")

# (c) peak over typical -----------------------------------------------------------------------------
ax = fig.add_subplot(gs[2])
sv_ratio = S["peak_over_mean_list"]
cdf(ax, sv_ratio, SIDE_C["serverless"])
cdf(ax, P["ratio"], SIDE_C["agent"])
ax.set_xscale("log"); ax.set_xlim(0.8, 3000); ax.set_ylim(0, 1.0)
chart_axes(ax, grid="both"); plain_log_ticks(ax, "x", (1,), fmt=lambda v, _: f"{v:,.0f}×")
for v, side in ((S["peak_over_mean"]["p50"], "serverless"), (P["peak_over_typical"]["p50"], "agent")):
    ax.plot([v], [0.5], "o", ms=2.6, mfc=SIDE_C[side], mec=EDGE, mew=0.35, zorder=5)
note(ax, S["peak_over_mean"]["p50"] * 1.35, 0.58, f"{S['peak_over_mean']['p50']:.1f}×", color=SIDE_C["serverless"], fp=SB)
note(ax, P["peak_over_typical"]["p50"] * 1.35, 0.44, f"{P['peak_over_typical']['p50']:.0f}×", color=SIDE_C["agent"], fp=SB)
titles(ax, x="memory peak ÷ typical", y="CDF")
framed_legend(ax, [line(SIDE_C["serverless"], f"function ({len(sv_ratio)})"),
                   line(SIDE_C["agent"], f"agent session ({len(P['ratio'])})")], loc="lower right", size=4.8)
panel(ax, "c", "memory is not one size")

# (d) fixed per-call memory size ------------------------------------------------------------------
ax = fig.add_subplot(gs[3])
caps = [128, 256, 512, 1024, 2048]
br = [100 * POL["rate"][f"memcap:{c}"] for c in caps]
oom = [POL["agg"][f"memcap:{c}"]["oom"] for c in caps]
x = np.arange(len(caps))
bar(ax, x, br, 0.62, RED, "///")
for xi, b, o in zip(x, br, oom):
    note(ax, xi, b + 0.12, f"{b:.1f}%" if b else "0", ha="center", va="bottom", color=TXT, size=4.9)
ax.set_xticks(x); ax.set_xticklabels([str(c) for c in caps])
ax.set_ylim(0, 3.4)
chart_axes(ax, grid="y")
titles(ax, x="per-call memory limit (MB)", y="calls broken (%)")
note(ax, 4.35, 2.9, f"typical call: {P['mem_peak_mb']['p50']:.1f} MB\nlargest: {P['mem_peak_mb']['max'] / 1024:.1f} GiB",
     ha="right", va="top", size=4.8, color=TXT_MID)
panel(ax, "d", "fixed sizing breaks or wastes")

save(fig, D.ROOT / "figures" / "characterization.pdf")
print("wrote characterization.pdf")
