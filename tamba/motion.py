"""Finishing touches for motion: glyph-matching rewrites, a pen head for lines being drawn, fading trails."""
from __future__ import annotations

import math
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


# ------------------------------------------------------------------ idle motion ("something is always moving")
import math as _m

_IDLE_CLASSES = {}


def _idle_class(cls):
    """A subclass whose matrix adds the idle offset on top of x / y / rotation / scale (so tweens still work)."""
    if getattr(cls, "_is_idle", False):
        return cls
    sub = _IDLE_CLASSES.get(cls)
    if sub is None:
        def _matrix(self):
            m = cls._matrix(self)
            off = self.__dict__.get("_idle_off")
            if off is not None:
                dx, dy, dr, ds = off
                if dr or ds:
                    px, py = self._pivot_local()
                    m.preTranslate(px, py)
                    if dr:
                        m.preRotate(-dr)
                    if ds:
                        m.preScale(1.0 + ds, 1.0 + ds)
                    m.preTranslate(-px, -py)
                if dx or dy:
                    m.postTranslate(dx, -dy)
            return m
        sub = type(cls.__name__, (cls,), {"_matrix": _matrix, "_is_idle": True, "__doc__": cls.__doc__,
                                          "__module__": cls.__module__})
        _IDLE_CLASSES[cls] = sub
    return sub


def _ease01(x):
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return x * x * (3 - 2 * x)


def _idle_tick(n, t, dt):
    d = n.__dict__
    specs = d.get("_idle")
    if not specs:
        return
    if d.get("_idle_owner") != id(n):                # a copy(): give it its own phases
        specs = d["_idle"] = [dict(sp) for sp in specs]
        d["_idle_owner"] = id(n)
    dx = dy = dr = ds = 0.0
    keep = []
    for sp in specs:
        if sp["t0"] is None:
            sp["t0"] = t
            if sp["ph"] is None:                     # phase from where the node is: neighbours never move in
                c = n.center                         # lockstep, and every render process agrees
                sp["ph"] = sp["ph0"] = (math.sin(c[0] * 12.9898 + c[1] * 78.233 + sp["seed"]) * 43758.5453) % _m.tau
        env = _ease01((t - sp["t0"]) / sp["ramp"])
        if sp.get("stop") is not None:
            if sp["stop"] < 0:
                sp["stop"] = t
            env *= 1.0 - _ease01((t - sp["stop"]) / sp["out"])
            if env <= 0.0:
                if sp["kind"] == "spin":
                    n.rotation += sp["ang"]
                elif sp["kind"] == "orbit" and "last" in sp:
                    n.shift(*sp["last"])
                continue
        keep.append(sp)
        k = sp["kind"]
        if k == "spin":
            sp["ang"] += dt * 360.0 / sp["period"] * env * sp["dir"]
            dr += sp["ang"]
            continue
        sp["ph"] += dt * _m.tau / sp["period"]
        ph = sp["ph"]
        if k == "float":
            a = sp["amp"] * env
            dy += a * _m.sin(ph)
            dx += a * 0.4 * _m.sin(ph * 0.618 + 1.3)
            dr += sp["tilt"] * env * _m.sin(ph * 0.8 + 0.5)
        elif k == "breathe":
            ds += sp["amp"] * env * _m.sin(ph)
        elif k == "sway":
            dr += sp["amp"] * env * _m.sin(ph)
        elif k == "orbit":
            c = sp["center"]
            c = np.asarray(c.center if isinstance(c, Node) else c, dtype=float)
            base = sp.setdefault("base", np.asarray(n.center, dtype=float) - np.asarray(d.get("_idle_off", (0, 0, 0, 0))[:2]))
            r = base - c
            sp["ang"] += dt * _m.tau / sp["period"] * env * sp["dir"]
            ang = sp["ang"]
            ca, sa = _m.cos(ang), _m.sin(ang)
            q = np.array([r[0] * ca - r[1] * sa, r[0] * sa + r[1] * ca])
            off = (q - r) * np.array([1.0, sp["squash"]])
            sp["last"] = (float(off[0]), float(off[1]))
            dx += float(off[0])
            dy += float(off[1])
            if sp["turn"]:
                dr += _m.degrees(ang)
    d["_idle"] = keep
    d["_idle_off"] = (dx, dy, dr, ds)
    n._mark()


def idle(node, kind, period, ramp=0.8, **spec):
    """Attach a looping idle motion to a node (it composes with tweens and layout). Returns the node."""
    if not node.__dict__.get("_idle"):
        node.__dict__["_idle"] = []
        node.__dict__["_idle_owner"] = id(node)
    if not getattr(type(node), "_is_idle", False):
        object.__setattr__(node, "__class__", _idle_class(type(node)))
    if not node.__dict__.get("_idle_on"):
        node.__dict__["_idle_on"] = True
        node.always(_idle_tick)
    k = len(node.__dict__["_idle"])
    node.__dict__["_idle"].append(dict(kind=kind, period=float(period), ramp=max(1e-3, ramp), t0=None,
                                       ph=None, ph0=0.0, seed=k * 1.7, ang=0.0, stop=None, out=0.6, **spec))
    return node


def float_(node, amp=10.0, period=4.0, tilt=0.0):
    """Gentle hovering drift (vertical bob + slower sideways sway). node.float(amp=12, period=5)."""
    return idle(node, "float", period, amp=float(amp), tilt=float(tilt))


def breathe(node, amount=0.04, period=3.0):
    """Slow scale in and out by +-amount: node.breathe(0.05)."""
    return idle(node, "breathe", period, amp=float(amount))


def sway(node, deg=4.0, period=4.0):
    """Rock back and forth by +-deg degrees around the pivot."""
    return idle(node, "sway", period, amp=float(deg))


def spin(node, period=8.0):
    """Turn continuously, one turn per `period` seconds (negative = clockwise)."""
    return idle(node, "spin", abs(period) or 1.0, dir=-1.0 if period < 0 else 1.0)


def orbit(node, center=(0, 0), period=8.0, squash=1.0, turn=False, clockwise=False):
    """Circle around a point or node (radius = current distance). squash<1 flattens it into an ellipse."""
    return idle(node, "orbit", period, center=center, squash=float(squash), turn=bool(turn),
                dir=-1.0 if clockwise else 1.0)


def still(node, dur=0.6):
    """Ease every idle motion on this node to a stop."""
    for sp in node.__dict__.get("_idle") or ():
        if sp["stop"] is None:
            sp["stop"], sp["out"] = -1.0, max(1e-3, dur)
    return node
