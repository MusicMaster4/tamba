"""Pie / donut chart with sweep-in entrance and slice highlighting."""
from __future__ import annotations

import math

import numpy as np

from .. import color as C
from ..anim import Anim, Par, From, Call
from ..node import Group, LEFT, RIGHT, DOWN, CENTER
from ..shapes import Sector, Circle
from ..text import Text, Counter, Caption


class _Sweep(Anim):
    default_ease = "in_out_cubic"

    def __init__(self, pie, dur=1.4, ease=None, delay=0.0):
        super().__init__(dur, ease, delay)
        self.pie = pie

    def _prepare(self, scene):
        self.update(0.0)

    def update(self, a):
        A = 360.0 * a
        for s, (c0, c1) in zip(self.pie.slices, self.pie.spans):
            hi = min(c1, A)
            s.start, s.end = (90 - hi, 90 - c0) if hi > c0 else (90 - c0, 90 - c0)


class PieChart(Group):
    """PieChart({"A": 40, "B": 35, "C": 25}, radius=280, inner=0.0)      inner=0.6 -> donut

    labels: "legend" (right side, default) | "outside" | None.     fmt formats the share: "{:.0f}%".
    .slices  .legend  .hub (donut centre: .center_value Counter + .center_label)
    highlight("B")  -> pulls the slice out, dims the rest, shows its value in the donut centre.   reset()
    Default enter(): slices sweep in clockwise from 12 o'clock, legend rows follow.
    """

    def __init__(self, data, radius=280.0, inner=0.0, colors=None, gap=6.0, labels="legend", fmt="{:.0f}%",
                 size=30.0, center=None, **kw):
        super().__init__()
        items = list(data.items()) if isinstance(data, dict) else list(data)
        self.names = [str(k) for k, _ in items]
        self.vals = [float(v) for _, v in items]
        self.total = sum(self.vals) or 1.0
        self.shares = [v / self.total * 100 for v in self.vals]
        self.radius, self.fmt = float(radius), fmt
        cols = list(colors) if colors else C.series(len(items))
        self.colors = [cols[i % len(cols)] for i in range(len(items))]
        ri = radius * inner if inner <= 1 else inner
        self.slices, self.spans, self.mids = [], [], []
        cum = 0.0
        self.disc = Group()
        for v, col in zip(self.vals, self.colors):
            c0 = cum / self.total * 360
            cum += v
            c1 = cum / self.total * 360
            s = Sector(radius, 90 - c1, 90 - c0, inner=ri, gap=gap, fill=col)
            s.round = min(8.0, radius * 0.02) if (c1 - c0) > 6 else 0.0
            self.slices.append(s)
            self.spans.append((c0, c1))
            self.mids.append(math.radians(90 - (c0 + c1) / 2))
            self.disc.add(s)
        self.add(self.disc)
        self.hub = None
        if ri > 0:
            self._center_default = center or ("Total", self.total, "{:,.0f}")
            lab, val, f = self._center_default
            self.center_value = Counter(val, f, size=ri * 0.46, weight=600)
            self.center_label = Caption(lab, size=max(20, ri * 0.15))
            self.center_value.y = ri * 0.06
            self.center_label.y = -ri * 0.36
            self.hub = Group(self.center_value, self.center_label)
            self.add(self.hub)
        self.legend = None
        self.rows = []
        if labels == "legend":
            self.legend = Group()
            for name, sh, col in zip(self.names, self.shares, self.colors):
                dot = Circle(size * 0.3, fill=col)
                t = Text(name, size=size, color=C.SOFT, weight=450, anchor="left")
                t.x = size * 0.9
                pct = Text(fmt.format(sh), size=size, color=C.FG, weight=600, tabular=True, anchor="right")
                row = Group(dot, t, pct)
                row._pct = pct
                self.rows.append(row)
                self.legend.add(row)
            wmax = max(r.children[1].bbox.width for r in self.rows)
            pmax = max(r._pct.bbox.width for r in self.rows)
            for k, row in enumerate(self.rows):
                row._pct.x = size * 0.9 + wmax + size * 1.3 + pmax
                row.y = -k * size * 1.75
            self.legend.move_to(radius + size * 3.0 + self.legend.bbox.width / 2, 0)
            self.add(self.legend)
        elif labels == "outside":
            self.legend = Group()
            for name, sh, a in zip(self.names, self.shares, self.mids):
                right = math.cos(a) >= 0
                t = Text(f"{name}  **{fmt.format(sh)}**", size=size, color=C.SOFT, anchor="left" if right else "right")
                t.x = math.cos(a) * (radius + 38)
                t.y = math.sin(a) * (radius + 38)
                self.rows.append(t)
                self.legend.add(t)
            self.add(self.legend)
        if self.legend is not None and labels == "legend":
            # keep the pie + legend block centred on the node origin
            b = self._local_bounds()
            off = b.centerX()
            for c in self.children:
                c.x -= off
        if kw:
            self.set(**kw)

    def index(self, key):
        return key if isinstance(key, int) else self.names.index(str(key))

    def _enter(self, dur=None, lag=None, ease=None):
        an = [_Sweep(self, dur or 1.4, ease)]
        if self.hub is not None:
            an.append(From(self.hub, opacity=0, scale=0.85, dur=0.7, delay=0.5))
        if self.rows:
            an.append(Par(*[From(r, opacity=0, dx=-22, dur=0.55) for r in self.rows], lag=0.09, delay=0.35))
        p = Par(*an)
        p._adds = (self,)
        return p

    def _set_center(self, label, fmt):
        self.center_label.text = label
        self.center_value.fmt = fmt

    def highlight(self, key, pull=26.0, dim=0.25, dur=0.6, scale=1.04):
        """Pull one slice out and dim the others."""
        k = self.index(key)
        an = []
        for i, s in enumerate(self.slices):
            if i == k:
                an.append(s.to(x=math.cos(self.mids[i]) * pull, y=math.sin(self.mids[i]) * pull, scale=scale,
                               opacity=1.0, dur=dur, ease="out_cubic"))
            else:
                an.append(s.to(x=0.0, y=0.0, scale=1.0, opacity=dim, dur=dur, ease="out_cubic"))
        for i, r in enumerate(self.rows):
            an.append(r.to(opacity=1.0 if i == k else 0.35, dur=dur))
        if self.hub is not None:
            an.append(Call(lambda: self._set_center(self.names[k], self.fmt)))
            an.append(self.center_value.to(value=self.shares[k], dur=dur, ease="out_cubic"))
            an.append(self.hub.pulse(1.06, dur=dur))
        par = Par(*an)
        par._desc = f'pie.highlight({self.names[k]})'
        return par

    def reset(self, dur=0.6):
        an = [s.to(x=0.0, y=0.0, scale=1.0, opacity=1.0, dur=dur) for s in self.slices]
        an += [r.to(opacity=1.0, dur=dur) for r in self.rows]
        if self.hub is not None:
            lab, val, f = self._center_default
            an.append(Call(lambda: self._set_center(lab, f)))
            an.append(self.center_value.to(value=val, dur=dur))
        par = Par(*an)
        par._desc = 'pie.reset()'
        return par
