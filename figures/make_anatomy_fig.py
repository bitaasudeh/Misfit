#!/usr/bin/env python3
"""Figure 1: the same sandbox, a different call. Two lanes on one column grid: a serverless invocation
(one owner, a straight line) above one step of an agent (three owners, a loop). The two microVM boxes
sit in the same column and share one gray fill: the same sandbox.

Designed for print: black and gray only, so it reads the same on a black-and-white printer. Meaning is
carried by position, fill and weight, never by colour: owners are small gray capitals inside each box,
measured medians (paper_data) are bold, the one finding that matters is bold, everything else is gray."""
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

import paper_data as D
from paper_style import FULL, R, M, SB

S, L, P = D.serverless(), D.live(), D.published()
INK, TEXT, GRAY, LIGHT = "#111111", "#222222", "#5F5F5F", "#E6E6E6"   # ink, body, secondary, sandbox fill
W, H = 700.0, 146.0                                   # one unit is 0.01 in
FS = {"lane": 7.4, "owner": 5.4, "main": 6.8, "num": 6.6, "note": 5.8}
COLS = [(96, 236), (256, 356), (376, 526), (546, 690)]   # shared by both lanes; column 3 is the microVM
TOP, BOT = (94, 140), (26, 72)                         # lane boxes (y0, y1)
STEP = 9.5                                             # line spacing inside a box

fig = plt.figure(figsize=(FULL, FULL * H / W))
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(0, H)
ax.set_aspect("equal"); ax.axis("off")


def ms(v):
    return f"{D.rnd(v * 1e3, 1)} ms" if v < 0.01 else (f"{D.rnd(v * 1e3)} ms" if v < 1 else f"{D.rnd(v, 1)} s")


def t(x, y, s, size, fp=R, c=TEXT, ha="center", va="center"):
    ax.text(x, y, s, fontproperties=fp, fontsize=size, color=c, ha=ha, va=va, zorder=8)


def box(col, lane, owner, verb, num=None, note=None, sandbox=False, note_bold=False):
    (x0, x1), (y0, y1) = COLS[col], lane
    ax.add_patch(FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle="round,pad=0,rounding_size=2.5",
                                fc=LIGHT if sandbox else "white", ec=INK, lw=0.8, zorder=2))
    lines = [(owner.upper(), FS["owner"], M, GRAY), (verb, FS["main"], M, INK)]
    if num:
        lines.append((num, FS["num"], SB, INK))
    if note:
        lines.append((note, FS["note"], SB if note_bold else R, INK if note_bold else GRAY))
    yc = (y0 + y1) / 2 + STEP * (len(lines) - 1) / 2
    for i, (s_, size, fp, c) in enumerate(lines):
        t((x0 + x1) / 2, yc - STEP * i, s_, size, fp, c)


def arrow(p0, p1, lw=0.8, rad=0.0, head=2.0, ls="-"):
    a = FancyArrowPatch(p0, p1, connectionstyle=f"arc3,rad={rad}", mutation_scale=1,
                        arrowstyle=f"-|>,head_width={head},head_length={head * 1.6}",
                        color=INK, lw=lw, shrinkA=0, shrinkB=0, zorder=5)
    a.set_linestyle(ls)
    ax.add_patch(a)


def chain(lane):
    y = sum(lane) / 2
    for (_, a), (b, _) in zip(COLS, COLS[1:]):
        arrow((a + 1, y), (b - 1, y))


def lane_label(lane, l1, l2, sub):
    yc = sum(lane) / 2
    t(0, yc + 12, l1, FS["lane"], SB, INK, ha="left")
    t(0, yc + 1, l2, FS["lane"], SB, INK, ha="left")
    t(0, yc - 11, sub, FS["note"], R, GRAY, ha="left")


# serverless invocation: one owner, a straight line
lane_label(TOP, "Serverless", "function", "one owner")
box(0, TOP, "client", "send an event")
box(1, TOP, "platform", "route", ms(S["overhead_s"]["p50"]))
box(2, TOP, "platform", "run the function", ms(S["warm_exec_s"]["p50"]), sandbox=True)
box(3, TOP, "platform", "return", "nothing kept")
chain(TOP)

# the same sandbox: one label between the two gray boxes
xc = sum(COLS[2]) / 2
t(xc, (BOT[1] + TOP[0]) / 2, f"same microVM, {D.rnd(L['vm_boot_s']['p50'], 2)} s boot", FS["note"], M, INK)
for y0, y1 in ((BOT[1], BOT[1] + 5), (TOP[0] - 5, TOP[0])):
    ax.plot([xc, xc], [y0, y1], color=INK, lw=0.6, zorder=1)

# agent tool call: three owners, a loop
lane_label(BOT, "Agent", "tool call", "three owners")
box(0, BOT, "model server (GPU)", "decide a command", ms(L["step_llm_s"]["p50"]), "holds the KV cache")
box(1, BOT, "harness", "send", ms(L["step_harness_s"]["p50"]))
box(2, BOT, "sandbox service", "run the command", ms(P["exec_s"]["p50"]),
    f"idle {D.rnd(100 * L['sandbox_idle']['p50'], 1)}% of the session", sandbox=True, note_bold=True)
box(3, BOT, "harness", "append the output", "context grows")
chain(BOT)
arrow((sum(COLS[3]) / 2, BOT[0]), (sum(COLS[0]) / 2, BOT[0]), lw=0.8, rad=-0.06)
t((sum(COLS[0]) + sum(COLS[3])) / 4, 5,
  f"repeats {D.rnd(P['steps']['p50'])} times per session (median); each command needs the previous output",
  FS["note"], R, GRAY)

fig.savefig(D.ROOT / "figures" / "anatomy.pdf", bbox_inches="tight", pad_inches=0.02)
print("wrote anatomy.pdf")
