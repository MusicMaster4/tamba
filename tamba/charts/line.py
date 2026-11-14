"""Line chart for one or more series."""
from __future__ import annotations

import numpy as np
import skia

from .. import color as C
from ..anim import Anim, Par, From, Draw
from ..motion import Pen
from ..node import Group, RIGHT, UP
from ..shapes import Curve, Circle, Shape, _poly, _smooth
from ..text import Text
from .axes import Axes, nice_range, tick_text


class _Fill(Anim):
    """Uncover an area exactly up to the tip of the line that is being drawn above it."""

    default_ease = "linear"

    def __init__(self, area, line, dur, delay):
        super().__init__(dur, None, delay)
        self.area, self.line = area, line

    def _prepare(self, scene):
        self.area.visible = True
        self.area.clip = skia.Rect.MakeLTRB(0, 0, 0, 0)

    def update(self, a):
        b = self.area._own_bounds()
        x = self.area.to_local(self.line.point_at(self.line.draw_end))[0]
        self.area.clip = skia.Rect.MakeLTRB(b.left() - 2, b.top() - 2, x, b.bottom() + 2)

    def finish(self):
        self.area.clip = None


class LineChart(Group):
    """LineChart({"Series A": [3, 5, 8, ...], "B": [...]}, x=["Jan", "Feb", ...], width=1200, height=560)

    area: gradient wash under the line (default on for a single series).   smooth: curved lines.
    y=(min, max, step) to fix the scale.   fmt: end-label value format.   x_every: label every k-th x tick.
    .ax (Axes)  .lines  .dots  .end_labels   Default enter(): axes, then each line draws with its end dot + label.
    """

    def __init__(self, series, x=None, width=1200.0, height=560.0, colors=None, y=None, fmt=None, area=None,
                 smooth=True, labels=True, x_every=None, size=26.0, stroke_width=4.0, **kw):
        super().__init__()
        if not isinstance(series, dict):
            series = {"": list(series)}
        self.names = list(series)
        data = [np.asarray(v, dtype=float) for v in series.values()]
        n = max(len(d) for d in data)
        lo, hi = min(float(d.min()) for d in data), max(float(d.max()) for d in data)
        if y is None:
            y = nice_range(min(lo, 0.0) if lo >= 0 and lo < (hi - lo) * 0.6 else lo, hi, 5)
        xl = list(x) if x is not None else [str(i + 1) for i in range(n)]
        every = x_every or max(1, int(np.ceil(n / 12)))
        xt = {i: str(xl[i]) for i in range(0, n, every)}
        self.ax = Axes(x=(0, max(n - 1, 1), 1), y=y, width=width, height=height, grid="y", tips=False,
                       x_ticks=xt, size=size * 0.92)
        self.add(self.ax)
        cols = list(colors) if colors else C.series(len(data))
        if area is None:
            area = len(data) == 1
        self.lines, self.dots, self.end_labels, self.areas = [], [], [], []
        ymax_px = []
        for k, (name, d) in enumerate(zip(self.names, data)):
            col = cols[k % len(cols)]
            pts = np.array([self.ax.l(i, v) for i, v in enumerate(d)])
            ln = Curve(pts, smooth=smooth, stroke=col, stroke_width=stroke_width)
            if smooth:
                ln.path = _smooth(pts, False, 0.6)
            if area:
                base = self.ax.l(0, self.ax.y0)[1]
                p = (_smooth(pts, False, 0.6) if smooth else _poly(pts))
                p.lineTo(pts[-1][0], -base)
                p.lineTo(pts[0][0], -base)
                p.close()
                ar = Shape(p, fill=C.gradient(C.alpha(col, 0.0), C.alpha(col, 0.30), angle=90))
                self.areas.append(ar)
                self.ax.content.add(ar)
            self.ax.content.add(ln)
            dot = Circle(stroke_width * 1.7, fill=col, stroke=C.BG, stroke_width=4)
            dot.x, dot.y = pts[-1]
            self.ax.over.add(dot)
            self.lines.append(ln)
            self.dots.append(dot)
            ymax_px.append(pts[-1][1])
        if labels:
            f = fmt if callable(fmt) else (lambda v: fmt.format(v)) if fmt else (
                lambda v: f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.1f}")
            ys = list(ymax_px)
            # nudge apart end labels that would collide
            order = sorted(range(len(ys)), key=lambda i: ys[i])
            for a, b in zip(order, order[1:]):
                if ys[b] - ys[a] < size * 1.25:
                    ys[b] = ys[a] + size * 1.25
            for k, (name, d) in enumerate(zip(self.names, data)):
                txt = f"{name}  **{f(d[-1])}**" if name else f"**{f(d[-1])}**"
                t = Text(txt, size=size * 1.08, color=C.SOFT, anchor="left", weight=400)
                t.x, t.y = width / 2 + 26, ys[k]
                self.ax.over.add(t)
                self.end_labels.append(t)
        if kw:
            self.set(**kw)

    def _enter(self, dur=None, lag=None, ease=None):
        ax = self.ax
        an = [From(ax.grid, opacity=0, dur=0.7, ease="out_cubic"), Draw(ax.x_axis, dur=0.7),
              From(ax.y_axis, opacity=0, dur=0.4), From(ax.tick_marks, opacity=0, dur=0.4, delay=0.2),
              Par(*[From(t, opacity=0, dy=-10, dur=0.4) for t in ax.tick_labels.children],
                  lag=min(0.03, 0.6 / max(1, len(ax.tick_labels.children))), delay=0.2)]
        d = dur or 1.5
        lg = lag if lag is not None else 0.3
        for k, ln in enumerate(self.lines):
            t0 = 0.5 + k * lg
            an.append(Draw(ln, dur=d, delay=t0, ease="in_out_cubic"))
            an.append(Pen(ln, dur=d, delay=t0, host=ax.over))
            if self.areas:
                an.append(_Fill(self.areas[k], ln, dur=d, delay=t0))
            an.append(From(self.dots[k], opacity=0, scale=0.2, dur=0.45, delay=t0 + d - 0.15, ease="out_back"))
            if self.end_labels:
                an.append(From(self.end_labels[k], opacity=0, dx=-18, dur=0.5, delay=t0 + d - 0.05))
        p = Par(*an)
        p._adds = (self,)
        return p
