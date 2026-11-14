"""Bar charts (vertical columns or horizontal ranked bars), animatable between value sets."""
from __future__ import annotations

import numpy as np
import skia

from .. import color as C
from .. import easing as E
from ..anim import Anim, Par, From
from ..node import Group, UP, DOWN, LEFT, RIGHT
from ..shapes import Shape, Bar, Line
from ..text import Text, Counter
from .axes import nice_range, tick_text, _ticks


def _lit(col, angle):
    """Bar fill: dim at the base, full colour at the tip — reads as a lit column rather than a flat block."""
    return C.gradient(C.mix(col, C.BG, 0.72), col, angle=angle, stops=[0.0, 0.92])


class _BarsTo(Anim):
    """Tween every bar (height, counter, label position, rank) to new values, staggered."""

    default_ease = "out_cubic"

    def __init__(self, chart, targets, dur=1.0, ease=None, delay=0.0, lag=0.0, from_zero=False):
        n = len(targets)
        super().__init__(dur + lag * max(0, n - 1), None, delay)
        self.chart, self.targets, self.one, self.lag, self.from_zero = chart, list(targets), dur, lag, from_zero
        self.ease_one = ease

    def _prepare(self, scene):
        if self.from_zero:
            c = self.chart
            for i in range(len(c.vals)):
                c._apply(i, 0.0)

    def begin(self):
        c = self.chart
        self.start = list(c.vals)
        self.ef = E.get(self.ease_one or "out_cubic")
        self._ef = E.linear
        if c.horizontal and c.sort:
            order = sorted(range(len(self.targets)), key=lambda i: -self.targets[i])
            self.y0 = [r.y for r in c.rows]
            self.y1 = [0.0] * len(order)
            for rank, i in enumerate(order):
                self.y1[i] = c._row_y(rank)

    def update(self, a):
        c = self.chart
        t = a * self.dur
        for i, (s, e) in enumerate(zip(self.start, self.targets)):
            u = self.ef(max(0.0, min(1.0, (t - i * self.lag) / max(self.one, 1e-9))))
            c._apply(i, s + (e - s) * u)
        if c.horizontal and c.sort:
            u = E.in_out_cubic(max(0.0, min(1.0, a)))
            for r, y0, y1 in zip(c.rows, self.y0, self.y1):
                r.y = y0 + (y1 - y0) * u


class BarChart(Group):
    """BarChart({"A": 12, "B": 30, ...}, width=1100, height=560, horizontal=False)

    color: one colour for all bars (default) or colors=[...] / {"A": RED}.   fmt: value label format.
    horizontal=True gives ranked rows; sort=True keeps them ordered when values change (bar race).
    .bars .values .labels .rows;  highlight("B")  unhighlight()  set_values({...} or [...], dur=1)
    Default enter(): grid fades, bars grow from zero with counting labels.
    """

    def __init__(self, data, width=1100.0, height=560.0, horizontal=False, color=None, colors=None,
                 fmt="{:,.0f}", vmax=None, grid=True, ratio=0.4, max_bar=72.0, sort=False, size=28.0,
                 show_values=True, r=None, **kw):
        super().__init__()
        items = list(data.items()) if isinstance(data, dict) else list(data)
        self.names = [str(k) for k, _ in items]
        self.target = [float(v) for _, v in items]
        self.vals = list(self.target)
        self.w, self.h, self.horizontal, self.sort, self.fmt = float(width), float(height), horizontal, sort, fmt
        n = len(items)
        lo, hi, st = nice_range(0, vmax if vmax is not None else max(self.target) * 1.02, 4 if horizontal else 5)
        self.vmax, self.step = hi, st
        base = color or C.ACCENT
        if isinstance(colors, dict):
            cols = [colors.get(k, base) for k in self.names]
        elif colors == "series":
            cols = C.series(n)
        elif colors:
            cols = [colors[i % len(colors)] for i in range(n)]
        else:
            cols = [base] * n
        self.colors = cols
        self.fills = [_lit(c, 0 if horizontal else 90) for c in cols]
        W, H = self.w, self.h
        self.chrome = Group()
        gp = skia.Path()
        self.tick_labels = Group()
        ticks = _ticks(0, hi, st)
        self.bars, self.values, self.labels, self.rows = [], [], [], []
        if not horizontal:
            slot = W / n
            bw = min(slot * ratio, max_bar)
            for v in ticks:
                y = -H / 2 + v / hi * H
                if v > 0 and grid:
                    gp.moveTo(-W / 2, -y)
                    gp.lineTo(W / 2, -y)
                if grid:
                    self.tick_labels.add(Text(tick_text(v, st), size=size * 0.82, color=C.MUTED, tabular=True)
                                         .move_to(-W / 2 - 18, y, anchor=RIGHT))
            self.base = Line((-W / 2, -H / 2), (W / 2, -H / 2), stroke=C.LINE, stroke_width=2.5)
            for i, (name, v) in enumerate(zip(self.names, self.target)):
                x = -W / 2 + slot * (i + 0.5)
                bar = Bar(bw, 0.001, r if r is not None else min(5.0, bw / 6), grow="up", fill=_lit(cols[i], 90))
                bar.x, bar.y = x, -H / 2
                lab = Text(name, size=size, color=C.SOFT, max_width=slot - 12, line_height=1.15)
                lab.move_to(x, -H / 2 - 24, anchor=UP)
                val = Counter(v, fmt, size=size, weight=600, color=C.FG)
                val.x = x
                val.visible = show_values
                row = Group(bar, val, lab)
                self.bars.append(bar)
                self.values.append(val)
                self.labels.append(lab)
                self.rows.append(row)
        else:
            slot = H / n
            bw = min(slot * ratio, max_bar * 0.6)
            self._slot = slot
            for v in ticks:
                x = -W / 2 + v / hi * W
                if v > 0 and grid:
                    gp.moveTo(x, -H / 2)
                    gp.lineTo(x, H / 2)
                if grid:
                    self.tick_labels.add(Text(tick_text(v, st), size=size * 0.82, color=C.MUTED, tabular=True)
                                         .move_to(x, -H / 2 - 18, anchor=UP))
            self.base = Line((-W / 2, -H / 2), (-W / 2, H / 2), stroke=C.LINE, stroke_width=2.5)
            order = sorted(range(n), key=lambda i: -self.target[i]) if sort else list(range(n))
            rank = {i: k for k, i in enumerate(order)}
            for i, (name, v) in enumerate(zip(self.names, self.target)):
                bar = Bar(0.001, bw, r if r is not None else min(5.0, bw / 5), grow="right", fill=_lit(cols[i], 0))
                bar.x = -W / 2
                lab = Text(name, size=size, color=C.SOFT, anchor="right")
                lab.x = -W / 2 - 20
                val = Counter(v, fmt, size=size, weight=600, color=C.FG, anchor="left")
                val.visible = show_values
                row = Group(bar, val, lab)
                row.y = self._row_y(rank[i])
                self.bars.append(bar)
                self.values.append(val)
                self.labels.append(lab)
                self.rows.append(row)
        self.grid = Shape(gp, stroke=C.GRID, stroke_width=1.5)
        self.chrome.add(self.grid, self.tick_labels)
        self.body = Group(*self.rows)
        self.add(self.chrome, self.body, self.base)
        for i, v in enumerate(self.target):
            self._apply(i, v)
        if kw:
            self.set(**kw)

    def _row_y(self, rank):
        return self.h / 2 - self._slot * (rank + 0.5)

    def _apply(self, i, v):
        self.vals[i] = v
        bar, val = self.bars[i], self.values[i]
        if self.horizontal:
            L = max(0.001, v / self.vmax * self.w)
            bar.w = L
            val.x = -self.w / 2 + L + 16
        else:
            L = max(0.001, v / self.vmax * self.h)
            bar.h = L
            val.y = -self.h / 2 + L + 14 + val._cap / 2
        val.value = v

    def index(self, key):
        return key if isinstance(key, int) else self.names.index(str(key))

    # ---------------------------------------------------------------- animations
    def _enter(self, dur=None, lag=None, ease=None):
        n = len(self.bars)
        lg = lag if lag is not None else min(0.09, 0.8 / max(n, 1))
        an = [From(self.grid, opacity=0, dur=0.7, ease="out_cubic"),
              From(self.base, opacity=0, dur=0.5),
              Par(*[From(t, opacity=0, dur=0.4) for t in self.tick_labels.children], lag=0.04),
              Par(*[From(l, opacity=0, dy=-14 if not self.horizontal else 0, dx=-14 if self.horizontal else 0,
                         dur=0.5) for l in self.labels], lag=lg, delay=0.15),
              Par(*[From(v, opacity=0, dur=0.4) for v in self.values if v.visible], lag=lg, delay=0.35),
              _BarsTo(self, self.target, dur or 1.0, ease or "out_quart", delay=0.25, lag=lg, from_zero=True)]
        p = Par(*an)
        p._adds = (self,)
        return p

    def set_values(self, data, dur=1.0, ease=None, lag=0.0):
        """Animate to new values (dict by label, or list in the original order)."""
        if isinstance(data, dict):
            tg = [float(data.get(k, self.target[i])) for i, k in enumerate(self.names)]
        else:
            tg = [float(v) for v in data]
        self.target = tg
        an = _BarsTo(self, tg, dur, ease or "in_out_cubic", lag=lag)
        an._desc = 'bars.set_values()'
        return an

    def highlight(self, *keys, color=None, dim=0.28, dur=0.5):
        """Emphasise some bars and dim the rest. color recolours the highlighted ones."""
        idx = {self.index(k) for k in keys}
        an = []
        for i, row in enumerate(self.rows):
            an.append(row.to(opacity=1.0 if i in idx else dim, dur=dur))
            if i in idx and color is not None:
                an.append(self.bars[i].to(fill=_lit(color, 0 if self.horizontal else 90), dur=dur))
        par = Par(*an)
        par._desc = 'bars.highlight(' + ', '.join(str(k) for k in keys) + ')'
        return par

    def unhighlight(self, dur=0.5):
        return Par(*[r.to(opacity=1.0, dur=dur) for r in self.rows],
                   *[b.to(fill=c, dur=dur) for b, c in zip(self.bars, self.fills)])
