#!/usr/bin/env python3
"""Figure 5: what each session mechanism would replace, built or estimated from operations measured on our host
(no model, no simulation).
(a) time: M1 undo by re-running the session (memcap:1024 replay wall time) vs restoring a snapshot (reset
policy); M3 how long the sandbox holds its memory per step: while the model decodes the step (live) vs while
saving and then resuming a snapshot (function microVMs); M4 (built, KV half) median prefill of the 8-session
replay without and with vLLM's CPU KV offloading (results/e6b_reset.jsonl, results/m4_offload.jsonl).
(b) memory: M2 the fixed limit that fails no command (1 GiB) vs the guest's memory between commands.
Gray hatched = today; teal = with the mechanism, solid where we built it (M1, M4's KV half) and dotted
("estimated") where it is not built (M2, M3) and the bar is the measured cost of the operation it would use."""
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.transforms import blended_transform_factory

import paper_data as D
from paper_style import (COL, SIZE, INK, MID, BASE, OURS, EDGE, ALPHA, R, SB, chart_axes, titles, panel, note,
                         log_ticks, seconds, fit, save)

S, L, POL, E = D.serverless(), D.live(), D.policies(), D.e6b()
fig = plt.figure(figsize=(COL, 1.18))
gs = fig.add_gridspec(1, 2, width_ratios=[3.0, 1.35], wspace=0.44, left=0.0, right=1.0, bottom=0.0, top=1.0)
TODAY, BUILT, NOT_BUILT = dict(fc=BASE, hatch="///"), dict(fc=OURS, hatch=""), dict(fc=OURS, hatch="...")


def bars(ax, xs, vals, styles, floor):
    for x, v, st_ in zip(xs, vals, styles):
        ax.bar(x, v - floor, bottom=floor, width=0.72, color=st_["fc"], hatch=st_["hatch"], edgecolor=EDGE,
               lw=0.6, alpha=ALPHA, zorder=3)


# (a) time ---------------------------------------------------------------------------------------------
ax = fig.add_subplot(gs[0])
M1, M4 = D.m1_versioned(), D.m4_offload()
groups = [("M1\nversions", M1["rerun_s"]["p50"], M1["restore_s"]["p50"], BUILT),          # re-run vs restore
          ("M3\nmemory held", L["step_llm_s"]["p50"],                                      # decode vs save + resume
           S["snapshot_s"]["p50"] + S["restore_s"]["p50"], NOT_BUILT),
          ("M4\nKV half", M4["base"]["lat_s"]["p50"],                                      # 8-session prefill without
           M4["offload"]["lat_s"]["p50"], BUILT)]                                          # vs with vLLM CPU KV offloading
FLOOR, DX = 4e-3, 1.15                       # DX: today bar to mechanism bar, room for the label of a short bar
tr = blended_transform_factory(ax.transData, ax.transAxes)
for g, (name, today, mech, style) in enumerate(groups):
    x0 = g * 2.7
    bars(ax, [x0, x0 + DX], [today, mech], [TODAY, style], FLOOR)
    for x, v in ((x0, today), (x0 + DX, mech)):                              # one decimal from 1 s, as the text
        note(ax, x, v * 1.35, f"{D.rnd(v, 2) if v < 1 else D.rnd(v, 1)} s" if v >= 0.1 else
             f"{D.rnd(v * 1e3)} ms", ha="center", va="bottom", fp=SB)
    ax.text(x0 + DX / 2, -0.06, name, transform=tr, fontproperties=SB, fontsize=SIZE["note"], color=INK,
            ha="center", va="top")
ax.set_xticks([])
ax.set_xlim(-0.7, 2 * 2.7 + DX + 0.65)
ax.set_yscale("log"); ax.set_ylim(FLOOR, 120)
chart_axes(ax, grid="y")
ax.tick_params(axis="x", length=0, pad=2)
log_ticks(ax, "y", [1e-2, 1e-1, 1, 10], seconds)
key = lambda st_, lab: Patch(facecolor=st_["fc"], hatch=st_["hatch"], edgecolor=EDGE, lw=0.6, alpha=ALPHA, label=lab)
ax.legend(handles=[key(TODAY, "today"), key(BUILT, "built"), key(NOT_BUILT, "estimated")],
          ncol=3, loc="lower right", bbox_to_anchor=(1.0, 1.06), frameon=False, borderaxespad=0.0, borderpad=0.0,
          handlelength=1.4, handleheight=1.0, handletextpad=0.35, columnspacing=0.8,
          prop=R.copy().__class__(fname=R.get_file(), size=SIZE["note"]))
titles(ax, y="time (median)")
panel(ax, "a", "time", x=-0.2)

# (b) memory -------------------------------------------------------------------------------------------
ax = fig.add_subplot(gs[1])
MB = 1.048576
vals = [1024 * MB, L["guest_floor_mb"]["p50"] * MB]                         # MB (decimal)
bars(ax, [0, 1], vals, [TODAY, NOT_BUILT], 10)
note(ax, 0, vals[0] * 1.35, f"{D.rnd(vals[0])} MB", ha="center", va="bottom", fp=SB)
note(ax, 1, vals[1] * 1.35, f"{D.rnd(vals[1])} MB", ha="center", va="bottom", fp=SB)
ax.set_xticks([])
ax.set_xlim(-0.9, 1.6)                                # room between the y axis and the 1,074 MB label
ax.set_yscale("log"); ax.set_ylim(10, 8000)
chart_axes(ax, grid="y")
ax.tick_params(axis="x", length=0, pad=2)
log_ticks(ax, "y", [10, 100, 1000], lambda v: f"{v / 1000:g} GB" if v >= 1000 else f"{v:g} MB")
tr = blended_transform_factory(ax.transData, ax.transAxes)
ax.text(0.5, -0.06, "M2\nelastic memory", transform=tr, fontproperties=SB, fontsize=SIZE["note"], color=INK,
        ha="center", va="top")
panel(ax, "b", "memory", x=-0.55)

fit(fig, gs)
save(fig, D.ROOT / "figures" / "gaps.pdf")
print("wrote gaps.pdf")
