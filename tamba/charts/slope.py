"""Slope chart: how each item changed between two moments, one line per item."""
from __future__ import annotations

import numpy as np

from .. import color as C
from ..anim import Par, From, Draw
from ..node import Group, DOWN
from ..shapes import Line, Circle
from ..text import Text
from .line import spread, _fmt_fn


class SlopeChart(Group):
    """SlopeChart({"Coal": (9400, 10430), "Solar": (250, 1630), ...}, left="2015", right="2023", width=900, height=620)

    Each item: (before, after). Labels sit directly at both ends (name + value left, value right) and are nudged
    apart when they would touch.  zero=True starts the scale at 0 (default: fit to the data).
    colors: one accent for all (default) | "series" | list | {name: colour}.  fmt: value format.  change=True adds "+12%" to right labels.
    .lines .left_dots .right_dots .left_labels .right_labels
    highlight("Solar") keeps it in colour and greys the rest;  unhighlight().
    Default enter(): the two columns, then every line draws left to right and its end value appears.
    """

    def __init__(self, data, left="Before", right="After", width=900.0, height=620.0, colors=None, fmt=None,
                 zero=False, size=28.0, change=False, stroke_width=4.0, **kw):
        super().__init__()
        self.names = [str(k) for k in data]
        a = np.array([float(v[0]) for v in data.values()])
        b = np.array([float(v[1]) for v in data.values()])
        self.a, self.b = a, b
        lo = 0.0 if zero else float(min(a.min(), b.min()))
        hi = float(max(a.max(), b.max()))
        span = hi - lo or 1.0
        W, H = float(width), float(height)
        self.w, self.h = W, H
        yv = lambda v: -H / 2 + (v - lo) / span * H
        n = len(self.names)
        base = [C.ACCENT] * n if colors in (None, "accent") else C.series(n)
        if isinstance(colors, dict):
            cols = [colors.get(nm, base[i]) for i, nm in enumerate(self.names)]
        elif colors and colors != "series":
            cols = [colors[i % len(colors)] for i in range(n)]
        else:
            cols = base
        self.colors = cols
        f = _fmt_fn(fmt)
        xl, xr = -W / 2, W / 2
        self.axes = Group(Line((xl, -H / 2 - 20), (xl, H / 2 + 20), stroke=C.GRID, stroke_width=2),
                          Line((xr, -H / 2 - 20), (xr, H / 2 + 20), stroke=C.GRID, stroke_width=2))
        self.heads = Group(Text(str(left), size=size * 1.05, weight=600, color=C.MUTED, tabular=True)
                           .move_to(xl, H / 2 + 44, anchor=DOWN),
                           Text(str(right), size=size * 1.05, weight=600, color=C.MUTED, tabular=True)
                           .move_to(xr, H / 2 + 44, anchor=DOWN))
        self.add(self.axes, self.heads)
        self.lines, self.left_dots, self.right_dots, self.left_labels, self.right_labels = [], [], [], [], []
        ya, yb = [yv(v) for v in a], [yv(v) for v in b]
        la = spread(ya, size * 1.25)
        lb = spread(yb, size * 1.25)
        body = Group()
        for i, nm in enumerate(self.names):
            col = cols[i]
            ln = Line((xl, ya[i]), (xr, yb[i]), stroke=col, stroke_width=stroke_width)
            d0 = Circle(stroke_width * 1.7, fill=col, stroke=C.BG, stroke_width=3.5)
            d0.x, d0.y = xl, ya[i]
            d1 = Circle(stroke_width * 1.7, fill=col, stroke=C.BG, stroke_width=3.5)
            d1.x, d1.y = xr, yb[i]
            t0 = Text("", size=size, color=C.SOFT, anchor="right", tabular=True,
                      spans=[(nm, {}), ("  ", {}), (f(a[i]), {"color": C.to_hex(C.FG), "bold": True})])
            t0.x, t0.y = xl - 26, la[i]
            sp = [(f(b[i]), {"bold": True})]
            if change and a[i]:
                pct = (b[i] / a[i] - 1) * 100
                sp += [("  ", {}), (f"{pct:+.0f}%", {"color": C.to_hex(C.MUTED)})]
            sp += [("  ", {}), (nm, {"color": C.to_hex(C.SOFT)})]
            t1 = Text("", size=size, color=C.FG, anchor="left", tabular=True, spans=sp)
            t1.x, t1.y = xr + 26, lb[i]
            body.add(ln)
            self.lines.append(ln)
            self.left_dots.append(d0)
            self.right_dots.append(d1)
            self.left_labels.append(t0)
            self.right_labels.append(t1)
        body.add(*self.left_dots, *self.right_dots, *self.left_labels, *self.right_labels)
        self.body = body
        self.add(body)
        b_ = self._local_bounds()
        off = b_.centerX()
        for c in self.children:
            c.x -= off
        if kw:
            self.set(**kw)

    def index(self, key):
        return key if isinstance(key, int) else self.names.index(str(key))

    def _parts(self, i):
        return (self.lines[i], self.left_dots[i], self.right_dots[i], self.left_labels[i], self.right_labels[i])

    def _enter(self, dur=None, lag=None, ease=None):
        n = len(self.names)
        d = dur or 1.1
        lg = lag if lag is not None else min(0.18, 1.2 / max(n, 1))
        an = [From(self.axes, opacity=0, dur=0.6), Par(*[From(h, opacity=0, dy=-10, dur=0.5) for h in self.heads],
                                                         delay=0.1)]
        order = sorted(range(n), key=lambda i: -self.a[i])
        for k, i in enumerate(order):
            t0 = 0.3 + k * lg
            an += [From(self.left_dots[i], opacity=0, scale=0.2, dur=0.4, delay=t0, ease="out_back"),
                   From(self.left_labels[i], opacity=0, dx=14, dur=0.45, delay=t0),
                   Draw(self.lines[i], dur=d, delay=t0 + 0.2, ease="in_out_cubic"),
                   From(self.right_dots[i], opacity=0, scale=0.2, dur=0.4, delay=t0 + 0.2 + d - 0.1, ease="out_back"),
                   From(self.right_labels[i], opacity=0, dx=-14, dur=0.45, delay=t0 + 0.2 + d)]
        p = Par(*an)
        p._adds = (self,)
        return p

    def highlight(self, *keys, color=None, dur=0.6):
        """Keep some items in colour (color= recolours them, e.g. ACCENT2); grey the rest."""
        idx = {self.index(k) for k in keys}
        an = []
        for i in range(len(self.names)):
            on = i in idx
            ln, d0, d1, t0, t1 = self._parts(i)
            grey = C.LINE
            c = (color or self.colors[i]) if on else grey
            an += [ln.to(stroke=c, dur=dur), d0.to(fill=c, dur=dur), d1.to(fill=c, dur=dur),
                   t0.to(opacity=1.0 if on else 0.32, dur=dur), t1.to(opacity=1.0 if on else 0.32, dur=dur)]
            if on:
                for node in (ln, d0, d1, t0, t1):
                    node.z = 1
        p = Par(*an)
        p._desc = "slope.highlight(" + ", ".join(str(k) for k in keys) + ")"
        return p

    def unhighlight(self, dur=0.6):
        an = []
        for i in range(len(self.names)):
            ln, d0, d1, t0, t1 = self._parts(i)
            an += [ln.to(stroke=self.colors[i], dur=dur), d0.to(fill=self.colors[i], dur=dur),
                   d1.to(fill=self.colors[i], dur=dur), t0.to(opacity=1.0, dur=dur), t1.to(opacity=1.0, dur=dur)]
        return Par(*an)
