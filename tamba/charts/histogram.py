"""Histogram where every observation is a dot that drops into its bin (or classic bars)."""
from __future__ import annotations

import builtins
import math

import numpy as np

from .. import color as C
from ..anim import Par, From, Draw
from ..node import Group, UP, DOWN
from ..shapes import Circle, Line, Bar
from ..text import Text
from .axes import nice_range, nice_step, tick_text, _ticks

_range = builtins.range


class Histogram(Group):
    """Histogram(values, bins=12, range=(lo, hi), width=1200, height=520, style="dots")

    style="dots": one dot per observation, stacked in its bin ("1 dot = 1 country") — they drop in on enter.
    style="bars": classic bars that grow.   step: bin width in data units (instead of bins).
    color: colour (default ACCENT); colors={"name": c} with labels=[...] colours individual observations.
    labels: names for the values (same order) so you can highlight("Japan").   fmt: tick format.  unit: short note.
    .dots .bars .edges   highlight(lo, hi) keeps observations in [lo, hi] (or highlight("Japan", ...) by name);
    unhighlight();  ref(value, "label") (play it).
    Default enter(): axis, then the dots fall into their bins bottom row first.
    """

    def __init__(self, values, bins=12, range=None, step=None, width=1200.0, height=520.0, style="dots",
                 color=None, colors=None, labels=None, fmt=None, unit=None, size=24.0, gap=0.16, max_dot=30.0, **kw):
        super().__init__()
        v = np.asarray(values, dtype=float)
        self.values = v
        self.names = [str(s) for s in labels] if labels is not None else None
        if range is None:
            lo, hi, st = nice_range(float(v.min()), float(v.max()), bins if step is None else 5)
            range = (lo, hi)
        lo, hi = float(range[0]), float(range[1])
        if step is not None:
            nb = max(1, int(round((hi - lo) / step)))
        else:
            nb = int(bins)
        edges = np.linspace(lo, hi, nb + 1)
        self.edges = edges
        idx = np.clip(np.searchsorted(edges, v, side="right") - 1, 0, nb - 1)
        self.bin_of = idx
        counts = np.bincount(idx, minlength=nb)
        self.counts = counts
        W, H = float(width), float(height)
        self.w, self.h, self.lo, self.hi = W, H, lo, hi
        binw = W / nb
        col = color or C.ACCENT
        self.style = style
        self.dots, self.bars = [], []
        body = Group()
        if style == "dots":
            maxc = max(1, int(counts.max()))
            inner = binw * (1 - gap * 0.5)
            cand = [(min(inner / q, H / math.ceil(maxc / q), max_dot), q) for q in _range(1, 41)]
            top_s = max(c[0] for c in cand)
            sp, per = next(c for c in cand if c[0] >= 0.6 * top_s)     # fewest columns per bin that still fills
            r = sp * 0.5 * (1 - gap)
            s = sp
            self.dot_r = r
            self._top = -H / 2 + math.ceil(maxc / per) * sp
            fill = [0] * nb
            order = np.argsort(v, kind="stable")
            self._row = []
            for j in order:
                b = idx[j]
                k = fill[b]
                fill[b] += 1
                row, colk = divmod(k, per)
                x = -W / 2 + b * binw + (binw - per * sp) / 2 + (colk + 0.5) * sp
                y = -H / 2 + (row + 0.5) * s
                cc = col
                if colors and self.names is not None:
                    cc = colors.get(self.names[j], col)
                d = Circle(r, fill=cc)
                d.x, d.y = x, y
                d._i, d._row = int(j), row
                self.dots.append(d)
                body.add(d)
            self.dots.sort(key=lambda d: d._i)
        else:
            top = max(1, int(counts.max()))
            self._top = H / 2
            for b, c in enumerate(counts):
                bar = Bar(binw * (1 - gap * 0.6), max(0.001, c / top * H), 3.0, grow="up",
                          fill=C.gradient(C.mix(col, C.BG, 0.6), col, angle=90))
                bar.x, bar.y = -W / 2 + (b + 0.5) * binw, -H / 2
                self.bars.append(bar)
                body.add(bar)
        self.body = body
        self.base = Line((-W / 2 - 10, -H / 2 - 4), (W / 2 + 10, -H / 2 - 4), stroke=C.LINE, stroke_width=2)
        tst = nice_step(hi - lo, 6)
        self.tick_labels = Group()
        for t in _ticks(math.ceil(lo / tst - 1e-9) * tst, hi, tst):
            s = (fmt(t) if callable(fmt) else fmt.format(t)) if fmt else tick_text(t, tst)
            x = -W / 2 + (t - lo) / (hi - lo) * W
            self.tick_labels.add(Text(s, size=size, color=C.MUTED, tabular=True).move_to(x, -H / 2 - 22, anchor=UP))
        self.note = None
        if unit:
            self.note = Text(unit, size=size * 0.95, color=C.MUTED).move_to(-W / 2, self._top + 26, anchor=(-1, -1))
        self.notes = Group()
        self.add(self.base, self.tick_labels, body, self.notes, *([self.note] if self.note else []))
        if kw:
            self.set(**kw)

    def x_of(self, value):
        """Local x of a data value."""
        return -self.w / 2 + (value - self.lo) / (self.hi - self.lo) * self.w

    def index(self, key):
        return key if isinstance(key, int) else self.names.index(str(key))

    def _enter(self, dur=None, lag=None, ease=None):
        an = [Draw(self.base, dur=0.6, ease="out_cubic"),
              Par(*[From(t, opacity=0, dy=-8, dur=0.4) for t in self.tick_labels.children], lag=0.03, delay=0.15)]
        if self.note is not None:
            an.append(From(self.note, opacity=0, dur=0.6, delay=0.3))
        d = dur or 2.0
        if self.dots:
            rng = np.random.default_rng(7)
            keys = [(dt._row + rng.random() * 1.6, k) for k, dt in enumerate(self.dots)]
            keys.sort()
            n = len(keys)
            fall = min(0.6, d * 0.4)
            span = max(0.0, d - fall)
            drop = min(self.h * 0.5, 220.0)
            for rank, (_, k) in enumerate(keys):
                an.append(From(self.dots[k], dy=drop, opacity=0, dur=fall, delay=0.35 + span * rank / max(n - 1, 1),
                               ease="out_cubic"))
        else:
            n = len(self.bars)
            an.append(Par(*[From(b, scale=(1.0, 0.0), opacity=0, dur=0.7, ease="out_cubic") for b in self.bars],
                          lag=min(0.06, d / max(n, 1)), delay=0.3))
        p = Par(*an)
        p._adds = (self,)
        return p

    def _keep(self, keys):
        if not any(isinstance(k, str) for k in keys):
            a, b = sorted(float(k) for k in keys[:2]) if len(keys) >= 2 else (float(keys[0]), float(keys[0]))
            return lambda j: a <= self.values[j] <= b
        idx = {self.index(k) for k in keys}
        return lambda j: j in idx

    def highlight(self, *keys, dim=0.2, dur=0.5, color=None):
        """highlight(lo, hi): observations with lo <= value <= hi stay bright; or highlight("A", "B") by label."""
        keep = self._keep(keys)
        an = []
        if self.dots:
            for d in self.dots:
                on = keep(d._i)
                an.append(d.to(opacity=1.0 if on else dim, dur=dur, ease="in_out_cubic"))
                if on and color is not None:
                    an.append(d.to(fill=color, dur=dur))
        else:
            a, b = sorted(float(k) for k in keys[:2])
            for i, bar in enumerate(self.bars):
                mid = (self.edges[i] + self.edges[i + 1]) / 2
                an.append(bar.to(opacity=1.0 if a <= mid <= b else dim, dur=dur))
        p = Par(*an)
        p._desc = "histogram.highlight()"
        return p

    def unhighlight(self, dur=0.5):
        return Par(*[d.to(opacity=1.0, dur=dur) for d in self.dots + self.bars])

    def ref(self, value, label=None, color=None):
        """Vertical reference line at a data value (median, average...). Play the result to show it."""
        from .notes import Ref
        x = self.x_of(value)
        r = Ref((x, -self.h / 2 - 4), (x, self.h / 2 + 12), label, color=color, size=22)
        self.notes.add(r)
        return r

    def annotate(self, key, text, direction=None, **kw):
        """Label + leader at one observation (by label or index). Play the result to show it."""
        from .notes import Note, auto_direction
        d = self.dots[self.index(key)]
        p = np.array([d.x, d.y])
        dr = direction if direction is not None else auto_direction(p, self.w, self.h)
        n = Note(p, text, dr, gap=self.dot_r + 4, dot=False, **kw)
        self.notes.add(n)
        return n
