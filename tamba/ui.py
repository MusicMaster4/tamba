"""Ready-made building blocks: headers, boxes, connectors, legends, stats, gauges, annotations, backdrops."""
from __future__ import annotations

import math

import numpy as np
import skia

from . import color as C
from .anim import Anim, Par, From, Draw, Tween
from .node import Node, Group, BBox, frame, pt, UP, DOWN, LEFT, RIGHT, CENTER, UL, UR, _bbox_of
from .shapes import Shape, Rect, Circle, Line, Arrow, Arc, Bar, Dot
from .text import Text, Counter, Heading, Subtitle, Label, Caption


# ------------------------------------------------------------------ small print
def Footer(text, **kw):
    """Small source line pinned bottom-left."""
    t = Caption(text, align="left", anchor="left", **{"size": 22, "color": C.DIM, **kw})
    t.fixed = True
    t.to_corner(DOWN + LEFT, margin=56)
    return t


# ------------------------------------------------------------------ boxes & connectors
class Box(Group):
    """Labelled rounded box for diagrams / cards. Box("API", icon="server", sub="FastAPI")

    .rect, .label (Text), .icon. w/h fix the size; otherwise it hugs the content with pad=(x, y).
    """

    def __init__(self, text="", w=None, h=None, pad=(34, 24), r=10, fill=None, stroke=None, stroke_width=1.5,
                 color=None, size=30, weight=450, icon=None, icon_color=None, sub=None, glow=0.0, **kw):
        super().__init__()
        self.label = Text(text, size=size, weight=weight, color=color or C.FG) if text else None
        self.sub = Text(sub, size=size * 0.72, color=C.MUTED) if sub else None
        self.icon = None
        txt = Group(*[t for t in (self.label, self.sub) if t is not None])
        if self.sub and self.label:
            self.sub.next_to(self.label, DOWN, size * 0.42, align=LEFT if icon else CENTER)
        content = Group()
        if icon:
            from .icons import Icon
            self.icon = Icon(icon, size=size * (1.9 if self.sub else 1.25), color=icon_color or color or C.FG,
                             weight=1.5)
            content.add(self.icon)
        if txt.children:
            content.add(txt)
        if len(content.children) == 2:
            txt.next_to(self.icon, RIGHT, size * 0.55)
        cb = content.bbox
        W = w if w is not None else cb.width + 2 * pad[0]
        H = h if h is not None else cb.height + 2 * pad[1]
        self.rect = Rect(W, H, r, fill=fill if fill is not None else C.alpha(C.FG, 0.035),
                         stroke=stroke if stroke is not None else C.DIM, stroke_width=stroke_width, glow=glow)
        content.move_to(0, 0)
        self.add(self.rect, content)
        self.content = content
        if kw:
            self.set(**kw)


def Pill(text, color=None, fill=None, size=26, **kw):
    """Small fully-rounded tag."""
    return Box(text, pad=(22, 13), r=999, size=size, weight=500, color=color or C.FG,
               fill=fill if fill is not None else C.SURFACE2, stroke=kw.pop("stroke", "#00000000"), **kw)


def _edge_point(node, toward, gap):
    c = pt(node)
    d = pt(toward) - c
    L = float(np.hypot(*d))
    if L < 1e-6:
        return c
    if isinstance(node, Circle):
        return c + d / L * (node.width / 2 + gap)
    b = _bbox_of(node).pad(gap)
    tx = (b.width / 2) / abs(d[0]) if abs(d[0]) > 1e-9 else float("inf")
    ty = (b.height / 2) / abs(d[1]) if abs(d[1]) > 1e-9 else float("inf")
    return c + d * min(tx, ty, 1.0)


def connect(a, b, bend=0.0, gap=12.0, arrow=True, both=False, color=None, width=3.0, **kw):
    """Arrow from the edge of node a to the edge of node b (works for boxes, circles, text, points)."""
    pa, pb = _edge_point(a, b, gap), _edge_point(b, a, gap)
    kw.setdefault("stroke", color or C.MUTED)
    kw.setdefault("stroke_width", width)
    return Arrow(pa, pb, bend=bend, both=both, head=None if arrow else 0, **kw)


# ------------------------------------------------------------------ legend / stats / gauges
class Legend(Group):
    """Legend([("Label", colour), ...], direction=DOWN). swatch: "dot" | "line" | "square"."""

    def __init__(self, items, direction=DOWN, size=28, gap=None, swatch="dot", color=None, **kw):
        super().__init__()
        self.rows = []
        for name, col in items:
            if swatch == "line":
                sw = Line((-16, 0), (16, 0), stroke=col, stroke_width=5)
            elif swatch == "square":
                sw = Rect(size * 0.62, size * 0.62, 5, fill=col)
            else:
                sw = Circle(size * 0.3, fill=col)
            t = Text(name, size=size, color=color or C.SOFT, weight=450)
            t.next_to(sw, RIGHT, size * 0.5)
            row = Group(sw, t)
            self.rows.append(row)
            self.add(row)
        horizontal = abs(np.asarray(direction)[0]) > 0
        self.arrange(direction, gap if gap is not None else (size * 1.3 if horizontal else size * 0.62),
                     align=CENTER if horizontal else LEFT)
        if kw:
            self.set(**kw)


class CountUp(Anim):
    """Counter runs from `start` to its current value (hidden prep: shows start immediately)."""

    default_ease = "out_cubic"

    def __init__(self, counter, start=0.0, dur=1.2, ease=None, delay=0.0):
        super().__init__(dur, ease, delay)
        self.c, self.start = counter, start

    def _prepare(self, scene):
        self.end = self.c.value
        self.c.value = self.start

    def update(self, a):
        self.c.value = self.start + (self.end - self.start) * a


class Stat(Group):
    """Big number with a label: Stat("Monthly users", 48200, fmt="compact", delta="+12.4%", good=True).

    .number (Counter), .label. Default enter(): rises in while counting up from 0.
    """

    def __init__(self, label, value, fmt="{:,.0f}", delta=None, good=True, size=96, align="left", color=None, **kw):
        super().__init__()
        al = {"left": LEFT, "center": CENTER, "right": RIGHT}[align]
        self.label = Caption(label, size=max(22, size * 0.3), align=align, anchor=align)
        self.number = Counter(value, fmt, size=size, weight=600, color=color or C.FG, anchor=align)
        self.number.next_to(self.label, DOWN, size * 0.3, align=al)
        self.add(self.label, self.number)
        self.delta = None
        if delta:
            col = C.GOOD if good else C.CRITICAL
            arrow = "▲" if str(delta).strip().startswith("+") else "▼" if str(delta).strip().startswith("-") else ""
            self.delta = Text(f"{arrow} {delta}".strip(), size=max(22, size * 0.27), weight=500, color=col,
                              anchor=align, font="sans")
            self.delta.next_to(self.number, DOWN, size * 0.3, align=al)
            self.add(self.delta)
        if kw:
            self.set(**kw)

    def _enter(self, dur=None, lag=None, ease=None):
        p = Par(self.label.enter("fade", dur=0.5),
                From(self.number, opacity=0, dy=-30, dur=0.7),
                CountUp(self.number, 0.0, dur or 1.4),
                self.delta.enter("rise", by=None, delay=0.7) if self.delta else None)
        p._adds = (self,)
        return p


class ProgressRing(Group):
    """Circular gauge. ProgressRing(0.72, r=130, width=20, color=TEAL); ring.to(value=0.9) animates it.

    Default enter(): the arc sweeps from 0 while the label counts.
    """

    _props = Group._props + ("value",)

    def __init__(self, value=0.0, r=130.0, width=20.0, color=None, track=None, label=True, fmt="{:.0f}%", size=None,
                 **kw):
        super().__init__()
        self.r = r
        self.track = Arc(r, 0, 360, stroke=track or C.SURFACE2, stroke_width=width)
        self.arc = Arc(r, 90, 90, stroke=color or C.gradient(*C.palette()), stroke_width=width)
        self.add(self.track, self.arc)
        self.number = None
        if label:
            self.number = Counter(0, fmt, size=size or r * 0.52, weight=600)
            self.add(self.number)
        self._value = 0.0
        self.value = value
        if kw:
            self.set(**kw)

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, v):
        self._value = float(v)
        self.arc.end = 90 - 360 * max(0.0, min(1.0, self._value))
        if self.number is not None:
            self.number.value = self._value * 100

    def _enter(self, dur=None, lag=None, ease=None):
        tgt = self._value

        class _Sweep(Anim):
            default_ease = "out_cubic"

            def _prepare(s, scene):
                self.value = 0.0

            def update(s, a):
                self.value = tgt * a
        p = Par(From(self, opacity=0, scale=0.9, dur=0.6), _Sweep(dur or 1.4, ease))
        p._adds = (self,)
        return p


class ProgressBar(Group):
    """Horizontal meter. ProgressBar(0.6, w=600, h=16); bar.to(value=0.9)."""

    _props = Group._props + ("value",)

    def __init__(self, value=0.0, w=600.0, h=16.0, color=None, track=None, **kw):
        super().__init__()
        self.w = w
        self.track = Rect(w, h, h / 2, fill=track or C.SURFACE2)
        self.bar = Bar(0.001, h, h / 2, grow="right", fill=color or C.ACCENT)
        self.bar.x = -w / 2
        self.add(self.track, self.bar)
        self._value = 0.0
        self.value = value
        if kw:
            self.set(**kw)

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, v):
        self._value = float(v)
        self.bar.w = max(0.001, self.w * max(0.0, min(1.0, self._value)))


# ------------------------------------------------------------------ annotations
def _line_boxes(node):
    """Bounding boxes per text line (a selection that wraps gives one box per line)."""
    if not isinstance(node, Node):
        return [_bbox_of(node)]
    leaves = [l for l in node.leaves() if hasattr(l, "ci")]
    if not leaves:
        return [node.bbox]
    rows = []
    for g in leaves:
        b = g.bbox
        cy = (b.top + b.bottom) / 2
        for r in rows:
            if abs(r[0] - cy) < max(4.0, b.height * 0.6):
                r[1].append(b)
                break
        else:
            rows.append([cy, [b]])
    return [BBox(min(b.left for b in bs), min(b.bottom for b in bs), max(b.right for b in bs),
                 max(b.top for b in bs)) for _, bs in rows]


def _per_line(node, make):
    parts = [make(b) for b in _line_boxes(node)]
    return parts[0] if len(parts) == 1 else Group(*parts)


def underline(node, color=None, width=6.0, gap=12.0, **kw):
    """Line under a node or text selection (enter it with "draw"). Wrapped text gets one line per row."""
    return _per_line(node, lambda b: Line((b.left, b.bottom - gap), (b.right, b.bottom - gap),
                                         stroke=color or C.ACCENT, stroke_width=width, **kw))


def strike(node, color=None, width=5.0, **kw):
    return _per_line(node, lambda b: Line((b.left - 6, (b.top + b.bottom) / 2), (b.right + 6, (b.top + b.bottom) / 2),
                                         stroke=color or C.RED, stroke_width=width, **kw))


def outline(node, pad=18.0, r=14.0, color=None, width=4.0, **kw):
    """Rounded frame around a node (enter it with "draw")."""
    b = _bbox_of(node)
    rc = Rect(b.width + 2 * pad, b.height + 2 * pad, r, fill=None, stroke=color or C.ACCENT, stroke_width=width, **kw)
    return rc.move_to(b.center)


def marker(node, color=None, pad=(12, 14), opacity=0.3, r=8.0, **kw):
    """Highlighter block behind a node or text selection (enter it with "wipe"). Drawn underneath (z=-1)."""
    def make(b):
        rc = Rect(b.width + 2 * pad[0], b.height + 2 * pad[1], r, fill=C.alpha(color or C.YELLOW, opacity), **kw)
        return rc.move_to(b.center)
    g = _per_line(node, make)
    g.z = -1
    return g


def callout(target, text, direction=UR, length=110.0, color=None, size=28, shelf=None, icon=None, **kw):
    """Leader line from a node/point to a short label: a diagonal, then a short level shelf the label sits on.

    Returns Group(dot, line, label) with .label. shelf=0 for a plain diagonal; icon="name" puts an icon first.
    """
    from .shapes import Curve
    d = np.asarray(direction, dtype=float)
    d = d / max(np.hypot(*d), 1e-9)
    p0 = _edge_point(target, pt(target) + d * 10000, 6) if isinstance(target, Node) else pt(target)
    p1 = p0 + d * length
    side = 1.0 if d[0] >= 0 else -1.0
    sh = (size * 1.1 if abs(d[1]) > 1e-6 else 0.0) if shelf is None else shelf
    p2 = p1 + np.array([side * sh, 0.0])
    col = color or C.SOFT
    dot = Dot(4, fill=col).move_to(p0)
    ln = Curve([p0, p1, p2] if sh > 0 else [p0, p1], smooth=False, stroke=col, stroke_width=1.75)
    lab = tag(None, text, icon=icon, color=col, size=size, **kw) if icon else Text(text, size=size, color=col, **kw)
    lab.next_to(p2, RIGHT if side > 0 else LEFT, size * 0.45)
    g = Group(dot, ln, lab)
    g.label = lab
    return g


def tag(node, text=None, icon=None, direction=DOWN, gap=16.0, size=26, color=None, icon_color=None, **kw):
    """Label anything with an icon and/or 1-2 words in one call: tag(planet, "Earth", icon="globe").

    Placed next to `node` (direction=DOWN/UP/LEFT/RIGHT); pass node=None to place it yourself.
    Returns Group(icon, text) with .icon and .text.
    """
    col = color or C.SOFT
    g = Group()
    g.icon = g.text = None
    if icon:
        from .icons import Icon
        g.icon = Icon(icon, size=size * 1.05, color=icon_color or col, weight=1.75)
        g.add(g.icon)
    if text:
        g.text = Text(text, size=size, color=col, weight=kw.pop("weight", 450), **kw)
        if g.icon is not None:
            g.text.next_to(g.icon, RIGHT, size * 0.38)
        g.add(g.text)
    if node is not None:
        g.next_to(node, direction, gap)
    return g


# ------------------------------------------------------------------ backdrops
class DotGrid(Shape):
    """Subtle dot-grid backdrop covering the frame. scene.add(DotGrid())"""

    def __init__(self, step=64.0, r=1.6, color=None, **kw):
        p = skia.Path()
        nx, ny = int(frame.w / 2 // step) + 1, int(frame.h / 2 // step) + 1
        for i in range(-nx, nx + 1):
            for j in range(-ny, ny + 1):
                p.addCircle(i * step, j * step, r)
        super().__init__(p, fill=color or C.alpha(C.WHITE, 0.09), **kw)
        self.fixed = True
        self.z = -100


class GridLines(Shape):
    """Subtle line-grid backdrop covering the frame."""

    def __init__(self, step=96.0, color=None, width=1.5, **kw):
        p = skia.Path()
        W, H = frame.w / 2, frame.h / 2
        x = 0.0
        while x <= W:
            for sx in ((x, -x) if x else (0.0,)):
                p.moveTo(sx, -H)
                p.lineTo(sx, H)
            x += step
        y = 0.0
        while y <= H:
            for sy in ((y, -y) if y else (0.0,)):
                p.moveTo(-W, sy)
                p.lineTo(W, sy)
            y += step
        super().__init__(p, stroke=color or C.alpha(C.WHITE, 0.045), stroke_width=width, **kw)
        self.fixed = True
        self.z = -100


def Glow(color=None, r=520.0, opacity=0.22, **kw):
    """Soft ambient light blob (radial gradient). Put one or two behind the content for depth."""
    col = color or C.ACCENT
    c = Circle(r, fill=C.radial(C.alpha(col, opacity), C.alpha(col, opacity * 0.35), C.alpha(col, 0.0)), **kw)
    c.z = -90
    return c
