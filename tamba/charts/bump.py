"""Bump chart: a ranking over time, one S-curved line per item, rank 1 at the top."""
from __future__ import annotations

import math

import numpy as np
import skia

from .. import color as C
from ..anim import Par, From, Draw
from ..motion import Pen
from ..node import Group
from ..shapes import Circle, Line, Shape
from ..text import Text
from .line import spread


def _ranks(data, rank):
    """{name: [values]} -> rank matrix (items x steps); rank=True ranks values per column (largest = 1, ties stable)."""
    v = np.array([[float(x) for x in row] for row in data.values()])
    if not rank:
        return v
    r = np.zeros_like(v)
    for j in range(v.shape[1]):
        order = sorted(range(v.shape[0]), key=lambda i: -v[i, j])     # sorted() is stable: ties keep data order
        for k, i in enumerate(order):
            r[i, j] = k + 1
    return r


class BumpChart(Group):
    """BumpChart({"Python": [3, 2, 1, 1], "Java": [1, 1, 2, 3], ...}, x=[2015, 2018, 2021, 2024], width=1400, height=640)

    Each item: its rank at every x (1 = top), or raw values with rank=True (ranked per column, largest first, ties in
    data order). One smooth S-curved line per item with a dot at every step; names label the right end directly
    (left="names" also labels the start, "ranks" puts rank numbers there, None nothing). x labels run along the
    bottom; hairline guides only. width / height: the whole chart, labels included.
    colors: list or {name: colour} (default: the palette).  stroke_width, size (label size), dot (radius).
    .names .ranks .lines .dots (lists per item) .end_labels .start_labels .xs
    highlight("A", "B") lifts lines (colour, thicker) and greys the rest;  reset();  annotate(x, "note", series="A").
    point(x, series) is the scene point of an item at x (label or index).
    Default enter(): guides and years, then each line draws left to right behind a pen head, starts staggered.
    """

    def __init__(self, data, x=None, width=1400.0, height=640.0, rank=False, colors=None, left="names", size=26.0,
                 stroke_width=4.0, dot=None, **kw):
        super().__init__()
        self.names = [str(k) for k in data]
        R = _ranks(data, rank)
        self.ranks = R
        n, m = R.shape
        if x is None:
            x = list(range(1, m + 1))
        self.x_labels = [str(v) for v in x][:m]
        W, H = float(width), float(height)
        self.w, self.h, self.size, self.sw = W, H, size, stroke_width
        base = C.series(n)
        if isinstance(colors, dict):
            cols = [colors.get(nm, base[i]) for i, nm in enumerate(self.names)]
        elif colors:
            cols = [colors[i % len(colors)] for i in range(n)]
        else:
            cols = base
        self.colors = cols
        top = int(R.max())
        ph = H - size * 2.6                   # plot height; the x labels sit below it
        rh = ph / max(top - 1, 1)
        yt = H / 2
        self._yr = lambda r: yt - (r - 1) * rh
        pad = size * 0.8
        self.end_labels, self.start_labels = [], []
        for i, nm in enumerate(self.names):
            t = Text(nm, size=size, color=C.lighten(cols[i], 0.1), weight=550, anchor="left", markup=False)
            self.end_labels.append(t)
        rw = max(t.width for t in self.end_labels) + pad
        if left == "names":
            self.start_labels = [Text(nm, size=size, color=C.SOFT, anchor="right", markup=False) for nm in self.names]
            if max(t.width for t in self.start_labels) + rw > W * 0.45:      # names twice leave no room: ranks
                left = "ranks"
        self.left_mode = left
        if left == "ranks":
            self.start_labels = [Text(str(r), size=size * 0.9, color=C.MUTED, anchor="right", tabular=True)
                                 for r in range(1, top + 1)]
        lw = max((t.width for t in self.start_labels), default=0.0) + pad if self.start_labels else 0.0
        xa, xb = -W / 2 + lw, W / 2 - rw
        self.xs = [xa + (xb - xa) * j / max(m - 1, 1) for j in range(m)]
        # hairline guides + x labels
        self.guides = Group(*[Line((xx, yt + size * 0.6), (xx, yt - ph - size * 0.6), stroke=C.GRID, stroke_width=1.5)
                              for xx in self.xs])
        self.ticks = Group()
        tw = max(len(v) for v in self.x_labels) * size * 0.6 + size
        every = max(1, math.ceil(tw / max((xb - xa) / max(m - 1, 1), 1.0)))
        for j, xx in enumerate(self.xs):
            if (m - 1 - j) % every == 0:       # crowded: label every k-th step, always the last one
                t = Text(self.x_labels[j], size=size * 0.92, color=C.MUTED, tabular=True)
                t.move_to(xx, -H / 2 + size * 0.5)
                self.ticks.add(t)
        self.add(self.guides, self.ticks)
        r = dot if dot is not None else stroke_width * 1.55
        self.lines, self.dots, self._seg = [], [], []
        body, marks = Group(), Group()
        for i in range(n):
            pts = [(self.xs[j], self._yr(R[i, j])) for j in range(m)]
            p = skia.Path()
            p.moveTo(pts[0][0], -pts[0][1])
            segs = [0.0]
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                dx = (x1 - x0) * 0.5
                p.cubicTo(x0 + dx, -y0, x1 - dx, -y1, x1, -y1)
                q = skia.Path()
                q.moveTo(x0, -y0)
                q.cubicTo(x0 + dx, -y0, x1 - dx, -y1, x1, -y1)
                segs.append(segs[-1] + skia.PathMeasure(q, False).getLength())
            self._seg.append([s / (segs[-1] or 1.0) for s in segs])
            ln = Shape(p, stroke=cols[i], stroke_width=stroke_width)
            body.add(ln)
            self.lines.append(ln)
            ds = []
            for (xx, yy) in pts:
                d = Circle(r, fill=cols[i], stroke=C.BG, stroke_width=3.0)
                d.x, d.y = xx, yy
                marks.add(d)
                ds.append(d)
            self.dots.append(ds)
        self.body, self.marks = body, marks
        self.add(body, marks)
        ye = spread([self._yr(R[i, -1]) for i in range(n)], size * 1.25)
        labs = Group()
        for i, t in enumerate(self.end_labels):
            t.x, t.y = xb + pad, ye[i]
            labs.add(t)
        if left == "names":
            ys = spread([self._yr(R[i, 0]) for i in range(n)], size * 1.25)
            for i, t in enumerate(self.start_labels):
                t.x, t.y = xa - pad, ys[i]
                labs.add(t)
        else:
            for k, t in enumerate(self.start_labels):
                t.x, t.y = xa - pad, self._yr(k + 1)
                labs.add(t)
        self.labels = labs
        self.over = Group()
        self.notes = Group()
        self.add(labs, self.notes, self.over)
        if kw:
            self.set(**kw)

    # ---------------------------------------------------------------- helpers
    def index(self, key):
        return key if isinstance(key, int) else self.names.index(str(key))

    def xi(self, x):
        """Column index of an x label (or the index itself)."""
        s = str(x)
        return self.x_labels.index(s) if s in self.x_labels else int(x)

    def _local(self, x, series):
        j, i = self.xi(x), self.index(series)
        return np.array([self.xs[j], self._yr(self.ranks[i, j])])

    def point(self, x, series=0):
        """Scene point of an item at x (label or index)."""
        return self.to_world(self._local(x, series))

    def annotate(self, x, text, series=0, direction=None, **kw):
        """Label + leader line pointing at an item's dot at x. Play the result to show it."""
        from .notes import Note, clear_direction
        p = self._local(x, series)
        kw.setdefault("size", self.size * 0.92)
        if direction is None:
            obs = []
            for ln in self.lines:
                pm = skia.PathMeasure(ln.path, False)
                L = pm.getLength()
                for t in np.linspace(0, L, 90):
                    q = pm.getPosTan(t)
                    if q is not None:
                        obs.append((q[0].x(), -q[0].y()))
            for t in list(self.ticks) + list(self.labels):       # words already on the chart count as marks too
                b = t.bbox
                a, c = self.to_local((b.left, b.bottom)), self.to_local((b.right, b.top))
                obs += [(u, v) for u in np.linspace(a[0], c[0], 8) for v in np.linspace(a[1], c[1], 3)]
            direction, kw["length"] = clear_direction(p, obs, self.w, self.h, text, kw)
        n = Note(p, text, direction, **kw)
        self.notes.add(n)
        return n

    # ---------------------------------------------------------------- focus
    def highlight(self, *names, dur=0.6):
        """Lift some lines (own colour, thicker, in front); the rest go grey."""
        keep = {self.index(k) for k in names}
        an = []
        for i, ln in enumerate(self.lines):
            on = i in keep
            c = self.colors[i] if on else C.LINE
            ln.z = 1 if on else 0
            an.append(ln.to(stroke=c, stroke_width=self.sw * (1.45 if on else 0.8), dur=dur, ease="in_out_cubic"))
            for d in self.dots[i]:
                d.z = 1 if on else 0
                an.append(d.to(fill=c, dur=dur))
            an.append(self.end_labels[i].to(opacity=1.0 if on else 0.3, dur=dur))
            if self.left_mode == "names":
                an.append(self.start_labels[i].to(opacity=1.0 if on else 0.3, dur=dur))
        p = Par(*an)
        p._desc = "bump.highlight(" + ", ".join(str(k) for k in names) + ")"
        return p

    def reset(self, dur=0.6):
        """All lines back in colour at their normal weight."""
        an = []
        for i, ln in enumerate(self.lines):
            an.append(ln.to(stroke=self.colors[i], stroke_width=self.sw, dur=dur))
            an += [d.to(fill=self.colors[i], dur=dur) for d in self.dots[i]]
        an += [t.to(opacity=1.0, dur=dur) for t in self.end_labels + self.start_labels]
        p = Par(*an)
        p._desc = "bump.reset()"
        return p

    unhighlight = reset

    def _enter(self, dur=None, lag=None, ease=None):
        n = len(self.names)
        d = dur or 2.0
        lg = lag if lag is not None else min(0.14, 1.0 / max(n, 1))
        an = [Par(*[From(g, opacity=0, dur=0.6) for g in self.guides], lag=0.05),
              Par(*[From(t, opacity=0, dy=-8, dur=0.45) for t in self.ticks], lag=0.05, delay=0.1)]
        if self.left_mode != "names":
            an.append(Par(*[From(t, opacity=0, dx=10, dur=0.45) for t in self.start_labels], lag=0.03, delay=0.2))
        order = sorted(range(n), key=lambda i: self.ranks[i, 0])
        for k, i in enumerate(order):
            t0 = 0.4 + k * lg
            ln = self.lines[i]
            an += [Draw(ln, dur=d, delay=t0, ease="in_out_sine"), Pen(ln, dur=d, delay=t0, host=self.over)]
            for j, dt in enumerate(self.dots[i]):
                a = math.acos(1 - 2 * min(1.0, self._seg[i][j])) / math.pi
                an.append(From(dt, opacity=0, scale=0.2, dur=0.35, delay=t0 + d * a - 0.05, ease="out_back"))
            if self.left_mode == "names":
                an.append(From(self.start_labels[i], opacity=0, dx=12, dur=0.45, delay=t0 - 0.1))
            an.append(From(self.end_labels[i], opacity=0, dx=-14, dur=0.5, delay=t0 + d - 0.05))
        p = Par(*an)
        p._adds = (self,)
        return p
