#!/usr/bin/env python3
"""Figure 2: the same sandbox, a different call. Functions against the tool calls of the live agent sessions
(SWE-bench Verified and Terminal-Bench, one microVM per session). (a) time per component (median marker, p10-p90
bar); (b) how long one call runs; (c) memory peak of a function's or a session's largest call over its median
call; (d) sessions in which a command fails when every command gets one fixed memory size (replays).
Colours follow paper_style: serverless blue and solid; agents orange, SWE-bench dashed with squares and
Terminal-Bench darker, dotted, with triangles."""
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

import paper_data as D
from paper_style import (FULL, SIZE, INK, LIGHT, DASH, DOT, SV, AG, SV_INK, AG_INK, EDGE, R, SB, chart_axes, titles, panel,
                         note, cdf, log_ticks, seconds, fit, save)

S, H, HP, TB, TM = D.serverless(), D.hosted(), D.hosted_policies(), D.tb()["shape"]["session"], D.tb_memcap()
TBC = AG_INK                                         # Terminal-Bench: the agent colour's darker ink
fig = plt.figure(figsize=(FULL, 1.16))
# panels (a)-(d) in columns 0, 2, 4, 6, with a spacer column between each pair
gs = fig.add_gridspec(1, 7, width_ratios=[1.5, 0.40, 1, 0.635, 1, 0.50, 1.12], wspace=0.0,
                      left=0.0, right=1.0, bottom=0.0, top=1.0)

# (a) where the time goes: one row per component, function and agent side by side ------------------
ax = fig.add_subplot(gs[0])
rows = [("handler or harness", S["overhead_s"], H["harness_s"], None),
        ("call runs", S["warm_exec_s"], H["exec_s"], TB["exec_s"]),
        ("microVM boot (cold)", S["vm_boot_s"], H["vm_boot_s"], None),
        ("model replies", None, H["reply_s"], D.summ(TB["replies"]))]
SERIES = ((0, SV, "o", None), (1, AG, "s", AG_INK), (2, TBC, "^", None))        # function, SWE-bench, Terminal-Bench
for y, row in enumerate(rows):
    have = [k for k in range(3) if row[1 + k] is not None]
    for j, k in enumerate(have):
        s_, (_, c, mk, centre) = row[1 + k], SERIES[k]
        yy = y + (j - (len(have) - 1) / 2) * 0.27
        ax.plot([s_["p10"], s_["p90"]], [yy, yy], color=c, alpha=0.35, lw=2.6, solid_capstyle="butt", zorder=3)
        if centre:                                   # SWE-bench bars carry a dark centre line, so print tells them apart
            ax.plot([s_["p10"], s_["p90"]], [yy, yy], color=centre, lw=0.6, solid_capstyle="butt", zorder=3.5)
        ax.plot(s_["p50"], yy, mk, ms=3.6, mfc=c, mec=EDGE, mew=0.6, zorder=4)
ax.set_yticks(range(len(rows))); ax.set_yticklabels([r[0] for r in rows])
ax.set_ylim(len(rows) - 0.42, -0.6)
ax.set_xscale("log"); ax.set_xlim(1.5e-4, 60)
chart_axes(ax, grid="x")
ax.tick_params(axis="y", length=0, pad=3)
log_ticks(ax, "x", [1e-3, 1e-2, 1e-1, 1, 10], seconds)
key = lambda c, mk, centre: ((Line2D([], [], color=c, alpha=0.35, lw=2.6, solid_capstyle="butt"),)
                             + ((Line2D([], [], color=centre, lw=0.6, solid_capstyle="butt"),) if centre else ())
                             + (Line2D([], [], ls="", marker=mk, ms=3.6, mfc=c, mec=EDGE, mew=0.6),))
ax.legend(handles=[key(c, mk, ce) for _, c, mk, ce in SERIES], labels=["function", "SWE-bench", "Terminal-Bench"], ncol=3,
          loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False, borderaxespad=0.0, borderpad=0.0,
          handlelength=1.3, handletextpad=0.3, columnspacing=0.7,
          prop=R.copy().__class__(fname=R.get_file(), size=SIZE["note"]))
titles(ax, x="time (median, p10\u2013p90)")
panel(ax, "a", "time per component", x=-0.78, y=1.2)

# (b) how long a call runs ------------------------------------------------------------------------
ax = fig.add_subplot(gs[2])
cdf(ax, S["warm_exec"], SV)
cdf(ax, [max(x, 1e-4) for x in H["exec"]], AG, ls=DASH)
cdf(ax, [max(x, 1e-4) for x in TB["exec"]], TBC, ls=DOT, lw=1.4)
ax.set_xscale("log"); ax.set_xlim(3e-4, 1500); ax.set_ylim(0, 1.0)
chart_axes(ax, grid="y"); log_ticks(ax, "x", [1e-3, 1e-1, 10, 1000], seconds)
ax.set_yticks([0, 0.5, 1])
ax.axvline(900, color=INK, lw=0.6, ls=(0, (1.5, 1.5)), zorder=2)            # the longest a Lambda call may run
note(ax, 600, 0.3, "15 min", ha="right", va="center", size=5.8)
titles(ax, x="execution time", y="CDF")
panel(ax, "b", "call duration", x=-0.3)

# (c) memory peak over the median call --------------------------------------------------------------
ax = fig.add_subplot(gs[4])
cdf(ax, S["peak_over_mean_list"], SV)
cdf(ax, H["ratio"], AG, ls=DASH)
cdf(ax, TB["ratio"], TBC, ls=DOT, lw=1.4)
ax.set_xscale("log"); ax.set_xlim(0.8, 3000); ax.set_ylim(0, 1.0)
chart_axes(ax, grid="y"); log_ticks(ax, "x", [1, 10, 100, 1000], lambda v: f"{v:.0f}")
ax.set_yticks([0, 0.5, 1])
meds = ((S["peak_over_mean"]["p50"], SV, "o", SV_INK, 1), (TB["peak_over_typical"]["p50"], TBC, "^", AG_INK, 0),
        (H["peak_over_typical"]["p50"], AG, "s", AG_INK, 0))
for i, (v, c, mk, ink, nd) in enumerate(meds):      # each median on its curve, and its value in the free corner
    ax.plot([v], [0.5], mk, ms=3.4, mfc=c, mec=EDGE, mew=0.6, zorder=5)
    ax.plot([90], [0.44 - 0.14 * i], mk, ms=3.2, mfc=c, mec=EDGE, mew=0.6, zorder=5)
    note(ax, 150, 0.44 - 0.14 * i, f"{D.rnd(v, nd)}\u00d7", ink, va="center", fp=SB)
titles(ax, x="memory peak \u00f7 median (\u00d7)", y="CDF")
panel(ax, "c", "memory peak", x=-0.3)

# (d) one fixed memory size for every command -------------------------------------------------------
ax = fig.add_subplot(gs[6])
caps = [128, 256, 512, 1024, 2048]
swe = [100 * HP["memcap"][c]["sessions"] / HP["sessions"] for c in caps if c in HP["memcap"]]
tbm = [100 * TM["caps"][c]["fail_frac"] for c in caps if c in TM["caps"]]
ax.plot(range(len(swe)), swe, color=AG, ls=DASH, marker="s", ms=3.4, mfc=AG, mec=EDGE, mew=0.6, zorder=4)
ax.plot(range(len(tbm)), tbm, color=TBC, ls=DOT, lw=1.4, marker="^", ms=3.6, mfc=TBC, mec=EDGE, mew=0.6, zorder=4)
for i, v in enumerate(tbm):
    note(ax, i, v + 3.5, D.rnd(v), ha="center", va="bottom", fp=SB, size=5.9)
ax.set_xticks(range(len(caps))); ax.set_xticklabels([f"{c * 1.048576 / 1000:.2g}" for c in caps])   # MiB limits in GB
ax.set_xlim(-0.4, len(caps) - 0.6); ax.set_ylim(0, 47); ax.set_yticks([0, 20, 40])
chart_axes(ax, grid="y")
titles(ax, x="per-command limit (GB)", y="sessions (%)")
panel(ax, "d", "a command fails", x=-0.35)

fit(fig, gs)
save(fig, D.ROOT / "figures" / "characterization.pdf")
print("wrote characterization.pdf")
