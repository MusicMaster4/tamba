"""Axes for plotting functions and data."""
from __future__ import annotations

import math

import numpy as np
import skia

from .. import color as C
from ..anim import Par, From, Draw
from ..motion import Pen
from ..node import Group, UP, DOWN, LEFT, RIGHT, UR, CENTER
from ..shapes import Shape, P, Line, Arrow, Circle, Rect, _poly
from ..text import Text, compact


def nice_step(span, n=5):
    if span <= 0:
        return 1.0
    raw = span / max(n, 1)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag * 1.0001:
            return m * mag
    return 10 * mag


def nice_range(lo, hi, n=5):
    """(lo, hi, step) rounded outward to clean tick values."""
    if hi <= lo:
        hi = lo + 1
    st = nice_step(hi - lo, n)
    return math.floor(lo / st + 1e-9) * st, math.ceil(hi / st - 1e-9) * st, st


def tick_text(v, step):
    if abs(v) < 1e-12:
        return "0"
    if abs(v) >= 10000:
        return compact(v)
    if step >= 1 and abs(v - round(v)) < 1e-9:
        return f"{v:,.0f}"
    d = max(0, min(4, -math.floor(math.log10(step) - 1e-9))) if step < 1 else 1
    return f"{v:.{d}f}"


def _ticks(lo, hi, st):
    n = int(math.floor((hi - lo) / st + 1e-6))
    return [lo + i * st for i in range(n + 1)]


def _num(v):
    return isinstance(v, (int, float, np.integer, np.floating)) and not isinstance(v, bool)


def _xfmt(v):
    """Tick text for an x value: years stay '2015' (no thousands comma)."""
    if abs(v - round(v)) < 1e-9 and 1000 <= abs(v) <= 2999:
        return str(int(round(v)))
    return tick_text(v, 1 if abs(v - round(v)) < 1e-9 else 0.1)


def x_layout(x, n, width, size, every=None):
    """Positions + ticks for a data chart's x axis.

    Numeric x (years, measurements) -> true spacing; strings -> evenly spaced categories.
    Returns (positions, (lo, hi), ticks {pos: text}, labels [str]).
    """
    if x is not None and len(x) and all(_num(v) for v in x):
        xs = np.asarray(x, dtype=float)
        lo, hi = float(xs.min()), float(xs.max())
        if hi <= lo:
            hi = lo + 1
        gaps = np.diff(np.sort(xs)) / (hi - lo) * width
        if every is None and len(xs) <= 14 and (len(xs) < 2 or gaps.min() >= size * 3.2):
            ticks = {float(v): _xfmt(v) for v in xs}
        else:
            st = nice_step(hi - lo, max(2, min(8, int(width / (size * 5)))))
            if all(abs(v - round(v)) < 1e-9 for v in xs):
                st = max(1.0, round(st))
            vals = _ticks(math.ceil(lo / st - 1e-9) * st, hi, st)
            ticks = {float(v): _xfmt(v) for v in vals}
        return xs, (lo, hi), ticks, [_xfmt(v) for v in xs]
    labels = [str(v) for v in x] if x is not None else [str(i + 1) for i in range(n)]
    k = every or max(1, int(np.ceil(n / 10)))
    ticks = {float(i): labels[i] for i in range(0, n, k)}
    if (n - 1) % k and (n - 1) - max(ticks) >= k * 0.6:
        ticks[float(n - 1)] = labels[n - 1]
    return np.arange(n, dtype=float), (0.0, float(max(n - 1, 1))), ticks, labels


def edge_align(ax):
    """Newsroom detail: x tick labels that sit on the plot's left / right edge are aligned to it (not centred),
    so the first one never collides with the y labels and the last one stays clear of end labels."""
    w, h = ax.w, ax.h
    for t in ax.tick_labels.children:
        b = t.bbox
        if t.y > -h / 2 - 2:
            continue
        hw = b.width / 2
        if abs(t.x + w / 2) < 2 and hw > 0:
            t.x += hw - 2
        elif abs(t.x - w / 2) < 2 and hw > 0:
            t.x -= hw - 2


def _mono_slopes(x, y):
    """Fritsch-Carlson / Steffen tangents: a smooth curve that never overshoots the data (no fake dips)."""
    n = len(x)
    h = np.diff(x)
    h[h == 0] = 1e-9
    d = np.diff(y) / h
    m = np.zeros(n)
    if n == 2:
        m[:] = d[0]
        return m
    w1 = 2 * h[1:] + h[:-1]
    w2 = h[1:] + 2 * h[:-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        hm = (w1 + w2) / (w1 / d[:-1] + w2 / d[1:])
    m[1:-1] = np.where(d[:-1] * d[1:] > 0, hm, 0.0)

    def end(h0, h1, d0, d1):
        e = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if np.sign(e) != np.sign(d0):
            return 0.0
        if np.sign(d0) != np.sign(d1) and abs(e) > abs(3 * d0):
            return 3 * d0
        return e
    m[0] = end(h[0], h[1], d[0], d[1])
    m[-1] = end(h[-1], h[-2], d[-1], d[-2])
    return m


def monotone_path(points, path=None, move=True):
    """skia path through local (y-up) points, x increasing, with monotone cubic interpolation.
    Pass `path` to append to an existing path (move=False continues it with a line to the first point)."""
    pts = np.asarray(points, dtype=float)
    p = path if path is not None else skia.Path()
    if len(pts) == 0:
        return p
    x, y = pts[:, 0], pts[:, 1]
    (p.moveTo if move else p.lineTo)(x[0], -y[0])
    if len(pts) < 3:
        for a, b in pts[1:]:
            p.lineTo(a, -b)
        return p
    rev = x[-1] < x[0]
    if rev:
        x, y = x[::-1], y[::-1]
    m = _mono_slopes(x, y)
    if rev:
        x, y, m = x[::-1], y[::-1], m[::-1]
    for i in range(len(x) - 1):
        hx = (x[i + 1] - x[i]) / 3
        p.cubicTo(x[i] + hx, -(y[i] + m[i] * hx), x[i + 1] - hx, -(y[i + 1] - m[i + 1] * hx), x[i + 1], -y[i + 1])
    return p


class Plot(Shape):
    """A function curve inside Axes. .at(x) -> scene point on the curve."""
    _color_target = "stroke"

    def __init__(self, ax, fn, x_range=None, n=360, live=False, **kw):
        self.ax, self.fn, self.n = ax, fn, n
        self.x_range = x_range or (ax.x0, ax.x1)
        kw.setdefault("stroke", C.ACCENT)
        kw.setdefault("stroke_width", 5.0)
        super().__init__(**kw)
        if live:
            self.always(Plot.refresh)

    def refresh(self):
        """Re-sample the function (call when something it reads has changed)."""
        self.__dict__["_dirty"] = True
        self._mark()

    def _build(self):
        ax = self.ax
        xs = np.linspace(self.x_range[0], self.x_range[1], self.n)
        ys = _eval(self.fn, xs)
        px = (xs - ax.x0) / (ax.x1 - ax.x0) * ax.w - ax.w / 2
        py = -((ys - ax.y0) / (ax.y1 - ax.y0) * ax.h - ax.h / 2)
        lim = ax.h * 4
        p = skia.Path()
        pen = False
        last = 0.0
        for x, y in zip(px.tolist(), py.tolist()):
            if not math.isfinite(y) or abs(y) > lim:
                pen = False
                continue
            if pen and abs(y - last) > ax.h * 1.5:
                pen = False
            if pen:
                p.lineTo(x, y)
            else:
                p.moveTo(x, y)
                pen = True
            last = y
        return p

    def at(self, x):
        return self.ax.c2p(x, float(_eval(self.fn, np.array([float(x)]))[0]))


def _eval(fn, xs):
    try:
        ys = np.asarray(fn(xs), dtype=float)
        if ys.shape != xs.shape:
            ys = np.broadcast_to(ys, xs.shape).astype(float)
        return ys
    except Exception:
        return np.array([float(fn(float(v))) for v in xs])


class Area(Shape):
    """Filled region between fn and a baseline (0 or another fn) from x0 to x1. Tween x0 / x1."""
    x0 = P()
    x1 = P()

    def __init__(self, ax, fn, x0, x1, base=0.0, n=200, **kw):
        self.ax, self.fn, self.base, self.n = ax, fn, base, n
        self._x0, self._x1 = x0, x1
        kw.setdefault("fill", C.alpha(C.ACCENT, 0.28))
        super().__init__(**kw)

    def _build(self):
        ax = self.ax
        if abs(self._x1 - self._x0) < 1e-9:
            return skia.Path()
        xs = np.linspace(self._x0, self._x1, max(8, int(self.n)))
        top = _eval(self.fn, xs)
        bot = _eval(self.base, xs) if callable(self.base) else np.full_like(xs, float(self.base))
        pts = [ax.l(x, y) for x, y in zip(xs, top)] + [ax.l(x, y) for x, y in zip(xs[::-1], bot[::-1])]
        return _poly(pts, closed=True)


class Tangent(Shape):
    """Tangent line to fn at x = u. Tween u to slide it."""
    _color_target = "stroke"
    u = P()

    def __init__(self, ax, fn, u, length=340.0, **kw):
        self.ax, self.fn, self._u, self.length = ax, fn, u, length
        kw.setdefault("stroke", C.YELLOW)
        kw.setdefault("stroke_width", 4.0)
        super().__init__(**kw)

    def slope(self):
        h = (self.ax.x1 - self.ax.x0) * 1e-4
        y = _eval(self.fn, np.array([self._u - h, self._u + h]))
        return float((y[1] - y[0]) / (2 * h))

    def _build(self):
        ax = self.ax
        p0 = ax.l(self._u, float(_eval(self.fn, np.array([self._u]))[0]))
        m = self.slope()
        d = np.array([ax.w / (ax.x1 - ax.x0), m * ax.h / (ax.y1 - ax.y0)])
        d = d / max(np.hypot(*d), 1e-9) * self.length / 2
        return _poly([p0 - d, p0 + d])


class Tracker(Circle):
    """Dot riding a function: d = ax.tracker(fn, 1.0); play(d.to(u=4))."""

    def __init__(self, ax, fn, u, r=10.0, **kw):
        self.ax, self.fn = ax, fn
        kw.setdefault("fill", C.FG)
        super().__init__(r, **kw)
        self.u = u

    @property
    def u(self):
        return self._u

    @u.setter
    def u(self, v):
        self._u = float(v)
        self.x, self.y = self.ax.l(self._u, float(_eval(self.fn, np.array([self._u]))[0]))


class Axes(Group):
    """Axes(x=(min, max, step), y=(min, max, step), width=1100, height=620)

    ax.plot(fn)  ax.area(fn, x0, x1)  ax.dot(x, y)  ax.label(x, y, "text")  ax.vline(x)  ax.hline(y)
    ax.tangent(fn, x)  ax.tracker(fn, x)  ax.scatter(xs, ys)  ax.riemann(fn, x0, x1, n)  ax.line(p, q)
    ax.c2p(x, y) -> scene point.   Everything created through ax.* is a child of the axes.
    grid: True | "x" | "y" | False.   x_ticks / y_ticks: list of values or {value: "label"}.
    Default enter(): axes draw, ticks fade, then every plot draws on.
    """

    def __init__(self, x=(-5, 5, 1), y=(-3, 3, 1), width=1100.0, height=620.0, grid=True, labels=True,
                 x_label=None, y_label=None, x_fmt=None, y_fmt=None, tips=True, x_ticks=None, y_ticks=None,
                 size=24.0, color=None, **kw):
        super().__init__()
        self.x0, self.x1 = float(x[0]), float(x[1])
        self.y0, self.y1 = float(y[0]), float(y[1])
        self.xs = float(x[2]) if len(x) > 2 else nice_step(self.x1 - self.x0, 8)
        self.ys = float(y[2]) if len(y) > 2 else nice_step(self.y1 - self.y0, 6)
        self.w, self.h = float(width), float(height)
        col = color or C.LINE
        w, h = self.w, self.h
        ax_y = min(max(0.0, self.y0), self.y1)      # y value where the x axis sits
        ax_x = min(max(0.0, self.x0), self.x1)
        oy = self.l(0, ax_y)[1]
        ox = self.l(ax_x, 0)[0]

        def spec(ticks, lo, hi, st, fmt):
            if isinstance(ticks, dict):
                return list(ticks.items())
            vals = ticks if ticks is not None else _ticks(math.ceil(lo / st - 1e-9) * st, hi, st)
            f = fmt if callable(fmt) else (lambda v: fmt.format(v)) if fmt else (lambda v: tick_text(v, st))
            return [(v, f(v)) for v in vals]

        xt = spec(x_ticks, self.x0, self.x1, self.xs, x_fmt)
        yt = spec(y_ticks, self.y0, self.y1, self.ys, y_fmt)

        self.grid = Shape(skia.Path(), stroke=C.GRID, stroke_width=1.5)
        gp = skia.Path()
        if grid in (True, "x", "both"):
            for v, _ in xt:
                px = self.l(v, 0)[0]
                if abs(px - ox) > 1:
                    gp.moveTo(px, -h / 2)
                    gp.lineTo(px, h / 2)
        if grid in (True, "y", "both"):
            for v, _ in yt:
                py = -self.l(0, v)[1]
                if abs(py + oy) > 1:
                    gp.moveTo(-w / 2, py)
                    gp.lineTo(w / 2, py)
        self.grid.path = gp
        ext = 26 if tips else 0
        mk = (lambda a, b: Arrow(a, b, stroke=col, stroke_width=2.5, head=13)) if tips else \
            (lambda a, b: Line(a, b, stroke=col, stroke_width=2.5))
        self.x_axis = mk((-w / 2, oy), (w / 2 + ext, oy))
        self.y_axis = mk((ox, -h / 2), (ox, h / 2 + ext))
        self.ticks = Group()
        self.tick_labels = Group()
        tp = skia.Path()
        cross = self.x0 < 0 < self.x1 and self.y0 < 0 < self.y1
        for v, s in xt:
            px = self.l(v, 0)[0]
            if cross and abs(v) < 1e-9:
                continue
            tp.moveTo(px, -oy - 6)
            tp.lineTo(px, -oy + 6)
            if labels and s:
                self.tick_labels.add(Text(s, size=size, color=C.MUTED, tabular=True).move_to(px, oy - 16, anchor=UP))
        for v, s in yt:
            py = self.l(0, v)[1]
            if cross and abs(v) < 1e-9:
                continue
            tp.moveTo(ox - 6, -py)
            tp.lineTo(ox + 6, -py)
            if labels and s:
                self.tick_labels.add(Text(s, size=size, color=C.MUTED, tabular=True).move_to(ox - 18, py, anchor=RIGHT))
        self.tick_marks = Shape(tp, stroke=col, stroke_width=2.0)
        self.titles = Group()
        if x_label:
            self.titles.add(Text(x_label, size=size * 1.15, color=C.SOFT)
                            .move_to(w / 2 + ext + 16, oy, anchor=LEFT))
        if y_label:
            self.titles.add(Text(y_label, size=size * 1.15, color=C.SOFT)
                            .move_to(ox, h / 2 + ext + 18, anchor=DOWN))
        self.chrome = Group(self.grid, self.tick_marks, self.x_axis, self.y_axis, self.tick_labels, self.titles)
        self.content = Group()
        self.content.clip = skia.Rect.MakeLTRB(-w / 2 - 6, -h / 2 - 6, w / 2 + 6, h / 2 + 6)
        self.over = Group()   # dots / labels: never clipped
        self.add(self.chrome, self.content, self.over)
        if kw:
            self.set(**kw)

    # ---------------------------------------------------------------- coordinates
    def l(self, x, y):
        """Axes value -> local point (origin = centre of the plot area)."""
        return np.array([(x - self.x0) / (self.x1 - self.x0) * self.w - self.w / 2,
                         (y - self.y0) / (self.y1 - self.y0) * self.h - self.h / 2])

    def c2p(self, x, y):
        """Axes value -> scene point."""
        return self.to_world(self.l(x, y))

    def p2c(self, p):
        q = self.to_local(p)
        return np.array([(q[0] + self.w / 2) / self.w * (self.x1 - self.x0) + self.x0,
                         (q[1] + self.h / 2) / self.h * (self.y1 - self.y0) + self.y0])

    # ---------------------------------------------------------------- content
    def plot(self, fn, x_range=None, **kw):
        p = Plot(self, fn, x_range, **kw)
        self.content.add(p)
        return p

    def area(self, fn, x0=None, x1=None, base=0.0, **kw):
        a = Area(self, fn, self.x0 if x0 is None else x0, self.x1 if x1 is None else x1, base, **kw)
        self.content.add(a)
        return a

    def riemann(self, fn, x0, x1, n=8, **kw):
        """n rectangles under fn (left sums). Returns a Group."""
        kw.setdefault("fill", C.alpha(C.ACCENT, 0.3))
        kw.setdefault("stroke", C.ACCENT)
        kw.setdefault("stroke_width", 2.0)
        g = Group()
        dx = (x1 - x0) / n
        for i in range(n):
            xa = x0 + i * dx
            ya = float(_eval(fn, np.array([xa]))[0])
            a, b = self.l(xa, 0), self.l(xa + dx, ya)
            r = Rect(abs(b[0] - a[0]), abs(b[1] - a[1]), 0, **kw)
            r.x, r.y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            g.add(r)
        self.content.add(g)
        return g

    def tangent(self, fn, x, length=340.0, **kw):
        t = Tangent(self, fn, x, length, **kw)
        self.content.add(t)
        return t

    def tracker(self, fn, x, r=10.0, **kw):
        t = Tracker(self, fn, x, r, **kw)
        self.over.add(t)
        return t

    def dot(self, x, y, r=9.0, **kw):
        kw.setdefault("fill", C.FG)
        d = Circle(r, **kw)
        d.x, d.y = self.l(x, y)
        self.over.add(d)
        return d

    def scatter(self, xs, ys, r=7.0, **kw):
        kw.setdefault("fill", C.ACCENT)
        g = Group()
        for x, y in zip(xs, ys):
            d = Circle(r, **kw)
            d.x, d.y = self.l(x, y)
            g.add(d)
        self.over.add(g)
        return g

    def line(self, p, q, **kw):
        kw.setdefault("stroke", C.SOFT)
        kw.setdefault("stroke_width", 3.0)
        ln = Line(self.l(*p), self.l(*q), **kw)
        self.content.add(ln)
        return ln

    def vline(self, x, y0=None, y1=None, label=None, **kw):
        """Dashed vertical line at x (part of the axes). label="..." -> a Ref you play to show instead."""
        if label is not None:
            return self.ref(x=x, label=label, color=kw.get("stroke"))
        kw.setdefault("dash", (10, 10))
        kw.setdefault("stroke", C.MUTED)
        kw.setdefault("stroke_width", 2.5)
        return self.line((x, self.y0 if y0 is None else y0), (x, self.y1 if y1 is None else y1), **kw)

    def hline(self, y, x0=None, x1=None, label=None, **kw):
        """Dashed horizontal line at y (part of the axes). label="..." -> a Ref you play to show instead."""
        if label is not None:
            return self.ref(y=y, label=label, color=kw.get("stroke"))
        kw.setdefault("dash", (10, 10))
        kw.setdefault("stroke", C.MUTED)
        kw.setdefault("stroke_width", 2.5)
        return self.line((self.x0 if x0 is None else x0, y), (self.x1 if x1 is None else x1, y), **kw)

    # ---------------------------------------------------------------- annotations (hidden until played)
    def ref(self, y=None, x=None, label=None, color=None, size=22.0):
        """Reference line at value y (horizontal) or x (vertical) with a small label at its end.
        Returns a node that appears when played: self.play(ax.ref(y=50, label="target"))."""
        from .notes import Ref
        if y is not None:
            a, b = self.l(self.x0, y), self.l(self.x1, y)
        else:
            a, b = self.l(x, self.y0), self.l(x, self.y1)
        r = Ref(a, b, label, color=color, size=size)
        self.over.add(r)
        return r

    def band(self, a, b, label=None, axis="x", color=None, opacity=0.055):
        """Tinted span from a to b along x (a period) or y (axis="y", a range), with an optional label.
        Returns a node that appears when played: self.play(ax.band(2008, 2009, "Recession"))."""
        from .notes import Band
        if axis == "x":
            p, q = self.l(a, self.y0), self.l(b, self.y1)
        else:
            p, q = self.l(self.x0, a), self.l(self.x1, b)
        bd = Band(p[0], p[1], q[0], q[1], label, color=color, opacity=opacity, vertical=axis == "x",
                  label_at="inside")
        bd.z = -1              # under the data, inside the plot
        self.content.add(bd)
        return bd

    def annotate(self, x, y, text, direction=None, length=64.0, dot=True, **kw):
        """Short label + leader line pointing at data point (x, y); direction UR/UL/DR/DL/UP/DOWN (auto by default).
        Returns a node that appears when played: self.play(ax.annotate(3, 9.5, "peak"))."""
        from .notes import Note, auto_direction
        p = self.l(x, y)
        d = direction if direction is not None else auto_direction(p, self.w, self.h)
        n = Note(p, text, d, length=length, dot=dot, **kw)
        self.over.add(n)
        return n

    def label(self, x, y, text, direction=UR, gap=14.0, **kw):
        kw.setdefault("size", 28)
        t = text if not isinstance(text, str) else Text(text, **kw)
        self.over.add(t)
        d = np.asarray(direction, dtype=float)
        p = self.l(x, y)
        t.x, t.y = 0.0, 0.0
        b = t._local_bounds()
        hw, hh = (b.width() / 2, b.height() / 2) if b is not None else (0, 0)
        t.x = p[0] + np.sign(d[0]) * (gap + hw)
        t.y = p[1] + np.sign(d[1]) * (gap + hh)
        return t

    # ---------------------------------------------------------------- entrance
    def _enter(self, dur=None, lag=None, ease=None):
        an = [From(self.grid, opacity=0, dur=0.8, ease="out_cubic"),
              Draw(self.x_axis, dur=0.8), Draw(self.y_axis, dur=0.8),
              From(self.tick_marks, opacity=0, dur=0.5, delay=0.35)]
        labs = [t for t in self.tick_labels.children if t.visible]
        if labs:
            an.append(Par(*[From(t, opacity=0, dy=-10, dur=0.45) for t in labs],
                          lag=min(0.03, 0.6 / len(labs)), delay=0.3))
        for t in self.titles.children:
            an.append(From(t, opacity=0, dur=0.5, delay=0.6))
        t0 = 0.7
        for c in self.content.children:
            if not c.visible:
                continue
            if isinstance(c, Plot):
                an.append(Draw(c, dur=1.3, delay=t0))
                an.append(Pen(c, dur=1.3, delay=t0, host=self.over))
                t0 += 0.25
            else:
                an.append(From(c, opacity=0, dur=0.7, delay=t0 + 0.2))
        for c in self.over.children:
            if c.visible:
                an.append(From(c, opacity=0, scale=0.6, dur=0.5, delay=t0 + 0.5, ease="out_back"))
        p = Par(*an)
        p._adds = (self,)
        return p
