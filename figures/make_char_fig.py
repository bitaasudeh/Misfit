#!/usr/bin/env python3
"""Figure 2: the same sandbox, a different call. (a) time per component, a function and an agent side
by side on each row (median marker, p10-p90 bar); (b) how long one call runs; (c) memory peak over the median call, per
function and per agent session; (d) published tool calls broken by a fixed per-call memory size.
Colours follow paper_style: serverless blue and solid, agents orange and dashed, the model purple."""
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

import paper_data as D
from paper_style import (FULL, SIZE, INK, LIGHT, DASH, SV, AG, SV_INK, AG_INK, GPU, EDGE, R, SB, chart_axes, titles, panel,
                         note, bar, cdf, log_ticks, seconds, fit, save)

S, L, P, POL = D.serverless(), D.live(), D.published(), D.policies()
fig = plt.figure(figsize=(FULL, 1.30))
# panels (a)-(d) in columns 0, 2, 4, 6, with a spacer column between each pair (wspace 0.55 is 0.635 of them):
# the population names in (a)'s row labels take ~22 pt, which the two roomier gaps give back, so every panel
# keeps its width and tick spacing, and each gap keeps ~7 pt of clear space (the "functions" note of (b)
# already sets the middle one)
gs = fig.add_gridspec(1, 7, width_ratios=[1.5, 0.513, 1, 0.635, 1, 0.426, 1.12], wspace=0.0,
                      left=0.0, right=1.0, bottom=0.0, top=1.0)

# (a) where the time goes: one row per component, function and agent side by side ------------------
ax = fig.add_subplot(gs[0])
rows = [("HTTP handler or harness", S["overhead_s"], L["step_harness_s"]),  # ordered by the agent median
        ("call runs", S["warm_exec_s"], P["exec_s"]),
        ("microVM boot (cold)", S["vm_boot_s"], L["vm_boot_s"]),
        ("time between calls (frontier)", None, P["gap_s"]),
        ("model decodes a step (local 4B)", None, L["step_llm_s"])]
OFF = 0.19                                           # function above, agent below, when a row has both
for y, (lab, fn, ag) in enumerate(rows):
    for s_, c, mk, dy in ((fn, SV, "o", -OFF), (ag, AG, "s", OFF)):
        if s_ is None:
            continue
        yy = y + (dy if fn is not None else 0.0)
        ax.plot([s_["p10"], s_["p90"]], [yy, yy], color=c, alpha=0.35, lw=3.0, solid_capstyle="butt", zorder=3)
        if c == AG:                                  # agent bars carry a dark centre line, so print tells them apart
            ax.plot([s_["p10"], s_["p90"]], [yy, yy], color=AG_INK, lw=0.6, solid_capstyle="butt", zorder=3.5)
        ax.plot(s_["p50"], yy, mk, ms=3.8, mfc=c, mec=EDGE, mew=0.6, zorder=4)
ax.set_yticks(range(len(rows))); ax.set_yticklabels([r[0] for r in rows])
ax.set_ylim(len(rows) - 0.45, -0.55)
ax.set_xscale("log"); ax.set_xlim(1.5e-4, 60)
chart_axes(ax, grid="x")
ax.tick_params(axis="y", length=0, pad=3)
log_ticks(ax, "x", [1e-3, 1e-2, 1e-1, 1, 10], seconds)
key = lambda c, mk: ((Line2D([], [], color=c, alpha=0.35, lw=3.0, solid_capstyle="butt"),)    # as plotted: the bar,
                     + ((Line2D([], [], color=AG_INK, lw=0.6, solid_capstyle="butt"),) if c == AG else ())  # the agent's
                     + (Line2D([], [], ls="", marker=mk, ms=3.8, mfc=c, mec=EDGE, mew=0.6),))  # centre line, the marker
ax.legend(handles=[key(SV, "o"), key(AG, "s")], labels=["function", "agent"], ncol=2,
          loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False, borderaxespad=0.0, borderpad=0.0,
          handlelength=1.6, handletextpad=0.4, columnspacing=0.9,
          prop=R.copy().__class__(fname=R.get_file(), size=SIZE["note"]))
titles(ax, x="time (median, p10\u2013p90)")
panel(ax, "a", "time per component", x=-1.0285)             # flush with the row labels

# (b) how long a call runs ------------------------------------------------------------------------
ax = fig.add_subplot(gs[2])
cdf(ax, S["warm_exec"], SV)
cdf(ax, P["exec"], AG, ls=DASH)
ax.set_xscale("log"); ax.set_xlim(3e-4, 40); ax.set_ylim(0, 1.0)
chart_axes(ax, grid="y"); log_ticks(ax, "x", [1e-3, 1e-1, 10], seconds)
ax.set_yticks([0, 0.5, 1])
note(ax, 8e-3, 0.8, "tool calls", AG_INK, ha="right", fp=SB, bg=True)
note(ax, 1.0, 0.45, "functions", SV_INK, ha="left", fp=SB, bg=True)
titles(ax, x="execution time", y="CDF")
panel(ax, "b", "call duration", x=-0.3)

# (c) memory peak over the median call --------------------------------------------------------------
ax = fig.add_subplot(gs[4])
cdf(ax, S["peak_over_mean_list"], SV)
cdf(ax, P["ratio"], AG, ls=DASH)
ax.set_xscale("log"); ax.set_xlim(0.8, 3000); ax.set_ylim(0, 1.0)
chart_axes(ax, grid="y"); log_ticks(ax, "x", [1, 10, 100, 1000], lambda v: f"{v:.0f}")
ax.set_yticks([0, 0.5, 1])
ax.plot([S["peak_over_mean"]["p50"]], [0.5], "o", ms=3.4, mfc=SV, mec=EDGE, mew=0.6, zorder=5)
ax.plot([P["peak_over_typical"]["p50"]], [0.5], "s", ms=3.4, mfc=AG, mec=EDGE, mew=0.6, zorder=5)
note(ax, 1.35, 0.4, f"{D.rnd(S['peak_over_mean']['p50'], 1)}×", SV_INK, fp=SB)
note(ax, 70, 0.4, f"{D.rnd(P['peak_over_typical']['p50'])}×", AG_INK, fp=SB)
titles(ax, x="memory peak ÷ median (×)", y="CDF")
panel(ax, "c", "memory peak", x=-0.3)

# (d) a fixed per-call memory size --------------------------------------------------------------------
ax = fig.add_subplot(gs[6])
caps = [128, 256, 512, 1024]
MC = D.memcap()                                    # failed = OOM-killed, or output changed (comparable calls)
br = [100 * MC[c]["fail_frac"] for c in caps]
bar(ax, range(len(caps)), br, 0.58, AG, "///")
for i, b in enumerate(br):
    note(ax, i, b + 0.1, f"{D.rnd(b, 1)}%" if b else "0", ha="center", va="bottom", fp=SB)
ax.set_xticks(range(len(caps))); ax.set_xticklabels([D.rnd(c * 1.048576) for c in caps])   # MiB limits in MB
ax.set_xlim(-0.7, 3.6); ax.set_ylim(0, 3.9); ax.set_yticks([0, 1, 2, 3])
chart_axes(ax, grid="y")
titles(ax, x="per-call limit (MB)", y="calls failed (%)")
panel(ax, "d", "fixed memory size", x=-0.35)

fit(fig, gs)
save(fig, D.ROOT / "figures" / "characterization.pdf")
print("wrote characterization.pdf")
