"""Waffle / dot-matrix chart: shares as countable units ("1 square = 1%", "1 dot = 1 million people")."""
from __future__ import annotations

import math

import numpy as np

from .. import color as C
from ..anim import Par, From
from ..node import Group, LEFT, RIGHT, UP, DOWN
from ..shapes import Rect, Circle
from ..text import Text


def _largest_remainder(vals, total):
    raw = np.asarray(vals, dtype=float)
    s = raw.sum()
    if s <= 0:
        return [0] * len(raw)
    q = raw / s * total
    base = np.floor(q).astype(int)
    rest = int(total - base.sum())
    for i in np.argsort(-(q - base))[:rest]:
        base[i] += 1
    return base.tolist()


class Waffle(Group):
    """Waffle({"Coal": 35.4, "Gas": 22.5, ...}, cols=10, rows=10, cell=44, gap=9, shape="square")

    The values are shared out over cols x rows units (largest-remainder rounding); categories fill column by column
    so each one is a solid block. total=100 with fewer values -> the rest are empty track cells (e.g. {"Low-carbon": 39}).
    whole=True: values are already unit counts (1 unit each), no rescaling.
    shape: "square" | "dot".   unit: small note under the grid, e.g. "1 square = 1% of electricity".
    labels: "legend" (rows at the right: swatch, name, value) | None.   fmt: legend value format ("{:.0f}%").
    .cells (all)  .groups[i] (cells of category i)  .rows (legend rows)
    highlight("Coal") fades the other units;  unhighlight().
    Default enter(): the units fill in, category by category; legend rows arrive with their colour.
    """

    def __init__(self, data, cols=10, rows=10, cell=44.0, gap=9.0, shape="square", colors=None, total=None,
                 whole=False, unit=None, labels="legend", fmt="{:.0f}%", size=30.0, order="columns", **kw):
        super().__init__()
        items = list(data.items()) if isinstance(data, dict) else list(data)
        self.names = [str(k) for k, _ in items]
        vals = [float(v) for _, v in items]
        cap = cols * rows
        if whole:
            counts = [int(round(v)) for v in vals]
        elif total is not None:
            counts = _largest_remainder(vals + [max(0.0, total - sum(vals))], cap)[:-1]
        else:
            counts = _largest_remainder(vals, cap)
        self.counts = counts
        base = C.series(len(items))
        if isinstance(colors, dict):
            cols_ = [colors.get(n, base[i]) for i, n in enumerate(self.names)]
        elif colors:
            cols_ = [colors[i % len(colors)] for i in range(len(items))]
        else:
            cols_ = base
        self.colors = cols_
        step = cell + gap
        Wg, Hg = cols * step - gap, rows * step - gap
        self.grid_w, self.grid_h = Wg, Hg
        self.cells, self.groups = [], [[] for _ in items]
        owner = []
        for i, c in enumerate(counts):
            owner += [i] * c
        grid = Group()
        for u in range(cap):
            if order == "columns":
                cx, cy = u // rows, u % rows
            else:
                cx, cy = u % cols, u // cols
            x = -Wg / 2 + cell / 2 + cx * step
            y = Hg / 2 - cell / 2 - cy * step
            k = owner[u] if u < len(owner) else None
            col = self.colors[k] if k is not None else C.SURFACE2
            if shape == "dot":
                s = Circle(cell / 2, fill=col)
            else:
                s = Rect(cell, cell, cell * 0.16, fill=col)
            s.x, s.y = x, y
            s._k = k
            grid.add(s)
            self.cells.append(s)
            if k is not None:
                self.groups[k].append(s)
        self.grid = grid
        self.add(grid)
        self.note = None
        if unit:
            self.note = Text(unit, size=size * 0.74, color=C.MUTED).move_to(-Wg / 2, -Hg / 2 - size * 1.1,
                                                                             anchor=(-1, 0))
            self.add(self.note)
        self.rows = []
        self.legend = None
        if labels == "legend":
            self.legend = Group()
            for name, v, col in zip(self.names, vals, self.colors):
                sw = Rect(size * 0.62, size * 0.62, size * 0.12, fill=col) if shape != "dot" else \
                    Circle(size * 0.31, fill=col)
                t = Text(name, size=size, color=C.SOFT, weight=450, anchor="left")
                t.x = size * 0.9
                val = Text(fmt.format(v) if fmt else "", size=size, color=C.FG, weight=600, tabular=True,
                           anchor="right")
                row = Group(sw, t, val)
                row._val = val
                self.rows.append(row)
                self.legend.add(row)
            wmax = max(r.children[1].bbox.width for r in self.rows)
            vmax = max((r._val.bbox.width for r in self.rows), default=0)
            for k, row in enumerate(self.rows):
                row._val.x = size * 0.9 + wmax + size * 1.2 + vmax
                row.y = -k * size * 1.75
            lb = self.legend.bbox      # top-aligned with the grid: reads like an editorial key
            self.legend.move_to(Wg / 2 + size * 2.4 + lb.width / 2, Hg / 2 - lb.height / 2 - (cell - size * 0.62) / 2)
            self.add(self.legend)
            b = self._local_bounds()
            off = b.centerX()
            for c in self.children:
                c.x -= off
        if kw:
            self.set(**kw)

    def index(self, key):
        return key if isinstance(key, int) else self.names.index(str(key))

    def _enter(self, dur=None, lag=None, ease=None):
        n = len(self.cells)
        d = dur or 1.8
        per = lag if lag is not None else d / max(n, 1)
        an = []
        filled = [c for c in self.cells if c._k is not None]
        empty = [c for c in self.cells if c._k is None]
        if empty:
            an.append(Par(*[From(c, opacity=0, dur=0.5) for c in empty], lag=0.6 / max(len(empty), 1)))
        start = 0.25 if empty else 0.0
        an.append(Par(*[From(c, opacity=0, scale=0.3, dur=0.42, ease="out_back") for c in filled], lag=per,
                      delay=start))
        t = start
        for k, row in enumerate(self.rows):
            an.append(From(row, opacity=0, dx=-16, dur=0.5, delay=t))
            t += per * self.counts[k]
        if self.note is not None:
            an.append(From(self.note, opacity=0, dur=0.6, delay=start + per * len(filled)))
        p = Par(*an)
        p._adds = (self,)
        return p

    def highlight(self, *keys, dim=0.18, dur=0.5):
        """Keep some categories bright, fade the other units and legend rows."""
        idx = {self.index(k) for k in keys}
        an = [c.to(opacity=1.0 if c._k in idx else dim, dur=dur, ease="in_out_cubic") for c in self.cells
              if c._k is not None]
        an += [r.to(opacity=1.0 if i in idx else 0.35, dur=dur) for i, r in enumerate(self.rows)]
        p = Par(*an)
        p._desc = "waffle.highlight(" + ", ".join(str(k) for k in keys) + ")"
        return p

    def unhighlight(self, dur=0.5):
        return Par(*[c.to(opacity=1.0, dur=dur) for c in self.cells], *[r.to(opacity=1.0, dur=dur) for r in self.rows])
