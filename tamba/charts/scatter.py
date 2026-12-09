"""Scatter / bubble chart whose points glide between states (a Gapminder-style transition in one call)."""
from __future__ import annotations

import math

import numpy as np

from .. import color as C
from .. import easing as E
from ..anim import Anim, Par, From, Draw
from ..node import Group, LEFT, RIGHT, UP, DOWN
from ..shapes import Circle
from ..text import Text, compact
from .axes import Axes, nice_range, nice_step, tick_text


def _parse(v):
    """value -> (x, y, size, group)"""
    if isinstance(v, dict):
        return (float(v["x"]), float(v["y"]), float(v.get("size", 1.0)), v.get("group"))
    v = tuple(v)
    return (float(v[0]), float(v[1]), float(v[2]) if len(v) > 2 and v[2] is not None else 1.0,
            v[3] if len(v) > 3 else None)


def _log_ticks(lo, hi):
    """Tick values for a log axis between 10**lo and 10**hi: decades, plus 2 and 5 when the span is short."""
    a, b = math.floor(lo + 1e-9), math.ceil(hi - 1e-9)
    mult = (1, 2, 5) if b - a <= 3 else (1,)
    out = []
    for e in range(a, b + 1):
        for m in mult:
            v = m * 10 ** e
            if lo - 1e-9 <= math.log10(v) <= hi + 1e-9:
                out.append(v)
    return out


def _short(v):
    if v >= 1e3:
        return compact(v) if v >= 1e4 else f"{v / 1e3:g}K"
    return f"{v:g}"


class _Glide(Anim):
    """Move every bubble (and its label) from where it is to the next state."""

    default_ease = "in_out_cubic"

    def __init__(self, chart, targets, dur, ease, lag):
        super().__init__(dur + lag * max(0, len(targets) - 1), None, 0.0)
        self.chart, self.targets, self.one, self.lag = chart, targets, dur, lag
        self.ease_one = ease

    def begin(self):
        self._ef = E.linear
        self.ef = E.get(self.ease_one or "in_out_cubic")
        c = self.chart
        self.items = []
        for k, (i, (p, r)) in enumerate(self.targets.items()):
            b = c.bubbles[i]
            self.items.append((k, i, np.array([b.x, b.y]), np.asarray(p, dtype=float), b.r, r))
        pos = {i: (np.array([b.x, b.y]), b.r) for i, b in enumerate(c.bubbles)}
        for _, i, _, p1, _, r1 in self.items:
            pos[i] = (p1, r1)
        self.off0 = dict(c._off)
        self.off1 = c._layout_labels(pos)

    def update(self, a):
        c = self.chart
        t = a * self.dur
        for k, i, p0, p1, r0, r1 in self.items:
            u = self.ef(min(1.0, max(0.0, (t - k * self.lag) / max(self.one, 1e-9))))
            b = c.bubbles[i]
            b.x, b.y = p0 + (p1 - p0) * u
            b.r = r0 + (r1 - r0) * u
        for i in list(c.labels):
            k = next((it[0] for it in self.items if it[1] == i), 0)
            u = self.ef(min(1.0, max(0.0, (t - k * self.lag) / max(self.one, 1e-9))))
            o0, o1 = np.asarray(self.off0.get(i, self.off1[i])), np.asarray(self.off1[i])
            lab = c.labels[i]
            if np.hypot(*(o1 - o0)) > 30:      # changes side: fade out, jump, fade back in (never slides across)
                c._off[i] = tuple(o0 if u < 0.5 else o1)
                lab.__dict__.setdefault("_op", lab.opacity)
                lab.opacity = lab._op * abs(1 - 2 * u) ** 0.7
            else:
                c._off[i] = tuple(o0 + (o1 - o0) * u)
            c._place_label(i)

    def finish(self):
        for t in self.chart.labels.values():
            op = t.__dict__.pop("_op", None)
            if op is not None:
                t.opacity = op


class ScatterChart(Group):
    """ScatterChart({"China": (x, y), "India": (x, y, size, "Asia"), ...}, x=(lo, hi, step), y=(...), width=1300)

    Each point: (x, y[, size[, group]]) or dict(x=, y=, size=, group=). size -> bubble AREA (max radius = r_max).
    log_x / log_y: logarithmic axes (incomes, populations).  colors: {group or name: colour} (default: palette per group).
    labels: names to label directly (default: the 6 largest bubbles; "all" or [] also work).
    x_label / y_label: short axis titles.   fmt_x / fmt_y: tick formats.
    .ax .bubbles .names .labels(dict)
    set_data({...}, dur=2) glides every bubble to a new state;  highlight("A", "B") fades the rest and labels them;
    unhighlight();  annotate("A", "text");  ax.ref / ax.band work in data units (log axes: pass log10 values).
    Default enter(): axes draw, bubbles pop in left to right, labels follow.
    """

    def __init__(self, data, x=None, y=None, width=1300.0, height=640.0, log_x=False, log_y=False, r=9.0,
                 r_max=48.0, colors=None, labels=None, x_label=None, y_label=None, fmt_x=None, fmt_y=None,
                 size=24.0, opacity=0.62, **kw):
        super().__init__()
        self.names = [str(k) for k in data]
        pts = [_parse(v) for v in data.values()]
        self.log_x, self.log_y = log_x, log_y
        self.size = size
        xs = np.array([p[0] for p in pts])
        ys = np.array([p[1] for p in pts])
        self._has_size = any(len(tuple(v)) > 2 if not isinstance(v, dict) else "size" in v for v in data.values())
        self.smax = max(p[2] for p in pts) if self._has_size else 1.0
        self.r_min, self.r_max = r, r_max

        def rng(vals, spec, log):
            if spec is not None:
                if log:
                    return (math.log10(spec[0]), math.log10(spec[1]), 1.0)
                return tuple(spec) if len(spec) > 2 else (spec[0], spec[1], nice_step(spec[1] - spec[0], 5))
            if log:
                lv = np.log10(np.maximum(vals, 1e-12))
                return (math.floor(lv.min() * 2) / 2, math.ceil(lv.max() * 2) / 2, 1.0)
            pad = (vals.max() - vals.min()) * 0.08 or 1.0
            lo = 0.0 if vals.min() >= 0 and vals.min() < (vals.max() - vals.min()) * 0.5 else vals.min() - pad
            return nice_range(lo, vals.max() + pad, 5)

        xr, yr = rng(xs, x, log_x), rng(ys, y, log_y)

        def ticks(r, log, fmt):
            if not log:
                return None
            return {math.log10(v): (fmt(v) if callable(fmt) else fmt.format(v) if fmt else _short(v))
                    for v in _log_ticks(r[0], r[1])}

        self.ax = Axes(x=xr, y=yr, width=width, height=height, grid=True, tips=False, size=size * 0.92,
                       x_ticks=ticks(xr, log_x, fmt_x), y_ticks=ticks(yr, log_y, fmt_y),
                       x_fmt=None if log_x else fmt_x, y_fmt=None if log_y else fmt_y)
        self.ax.y_axis.visible = False
        self.ax.tick_marks.visible = False
        self.add(self.ax)
        self.titles = Group()
        if x_label:
            self.titles.add(Text(x_label, size=size, color=C.MUTED).move_to(width / 2, -height / 2 - size * 2.6,
                                                                            anchor=(1, 0)))
        if y_label:
            self.titles.add(Text(y_label, size=size, color=C.MUTED).move_to(-width / 2, height / 2 + size * 1.3,
                                                                            anchor=(-1, 0)))
        self.add(self.titles)

        groups = [p[3] for p in pts]
        gl = list(dict.fromkeys(g for g in groups if g is not None))
        gcol = dict(zip(gl, C.series(len(gl)))) if gl else {}
        if isinstance(colors, dict):
            gcol.update(colors)
        self.colors = []
        for name, g in zip(self.names, groups):
            col = (colors or {}).get(name) if isinstance(colors, dict) else None
            self.colors.append(col or gcol.get(g, C.ACCENT))
        self.groups = groups
        self.opacity_fill = opacity
        self.bubbles = []
        for name, p, col in zip(self.names, pts, self.colors):
            b = Circle(self._r(p[2]), fill=C.alpha(col, opacity), stroke=col, stroke_width=1.6)
            b.x, b.y = self._l(p[0], p[1])
            self.bubbles.append(b)
        self.dots = Group(*sorted(self.bubbles, key=lambda b: -b.r))
        self.ax.over.add(self.dots)
        if labels is None:
            order = sorted(range(len(pts)), key=lambda i: -pts[i][2])
            labels = [self.names[i] for i in order[:6]] if self._has_size else []
        elif labels == "all":
            labels = list(self.names)
        self.labels = {}
        self._off = {}
        self.label_layer = Group()
        self.ax.over.add(self.label_layer)
        for name in labels:
            self._make_label(self.names.index(str(name)), relayout=False)
        self._relayout()
        if kw:
            self.set(**kw)

    # ---------------------------------------------------------------- geometry
    def _r(self, s):
        if not self._has_size:
            return self.r_min
        return max(self.r_min * 0.55, math.sqrt(max(s, 0.0) / self.smax) * self.r_max)

    def _l(self, x, y):
        x = math.log10(max(x, 1e-12)) if self.log_x else x
        y = math.log10(max(y, 1e-12)) if self.log_y else y
        return self.ax.l(x, y)

    def c2p(self, x, y):
        """Data value -> scene point (log axes handled)."""
        return self.ax.to_world(self._l(x, y))

    def index(self, key):
        return key if isinstance(key, int) else self.names.index(str(key))

    def _make_label(self, i, show=True, relayout=True):
        if i in self.labels:
            return self.labels[i]
        t = Text(self.names[i], size=self.size, color=C.SOFT, weight=500, anchor="left")
        t._w = t.bbox.width
        t.visible = show
        self.labels[i] = t
        self.label_layer.add(t)
        if relayout:
            self._relayout()
        return t

    def _relayout(self):
        self._off = self._layout_labels({i: (np.array([b.x, b.y]), b.r) for i, b in enumerate(self.bubbles)})
        for i in self.labels:
            self._place_label(i)

    def _layout_labels(self, pos):
        """Choose a side for every label so it touches neither other labels nor other bubbles.
        pos: {bubble index: (centre, radius)} -> {label index: (dx_left_edge, dy_centre)}."""
        out, boxes = {}, []
        h = self.size * 0.8
        for i in sorted(self.labels, key=lambda i: -pos[i][1]):
            c, r = pos[i]
            w = self.labels[i]._w
            k = r * 0.7071
            cands = [(k + 6, k + 4), (r + 8, 0.0), (-k - 6 - w, k + 4), (-r - 8 - w, 0.0),
                     (k + 6, -k - 4), (-k - 6 - w, -k - 4), (-w / 2, r + 6 + h / 2), (-w / 2, -r - 6 - h / 2)]
            best, best_s = cands[0], None
            for n, (dx, dy) in enumerate(cands):
                l, rt = c[0] + dx - 3, c[0] + dx + w + 3
                bt, tp = c[1] + dy - h / 2 - 3, c[1] + dy + h / 2 + 3
                sc = 0.0
                for (L, R, B, T) in boxes:
                    ox, oy = min(rt, R) - max(l, L), min(tp, T) - max(bt, B)
                    if ox > 0 and oy > 0:
                        sc += ox * oy
                for j, (cj, rj) in pos.items():
                    if j == i:
                        continue
                    qx, qy = min(max(cj[0], l), rt), min(max(cj[1], bt), tp)
                    d = rj - math.hypot(cj[0] - qx, cj[1] - qy)
                    if d > 0:
                        sc += d * 6
                sc += max(0.0, rt - self.ax.w / 2 - 40) * 4 + max(0.0, tp - self.ax.h / 2) * 4 + n * 0.5
                if best_s is None or sc < best_s:
                    best, best_s = (dx, dy), sc
            out[i] = best
            dx, dy = best
            boxes.append((c[0] + dx, c[0] + dx + w, c[1] + dy - h / 2, c[1] + dy + h / 2))
        return out

    def _place_label(self, i):
        t = self.labels.get(i)
        if t is None:
            return
        b = self.bubbles[i]
        dx, dy = self._off.get(i, (b.r * 0.7071 + 6, b.r * 0.7071 + 4))
        t.x = b.x + dx
        t.y = b.y + dy

    # ---------------------------------------------------------------- animations
    def _enter(self, dur=None, lag=None, ease=None):
        ax = self.ax
        an = [From(ax.grid, opacity=0, dur=0.8, ease="out_cubic"), Draw(ax.x_axis, dur=0.7),
              Par(*[From(t, opacity=0, dy=-8, dur=0.4) for t in ax.tick_labels.children], lag=0.03, delay=0.2),
              Par(*[From(t, opacity=0, dur=0.6) for t in self.titles.children], delay=0.4)]
        order = sorted(range(len(self.bubbles)), key=lambda i: self.bubbles[i].x)
        n = len(order)
        lg = lag if lag is not None else min(0.05, 1.0 / max(n, 1))
        d = dur or 0.55
        an.append(Par(*[From(self.bubbles[i], scale=0.0, opacity=0, dur=d, ease="out_back") for i in order],
                      lag=lg, delay=0.45))
        t_end = 0.45 + lg * n
        labs = [t for t in self.labels.values() if t.visible]
        if labs:
            an.append(Par(*[From(t, opacity=0, dx=-8, dur=0.45) for t in labs], lag=0.06, delay=t_end * 0.7 + 0.2))
        p = Par(*an)
        p._adds = (self,)
        return p

    def set_data(self, data, dur=2.0, ease=None, lag=0.0):
        """Glide bubbles to new (x, y[, size]) values: dict by name. Names left out stay where they are."""
        tg = {}
        for k, v in data.items():
            i = self.index(str(k))
            x, y, s, _ = _parse(v)
            tg[i] = (self._l(x, y), self._r(s))
        an = _Glide(self, tg, dur, ease, lag)
        an._desc = "scatter.set_data()"
        return an

    def highlight(self, *keys, dim=0.16, dur=0.6, label=True):
        """Keep some bubbles bright (and labelled), fade the rest back."""
        idx = {self.index(k) for k in keys}
        an = []
        for i, b in enumerate(self.bubbles):
            an.append(b.to(opacity=1.0 if i in idx else dim, dur=dur, ease="in_out_cubic"))
            if i in idx:
                an.append(b.to(stroke_width=2.6, dur=dur))
        for i, t in self.labels.items():
            if i not in idx and t.visible:
                an.append(t.to(opacity=0.25, dur=dur))
        if label:
            for i in idx:
                fresh = i not in self.labels or not self.labels[i].visible
                t = self._make_label(i, show=True)
                t.color = C.FG
                an.append(From(t, opacity=0, dx=-8, dur=0.5, delay=dur * 0.4) if fresh else t.to(opacity=1.0, dur=dur))
        for i in idx:
            self.dots.children.remove(self.bubbles[i])
            self.dots.children.append(self.bubbles[i])
            self.dots._mark()
        p = Par(*an)
        p._desc = "scatter.highlight(" + ", ".join(str(k) for k in keys) + ")"
        return p

    def unhighlight(self, dur=0.6):
        an = [b.to(opacity=1.0, stroke_width=1.6, dur=dur) for b in self.bubbles]
        an += [t.to(opacity=1.0, dur=dur) for t in self.labels.values() if t.visible]
        return Par(*an)

    def annotate(self, key, text, direction=None, **kw):
        """Label + leader line from a bubble's edge. Play the result to show it."""
        from .notes import Note, auto_direction
        i = self.index(key)
        b = self.bubbles[i]
        p = np.array([b.x, b.y])
        d = direction if direction is not None else auto_direction(p, self.ax.w, self.ax.h)
        n = Note(p, text, d, gap=b.r + 4, dot=False, **kw)
        self.ax.over.add(n)
        return n
