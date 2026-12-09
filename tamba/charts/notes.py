"""Annotations that live on charts: a short label with a leader line, reference lines and bands.

They are created hidden and appear when you play them:  self.play(chart.annotate("China", "6x since 2015")).
"""
from __future__ import annotations

import numpy as np

from .. import color as C
from ..anim import Anim, Par, From, Draw
from ..node import Group, UP, DOWN, LEFT, RIGHT
from ..shapes import Curve, Circle, Line, Rect
from ..text import Text


class _Show(Anim):
    """Make a node visible when the animation is scheduled."""

    def __init__(self, node, delay=0.0):
        super().__init__(0.0, None, delay)
        self.node = node

    def _prepare(self, scene):
        self.node.visible = True


def _dir(direction):
    d = np.asarray(direction, dtype=float)
    return np.sign(d)


class Note(Group):
    """A short label with a thin leader line that points at a spot (made by chart.annotate / ax.annotate).

    The node starts hidden: play it (self.play(note)) to draw the leader and fade the text in; note.exit() removes it.
    .leader .text .dot
    """

    def __init__(self, point, text, direction=(1, 1), length=64.0, size=26.0, color=None, dot=True,
                 max_width=380.0, line_color=None, gap=6.0, halo=True, **kw):
        super().__init__()
        p = np.asarray(point, dtype=float)
        d = _dir(direction)
        lc = line_color or C.MUTED
        if d[0] == 0:          # straight up / down: vertical leader, text centred above / below
            sy = d[1] if d[1] != 0 else 1.0
            a = p + np.array([0.0, sy * gap])
            b = p + np.array([0.0, sy * (gap + length)])
            pts = [a, b]
            t = Text(text, size=size, color=color or C.SOFT, max_width=max_width, line_height=1.22, align="center")
            t.move_to(b[0], b[1] + sy * size * 0.45, anchor=DOWN if sy > 0 else UP)
        else:
            sx = d[0]
            sy = d[1]
            a = p + np.array([sx, sy]) * gap * 0.7
            e = p + np.array([sx * length * 0.55, sy * length * 0.75])
            f = e + np.array([sx * 26.0, 0.0])
            pts = [a, e, f] if sy != 0 else [p + np.array([sx * gap, 0.0]), p + np.array([sx * (gap + length), 0])]
            end = pts[-1]
            al = "left" if sx > 0 else "right"
            t = Text(text, size=size, color=color or C.SOFT, max_width=max_width, line_height=1.22, align=al)
            t.move_to(end[0] + sx * 12, end[1], anchor=LEFT if sx > 0 else RIGHT)
            if len(t.lines) > 1:   # one line sits on the leader; the rest grow away from the data
                t.y -= t.lines[-1].y if sy > 0 else t.lines[0].y
        self.leader = Curve(np.array(pts), smooth=False, stroke=lc, stroke_width=2.0)
        self.text = t
        self.halo = None
        if halo:     # a background-coloured outline behind the words keeps them legible over marks
            self.halo = t.copy()
            self.halo.color = C.BG
            self.halo.set(stroke=C.BG, stroke_width=9.0)
            self.halo._nolint = True      # not a second label for the layout checker
        self.label = Group(*([self.halo] if self.halo is not None else []), t)
        self.dot = Circle(5.0, fill=C.FG, stroke=C.BG, stroke_width=3.0) if dot else None
        if self.dot is not None:
            self.dot.x, self.dot.y = p
        self.add(self.leader, self.label, *([self.dot] if self.dot is not None else []))
        self.visible = False
        if kw:
            self.set(**kw)

    def _enter(self, dur=None, lag=None, ease=None):
        d = dur or 0.5
        an = [_Show(self)]
        if self.dot is not None:
            an.append(From(self.dot, opacity=0, scale=0.2, dur=0.35, ease="out_back"))
        an.append(Draw(self.leader, dur=d, delay=0.05, ease="out_cubic"))
        sx = -1 if self.text.x < self.leader.path.getBounds().centerX() else 1
        an.append(From(self.label, opacity=0, dx=-12 * sx, dur=0.55, delay=d * 0.6, ease="out_cubic"))
        p = Par(*an)
        p._adds = (self,)
        p._desc = f'annotate "{self.text.plain[:30]}"'
        return p


class Tag(Group):
    """A short label set inside a mark (e.g. at the end of a long bar), used when there is no room beside it.
    Play it to show it."""

    def __init__(self, point, text, size=26.0, color=None, anchor="right", **kw):
        super().__init__()
        self.text = Text(text, size=size, color=color or C.BG, weight=650, anchor=anchor)
        self.text.move_to(point[0], point[1], anchor=RIGHT if anchor == "right" else LEFT)
        self.add(self.text)
        self.visible = False
        if kw:
            self.set(**kw)

    def _enter(self, dur=None, lag=None, ease=None):
        p = Par(_Show(self), From(self.text, opacity=0, dx=-10, dur=dur or 0.5, ease="out_cubic"))
        p._adds = (self,)
        p._desc = f'tag "{self.text.plain[:30]}"'
        return p


class Band(Group):
    """A tinted span on a chart (a period, a target range) with an optional small label. Play it to show it.
    .rect .label"""

    def __init__(self, x0, y0, x1, y1, label=None, color=None, opacity=0.07, size=22.0, vertical=True,
                 label_at="top", **kw):
        super().__init__()
        l, r = min(x0, x1), max(x0, x1)
        b, t = min(y0, y1), max(y0, y1)
        col = color or C.FG
        self.rect = Rect(r - l, t - b, 0, fill=C.alpha(col, opacity))
        self.rect.x, self.rect.y = (l + r) / 2, (b + t) / 2
        self.edges = Group(Line((l, b), (l, t), stroke=C.alpha(col, opacity * 2.2), stroke_width=1.5),
                           Line((r, b), (r, t), stroke=C.alpha(col, opacity * 2.2), stroke_width=1.5)) \
            if vertical else Group(Line((l, b), (r, b), stroke=C.alpha(col, opacity * 2.2), stroke_width=1.5),
                                   Line((l, t), (r, t), stroke=C.alpha(col, opacity * 2.2), stroke_width=1.5))
        self.add(self.rect, self.edges)
        self.label = None
        if label:
            lab = Text(label, size=size, color=C.SOFT if color is None else col, weight=500)
            if vertical:
                lab.move_to((l + r) / 2, t + 14, anchor=DOWN) if label_at == "top" else \
                    lab.move_to((l + r) / 2, t - 18, anchor=UP)
            else:
                lab.move_to(r - 12, t - 12, anchor=(1, 1))
            self.label = lab
            self.add(lab)
        self.vertical = vertical
        self.visible = False
        if kw:
            self.set(**kw)

    def _enter(self, dur=None, lag=None, ease=None):
        d = dur or 0.7
        rev = (0.5, 0.0, 0.5, 1.0) if self.vertical else (0.0, 0.5, 1.0, 0.5)
        an = [_Show(self), From(self.rect, reveal=rev, dur=d, ease="out_cubic"),
              From(self.edges, opacity=0, dur=d)]
        if self.label is not None:
            an.append(From(self.label, opacity=0, dy=-10, dur=0.5, delay=d * 0.5))
        p = Par(*an)
        p._adds = (self,)
        p._desc = "band"
        return p


class Ref(Group):
    """A reference line across a chart (average, target, threshold) with a small label at its end.
    Play it to show it.  .line .label"""

    def __init__(self, a, b, label=None, color=None, size=22.0, dash=(8, 8), side="end", **kw):
        super().__init__()
        a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
        col = color or C.SOFT
        self.line = Line(a, b, stroke=col, stroke_width=2.0, dash=dash)
        self.add(self.line)
        self.label = None
        if label:
            lab = Text(label, size=size, color=col, weight=500)
            horiz = abs(b[1] - a[1]) < abs(b[0] - a[0])
            if horiz:      # label sits just above the right end of the line
                lab.move_to(b[0], b[1] + 12, anchor=(1, -1))
            else:          # label just right of the top end
                lab.move_to(b[0] + 10, b[1], anchor=(-1, 1))
            self.label = lab
            self.add(lab)
        self.visible = False
        if kw:
            self.set(**kw)

    def _enter(self, dur=None, lag=None, ease=None):
        d = dur or 0.7
        an = [_Show(self), Draw(self.line, dur=d, ease="out_cubic")]
        if self.label is not None:
            an.append(From(self.label, opacity=0, dur=0.5, delay=d * 0.6))
        p = Par(*an)
        p._adds = (self,)
        p._desc = "reference line"
        return p


def clear_direction(p, obstacles, w, h, text, kw=None, dirs=((1, 1), (-1, 1), (1, -1), (-1, -1))):
    """(direction, leader length) whose label box covers the fewest obstacle points (data marks) and stays inside
    the w x h plot (centred on 0)."""
    kw = {k: v for k, v in (kw or {}).items() if k in ("size", "max_width", "gap")}
    obs = np.asarray(obstacles, dtype=float).reshape(-1, 2)
    best, best_s = (dirs[0], 64.0), None
    k = 0
    for length in (64.0, 130.0):
        for d in dirs:
            n = Note(p, text, d, length=length, **kw)
            b = n.text.bbox
            pad = 14.0
            l, r, bt, tp = b.left - pad, b.right + pad, b.bottom - pad, b.top + pad
            hit = 0
            if len(obs):
                hit = int(np.sum((obs[:, 0] > l) & (obs[:, 0] < r) & (obs[:, 1] > bt) & (obs[:, 1] < tp)))
                seg = n.leader._points
                for a in np.linspace(0.15, 1, 6):
                    q = seg[0] + (seg[-1] - seg[0]) * a
                    hit += int(np.sum(np.hypot(obs[:, 0] - q[0], obs[:, 1] - q[1]) < 10)) * 2
            out = max(0.0, b.right - w / 2) + max(0.0, -w / 2 - b.left) + max(0.0, b.top - h / 2 + 10) +                 max(0.0, -h / 2 + 20 - b.bottom)
            s = hit * 10 + out * 12 + k * 0.5
            k += 1
            if best_s is None or s < best_s:
                best, best_s = (d, length), s
    return best


def auto_direction(p, w, h):
    """Leader direction for a point at local p inside a w x h plot centred on 0: away from the nearest edges."""
    sx = -1.0 if p[0] > w * 0.18 else 1.0
    sy = -1.0 if p[1] > h * 0.32 else 1.0
    return (sx, sy)
