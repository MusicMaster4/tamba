"""Bar charts (vertical columns or horizontal ranked bars), animatable between value sets."""
from __future__ import annotations

import math

import numpy as np
import skia

from .. import color as C
from .. import easing as E
from ..anim import Anim, Par, From
from ..node import Group, UP, DOWN, LEFT, RIGHT, frame
from ..shapes import Shape, Bar, Line
from ..text import Text, Counter
from .axes import nice_range, tick_text, _ticks


def _lit(col, angle):
    """Bar fill: dim at the base, full colour at the tip — reads as a lit column rather than a flat block."""
    return C.gradient(C.mix(col, C.BG, 0.72), col, angle=angle, stops=[0.0, 0.92])


def _clamp(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


class _BarsTo(Anim):
    """Tween every bar (length, counter, label) to new values, staggered.

    Sorted (race) charts re-rank continuously: a bar changes rows at the moment its value passes its neighbour's,
    with a quick eased slide; the climbing row passes OVER, the sinking row fades back while they cross, so two
    labels are never superimposed at equal strength.
    """

    default_ease = "out_cubic"

    def __init__(self, chart, targets, dur=1.0, ease=None, delay=0.0, lag=0.0, from_zero=False, swap=0.5):
        n = len(targets)
        super().__init__(dur + lag * max(0, n - 1), None, delay)
        self.chart, self.targets, self.one, self.lag, self.from_zero = chart, list(targets), dur, lag, from_zero
        self.ease_one = ease
        self.swap = swap

    def _prepare(self, scene):
        if self.from_zero:
            c = self.chart
            for i in range(len(c.vals)):
                c._apply(i, 0.0)

    def _val(self, i, t):
        s, e = self.start[i], self.targets[i]
        return s + (e - s) * self.ef(_clamp((t - i * self.lag) / max(self.one, 1e-9)))

    def begin(self):
        c = self.chart
        self.start = list(c.vals)
        self.ef = E.get(self.ease_one or "out_cubic")
        self._ef = E.linear
        self.events = None
        if c.horizontal and c.sort and not self.from_zero:
            n = len(self.targets)
            self.base = [r.y for r in c.rows]
            prev = list(c.rank)
            events = [[] for _ in range(n)]
            sw = min(self.swap, self.dur * 0.5)
            steps = max(30, int(self.dur * 90))
            for s in range(1, steps + 1):
                t = self.dur * s / steps
                vals = [self._val(i, t) for i in range(n)]
                order = sorted(range(n), key=lambda i: (-vals[i], prev[i]))
                for r, i in enumerate(order):
                    if r != prev[i]:
                        t0 = min(max(0.0, t - sw * 0.5), self.dur - sw)
                        events[i].append((t0, prev[i], r))
                        prev[i] = r
            self.events, self.sw, self.final = events, sw, prev

    def update(self, a):
        c = self.chart
        t = a * self.dur
        for i in range(len(self.targets)):
            c._apply(i, self._val(i, t))
        if self.events is None:
            return
        for i, row in enumerate(c.rows):
            y = self.base[i]
            up = fade = 0.0
            for t0, r0, r1 in self.events[i]:
                u = _clamp((t - t0) / self.sw)
                y += (c._row_y(r1) - c._row_y(r0)) * E.in_out_cubic(u)
                b = math.sin(math.pi * u)
                if r1 < r0:
                    up = max(up, b)
                else:
                    fade = max(fade, b)
            row.y = y
            row.z = 1 if up > 0.0 else 0
            k = 1.0 - 0.82 * fade
            c.labels[i].opacity = k
            c.values[i].opacity = k
            c.bars[i].opacity = 1.0 - 0.45 * fade

    def finish(self):
        if self.events is not None:
            c = self.chart
            c.rank = list(self.final)
            for i, row in enumerate(c.rows):
                row.y = c._row_y(c.rank[i])
                row.z = 0
                c.labels[i].opacity = c.values[i].opacity = c.bars[i].opacity = 1.0


class BarChart(Group):
    """BarChart({"A": 12, "B": 30, ...}, width=1100, height=560, horizontal=False)

    color: one colour for all bars (default) or colors=[...] / {"A": RED} / "series".   fmt: value label format.
    horizontal=True gives ranked rows; sort=True keeps them ordered when values change (bar race: bars swap rows
    the moment they pass each other).  grid: value gridlines + ticks (default: only when values are not shown).
    .bars .values .labels .rows
    highlight("B", color=)  unhighlight()  set_values({...} or [...], dur=1)
    annotate("B", "text") -> label + leader at the bar end;  ref(value, "label") -> reference line (play them).
    Default enter(): bars grow from zero with counting labels.
    """

    def __init__(self, data, width=1100.0, height=560.0, horizontal=False, color=None, colors=None,
                 fmt="{:,.0f}", vmax=None, grid=None, ratio=0.4, max_bar=72.0, sort=False, size=28.0,
                 show_values=True, r=None, **kw):
        super().__init__()
        items = list(data.items()) if isinstance(data, dict) else list(data)
        self.names = [str(k) for k, _ in items]
        self.target = [float(v) for _, v in items]
        self.vals = list(self.target)
        self.w, self.h, self.horizontal, self.sort, self.fmt = float(width), float(height), horizontal, sort, fmt
        self.size = size
        if grid is None:
            grid = not show_values
        n = len(items)
        lo, hi, st = nice_range(0, vmax if vmax is not None else max(self.target) * 1.02, 4 if horizontal else 5)
        if vmax is not None and not grid:
            hi = float(vmax)        # no ticks to align to: use the scale exactly as given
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
            self._slot = slot
            for v in ticks:
                y = -H / 2 + v / hi * H
                if v > 0 and grid:
                    gp.moveTo(-W / 2, -y)
                    gp.lineTo(W / 2, -y)
                if grid:
                    self.tick_labels.add(Text(tick_text(v, st), size=size * 0.82, color=C.MUTED, tabular=True)
                                         .move_to(-W / 2 - 18, y, anchor=RIGHT))
            self.base = Line((-W / 2, -H / 2), (W / 2, -H / 2), stroke=C.LINE, stroke_width=2.0)
            for i, (name, v) in enumerate(zip(self.names, self.target)):
                x = -W / 2 + slot * (i + 0.5)
                bar = Bar(bw, 0.001, r if r is not None else min(5.0, bw / 6), grow="up", fill=_lit(cols[i], 90))
                bar.x, bar.y = x, -H / 2
                lab = Text(name, size=size, color=C.SOFT, max_width=slot - 12, line_height=1.15)
                lab.move_to(x, -H / 2 - 22, anchor=UP)
                val = Counter(v, fmt, size=size * 0.96, weight=600, color=C.FG)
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
            self.base = Line((-W / 2, -H / 2), (-W / 2, H / 2), stroke=C.LINE, stroke_width=2.0)
            order = sorted(range(n), key=lambda i: -self.target[i]) if sort else list(range(n))
            rank = {i: k for k, i in enumerate(order)}
            self.rank = [rank[i] for i in range(n)]
            for i, (name, v) in enumerate(zip(self.names, self.target)):
                bar = Bar(0.001, bw, r if r is not None else min(5.0, bw / 5), grow="right", fill=_lit(cols[i], 0))
                bar.x = -W / 2
                lab = Text(name, size=size, color=C.SOFT, anchor="right")
                lab.x = -W / 2 - 20
                val = Counter(v, fmt, size=size * 0.96, weight=600, color=C.FG, anchor="left")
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
        self.notes = Group()
        self.add(self.chrome, self.body, self.base, self.notes)
        for i, v in enumerate(self.target):
            self._apply(i, v)
        if kw:
            self.set(**kw)

    def _row_y(self, rank):
        return self.h / 2 - self._slot * (rank + 0.5)

    def _len(self, v):
        return max(0.001, v / self.vmax * (self.w if self.horizontal else self.h))

    def _apply(self, i, v):
        self.vals[i] = v
        bar, val = self.bars[i], self.values[i]
        L = self._len(v)
        if self.horizontal:
            bar.w = L
            val.x = -self.w / 2 + L + 14
        else:
            bar.h = L
            val.y = -self.h / 2 + L + 14 + val._cap / 2
        val.value = v

    def index(self, key):
        return key if isinstance(key, int) else self.names.index(str(key))

    def tip(self, key):
        """Local point just past the end of a bar's value label (where an annotation should start)."""
        i = self.index(key)
        v = self.values[i]
        L = self._len(self.target[i])
        if self.horizontal:
            y = self._row_y(self.rank[i]) if self.sort else self.rows[i].y
            x = -self.w / 2 + L + (14 + v.bbox.width + 10 if v.visible else 8)
            return np.array([x, y])
        x = self.rows[i].x + self.bars[i].x
        top = -self.h / 2 + L + (14 + v._cap + 8 if v.visible else 6)
        return np.array([x, top])

    # ---------------------------------------------------------------- annotations (hidden until played)
    def annotate(self, key, text, direction=None, length=None, **kw):
        """Short label + leader line at the end of bar `key`. Play the result: self.play(chart.annotate("B", ".."))."""
        from .notes import Note
        p = self.tip(key)
        if direction is None and not self.horizontal and p[1] >= self.h * 0.25:
            # a tall bar: no room above, so the note leaves sideways from beside the value label (never through it)
            v, side = self.values[self.index(key)], 1.0 if p[0] < 0 else -1.0
            if v.visible:
                p = np.array([p[0] + side * (v.bbox.width / 2 + 2), p[1] - 8 - v._cap / 2])
            direction = (side, 0)
        if direction is None:
            direction = RIGHT if self.horizontal else UP
        size = kw.pop("size", self.size * 0.9)
        n = Note(p, text, direction, length=length or (40.0 if self.horizontal else 48.0), dot=False, size=size, **kw)
        self.notes.add(n)
        if self.horizontal and n.bbox.right > frame.right - 40:
            # no room beside the bar: set the words inside its bright end instead
            from .notes import Tag
            self.notes.remove(n)
            i = self.index(key)
            y = self._row_y(self.rank[i]) if self.sort else self.rows[i].y
            n = Tag((-self.w / 2 + self._len(self.target[i]) - 16, y), text, size=size * 0.92)
            self.notes.add(n)
        return n

    def ref(self, value, label=None, color=None):
        """Reference line at `value` across the bars (an average, a target). Play the result to show it."""
        from .notes import Ref
        L = -self.w / 2 + self._len(value) if self.horizontal else -self.h / 2 + self._len(value)
        if self.horizontal:
            a, b = (L, -self.h / 2), (L, self.h / 2 + 10)
        else:
            a, b = (-self.w / 2, L), (self.w / 2 + 10, L)
        r = Ref(a, b, label, color=color, size=self.size * 0.82)
        self.notes.add(r)
        return r

    # ---------------------------------------------------------------- animations
    def _enter(self, dur=None, lag=None, ease=None):
        n = len(self.bars)
        lg = lag if lag is not None else min(0.08, 0.7 / max(n, 1))
        an = [From(self.grid, opacity=0, dur=0.7, ease="out_cubic"),
              From(self.base, opacity=0, dur=0.5),
              Par(*[From(t, opacity=0, dur=0.4) for t in self.tick_labels.children], lag=0.04),
              Par(*[From(l, opacity=0, dy=-12 if not self.horizontal else 0, dx=-12 if self.horizontal else 0,
                         dur=0.5) for l in self.labels], lag=lg, delay=0.1),
              Par(*[From(v, opacity=0, dur=0.4) for v in self.values if v.visible], lag=lg, delay=0.3),
              _BarsTo(self, self.target, dur or 1.1, ease or "out_quart", delay=0.2, lag=lg, from_zero=True)]
        p = Par(*an)
        p._adds = (self,)
        return p

    def set_values(self, data, dur=1.0, ease=None, lag=0.0):
        """Animate to new values (dict by label, or list in the original order). Sorted charts re-rank."""
        if isinstance(data, dict):
            tg = [float(data.get(k, self.target[i])) for i, k in enumerate(self.names)]
        else:
            tg = [float(v) for v in data]
        self.target = tg
        an = _BarsTo(self, tg, dur, ease or "in_out_cubic", lag=lag, swap=min(0.55, max(0.3, dur * 0.22)))
        an._desc = 'bars.set_values()'
        return an

    def highlight(self, *keys, color=None, dim=0.28, dur=0.5):
        """Emphasise some bars and dim the rest. color recolours the highlighted ones."""
        idx = {self.index(k) for k in keys}
        an = []
        for i, row in enumerate(self.rows):
            an.append(row.to(opacity=1.0 if i in idx else dim, dur=dur, ease="in_out_cubic"))
            if i in idx and color is not None:
                an.append(self.bars[i].to(fill=_lit(color, 0 if self.horizontal else 90), dur=dur))
        par = Par(*an)
        par._desc = 'bars.highlight(' + ', '.join(str(k) for k in keys) + ')'
        return par

    def unhighlight(self, dur=0.5):
        return Par(*[r.to(opacity=1.0, dur=dur) for r in self.rows],
                   *[b.to(fill=c, dur=dur) for b, c in zip(self.bars, self.fills)])
