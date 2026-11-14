"""Finishing touches for motion: glyph-matching rewrites, a pen head for lines being drawn, fading trails."""
from __future__ import annotations

from collections import deque

import numpy as np
import skia

from . import color as C
from .anim import Anim
from .gl import draw_segments
from .node import Node, UPDATERS
from .shapes import Shape


# ------------------------------------------------------------------ rewrite (matching glyphs travel, the rest cross-fade)
def _sig(s):
    p = s.path
    b = p.computeTightBounds()
    h = max(b.height(), 1e-3)
    return (p.countVerbs(), p.countPoints(), round(b.width() / h, 1)), h * abs(s._world().getScaleY())


def _glyphs(n):
    return [s for s in n.leaves() if isinstance(s, Shape) and s.path is not None and not s.path.isEmpty()]


class Rewrite(Anim):
    """Turn one piece of text / maths into another: glyphs both share glide to their new place, the rest fade.

    Used automatically by morph() when both nodes are Text or Math — e.g. morph(eq1, eq2).
    """

    default_ease = "in_out_cubic"

    def __init__(self, a, b, dur=1.0, ease=None, delay=0.0):
        super().__init__(dur, ease, delay)
        self.a, self.b = a, b

    def nodes(self):
        return [self.b]

    def _prepare(self, scene):
        self.b.visible = False

    def begin(self):
        a, b = self.a, self.b
        b.visible = True
        ga, gb = _glyphs(a), _glyphs(b)
        pool = {}
        for g in sorted(gb, key=lambda g: g.center[0]):
            pool.setdefault(_sig(g)[0], []).append(g)
        self.moves, self.outs, self.ins = [], [], []
        used = set()
        last = {}
        a.__dict__["_nolint"] = b.__dict__["_nolint"] = True
        for g in sorted(ga, key=lambda g: g.center[0]):
            sig, h = _sig(g)
            cands = pool.get(sig)
            state = (g.x, g.y, g.sx, g.sy, g.opacity, g.fill)
            if cands:
                # keep reading order: take the first twin to the right of the previous match (words stay
                # together instead of letters crossing), else the nearest one
                ahead = [c for c in cands if c.center[0] >= last.get(sig, -1e9) - 1]
                t = ahead[0] if ahead else min(cands, key=lambda c: float(np.hypot(*(c.center - g.center))))
                last[sig] = t.center[0]
                cands.remove(t)
                used.add(id(t))
                k = _sig(t)[1] / max(h, 1e-6)
                g.shift(t.center - g.center)
                end = (g.x, g.y)
                g.x, g.y = state[0], state[1]
                self.moves.append((g, state, end, k, t, t.opacity))
                t.opacity = 0.0
            else:
                self.outs.append((g, state))
        for t in gb:
            if id(t) not in used:
                self.ins.append((t, t.opacity, t.y))
                t.opacity = 0.0

    def update(self, u):
        for g, st, end, k, t, _ in self.moves:
            g.x = st[0] + (end[0] - st[0]) * u
            g.y = st[1] + (end[1] - st[1]) * u
            s = 1.0 + (k - 1.0) * u
            g.sx, g.sy = st[2] * s, st[3] * s
            if g.fill is not None and t.fill is not None:
                g.fill = C.lerp_paint(st[5], t.fill, u)
        fo = max(0.0, 1.0 - u * 2.2)                       # leave first ...
        for g, st in self.outs:
            g.opacity = st[4] * fo
            g.y = st[1] + 16 * u
        fi = max(0.0, min(1.0, (u - 0.45) / 0.55))         # ... arrive second
        for t, op, y in self.ins:
            t.opacity = op * fi
            t.y = y - 16 * (1 - fi)

    def finish(self):
        for g, st, end, k, t, top in self.moves:
            g.x, g.y, g.sx, g.sy, g.opacity, g.fill = st
            t.opacity = top
        for g, st in self.outs:
            g.x, g.y, g.sx, g.sy, g.opacity, g.fill = st
        for t, op, y in self.ins:
            t.opacity, t.y = op, y
        self.a.visible = False
        self.a.__dict__.pop("_nolint", None)
        self.b.__dict__.pop("_nolint", None)


def rewrite(a, b, dur=1.0, ease=None, delay=0.0):
    return Rewrite(a, b, dur=dur, ease=ease, delay=delay)


# ------------------------------------------------------------------ pen head
class Pen(Anim):
    """A small bright dot that rides the tip of a shape while it is being drawn (pair it with enter("draw")).

    self.play(curve.enter("draw", dur=2), Pen(curve, dur=2))  — charts add it for you.
    """

    default_ease = "linear"

    def __init__(self, shape, dur=1.0, delay=0.0, r=None, color=None, glow=10.0, host=None):
        super().__init__(dur, None, delay)
        self.host = host
        from .shapes import Circle
        self.shape = shape
        self.dot = Circle(r or max(4.0, shape.stroke_width * 1.15), fill=color or C.FG, glow=glow)
        self.dot.visible = False
        self.dot.z = 50
        self.dot.fixed = _is_fixed(shape)
        if host is not None:
            host.add(self.dot)

    def nodes(self):
        return [] if self.host is not None else [self.dot]

    def _prepare(self, scene):
        self.dot.visible = False

    def update(self, a):
        s, d = self.shape, self.dot
        e = s.draw_end
        if a >= 1.0 or e <= 0.0 or not s.visible:
            d.visible = False
            return
        d.visible = True
        d.move_to(s.point_at(e))
        d.opacity = min(1.0, a * 12.0, (1.0 - a) * 7.0) * s.opacity

    def finish(self):
        self.dot.remove_self()


def _is_fixed(n):
    while n is not None:
        if n.fixed:
            return True
        n = n.parent
    return False


# ------------------------------------------------------------------ trail
class Trail(Node):
    """A fading, tapering tail that follows a moving node: self.add(Trail(planet, length=50)).

    length = how many frames of history; width = px at the head; color defaults to the node's own colour.
    """

    _live = True

    def __init__(self, target, length=45, width=None, color=None, glow=0.0, opacity=0.8, **kw):
        self.target = target
        self.length, self.glow = int(length), glow
        self.hist = deque(maxlen=self.length)
        col = color if color is not None else getattr(target, "color", None)
        if col is None or isinstance(col, C.Gradient):
            leaf = next((s for s in target.leaves() if isinstance(getattr(s, "color", None), (str, tuple))), None)
            col = leaf.color if leaf is not None else C.FG
        self.rgba = C.rgba(col)
        b = target.bbox
        self.w = width if width is not None else max(2.0, min(b.width, b.height) * 0.45)
        super().__init__(**kw)
        self.opacity = opacity
        self.z = getattr(target, "z", 0) - 1
        self.always(Trail._sample)

    def _sample(self):
        t = self.target
        if t.visible and t.opacity > 0.01 and _attached(t):
            self.hist.append(tuple(t.center))
        elif self.hist:
            self.hist.popleft()

    def _paint(self, canvas, a, rc):
        n = len(self.hist)
        if n < 2:
            return
        p = np.asarray(self.hist, dtype=np.float32)
        q = self.to_local(p[0]) - p[0]                      # trail lives in scene space
        u = np.linspace(0.0, 1.0, n - 1, dtype=np.float32) * (n / self.length)
        data = np.empty((n - 1, 9), dtype=np.float32)
        data[:, 0], data[:, 1] = p[:-1, 0] + q[0], -(p[:-1, 1] + q[1])
        data[:, 2], data[:, 3] = p[1:, 0] + q[0], -(p[1:, 1] + q[1])
        data[:, 4:7] = self.rgba[:3]
        data[:, 7] = self.rgba[3] * u ** 1.6
        data[:, 8] = self.w * (0.15 + 0.85 * u)
        draw_segments(canvas, rc, data, alpha=a, glow=self.glow)


def _attached(n):
    while n.parent is not None:
        n = n.parent
    return bool(n.__dict__.get("_is_root"))
