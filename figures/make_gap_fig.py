#!/usr/bin/env python3
"""Figure 6: what each session mechanism would replace, all measured on our host (no model, no simulation).
(a) time: M1 undo by re-running the session (memcap:1024 replay wall time) vs restoring a snapshot (reset
policy); M3 the sandbox idles while the model decodes a step (live) vs resuming from a snapshot (function
microVMs); M4 (built, KV half) median prefill of the 8-session replay without and with vLLM's CPU KV
offloading (results/e6b_reset.jsonl, results/m4_offload.jsonl).
(b) memory: M2 the fixed limit that fails no command (1 GiB) vs the guest's memory between commands.
Gray hatched = today, teal = the operation the mechanism would use."""
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.transforms import blended_transform_factory

import paper_data as D
from paper_style import (COL, SIZE, INK, MID, BASE, OURS, EDGE, ALPHA, R, SB, chart_axes, titles, panel, note,
                         log_ticks, seconds, fit, save)

S, L, POL, E = D.serverless(), D.live(), D.policies(), D.e6b()
fig = plt.figure(figsize=(COL, 1.18))
gs = fig.add_gridspec(1, 2, width_ratios=[3.0, 1.15], wspace=0.6, left=0.0, right=1.0, bottom=0.0, top=1.0)
TODAY, MECH = dict(fc=BASE, hatch="///"), dict(fc=OURS, hatch="")


def bars(ax, xs, vals, styles, floor):
    for x, v, st_ in zip(xs, vals, styles):
        ax.bar(x, v - floor, bottom=floor, width=0.72, color=st_["fc"], hatch=st_["hatch"], edgecolor=EDGE,
               lw=0.6, alpha=ALPHA, zorder=3)


# (a) time ---------------------------------------------------------------------------------------------
ax = fig.add_subplot(gs[0])
groups = [("M1 versions", ("re-run", D.m1_versioned()["rerun_s"]["p50"]), ("restore", D.m1_versioned()["restore_s"]["p50"])),
          ("M3 suspend", ("decode", L["step_llm_s"]["p50"]), ("resume", S["restore_s"]["p50"])),
          ("M4 context", ("no offload", D.m4_offload()["base"]["lat_s"]["p50"]),         # measured, 8 sessions:
                          ("offload", D.m4_offload()["offload"]["lat_s"]["p50"]))]       # vLLM CPU KV offloading
FLOOR = 4e-3
xs, ticks, labs = [], [], []
for g, (name, today, mech) in enumerate(groups):
    x0 = g * 2.7
    bars(ax, [x0, x0 + 1], [today[1], mech[1]], [TODAY, MECH], FLOOR)
    for x, (lab, v) in ((x0, today), (x0 + 1, mech)):
        note(ax, x, v * 1.35, seconds(float(D.rnd(v, 2) if v < 1 else D.rnd(v, 1))) if v >= 0.1 else
             f"{D.rnd(v * 1e3)} ms", ha="center", va="bottom", fp=SB)
        ticks.append(x); labs.append(lab)
    tr = blended_transform_factory(ax.transData, ax.transAxes)
    ax.text(x0 + 0.5, -0.06, name, transform=tr, fontproperties=SB, fontsize=SIZE["note"], color=INK,
            ha="center", va="top")
ax.set_xticks([])
ax.set_xlim(-0.6, 2 * 2.7 + 1.6)
ax.set_yscale("log"); ax.set_ylim(FLOOR, 120)
chart_axes(ax, grid="y")
ax.tick_params(axis="x", length=0, pad=2)
log_ticks(ax, "y", [1e-2, 1e-1, 1, 10], seconds)
ax.legend(handles=[Patch(facecolor=BASE, hatch="///", edgecolor=EDGE, lw=0.6, alpha=ALPHA, label="today"),
                   Patch(facecolor=OURS, edgecolor=EDGE, lw=0.6, alpha=ALPHA, label="mechanism")],
          ncol=2, loc="lower right", bbox_to_anchor=(1.0, 1.0), frameon=False, borderaxespad=0.0, borderpad=0.0,
          handlelength=1.1, handleheight=0.8, handletextpad=0.35, columnspacing=0.8,
          prop=R.copy().__class__(fname=R.get_file(), size=SIZE["note"]))
titles(ax, y="time (median)")
panel(ax, "a", "time", x=-0.2)

# (b) memory -------------------------------------------------------------------------------------------
ax = fig.add_subplot(gs[1])
MB = 1.048576
vals = [1024 * MB, L["guest_floor_mb"]["p50"] * MB]                         # MB (decimal)
bars(ax, [0, 1], vals, [TODAY, MECH], 10)
note(ax, 0, vals[0] * 1.35, f"{D.rnd(vals[0])} MB", ha="center", va="bottom", fp=SB)
note(ax, 1, vals[1] * 1.35, f"{D.rnd(vals[1])} MB", ha="center", va="bottom", fp=SB)
ax.set_xticks([])
ax.set_xlim(-0.6, 1.6)
ax.set_yscale("log"); ax.set_ylim(10, 8000)
chart_axes(ax, grid="y")
ax.tick_params(axis="x", length=0, pad=2)
log_ticks(ax, "y", [10, 100, 1000], lambda v: f"{v / 1000:g} GB" if v >= 1000 else f"{v:g} MB")
tr = blended_transform_factory(ax.transData, ax.transAxes)
ax.text(0.5, -0.06, "M2 memory", transform=tr, fontproperties=SB, fontsize=SIZE["note"], color=INK,
        ha="center", va="top")
panel(ax, "b", "memory", x=-0.55)

fit(fig, gs)
save(fig, D.ROOT / "figures" / "gaps.pdf")
print("wrote gaps.pdf")
