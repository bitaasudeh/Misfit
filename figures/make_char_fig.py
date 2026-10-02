#!/usr/bin/env python3
"""Figure 2: the same sandbox, a different call. (a) time per component of a function invocation and of
an agent step (median, p10-p90); (b) how long one call runs; (c) memory peak over the typical call, per
function and per agent session; (d) published tool calls broken by a fixed per-call memory size.
Colours follow paper_style: serverless blue and solid, agents orange and dashed, the model purple."""
import matplotlib.pyplot as plt
from matplotlib.transforms import blended_transform_factory

import paper_data as D
from paper_style import (FULL, SIZE, INK, MID, LIGHT, DASH, SV, AG, GPU, EDGE, R, SB, chart_axes, titles, panel, note, bar, cdf,
                         log_ticks, seconds, fit, save)

S, L, P, POL = D.serverless(), D.live(), D.published(), D.policies()
fig = plt.figure(figsize=(FULL, 1.58))
gs = fig.add_gridspec(1, 4, width_ratios=[1.5, 1, 1, 1.12], wspace=0.55, left=0.0, right=1.0, bottom=0.0, top=1.0)

# (a) where one call's time goes ------------------------------------------------------------------
ax = fig.add_subplot(gs[0])
groups = [("serverless function", True, [("platform overhead", S["overhead_s"]),
                                         ("function runs (warm)", S["warm_exec_s"]),
                                         ("microVM boot (cold)", S["vm_boot_s"])]),
          ("agent step", False, [("harness", L["step_harness_s"]), ("tool runs", P["exec_s"]),
                                 ("microVM boot", L["vm_boot_s"]), ("time between calls", P["gap_s"]),
                                 ("model decodes a step", L["step_llm_s"])])]
ys, labels, heads, y = [], [], [], 0.0
for head, filled, rows in groups:
    heads.append((y, head)); y += 1.0
    for lab, s in rows:
        c = SV if filled else (GPU if lab.startswith("model") else AG)
        ax.plot([s["p10"], s["p90"]], [y, y], color=c, alpha=0.38, lw=3.4, solid_capstyle="butt", zorder=3)
        ax.plot(s["p50"], y, "o" if filled else "s", ms=3.6, mfc=c, mec=EDGE, mew=0.6, zorder=4)
        ys.append(y); labels.append(lab); y += 1.0
    y += 0.7
ax.set_yticks(ys); ax.set_yticklabels(labels)
ax.set_ylim(y - 0.6, -0.7)
ax.set_xscale("log"); ax.set_xlim(1e-4, 60)
chart_axes(ax, grid="x")
ax.tick_params(axis="y", length=0, pad=3)
log_ticks(ax, "x", [1e-3, 1e-1, 10], seconds)
tr = blended_transform_factory(ax.transAxes, ax.transData)
for (yy, head), hc in zip(heads, (SV, AG)):
    ax.text(-0.03, yy, head, transform=tr, fontproperties=SB, fontsize=SIZE["note"], color=hc, ha="right", va="center")
titles(ax, x="median and p10–p90")
panel(ax, "a", "time per step", x=-0.7)

# (b) how long a call runs ------------------------------------------------------------------------
ax = fig.add_subplot(gs[1])
cdf(ax, S["warm_exec"], SV)
cdf(ax, P["exec"], AG, ls=DASH)
ax.set_xscale("log"); ax.set_xlim(3e-4, 40); ax.set_ylim(0, 1.0)
chart_axes(ax, grid="y"); log_ticks(ax, "x", [1e-3, 1e-1, 10], seconds)
ax.set_yticks([0, 0.5, 1])
note(ax, 8e-3, 0.8, "tool calls", AG, ha="right", fp=SB, bg=True)
note(ax, 1.0, 0.45, "functions", SV, ha="left", fp=SB, bg=True)
titles(ax, x="execution time", y="CDF")
panel(ax, "b", "call duration", x=-0.3)

# (c) memory peak over the typical call -------------------------------------------------------------
ax = fig.add_subplot(gs[2])
cdf(ax, S["peak_over_mean_list"], SV)
cdf(ax, P["ratio"], AG, ls=DASH)
ax.set_xscale("log"); ax.set_xlim(0.8, 3000); ax.set_ylim(0, 1.0)
chart_axes(ax, grid="y"); log_ticks(ax, "x", [1, 10, 100, 1000], lambda v: f"{v:.0f}")
ax.set_yticks([0, 0.5, 1])
ax.plot([S["peak_over_mean"]["p50"]], [0.5], "o", ms=3.4, mfc=SV, mec=EDGE, mew=0.6, zorder=5)
ax.plot([P["peak_over_typical"]["p50"]], [0.5], "s", ms=3.4, mfc=AG, mec=EDGE, mew=0.6, zorder=5)
note(ax, 1.35, 0.4, f"{D.rnd(S['peak_over_mean']['p50'], 1)}×", SV, fp=SB)
note(ax, 70, 0.4, f"{D.rnd(P['peak_over_typical']['p50'])}×", AG, fp=SB)
titles(ax, x="memory peak ÷ typical (×)", y="CDF")
panel(ax, "c", "memory peak", x=-0.3)

# (d) a fixed per-call memory size --------------------------------------------------------------------
ax = fig.add_subplot(gs[3])
caps = [128, 256, 512, 1024]
MC = D.memcap()                                    # failed = OOM-killed, or output changed (comparable calls)
br = [100 * MC[c]["fail_frac"] for c in caps]
bar(ax, range(len(caps)), br, 0.58, AG, "///")
for i, b in enumerate(br):
    note(ax, i, b + 0.1, f"{D.rnd(b, 1)}%" if b else "0", ha="center", va="bottom", fp=SB)
ax.set_xticks(range(len(caps))); ax.set_xticklabels([str(c) for c in caps])
ax.set_xlim(-0.7, 3.6); ax.set_ylim(0, 3.9); ax.set_yticks([0, 1, 2, 3])
chart_axes(ax, grid="y")
note(ax, 2.5, 2.5, f"typical call\n{D.rnd(P['mem_peak_mb']['p50'] * 1.048576, 1)} MB",
     ha="center", va="center", color=MID, bg=True)
titles(ax, x="per-call limit (MiB)", y="calls failed (%)")
panel(ax, "d", "fixed memory size", x=-0.35)

fit(fig, gs)
save(fig, D.ROOT / "figures" / "characterization.pdf")
print("wrote characterization.pdf")
