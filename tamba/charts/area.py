"""Stacked area chart / streamgraph / 100% shares, with direct labels at the right edge."""
from __future__ import annotations

import numpy as np
import skia

from .. import color as C
from ..anim import Anim, Par, From, Draw
from ..node import Group
from ..shapes import Shape, Line
from ..text import Text
from .axes import Axes, nice_range, monotone_path, x_layout, _num, edge_align
from .line import spread, _fmt_fn


class _Wipe(Anim):
    """Uncover the layers left to right (time flowing), with a thin bright cursor at the front."""

    default_ease = "in_out_sine"

    def __init__(self, chart, dur, delay):
        super().__init__(dur, None, delay)
        self.chart = chart

    def _prepare(self, scene):
        self.update(0.0)

    def update(self, a):
        c = self.chart
        W, H = c.w, c.h
        x = -W / 2 + (W + 4) * a
        c.layers.clip = skia.Rect.MakeLTRB(-W / 2 - 4, -H, x, H)
        c.cursor.visible = 0.0 < a < 1.0
        c.cursor.x = x
        c.cursor.opacity = min(1.0, a * 10, (1 - a) * 10)

    def finish(self):
        self.chart.layers.clip = None
        self.chart.cursor.visible = False


class AreaChart(Group):
    """AreaChart({"Coal": [...], "Gas": [...], ...}, x=[2000, 2001, ...], mode="stack", width=1300, height=600)

    mode: "stack" (layers on top of each other) | "share" (each x sums to 100%) | "stream" (centred, no y axis).
    First series sits at the bottom. Smooth monotone edges; each layer is labelled directly at its right end.
    colors: list or {name: colour} (default: palette).  fmt: end-label value format (None hides values).
    .ax .layers (Group) .areas .end_labels
    highlight("Solar", "Wind") fades the other layers back;  unhighlight();  annotate(x, "text", series=)
    band(x0, x1, "label");  ref(y, "label").   x may be an x label or an index.
    Default enter(): axes, then the layers wipe in left to right behind a thin cursor; labels follow.
    """

    def __init__(self, series, x=None, mode="stack", width=1300.0, height=600.0, colors=None, y=None, fmt="{:,.0f}",
                 x_every=None, size=26.0, labels=True, smooth=True, **kw):
        super().__init__()
        self.names = list(series)
        data = np.array([np.asarray(v, dtype=float) for v in series.values()])
        k, n = data.shape
        self.mode = mode
        self.w, self.h, self.size = float(width), float(height), size
        tot = data.sum(axis=0)
        if mode == "share":
            vals = data / np.where(tot == 0, 1, tot) * 100.0
        else:
            vals = data
        cum = np.vstack([np.zeros(n), np.cumsum(vals, axis=0)])
        if mode == "stream":
            off = -cum[-1] / 2
            cum = cum + off
        self.bottoms, self.tops = cum[:-1], cum[1:]
        self.data = data
        if y is None:
            if mode == "share":
                y = (0, 100, 25)
            elif mode == "stream":
                m = float(np.abs(cum).max()) * 1.05
                y = (-m, m, m)
            else:
                y = nice_range(0, float(cum[-1].max()), 4)
        xs, xr, xt, self.x_labels = x_layout(x, n, width, size * 0.92, x_every)
        self.xs = xs
        self._numeric = x is not None and len(x) > 0 and all(_num(v) for v in x)
        stream = mode == "stream"
        yfmt = (lambda v: f"{v:.0f}%") if mode == "share" else None
        self.ax = Axes(x=(xr[0], xr[1], 1), y=y, width=width, height=height, grid=False if stream else "y",
                       tips=False, x_ticks=xt, size=size * 0.92, y_fmt=yfmt,
                       y_ticks={} if stream else None)
        self.ax.y_axis.visible = False
        self.ax.tick_marks.visible = False
        if stream:
            self.ax.x_axis.visible = False
            for t in self.ax.tick_labels.children:      # stream: years sit under the whole shape
                t.y = -height / 2 - 6
        edge_align(self.ax)
        self.add(self.ax)
        if isinstance(colors, dict):
            base = C.series(k)
            cols = [colors.get(nm, base[i]) for i, nm in enumerate(self.names)]
        elif colors:
            cols = [colors[i % len(colors)] for i in range(k)]
        else:
            cols = C.series(k)
        self.colors = cols
        self.layers = Group()
        self.areas = []
        for i in range(k):
            top = np.array([self.ax.l(a, b) for a, b in zip(xs, self.tops[i])])
            bot = np.array([self.ax.l(a, b) for a, b in zip(xs, self.bottoms[i])])
            if smooth:
                p = monotone_path(top)
                monotone_path(bot[::-1], p, move=False)
            else:
                from ..shapes import _poly
                p = _poly(np.vstack([top, bot[::-1]]))
            p.close()
            col = cols[i]
            sh = Shape(p, fill=C.mix(col, C.BG, 0.12), stroke=C.BG, stroke_width=2.0)
            self.areas.append(sh)
            self.layers.add(sh)
        self.ax.content.add(self.layers)
        self.cursor = Line((0, -height / 2), (0, height / 2), stroke=C.alpha(C.FG, 0.55), stroke_width=2.0)
        self.cursor.visible = False
        self.ax.over.add(self.cursor)
        self.end_labels = []
        if labels:
            f = _fmt_fn(fmt) if fmt is not None else None
            mids = [(self.ax.l(xs[-1], (self.tops[i][-1] + self.bottoms[i][-1]) / 2))[1] for i in range(k)]
            ys = spread(mids, size * 1.25, lo=-height / 2 + size * 0.5, hi=height / 2 + size)
            for i, nm in enumerate(self.names):
                spans = [(nm, {"color": C.to_hex(C.lighten(cols[i], 0.12))})]
                if f is not None:
                    v = vals[i][-1]
                    spans += [("  ", {}), (f"{v:.0f}%" if mode == "share" else f(v), {"bold": True})]
                t = Text("", size=size * 1.04, color=C.SOFT, anchor="left", spans=spans, tabular=True)
                t.x, t.y = width / 2 + 22, ys[i]
                self.end_labels.append(t)
                self.ax.over.add(t)
        if kw:
            self.set(**kw)

    # ---------------------------------------------------------------- helpers
    def xi(self, x):
        s = str(x)
        if s in self.x_labels:
            return float(self.xs[self.x_labels.index(s)])
        return float(x) if self._numeric else float(np.interp(float(x), np.arange(len(self.xs)), self.xs))

    def index(self, key):
        return key if isinstance(key, int) else self.names.index(str(key))

    def annotate(self, x, text, series=None, direction=None, **kw):
        """Label + leader line at x: on the top edge of `series` (default: the top of the stack). Play it to show."""
        i = self.xi(x)
        k = len(self.names) - 1 if series is None else self.index(series)
        v = float(np.interp(i, self.xs, self.tops[k]))
        if series is not None:      # point into the middle of the layer
            v = (v + float(np.interp(i, self.xs, self.bottoms[k]))) / 2
        return self.ax.annotate(i, v, text, direction=direction, **kw)

    def band(self, x0, x1, label=None, **kw):
        return self.ax.band(self.xi(x0), self.xi(x1), label, **kw)

    def ref(self, y, label=None, **kw):
        return self.ax.ref(y=y, label=label, **kw)

    def highlight(self, *names, dim=0.22, dur=0.6):
        """Keep some layers in colour, fade the rest back."""
        keep = {self.index(n) for n in names}
        an = []
        for i, a in enumerate(self.areas):
            an.append(a.to(fill_opacity=1.0 if i in keep else dim, dur=dur, ease="in_out_cubic"))
            if self.end_labels:
                an.append(self.end_labels[i].to(opacity=1.0 if i in keep else 0.35, dur=dur))
        p = Par(*an)
        p._desc = "area.highlight(" + ", ".join(str(n) for n in names) + ")"
        return p

    def unhighlight(self, dur=0.6):
        return Par(*[a.to(fill_opacity=1.0, dur=dur) for a in self.areas],
                   *[t.to(opacity=1.0, dur=dur) for t in self.end_labels])

    def _enter(self, dur=None, lag=None, ease=None):
        ax = self.ax
        d = dur or 2.2
        an = [From(ax.grid, opacity=0, dur=0.7, ease="out_cubic"),
              Par(*[From(t, opacity=0, dy=-8, dur=0.4) for t in ax.tick_labels.children], lag=0.03, delay=0.15),
              _Wipe(self, d, 0.4)]
        if ax.x_axis.visible:
            an.append(Draw(ax.x_axis, dur=0.7))
        if self.end_labels:
            an.append(Par(*[From(t, opacity=0, dx=-14, dur=0.5) for t in self.end_labels][::-1], lag=0.07,
                          delay=0.4 + d - 0.25))
        p = Par(*an)
        p._adds = (self,)
        return p
