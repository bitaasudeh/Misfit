"""The paper's figure language, shared by every figure (adapted from TENURE's tenure_style.py).

Charts: a distinct colour per category from one research palette and a hatch per category drawn in a
dark edge colour, so every category stays apart in black and white; a framed legend; semibold axis
titles; light spines and a faint grid. Diagrams: dark ink at 5.6 to 8 pt, 0.8 pt strokes, colour that
carries meaning. Author every figure at its printed size (COL or FULL inches); never rescale in LaTeX.
Fixed meanings across the paper:
  serverless = blue, agent = orange; the agent's three owners: model (GPU) = purple,
  harness = brown, sandbox = orange; what we propose = teal; what breaks = red.
"""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

FD = "/usr/share/fonts/truetype/deck/"
for _w in (400, 500, 600, 700):
    fm.fontManager.addfont(FD + f"OnestRegular-{_w}.ttf")
R = fm.FontProperties(fname=FD + "OnestRegular-400.ttf")
M = fm.FontProperties(fname=FD + "OnestRegular-500.ttf")
SB = fm.FontProperties(fname=FD + "OnestRegular-600.ttf")
B = fm.FontProperties(fname=FD + "OnestRegular-700.ttf")

COL, FULL = 3.334, 7.00                              # \columnwidth, \textwidth of acmart sigplan 10pt (in)
SIZE = {"tick": 5.4, "label": 5.8, "head": 6.2, "cell": 5.2, "legend": 5.2, "note": 5.0}

EDGE = "#2D3748"                                     # bar and area edges; hatches take this colour
TXT, TXT_MID, TXT_FAINT = "#1F2937", "#4B5563", "#9CA3AF"
GRID, SPINE, FRAME = "#E5E7EB", "#9CA3AF", "#D1D5DB"
ALPHA = 0.85

BLUE, ORANGE, PURPLE, RED = "#2383E2", "#E9973F", "#9065B0", "#E03E3E"
BROWN, PINK, GRAY, TEAL = "#8D6E63", "#C14C8A", "#6B7280", "#0F7B6C"

SIDE_C = {"serverless": BLUE, "agent": ORANGE}
SIDE_H = {"serverless": "///", "agent": "..."}
PART_C = {"model": PURPLE, "harness": BROWN, "transport": GRAY, "tool": ORANGE,
          "boot": RED, "runtime": PINK, "exec": BLUE, "platform": GRAY}
PART_H = {"model": "xxx", "harness": "---", "transport": "", "tool": "...", "boot": "///",
          "runtime": "\\\\\\", "exec": "", "platform": ""}
MODEL_C = {"claude-4-5-sonnet-high": PINK, "gpt-5-mini": TEAL, "glm-5-high": BROWN}
MODEL_H = {"claude-4-5-sonnet-high": "///", "gpt-5-mini": "...", "glm-5-high": "xxx"}
MODEL_NAME = {"claude-4-5-sonnet-high": "Claude 4.5 Sonnet", "gpt-5-mini": "GPT-5 mini", "glm-5-high": "GLM-5"}
POL_C = {"fresh": RED, "fresh_extstate": ORANGE, "reset": PURPLE, "session": TEAL}
POL_H = {"fresh": "///", "fresh_extstate": "...", "reset": "xxx", "session": ""}

plt.rcParams.update({
    "font.family": "Onest", "font.size": SIZE["label"], "text.color": TXT,
    "axes.labelcolor": TXT, "axes.edgecolor": SPINE, "axes.linewidth": 0.6,
    "axes.labelsize": SIZE["label"], "axes.titlesize": SIZE["head"],
    "xtick.color": SPINE, "ytick.color": SPINE, "xtick.labelcolor": TXT_MID, "ytick.labelcolor": TXT_MID,
    "xtick.labelsize": SIZE["tick"], "ytick.labelsize": SIZE["tick"],
    "xtick.major.width": 0.5, "ytick.major.width": 0.5, "xtick.major.size": 2.2, "ytick.major.size": 2.2,
    "xtick.minor.size": 0, "ytick.minor.size": 0,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": False,
    "legend.frameon": False, "legend.fontsize": SIZE["legend"], "lines.linewidth": 1.0,
    "pdf.fonttype": 42, "axes.unicode_minus": False, "savefig.dpi": 300, "hatch.linewidth": 0.35,
})


def chart_axes(ax, grid="y") -> None:
    """No top or right spine, light spines and a faint grid behind the data."""
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(SPINE); ax.spines[side].set_linewidth(0.6)
    ax.tick_params(color=SPINE, labelcolor=TXT_MID, width=0.5, length=2.2, pad=1.5, labelsize=SIZE["tick"])
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_fontproperties(R); lab.set_fontsize(SIZE["tick"])
    if grid:
        ax.grid(axis=grid, color=GRID, lw=0.45, zorder=0)
        ax.set_axisbelow(True)


def titles(ax, x=None, y=None, pad=2.0) -> None:
    if x is not None:
        ax.set_xlabel(x, fontproperties=SB, fontsize=SIZE["label"], color=TXT, labelpad=pad)
    if y is not None:
        ax.set_ylabel(y, fontproperties=SB, fontsize=SIZE["label"], color=TXT, labelpad=pad)


def panel(ax, letter, text, x=-0.02, y=1.10) -> None:
    """A panel title, "(a) what it shows", left-aligned above the axes."""
    ax.text(x, y, f"({letter}) {text}", transform=ax.transAxes, fontproperties=SB,
            fontsize=SIZE["head"], color=TXT, ha="left", va="bottom")


def note(ax, x, y, s, color=TXT_MID, ha="left", va="center", size=None, fp=None, transform=None, **kw):
    return ax.text(x, y, s, fontproperties=fp or R, fontsize=size or SIZE["note"], color=color, ha=ha,
                   va=va, transform=transform or ax.transData, **kw)


def patch(colour, hatch="", label=None, ours=False) -> Patch:
    """A legend handle drawn exactly like the bars: fill, hatch and dark edge."""
    return Patch(facecolor=colour, edgecolor="#000000" if ours else EDGE, hatch=hatch,
                 lw=0.9 if ours else 0.45, alpha=ALPHA, label=label)


def line(colour, label, ls="-", marker=None) -> Line2D:
    return Line2D([], [], color=colour, ls=ls, lw=1.1, marker=marker, ms=3.0, mec=EDGE, mew=0.35, label=label)


def framed_legend(owner, handles, size=None, **kw):
    """A white, rounded frame with a light border, labels in mid ink."""
    prop = fm.FontProperties(fname=FD + "OnestRegular-400.ttf", size=size or SIZE["legend"])
    opts = dict(frameon=True, fancybox=True, framealpha=0.98, edgecolor=FRAME, facecolor="white",
                borderpad=0.4, labelspacing=0.28, handlelength=1.4, handleheight=0.75,
                handletextpad=0.4, columnspacing=0.9, borderaxespad=0.3)
    opts.update(kw)
    leg = owner.legend(handles=handles, prop=prop, **opts)
    leg.get_frame().set_linewidth(0.5)
    for t in leg.get_texts():
        t.set_color(TXT_MID)
    return leg


def bar(ax, x, h, w, colour, hatch="", bottom=0, horizontal=False, ours=False, **kw):
    f = ax.barh if horizontal else ax.bar
    args = dict(height=w, left=bottom) if horizontal else dict(width=w, bottom=bottom)
    return f(x, h, color=colour, hatch=hatch, edgecolor="#000000" if ours else EDGE,
             lw=0.9 if ours else 0.4, alpha=ALPHA, zorder=3, **args, **kw)


def cdf(ax, xs, colour, ls="-", lw=1.1, label=None, **kw):
    import numpy as np
    xs = np.sort(np.asarray(list(xs), float))
    ys = np.arange(1, len(xs) + 1) / len(xs)
    return ax.step(xs, ys, where="post", color=colour, ls=ls, lw=lw, label=label, zorder=4, **kw)


def plain_log_ticks(ax, axis="x", candidates=(1, 10), fmt=None):
    """Plain numbers (1,000 not 10^3) on a log axis at the given mantissas, inside the limits."""
    import numpy as np
    from matplotlib.ticker import FixedLocator, FuncFormatter, NullLocator
    lo, hi = (ax.get_xlim() if axis == "x" else ax.get_ylim())
    ticks = [m * 10 ** e for e in range(int(np.floor(np.log10(max(lo, 1e-12)))) - 1, int(np.ceil(np.log10(hi))) + 1)
             for m in candidates if lo <= m * 10 ** e <= hi * 1.0001]
    f = fmt or (lambda v, _: f"{v:,.0f}" if v >= 1 else f"{v:g}")
    a = ax.xaxis if axis == "x" else ax.yaxis
    a.set_major_locator(FixedLocator(ticks)); a.set_major_formatter(FuncFormatter(f)); a.set_minor_locator(NullLocator())


def seconds_fmt(v, _=None):
    """Durations on a log axis: 0.1 ms, 1 ms, 10 ms, 0.1 s, 1 s, 10 s, 100 s (Onest has no µ)."""
    if v < 0.1:
        return f"{v * 1e3:g} ms"
    return f"{v:g} s"


def save(fig, path) -> None:
    fig.savefig(path, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)


# ====================================================================== diagrams
DG = {"ink": "#111827", "text": "#1F2937", "sub": "#374151", "line": "#475569", "rule": "#CBD5E1"}
DG_BLUE = ("#1D4ED8", "#DBEAFE", "#1E3A8A")          # stroke, light fill, text
DG_RED = ("#DC2626", "#FEE2E2", "#991B1B")
DG_GREEN = ("#16A34A", "#DCFCE7", "#166534")
DG_ORANGE = ("#EA580C", "#FFEDD5", "#9A3412")
DG_PURPLE = ("#7C3AED", "#EDE9FE", "#5B21B6")
DG_BROWN = ("#8D6E63", "#EFEBE9", "#4E342E")
DG_TEAL = ("#0F7B6C", "#D5F0EC", "#0B5A4F")
DG_GRAY = ("#475569", "#F1F5F9", "#1F2937")
DG_SIZE = {"title": 7.4, "label": 6.6, "small": 5.8, "tiny": 5.2}
