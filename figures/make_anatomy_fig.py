#!/usr/bin/env python3
"""Figure 1: how a serverless function and an agent tool call are served today, drawn as systems.

(a) A FaaS invocation. The client calls the cloud provider, whose front end places the request on a
    Firecracker microVM; state lives in external storage, and one keep-alive timer decides how long
    the microVM stays warm.
(b) One step of a coding agent across three owners, each with its own timer: the model provider's
    GPU server (LLM and KV cache), the harness on the agent host, and the sandbox service's microVM.

Numbered steps are explained in the text (Section 2), so the figure carries names only. Colour is
paper_style's palette: one tint per owner (serverless blue, model purple, agent orange), the same
blue for the microVM in both lanes, and dark slate step markers. Tints are light enough to print as distinct grays; every label is at least 6.4 pt."""
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch

import paper_data as D
from paper_style import FULL, R, M, SB, INK, DARK, AG_INK, SV_INK, GPU_INK

L = D.live()
W, H, Y0 = 700.0, 166.0, 0.0                          # one unit is 0.01 in
# the saved PDF is 506.88 pt wide and set at \textwidth (504 pt), so 6.5 pt prints at 6.46 pt (>= 6.4)
FS = {"title": 7.4, "region": 6.5, "name": 7.0, "item": 6.6, "num": 6.5}
LH = 9.6

# one tint per owner (fill, edge, text); the microVM is the same blue in both lanes
# paper_style's palette: serverless blue, agent orange, model and GPU purple (tints for areas); region
# labels use the darker inks, since the edge colours print at 2.8:1 to 4.3:1 on their tints in grayscale
CLOUD = ("#EAF3FC", "#2383E2", SV_INK)
MODEL = ("#F1EAF7", "#9065B0", GPU_INK)
HOST = ("#FDF1E4", "#D9822B", AG_INK)
VM = ("#CFE3F8", "#1D63B0")
STEP = "#1F2937"                                      # step markers, dark slate on every tint

fig = plt.figure(figsize=(FULL, FULL * (H - Y0) / W))
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(Y0, H)
ax.set_aspect("equal"); ax.axis("off")


def t(x, y, s, size, fp=R, c=INK, ha="center", va="center", z=8):
    ax.text(x, y, s, fontproperties=fp, fontsize=size, color=c, ha=ha, va=va, zorder=z)


def rect(x0, y0, x1, y1, fc="white", ec=INK, ls="-", lw=0.8, r=3.0, z=2):
    p = FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle=f"round,pad=0,rounding_size={r}",
                       fc=fc, ec=ec, lw=lw, zorder=z)
    p.set_linestyle(ls)
    ax.add_patch(p)


def region(x0, y0, x1, y1, owner, timer, tint):
    """An owner: tinted area, name top-left, its own timer top-right."""
    fc, ec, tc = tint
    rect(x0, y0, x1, y1, fc=fc, ec=ec, lw=0.7, r=4, z=1)
    t(x0 + 6, y1 - 7, owner.upper(), FS["region"], M, tc, ha="left")
    t(x1 - 6, y1 - 7, timer, FS["region"], R, tc, ha="right")


def comp(x0, y0, x1, y1, name, sub=None, ec=INK):
    rect(x0, y0, x1, y1, ec=ec)
    if sub:
        t((x0 + x1) / 2, (y0 + y1) / 2 + LH / 2, name, FS["name"], SB)
        t((x0 + x1) / 2, (y0 + y1) / 2 - LH / 2, sub, FS["item"], R, DARK)
    else:
        t((x0 + x1) / 2, (y0 + y1) / 2, name, FS["name"], SB)


def microvm(x0, y0, x1, y1, title, layers, note=None):
    fc, ec = VM
    rect(x0, y0, x1, y1, fc=fc, ec=ec, lw=0.9)
    t(x0 + 8, y1 - 8, title, FS["name"], SB, ec, ha="left")
    if note:
        t(x1 - 8, y1 - 8, note, FS["name"], SB, ec, ha="right")
    gap, w = 8.0, (x1 - x0 - 16 - 8.0 * (len(layers) - 1)) / len(layers)
    for i, s_ in enumerate(layers):
        lx = x0 + 8 + i * (w + gap)
        rect(lx, y0 + 6, lx + w, y1 - 18, fc="white", ec=ec, lw=0.6, r=2)
        t(lx + w / 2, (y0 + 6 + y1 - 18) / 2, s_, FS["item"], R)


def num(x, y, n):
    ax.add_patch(Circle((x, y), 5.6, fc=STEP, ec="white", lw=0.6, zorder=9))
    t(x, y - 0.3, str(n), FS["num"], SB, "white", z=10)


def arrow(p0, p1, both=False):
    style = "<|-|>" if both else "-|>"
    ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle=f"{style},head_width=2.0,head_length=3.2",
                                 mutation_scale=1, color=INK, lw=0.8, shrinkA=0, shrinkB=0, zorder=5))


# ---------------------------------------------------------------- (a) serverless function
t(0, 159, "(a) Serverless function, one owner", FS["title"], SB, ha="left")
comp(0, 98, 66, 134, "Client")
region(82, 88, 700, 150, "cloud provider", "keep-alive timer", CLOUD)
comp(98, 98, 196, 134, "Front end", ec=CLOUD[1])
microvm(232, 94, 580, 138, "Firecracker microVM", ["guest kernel", "language runtime", "function code"])
comp(616, 98, 692, 134, "Storage", ec=CLOUD[1])
arrow((66, 124), (98, 124)); num(90, 132.5, 1)
arrow((196, 116), (240, 116)); num(214, 125, 2)
num(572, 120, 3)
arrow((580, 116), (616, 116), both=True); num(598, 125, 4)
arrow((98, 106), (66, 106)); num(90, 97.5, 5)

# ---------------------------------------------------------------- (b) agent tool call
t(0, 79, f"(b) Agent tool call, three owners, one of {D.rnd(D.published()['steps']['p50'])} steps per session (median)",
  FS["title"], SB, ha="left")
region(0, 4, 196, 66, "model provider", "cache TTL", MODEL)
rect(8, 10, 188, 52, ec=MODEL[1])
t(98, 45, "Model server (GPU)", FS["name"], SB)
for x0, x1, s_ in ((16, 96, "LLM"), (104, 180, "KV cache")):
    rect(x0, 15, x1, 36, fc="white", ec=MODEL[1], lw=0.6, r=2)
    t((x0 + x1) / 2, 25.5, s_, FS["item"], R)
region(220, 4, 364, 66, "agent host", "session end", HOST)
comp(240, 10, 344, 44, "Harness", "agent loop", ec=HOST[1])
region(388, 4, 700, 66, "sandbox service", "idle timeout", CLOUD)
microvm(396, 10, 692, 52, "Firecracker microVM", ["guest kernel", "repository", "shell command"],
        note=f"idle {D.rnd(100 * L['sandbox_idle']['p50'], 1)}%")
arrow((240, 36), (188, 36)); num(208, 44.5, 1)
arrow((188, 20), (240, 20)); num(208, 11.5, 2)
arrow((344, 36), (404, 36)); num(376, 44.5, 3)
num(684, 16, 4)
arrow((404, 20), (344, 20)); num(376, 11.5, 5)

fig.savefig(D.ROOT / "figures" / "anatomy.pdf", bbox_inches="tight", pad_inches=0.02)
print("wrote anatomy.pdf")
