#!/usr/bin/env python3
"""Figure 3: state, from the live sessions of the hosted model. (a) tasks solved when the agent runs under each
policy of Section 4.1, from a new microVM per command that keeps nothing up to the session sandbox; (b) what a
session leaves in its session sandbox when it ends, as shares of those sessions.
Print-first (paper_style): the two benchmarks differ by hatch and shade, bars carry their values."""
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

import paper_data as D
from paper_style import COL, SIZE, INK, MID, AG, AG_INK, EDGE, ALPHA, R, SB, chart_axes, titles, panel, note, bar, fit, save

G, HP, HM, TB = D.hosted_grades(), D.hosted_policies(), D.hosted(), D.tb()
L, S = TB["ladder"], TB["shape"]["session"]
SWE, TBS = dict(fc=AG, hatch="///"), dict(fc=AG_INK, hatch="")          # SWE-bench Verified, Terminal-Bench
fig = plt.figure(figsize=(COL, 1.30))
gs = fig.add_gridspec(1, 2, width_ratios=[1.0, 0.9], wspace=1.25, left=0.0, right=1.0, bottom=0.0, top=1.0)

# (a) tasks solved under each policy, from nothing kept to the session sandbox ---------------------
ax = fig.add_subplot(gs[0])
swe = lambda *cfgs: 100 * sum(G[c]["resolved"] for c in cfgs) / sum(G[c]["sessions"] for c in cfgs)
tb = lambda p: 100 * L["per"][p]["solved"] / L["per"][p]["sessions"]
rows = [("nothing", swe("fresh"), None),                                       # the policies of Section 4.1, by
        ("directory", swe("ffiles", "ffiles_img"), tb("fresh_files")),         # what a command finds of the ones
        ("disk", None, tb("fresh_disk")),                                      # before it
        ("session", swe("session", "session_img"), tb("session"))]
HA = 0.42
for i, (_, a_, b_) in enumerate(rows):
    both = a_ is not None and b_ is not None       # a policy that ran on one benchmark only gets one centred bar
    for v, st_, dy in ((a_, SWE, -HA / 2), (b_, TBS, HA / 2)):
        if v is None:
            continue
        y = i + (dy if both else 0.0)
        bar(ax, y, v, HA, st_["fc"], st_["hatch"], horizontal=True)
        note(ax, v + 2.5, y, D.rnd(v), ha="left", va="center", fp=SB, size=5.6)
ax.set_yticks(range(len(rows))); ax.set_yticklabels([r[0] for r in rows])
ax.set_ylim(len(rows) - 0.5, -0.5); ax.set_xlim(0, 118); ax.set_xticks([0, 50, 100])
chart_axes(ax, grid="x")
ax.tick_params(axis="y", length=0, pad=3)
titles(ax, x="tasks solved (%)")
key = lambda st_, lab: Patch(facecolor=st_["fc"], hatch=st_["hatch"], edgecolor=EDGE, lw=0.6, alpha=ALPHA, label=lab)
ax.legend(handles=[key(SWE, "SWE-bench"), key(TBS, "Terminal-Bench")], ncol=2, loc="lower left",
          bbox_to_anchor=(-0.42, 1.3), frameon=False, borderaxespad=0.0, borderpad=0.0, handlelength=1.3,
          handleheight=0.9, handletextpad=0.35, columnspacing=0.9,
          prop=R.copy().__class__(fname=R.get_file(), size=SIZE["note"]))
panel(ax, "a", "kept between commands", x=-0.42)

# (b) what a session leaves in its sandbox -----------------------------------------------------------
ax = fig.add_subplot(gs[1])
n = HM["sessions"]
left = [("installed software", 100 * HM["installs"] / n, 100 * S["install_sessions"] / S["sessions"]),
        ("files outside dir", 100 * HP["n_outside"] / HP["sessions"], 100 * S["outside_sessions"] / S["census_sessions"]),
        ("running process", 100 * HP["n_procs"] / HP["sessions"], 100 * S["proc_sessions"] / S["census_sessions"])]
H = 0.42
for i, (_, a, b) in enumerate(left):
    for v, st_, dy in ((a, SWE, -H / 2), (b, TBS, H / 2)):
        bar(ax, i + dy, v, H, st_["fc"], st_["hatch"], horizontal=True)
        note(ax, v + 1.5, i + dy, D.rnd(v), ha="left", va="center", fp=SB, size=5.6)
ax.set_yticks(range(len(left))); ax.set_yticklabels([r[0] for r in left])
ax.set_ylim(len(left) - 0.45, -0.55); ax.set_xlim(0, 56); ax.set_xticks([0, 25, 50])
chart_axes(ax, grid="x")
ax.tick_params(axis="y", length=0, pad=3)
titles(ax, x="sessions (%)")
panel(ax, "b", "left in the sandbox", x=-1.02)

fit(fig, gs)
save(fig, D.ROOT / "figures" / "state.pdf")
print("wrote state.pdf")
