"""Line chart for one or more series."""
from __future__ import annotations

import numpy as np
import skia

from .. import color as C
from ..anim import Anim, Par, From, Draw
from ..motion import Pen
from ..node import Group, RIGHT, UP
from ..shapes import Curve, Circle, Shape, _poly
from ..text import Text
from .axes import Axes, nice_range, tick_text, monotone_path, x_layout, _num, edge_align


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


def _fmt_fn(fmt):
    if callable(fmt):
        return fmt
    if fmt:
        return lambda v: fmt.format(v)
    return lambda v: f"{v:,.0f}" if abs(v - round(v)) < 1e-9 or abs(v) >= 100 else f"{v:,.1f}"


def spread(ys, gap, lo=None, hi=None):
    """Nudge label positions apart so neighbours are at least `gap` apart, staying near their targets."""
    ys = [float(v) for v in ys]
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    out = list(ys)
    for _ in range(40):
        moved = False
        for a, b in zip(order, order[1:]):
            d = out[b] - out[a]
            if d < gap - 1e-6:
                push = (gap - d) / 2
                out[a] -= push
                out[b] += push
                moved = True
        if lo is not None:
            out[order[0]] = max(out[order[0]], lo)
        if hi is not None:
            out[order[-1]] = min(out[order[-1]], hi)
        if not moved:
            break
    return out


class LineChart(Group):
    """LineChart({"Series A": [3, 5, 8, ...], "B": [...]}, x=["Jan", "Feb", ...], width=1200, height=560)

    area: gradient wash under the line (default on for a single series).   smooth: monotone curves (never overshoot).
    y=(min, max, step) to fix the scale.   fmt: end-label value format.   x_every: label every k-th x tick.
    Lines are labelled directly at their right end (name in the series colour + last value): no legend needed.
    .ax (Axes)  .lines  .dots  .end_labels
    highlight("A") (others fade back)  unhighlight()   annotate(x, "text", series=0)  band(x0, x1, "label")
    ref(y, "label") (reference line).   x may be an x label or an index.
    Default enter(): axes, then each line draws with its end dot + label.
    """

    def __init__(self, series, x=None, width=1200.0, height=560.0, colors=None, y=None, fmt=None, area=None,
                 smooth=True, labels=True, x_every=None, size=26.0, stroke_width=4.0, **kw):
        super().__init__()
        if not isinstance(series, dict):
            series = {"": list(series)}
        self.names = list(series)
        data = [np.asarray(v, dtype=float) for v in series.values()]
        self.data = data
        n = max(len(d) for d in data)
        lo, hi = min(float(np.nanmin(d)) for d in data), max(float(np.nanmax(d)) for d in data)
        if y is None:
            y = nice_range(min(lo, 0.0) if lo >= 0 and lo < (hi - lo) * 0.6 else lo, hi, 5)
        xs, xr, xt, self.x_labels = x_layout(x, n, width, size * 0.92, x_every)
        self.xs = xs
        self._numeric = x is not None and len(x) > 0 and all(_num(v) for v in x)
        self.ax = Axes(x=(xr[0], xr[1], 1), y=y, width=width, height=height, grid="y", tips=False,
                       x_ticks=xt, size=size * 0.92)
        self.ax.y_axis.visible = False      # newsroom style: hairline grid + baseline, no vertical spine
        self.ax.tick_marks.visible = False
        edge_align(self.ax)
        self.add(self.ax)
        cols = list(colors) if colors else C.series(len(data))
        if area is None:
            area = len(data) == 1
        self.colors = [cols[k % len(cols)] for k in range(len(data))]
        self.lines, self.dots, self.end_labels, self.areas = [], [], [], []
        ymax_px = []
        self.w, self.h, self.size = float(width), float(height), size
        for k, (name, d) in enumerate(zip(self.names, data)):
            col = self.colors[k]
            pts = np.array([self.ax.l(xs[i], v) for i, v in enumerate(d)])
            ln = Curve(pts, smooth=False, stroke=col, stroke_width=stroke_width)
            if smooth:
                ln.path = monotone_path(pts)
            if area:
                base = self.ax.l(0, self.ax.y0)[1]
                p = monotone_path(pts) if smooth else _poly(pts)
                p.lineTo(pts[-1][0], -base)
                p.lineTo(pts[0][0], -base)
                p.close()
                ar = Shape(p, fill=C.gradient(C.alpha(col, 0.0), C.alpha(col, 0.26), angle=90, stops=[0.0, 1.0]))
                self.areas.append(ar)
                self.ax.content.add(ar)
            self.ax.content.add(ln)
            dot = Circle(stroke_width * 1.6, fill=col, stroke=C.BG, stroke_width=4)
            dot.x, dot.y = pts[-1]
            self.ax.over.add(dot)
            self.lines.append(ln)
            self.dots.append(dot)
            ymax_px.append(pts[-1][1])
        self.fmt = _fmt_fn(fmt)
        if labels:
            f = self.fmt
            ys = spread(ymax_px, size * 1.3)
            for k, (name, d) in enumerate(zip(self.names, data)):
                val = f(d[-1])
                spans = ([(name, {"color": self.colors[k]}), ("  ", {})] if name else []) + [(val, {"bold": True})]
                t = Text("", size=size * 1.08, color=C.FG, anchor="left", weight=400, spans=spans, tabular=True)
                t.x, t.y = width / 2 + 24, ys[k]
                self.ax.over.add(t)
                self.end_labels.append(t)
        if kw:
            self.set(**kw)

    # ---------------------------------------------------------------- helpers
    def xi(self, x):
        """Index of an x label (or the index itself; fractional indices interpolate)."""
        s = str(x)
        if s in self.x_labels:
            return float(self.xs[self.x_labels.index(s)])
        return float(x) if self._numeric else float(np.interp(float(x), np.arange(len(self.xs)), self.xs))

    def index(self, key):
        return key if isinstance(key, int) else self.names.index(str(key))

    def point(self, x, series=0):
        """Scene point of series at x (label or index)."""
        i = self.xi(x)
        k = self.index(series)
        return self.ax.c2p(i, self.value_at(i, k))

    def value_at(self, xpos, series=0):
        k = self.index(series)
        d = self.data[k]
        return float(np.interp(xpos, self.xs[:len(d)], d))

    # ---------------------------------------------------------------- annotations (hidden until played)
    def annotate(self, x, text, series=0, direction=None, **kw):
        """Label + leader line pointing at the series value at x. Play the result to show it."""
        i = self.xi(x)
        v = self.value_at(i, series)
        if direction is None:
            from .notes import clear_direction
            direction, kw["length"] = clear_direction(self.ax.l(i, v), self._obstacles(), self.w, self.h, text, kw)
        return self.ax.annotate(i, v, text, direction=direction, **kw)

    def _obstacles(self):
        pts = []
        for ln in self.lines:
            pm = skia.PathMeasure(ln.path, False)
            L = pm.getLength()
            for t in np.linspace(0, L, 80):
                r = pm.getPosTan(t)
                if r is not None:
                    pts.append((r[0].x(), -r[0].y()))
        return np.array(pts)

    def band(self, x0, x1, label=None, **kw):
        """Tinted period between two x labels / indices. Play the result to show it."""
        return self.ax.band(self.xi(x0), self.xi(x1), label, **kw)

    def ref(self, y, label=None, **kw):
        """Horizontal reference line at value y with a label. Play the result to show it."""
        return self.ax.ref(y=y, label=label, **kw)

    # ---------------------------------------------------------------- focus
    def highlight(self, *names, dim=0.18, dur=0.6):
        """Keep some series bright, fade the others back."""
        keep = {self.index(k) for k in names}
        an = []
        for k in range(len(self.lines)):
            o = 1.0 if k in keep else dim
            for n in (self.lines[k], self.dots[k], *(self.areas[k:k + 1] if self.areas else [])):
                an.append(n.to(opacity=o, dur=dur, ease="in_out_cubic"))
            if self.end_labels:
                an.append(self.end_labels[k].to(opacity=1.0 if k in keep else 0.35, dur=dur))
        p = Par(*an)
        p._desc = "line.highlight(" + ", ".join(str(n) for n in names) + ")"
        return p

    def unhighlight(self, dur=0.6):
        nodes = self.lines + self.dots + self.areas + self.end_labels
        return Par(*[n.to(opacity=1.0, dur=dur) for n in nodes])

    def _enter(self, dur=None, lag=None, ease=None):
        ax = self.ax
        an = [From(ax.grid, opacity=0, dur=0.7, ease="out_cubic"), Draw(ax.x_axis, dur=0.7),
              Par(*[From(t, opacity=0, dy=-10, dur=0.4) for t in ax.tick_labels.children],
                  lag=min(0.03, 0.6 / max(1, len(ax.tick_labels.children))), delay=0.2)]
        d = dur or 1.6
        lg = lag if lag is not None else 0.3
        for k, ln in enumerate(self.lines):
            t0 = 0.5 + k * lg
            an.append(Draw(ln, dur=d, delay=t0, ease="in_out_sine"))
            an.append(Pen(ln, dur=d, delay=t0, host=ax.over))
            if self.areas:
                an.append(_Fill(self.areas[k], ln, dur=d, delay=t0))
            an.append(From(self.dots[k], opacity=0, scale=0.2, dur=0.45, delay=t0 + d - 0.15, ease="out_back"))
            if self.end_labels:
                an.append(From(self.end_labels[k], opacity=0, dx=-18, dur=0.5, delay=t0 + d - 0.05))
        p = Par(*an)
        p._adds = (self,)
        return p
