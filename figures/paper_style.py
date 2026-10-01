"""The paper's figure language, shared by every figure (adapted from TENURE's tenure_style.py).

Print first: reviewers read the paper on paper, often from a black-and-white printer. So every figure is
  - grayscale: categories differ by line style, marker and hatch, never by colour alone;
  - legible: no text below 6.4 pt at printed size (ticks 6.5, axis titles 7, panel titles 7.4);
  - direct: curves and bars carry their own labels; no legend sits on data, no second y-axis;
  - authored at its printed size (COL or FULL inches): fit() keeps every label inside the canvas,
    so LaTeX never rescales the figure and the text prints at exactly these sizes.
Fixed meanings: serverless = black solid, agent = gray (dashed where both share an axis);
what exists today = light gray, hatched; what we propose = solid black.
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm

FD = "/usr/share/fonts/truetype/deck/"
for _w in (400, 500, 600, 700):
    fm.fontManager.addfont(FD + f"OnestRegular-{_w}.ttf")
R = fm.FontProperties(fname=FD + "OnestRegular-400.ttf")
M = fm.FontProperties(fname=FD + "OnestRegular-500.ttf")
SB = fm.FontProperties(fname=FD + "OnestRegular-600.ttf")
B = fm.FontProperties(fname=FD + "OnestRegular-700.ttf")

COL, FULL = 3.334, 7.00                              # \columnwidth, \textwidth of acmart sigplan 10pt (in)
SIZE = {"tick": 6.5, "label": 7.0, "head": 7.4, "note": 6.4}

# grays that stay apart on a laser printer
INK, DARK, MID, SOFT, LIGHT, FAINT = "#111111", "#3F3F3F", "#707070", "#A3A3A3", "#D0D0D0", "#ECECEC"
GRID, SPINE = "#DEDEDE", "#7A7A7A"
DASH, DOT = (0, (3.2, 1.6)), (0, (1.0, 1.4))
SERVERLESS = dict(color=INK, ls="-", marker="o")
AGENT = dict(color=MID, ls=DASH, marker="s")

plt.rcParams.update({
    "font.family": "Onest", "font.size": SIZE["label"], "text.color": INK,
    "axes.labelcolor": INK, "axes.edgecolor": SPINE, "axes.linewidth": 0.6,
    "axes.labelsize": SIZE["label"], "axes.titlesize": SIZE["head"],
    "xtick.color": SPINE, "ytick.color": SPINE, "xtick.labelcolor": INK, "ytick.labelcolor": INK,
    "xtick.labelsize": SIZE["tick"], "ytick.labelsize": SIZE["tick"],
    "xtick.major.width": 0.6, "ytick.major.width": 0.6, "xtick.major.size": 2.5, "ytick.major.size": 2.5,
    "xtick.minor.size": 0, "ytick.minor.size": 0,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": False,
    "legend.frameon": False, "legend.fontsize": SIZE["note"], "lines.linewidth": 1.2,
    "pdf.fonttype": 42, "axes.unicode_minus": False, "savefig.dpi": 300, "hatch.linewidth": 0.5,
    "hatch.color": INK,
})


def chart_axes(ax, grid="y") -> None:
    """Left and bottom spines only, ticks outward, a faint grid behind the data."""
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(SPINE); ax.spines[side].set_linewidth(0.6)
    ax.tick_params(color=SPINE, labelcolor=INK, width=0.6, length=2.5, pad=2, labelsize=SIZE["tick"])
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_fontproperties(R); lab.set_fontsize(SIZE["tick"])
    if grid:
        ax.grid(axis=grid, color=GRID, lw=0.5, zorder=0)
        ax.set_axisbelow(True)


def titles(ax, x=None, y=None, pad=2.5) -> None:
    if x is not None:
        ax.set_xlabel(x, fontproperties=M, fontsize=SIZE["label"], color=INK, labelpad=pad)
    if y is not None:
        ax.set_ylabel(y, fontproperties=M, fontsize=SIZE["label"], color=INK, labelpad=pad)


def panel(ax, letter, text, x=0.0, y=1.06) -> None:
    """A short panel title, "(a) what it shows", left-aligned above the plot area."""
    ax.text(x, y, f"({letter}) {text}", transform=ax.transAxes, fontproperties=SB,
            fontsize=SIZE["head"], color=INK, ha="left", va="bottom")


def note(ax, x, y, s, color=INK, ha="left", va="center", size=None, fp=None, transform=None, bg=False, **kw):
    """Text in a chart; bg=True puts a white backing behind it so no gridline runs through a label."""
    if bg:
        kw["bbox"] = dict(boxstyle="square,pad=0.12", fc="white", ec="none")
    return ax.text(x, y, s, fontproperties=fp or R, fontsize=size or SIZE["note"], color=color, ha=ha,
                   va=va, transform=transform or ax.transData, zorder=7, **kw)


def bar(ax, x, h, w, fc=LIGHT, hatch="", horizontal=False, lw=0.6, **kw):
    f = ax.barh if horizontal else ax.bar
    args = dict(height=w) if horizontal else dict(width=w)
    return f(x, h, color=fc, hatch=hatch, edgecolor=INK, lw=lw, zorder=3, **args, **kw)


def cdf(ax, xs, color=INK, ls="-", lw=1.2, **kw):
    import numpy as np
    xs = np.sort(np.asarray(list(xs), float))
    ys = np.arange(1, len(xs) + 1) / len(xs)
    return ax.step(xs, ys, where="post", color=color, ls=ls, lw=lw, zorder=4, **kw)


def log_ticks(ax, axis, ticks, fmt) -> None:
    """Exactly these ticks on a log axis, labelled by fmt; no minor ticks."""
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
    a = ax.xaxis if axis == "x" else ax.yaxis
    a.set_major_locator(FixedLocator(ticks)); a.set_major_formatter(FuncFormatter(lambda v, _: fmt(v)))
    a.set_minor_locator(NullLocator())
    for lab in (ax.get_xticklabels() if axis == "x" else ax.get_yticklabels()):
        lab.set_fontproperties(R); lab.set_fontsize(SIZE["tick"])


def seconds(v) -> str:
    """Durations: 1 ms, 10 ms, 0.1 s, 1 s, 10 s (Onest has no micro sign)."""
    return f"{v * 1e3:g} ms" if v < 0.1 else f"{v:g} s"


def fit(fig, gs, pad=0.03, iters=6) -> None:
    """Pull the panels in until every label lies inside the canvas, so the saved figure has exactly the
    width it was authored at and LaTeX never shrinks its text (TENURE: never rescale in LaTeX)."""
    W, H = fig.get_size_inches()
    for _ in range(iters):
        fig.canvas.draw()
        bb = fig.get_tightbbox(fig.canvas.get_renderer())
        dl, dr = max(0.0, pad - bb.x0), max(0.0, bb.x1 - (W - pad))
        db, dt = max(0.0, pad - bb.y0), max(0.0, bb.y1 - (H - pad))
        if max(dl, dr, db, dt) < 0.002:
            break
        gs.update(left=gs.left + dl / W, right=gs.right - dr / W, bottom=gs.bottom + db / H, top=gs.top - dt / H)


def save(fig, path) -> None:
    fig.savefig(path, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
