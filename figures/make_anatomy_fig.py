#!/usr/bin/env python3
"""Figure 1: the same sandbox, a different contract. Top: one serverless invocation, a straight line
that one owner (the platform) runs end to end. Bottom: one agent step, a loop through three owners
(model server, harness, sandbox) that repeats for the whole session. The microVM in the middle is the
same on both sides; every number is a measured median from this study (misfit_data)."""
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

import misfit_data as D
from misfit_style import (FULL, DG, DG_BLUE, DG_ORANGE, DG_PURPLE, DG_BROWN, DG_RED, DG_TEAL, DG_GRAY, DG_SIZE,
                          R, M, SB, B)

S, L, P, K = D.serverless(), D.live(), D.published(), D.keepalive()
INK, TEXT, SUB, LINE, RULE = DG["ink"], DG["text"], DG["sub"], DG["line"], DG["rule"]
W, H = 700.0, 172.0
SZ = DG_SIZE

fig = plt.figure(figsize=(FULL, FULL * H / W))
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(6, H + 6)
ax.set_aspect("equal"); ax.axis("off")


def ms(v):
    return f"{v * 1e3:.1f} ms" if v < 0.01 else (f"{v * 1e3:.0f} ms" if v < 1 else f"{v:.1f} s")


def rbox(x0, y0, x1, y1, fc="white", ec=LINE, lw=0.8, r=3.0, dash=None, z=2):
    p = FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle=f"round,pad=0,rounding_size={r}",
                       fc=fc, ec=ec, lw=lw, zorder=z)
    if dash:
        p.set_linestyle(dash)
    ax.add_patch(p)


def t(x, y, s, size=SZ["label"], fp=R, c=TEXT, ha="left", va="center", z=8):
    return ax.text(x, y, s, fontproperties=fp, fontsize=size, color=c, ha=ha, va=va, zorder=z)


def arrow(p0, p1, c=LINE, lw=0.9, dash=None, rad=0.0, head=2.0, z=4):
    a = FancyArrowPatch(p0, p1, connectionstyle=f"arc3,rad={rad}", mutation_scale=1,
                        arrowstyle=f"-|>,head_width={head},head_length={head * 1.5}",
                        color=c, lw=lw, shrinkA=0, shrinkB=0, zorder=z, joinstyle="miter")
    if dash:
        a.set_linestyle(dash)
    ax.add_patch(a)


def stage(x0, x1, y0, y1, hue, owner, what, cost, extra=None):
    """A step: the owner on a tinted header, what happens, and its measured cost."""
    rbox(x0, y0, x1, y1, "white", hue[0], 0.85, 3.0)
    rbox(x0, y1 - 13, x1, y1, hue[1], hue[0], 0.85, 3.0, z=3)
    ax.add_patch(FancyBboxPatch((x0 + 0.45, y1 - 13), x1 - x0 - 0.9, 4, boxstyle="square,pad=0", fc=hue[1],
                                ec="none", zorder=3))      # square off the header's lower corners
    t((x0 + x1) / 2, y1 - 6.5, owner, SZ["small"], SB, hue[2], ha="center", z=9)
    t((x0 + x1) / 2, y1 - 22, what, SZ["label"], M, INK, ha="center")
    t((x0 + x1) / 2, y1 - 33, cost, SZ["small"], SB, hue[2], ha="center")
    if extra:
        t((x0 + x1) / 2, y1 - 43, extra, SZ["tiny"], R, SUB, ha="center")


def boot(v):
    return f"{v:.2f} s"


# ------------------------------------------------------------------ (top) a serverless invocation
YT0, YT1 = 112, 160
t(0, 170, "serverless invocation", SZ["title"], SB, DG_BLUE[2])
t(0, 150, "one owner,", SZ["small"], R, SUB)
t(0, 141, "a straight line", SZ["small"], R, SUB)
rbox(70, 124, 112, 148, "white", LINE, 0.8, 3.0)
t(91, 140, "event", SZ["label"], M, INK, ha="center"); t(91, 131, "HTTP, queue", SZ["tiny"], R, SUB, ha="center")
arrow((112, 136), (126, 136))
stage(126, 236, YT0, YT1, DG_BLUE, "platform", "route, reuse a box", ms(S["overhead_s"]["p50"]))
arrow((236, 136), (250, 136))
stage(250, 370, YT0, YT1, DG_GRAY, "sandbox (microVM)", "run the function", ms(S["warm_exec_s"]["p50"]),
      f"cold: boot {boot(S['vm_boot_s']['p50'])} + runtime {ms(S['runtime_ready_s']['p50'])}")
arrow((370, 136), (384, 136))
stage(384, 486, YT0, YT1, DG_BLUE, "platform", "return, freeze", "nothing kept")
ax.plot([126, 126, 486, 486], [163, 166, 166, 163], color=DG_BLUE[0], lw=0.8, zorder=5)
t(306, 171, "the platform owns every step", SZ["small"], M, DG_BLUE[2], ha="center")

# ------------------------------------------------------------------ the shared microVM
rbox(252, 95.5, 368, 108.5, "white", DG_TEAL[0], 0.8, 2.5, z=6)
t(310, 102, f"same microVM, boot {boot(L['vm_boot_s']['p50'])}", SZ["tiny"], SB, DG_TEAL[2], ha="center", z=9)
for y0, y1 in ((108.5, 112), (82, 95.5)):
    ax.plot([310, 310], [y0, y1], color=DG_TEAL[0], lw=0.9, zorder=5)

# ------------------------------------------------------------------ (bottom) an agent step
YB0, YB1 = 34, 82
t(0, 92, "agent tool call", SZ["title"], SB, DG_ORANGE[2])
t(0, 72, "three owners,", SZ["small"], R, SUB)
t(0, 63, "a loop of", SZ["small"], R, SUB)
t(0, 54, f"{D.rnd(P['steps']['p50'])} steps over", SZ["small"], R, SUB)
t(0, 45, f"{D.rnd(P['span_s']['p50'] / 60, 1)} min (median)", SZ["small"], R, SUB)
stage(70, 172, YB0, YB1, DG_PURPLE, "model server (GPU)", "decode a command", ms(L["step_llm_s"]["p50"]),
      f"holds the KV cache")
arrow((172, 58), (184, 58))
stage(184, 238, YB0, YB1, DG_BROWN, "harness", "parse, send", ms(L["step_harness_s"]["p50"]))
arrow((238, 58), (250, 58))
stage(250, 370, YB0, YB1, DG_ORANGE, "sandbox (microVM)", "run the command", ms(P["exec_s"]["p50"]),
      "keeps files and packages")
arrow((370, 58), (384, 58))
stage(384, 486, YB0, YB1, DG_BROWN, "harness", "append output", "the context grows")
arrow((435, YB0), (121, YB0), c=DG_ORANGE[0], lw=1.0, rad=-0.13, head=2.2)
t(278, 12, f"the next command depends on this output; the model takes {ms(P['gap_s']['p50'])} to write it (median)",
  SZ["tiny"], R, DG_ORANGE[2], ha="center")

# ------------------------------------------------------------------ the contract, clause by clause
X0 = 500
clauses = ["a call is short and stands alone",
           "no state survives the call",
           "one memory size fits every call",
           "one cold start: boot the box",
           "one owner, one keep-alive timer"]
breaks = [f"calls chain; the box idles {100 * L['sandbox_idle']['p50']:.1f}% of the time",
          f"stateless runs break {D.rnd(100 * D.policies()['rate']['fresh'])}% of calls",
          f"memory peaks at {D.rnd(P['peak_over_typical']['p50'])}× the typical call",
          "a second cold start, on the GPU",
          "three owners, three timers"]
from matplotlib.font_manager import FontProperties
CHECK = FontProperties(family="DejaVu Sans", weight="bold")      # Onest has no check mark
rbox(X0, 104, W - 1, 172, DG_BLUE[1], DG_BLUE[0], 0.8, 3.0, z=1)
t(X0 + 7, 163.5, "the serverless contract", SZ["label"], SB, DG_BLUE[2])
for i, c in enumerate(clauses):
    t(X0 + 7, 151.5 - 9.6 * i, "\u2713", SZ["small"], CHECK, DG_BLUE[0])
    t(X0 + 16, 151.5 - 9.6 * i, c, SZ["small"], R, TEXT)
rbox(X0, 22, W - 1, 92, "#FFF5F5", DG_RED[0], 0.8, 3.0, z=1)
t(X0 + 7, 84, "what an agent does instead", SZ["label"], SB, DG_RED[2])
for i, b in enumerate(breaks):
    t(X0 + 7, 72 - 10.6 * i, "×", SZ["small"], B, DG_RED[0])
    t(X0 + 16, 72 - 10.6 * i, b, SZ["small"], R, TEXT)

fig.savefig(D.ROOT / "figures" / "anatomy.pdf", bbox_inches="tight", pad_inches=0.02)
print("wrote anatomy.pdf")
