"""Animation engine: tweens, from/out states, composites.

An Anim is ticked with the seconds elapsed since it was scheduled. Start values are
captured when it actually begins, so chained animations on one property compose.
"""
from __future__ import annotations

import math

import numpy as np

from . import color as C
from . import easing as E
from .node import Node, pt

_PAINT_KEYS = {"fill", "stroke", "color", "glow_color", "bg"}


def _flat(items):
    out = []
    for i in items:
        if i is None:
            continue
        if isinstance(i, (list, tuple)):
            out.extend(_flat(i))
        elif isinstance(i, Node):
            out.append(i.enter())
        else:
            out.append(i)
    return out


class Anim:
    default_ease = "smooth"

    def __init__(self, dur=0.6, ease=None, delay=0.0):
        self.dur = float(dur)
        self.ease = ease
        self.delay = float(delay)
        self._begun = False
        self._done = False
        self._adds = ()
        self._u = 0.0

    @property
    def total(self):
        return self.delay + self.dur

    def after(self, seconds):
        """Delay the start: a.after(0.3)."""
        self.delay += seconds
        return self

    def set_dur(self, d):
        self.dur = float(d)
        return self

    def nodes(self):
        return list(self._adds)

    def _prepare(self, scene):
        pass

    def begin(self):
        pass

    def update(self, a):
        pass

    def finish(self):
        pass

    def _tick(self, t):
        if self._done:
            return
        lt = t - self.delay
        if lt < -1e-9:
            return
        if not self._begun:
            self._begun = True
            self._ef = E.get(self.ease if self.ease is not None else self.default_ease)
            self.begin()
        if self.dur <= 1e-9 or lt >= self.dur - 1e-9:
            self._u = 1.0
            self.update(self._ef(1.0))
            self._done = True
            self.finish()
        else:
            self._u = max(0.0, lt / self.dur)      # raw (un-eased) progress, for secondary curves
            self.update(self._ef(self._u))


class Par(Anim):
    """Run animations together; lag staggers their starts (offsets= gives each start time explicitly)."""

    def __init__(self, *anims, lag=0.0, delay=0.0, offsets=None):
        super().__init__(0.0, None, delay)
        self.anims = _flat(anims)
        self.offsets = list(offsets) if offsets is not None else [i * lag for i in range(len(self.anims))]
        self.rate = 1.0
        self._span()

    def _span(self):
        self.dur = max((o + a.total for o, a in zip(self.offsets, self.anims)), default=0.0) / self.rate

    def set_dur(self, d):
        self.rate = 1.0
        self._span()
        if d > 0 and self.dur > 0:
            self.rate = self.dur / d
            self.dur = float(d)
        return self

    def nodes(self):
        out = list(self._adds)
        if not out:
            for a in self.anims:
                out.extend(a.nodes())
        return out

    def _prepare(self, scene):
        for a in self.anims:
            a._prepare(scene)

    def _tick(self, t):
        if self._done:
            return
        lt = (t - self.delay) * self.rate
        if lt < -1e-9:
            return
        done = True
        for o, a in zip(self.offsets, self.anims):
            a._tick(lt - o)
            done = done and a._done
        self._done = done


class Seq(Par):
    """Run animations one after another."""

    def __init__(self, *anims, gap=0.0, delay=0.0):
        Anim.__init__(self, 0.0, None, delay)
        self.anims = _flat(anims)
        self.offsets, t = [], 0.0
        for a in self.anims:
            self.offsets.append(t)
            t += a.total + gap
        self.rate = 1.0
        self._span()


def _subject(a):
    for k in ("node", "target", "_node", "a"):
        n = a.__dict__.get(k)
        if isinstance(n, Node):
            return n
    ns = a.nodes()
    return ns[0] if ns else None


def stagger(*anims, lag=0.06, delay=0.0, order=None):
    """Start animations one after another, `lag` seconds apart.

    order= starts them by where their nodes are instead of list order: "left" "right" "top" "bottom" (a wave
    sweeping from that side), "out" (from the middle), "in", "random", "center", "edges", or a point / node
    (a ripple spreading from it). The total spread stays lag * (n - 1).
        stagger(*[t.to(rotation=90, ease="spring") for t in tiles], lag=0.03, order=tiles[0])
    """
    if order is None:
        return Par(*anims, lag=lag, delay=delay)
    from .presets import _staggered
    flat = _flat(anims)
    units = [_subject(a) for a in flat]
    if any(u is None for u in units):
        raise ValueError("stagger(order=...) needs animations of nodes (node.to(...), node.enter() ...)")
    return _staggered(units, flat, order, False, lag, delay, len(flat))


class Wait(Anim):
    def __init__(self, dur=1.0):
        super().__init__(dur)


class Call(Anim):
    """Run a function at a point in a sequence: Seq(a, Call(lambda: x.hide()), b)."""

    def __init__(self, fn, delay=0.0):
        super().__init__(0.0, None, delay)
        self.fn = fn

    def finish(self):
        self.fn()


# ------------------------------------------------------------------ value interpolation
def _kind(k, s, e):
    if k in _PAINT_KEYS or isinstance(s, (str, C.Gradient)) or isinstance(e, (str, C.Gradient)) or s is None:
        return "paint"
    if isinstance(s, (int, float, np.floating, np.integer)) and isinstance(e, (int, float, np.floating, np.integer)):
        return "num"
    return "arr"


def _lerp(kind, s, e, a):
    if kind == "num":
        return s + (e - s) * a
    if kind == "paint":
        return C.lerp_paint(s, e, a)
    sa, ea = np.asarray(s, dtype=float), np.asarray(e, dtype=float)
    if sa.shape != ea.shape:
        return e if a >= 0.5 else s
    return sa + (ea - sa) * a


def _same(a, b):
    if a is b:
        return True
    try:
        if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
            return np.shape(a) == np.shape(b) and bool(np.all(np.asarray(a) == np.asarray(b)))
        return a == b
    except Exception:
        return False


class Tween(Anim):
    """node.to(x=.., y=.., scale=.., rotation=.., opacity=.., fill=.., stroke=.., dx=.., dy=.., <any prop>=..)

    smear=0.3 stretches the node along its direction of travel while it moves fast (and settles back to
    exactly its own shape when it stops) — a subtle cartoon-free sense of speed for big moves.
    """

    def __init__(self, target, props, dur=0.6, ease=None, delay=0.0):
        super().__init__(dur, ease, delay)
        self.target = target
        props = dict(props)
        self.smear = float(props.pop("smear", 0.0) or 0.0)
        self.props = props

    def begin(self):
        items = []
        t = self.target
        for k, v in self.props.items():
            if k == "scale" and not isinstance(v, (tuple, list)):
                pairs = [("sx", v), ("sy", v)]
            elif k == "scale":
                pairs = [("sx", v[0]), ("sy", v[1])]
            elif k == "pos":
                pairs = [("x", v[0]), ("y", v[1])]
            elif k in ("dx", "dy", "drot"):
                real = {"dx": "x", "dy": "y", "drot": "rotation"}[k]
                pairs = [(real, getattr(t, real) + v)]
            else:
                pairs = [(k, v)]
            for key, end in pairs:
                objs = t._leaves_with(key) if isinstance(t, Node) else [t]
                if not objs:
                    raise AttributeError(f"{type(t).__name__} has no animatable property {key!r}")
                for o in objs:
                    s = getattr(o, key)
                    items.append((o, key, s, end, _kind(key, s, end)))
        self.items = items
        self._sm = None
        if self.smear and isinstance(t, Node) and not ({"scale", "sx", "sy"} & set(self.props)):
            mv = {k: e - s for o, k, s, e, _ in items if o is t and k in ("x", "y")}
            dx, dy = mv.get("x", 0.0), mv.get("y", 0.0)
            if abs(dx) + abs(dy) > 1.0:
                self._sm = (t.sx, t.sy, abs(dx) >= abs(dy), math.hypot(dx, dy))

    def update(self, a):
        for o, k, s, e, kind in self.items:
            setattr(o, k, _lerp(kind, s, e, a))
        if self._sm is not None:
            sx, sy, horiz, dist = self._sm
            u, h = self._u, 0.01
            v = (self._ef(min(1.0, u + h)) - self._ef(max(0.0, u - h))) / (min(1.0, u + h) - max(0.0, u - h))
            speed = dist * abs(v) / max(self.dur, 1e-6)                    # px per second
            k = 0.0 if u >= 1.0 else self.smear * min(1.0, speed / 2400.0)
            n = self.target
            if horiz:
                n.sx, n.sy = sx * (1 + k), sy / math.sqrt(1 + k)
            else:
                n.sx, n.sy = sx / math.sqrt(1 + k), sy * (1 + k)


def _geom_props(n):
    cls = type(n)
    g = cls.__dict__.get("_geom_cache")
    if g is None:
        from .shapes import P
        g = tuple(k for klass in cls.__mro__ for k, v in vars(klass).items() if isinstance(v, P))
        cls._geom_cache = g
    return g


def snapshot(nodes):
    snap = []
    for n in nodes:
        keys = n._props + n._paint_props + _geom_props(n)
        snap.append({k: getattr(n, k) for k in keys})
    return snap


class MethodAnim(Anim):
    """node.animate(dur).move_to(...).set(fill=...)  — tweens from the current state to the state after the calls."""

    def __init__(self, node, dur=0.6, ease=None, delay=0.0):
        super().__init__(dur, ease, delay)
        self._node = node
        self._calls = []

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        def rec(*a, **k):
            self._calls.append((name, a, k))
            return self
        return rec

    def begin(self):
        nodes = list(self._node.walk())
        before = snapshot(nodes)
        for name, a, k in self._calls:
            attr = getattr(type(self._node), name, None)
            if callable(attr):
                getattr(self._node, name)(*a, **k)
            else:
                setattr(self._node, name, a[0])
        after = snapshot(nodes)
        self.items = []
        for n, b, f in zip(nodes, before, after):
            for k, s in b.items():
                e = f[k]
                if not _same(s, e):
                    setattr(n, k, s)
                    self.items.append((n, k, s, e, _kind(k, s, e)))

    def update(self, a):
        for o, k, s, e, kind in self.items:
            setattr(o, k, _lerp(kind, s, e, a))


# ------------------------------------------------------------------ entrances / exits
def _slide_setup(n, direction):
    """Masked slide: where the content starts (offset in parent units) and the fixed window, as reveal fractions."""
    b = n._local_bounds()
    if b is None:
        return None
    w, h = b.width(), b.height()
    p = 40 + 0.1 * max(w, h)                       # the padding Node._draw adds around reveal boxes
    m = 3.0
    for l in n.walk():
        sw = getattr(l, "stroke_width", 0.0) if getattr(l, "stroke", None) is not None else 0.0
        m = max(m, 2.0 + sw * 0.5 + 2.2 * float(getattr(l, "glow", 0.0) or 0.0) + float(getattr(l, "shadow", 0.0) or 0.0))
    m = min(m, p)
    W, H = w + 2 * p, h + 2 * p
    ux, uy = float(direction[0]), float(direction[1])
    tx, ty = ux * (w + 2 * m), uy * (h + 2 * m)       # local units the content travels
    r = math.radians(n.rotation)
    c, s_ = math.cos(r), math.sin(r)
    px, py = tx * n.sx, ty * n.sy
    off = (px * c - py * s_, px * s_ + py * c)
    base = ((p - m) / W, (p - m) / H, 1 - (p - m) / W, 1 - (p - m) / H)
    return off, (tx / W, ty / H), base


def _slide_reveal(base, f, k):
    """Window that stays put while the content is displaced by k * travel."""
    x0, y0, x1, y1 = base
    return (x0 - f[0] * k, y0 - f[1] * k, x1 - f[0] * k, y1 - f[1] * k)


class From(Anim):
    """Animate from an offset state INTO the node's current state (hidden until it starts).

    opacity / dx / dy / scale / rotation / blur / reveal give the starting offset.
    slide=(0, -1): the node slides out from behind an invisible edge (a masked reveal) coming from that side.
    """

    default_ease = "out_quart"

    def __init__(self, node, dur=0.7, ease=None, delay=0.0, opacity=None, dx=0.0, dy=0.0, scale=None,
                 rotation=0.0, blur=0.0, reveal=None, slide=None):
        super().__init__(dur, ease, delay)
        self.node = node
        self.o = (opacity, dx, dy, scale, rotation, blur, reveal)
        self.slide = slide

    def nodes(self):
        return list(self._adds) or [self.node]

    def _prepare(self, scene):
        n = self.node
        n.visible = True
        self.f = (n.x, n.y, n.sx, n.sy, n.rotation, n.opacity, n.blur)
        self._was_reveal = n.reveal
        self._sl = _slide_setup(n, self.slide) if self.slide is not None else None
        self.update(0.0)

    def update(self, a):
        n = self.node
        op, dx, dy, sc, rot, blur, rev = self.o
        fx, fy, fsx, fsy, frot, fop, fblur = self.f
        b = 1.0 - a
        if dx:
            n.x = fx + dx * b
        if dy:
            n.y = fy + dy * b
        if sc is not None:
            k = sc + (1.0 - sc) * a
            n.sx, n.sy = fsx * k, fsy * k
        if rot:
            n.rotation = frot + rot * b
        if op is not None:
            n.opacity = fop * (op + (1.0 - op) * max(0.0, min(1.0, a * 1.35)))
        if blur:
            n.blur = max(0.0, fblur + blur * b)
        if rev is not None:
            n.reveal = tuple(r + (t - r) * a for r, t in zip(rev, (0.0, 0.0, 1.0, 1.0)))
        if self._sl is not None:
            off, f, base = self._sl
            n.x, n.y = fx + dx * b + off[0] * b, fy + dy * b + off[1] * b
            n.reveal = _slide_reveal(base, f, b)

    def finish(self):
        if self.o[6] is not None or self._sl is not None:
            self.node.reveal = self._was_reveal


class Out(Anim):
    """Animate to an offset state, then hide the node (its transform is restored so it can re-enter).

    Motion follows the ease (accelerating away); opacity fades on its own smooth curve of time, so the node
    dissolves while it starts to move instead of blinking out at the end. slide=(0, 1) exits behind an edge.
    """

    default_ease = "in_quad"

    def __init__(self, node, dur=0.45, ease=None, delay=0.0, opacity=0.0, dx=0.0, dy=0.0, scale=None,
                 rotation=0.0, blur=0.0, reveal=None, remove=True, slide=None):
        super().__init__(dur, ease, delay)
        self.node = node
        self.o = (opacity, dx, dy, scale, rotation, blur, reveal)
        self.remove = remove
        self.slide = slide

    def begin(self):
        n = self.node
        self.s = (n.x, n.y, n.sx, n.sy, n.rotation, n.opacity, n.blur, n.reveal)
        self._sl = _slide_setup(n, self.slide) if self.slide is not None else None

    def update(self, a):
        n = self.node
        op, dx, dy, sc, rot, blur, rev = self.o
        sx0, sy0, ssx, ssy, srot, sop, sblur, _ = self.s
        if dx:
            n.x = sx0 + dx * a
        if dy:
            n.y = sy0 + dy * a
        if sc is not None:
            k = 1.0 + (sc - 1.0) * a
            n.sx, n.sy = ssx * k, ssy * k
        if rot:
            n.rotation = srot + rot * a
        if op is not None:
            f = _smooth01(self._u / 0.9) if self._u < 1.0 else 1.0
            n.opacity = sop * (1.0 + (op - 1.0) * max(f, min(1.0, a)))
        if blur:
            n.blur = sblur + blur * a
        if rev is not None:
            n.reveal = tuple(f + (r - f) * a for f, r in zip((0.0, 0.0, 1.0, 1.0), rev))
        if self._sl is not None:
            off, f, base = self._sl
            n.x, n.y = sx0 + dx * a + off[0] * a, sy0 + dy * a + off[1] * a
            n.reveal = _slide_reveal(base, f, a)

    def finish(self):
        n = self.node
        if self.remove:
            n.visible = False
            n.x, n.y, n.sx, n.sy, n.rotation, n.opacity, n.blur, n.reveal = self.s
        elif self._sl is not None:
            n.reveal = self.s[7]


def _smooth01(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


class Draw(Anim):
    """Stroke the outline on, then fade the fill in (the classic 'write' look)."""

    default_ease = "in_out_cubic"

    def __init__(self, shape, dur=1.0, ease=None, delay=0.0, width=None, reverse=False):
        super().__init__(dur, ease, delay)
        self.node = shape
        self.width = width
        self.reverse = reverse

    def nodes(self):
        return list(self._adds) or [self.node]

    def _prepare(self, scene):
        s = self.node
        s.visible = True
        self.orig = (s.stroke, s.stroke_width, s.stroke_opacity, s.fill_opacity, s.draw_end)
        self.temp = s.stroke is None or s.stroke_width <= 0
        self.has_fill = s.fill is not None
        if self.temp:
            b = s._own_bounds()
            ref = min(b.width(), b.height()) if b is not None else 100
            s.stroke = s.fill
            s.stroke_width = self.width or max(1.6, min(3.5, ref * 0.035))
            s.stroke_opacity = 1.0
        if not self.reverse:
            self.update(0.0)

    def update(self, a):
        s = self.node
        if self.reverse:
            a = 1.0 - a
        st, sw, so, fo, de = self.orig
        if self.has_fill:
            s.draw_end = de * min(1.0, a / 0.72)
            s.fill_opacity = fo * _smooth01((a - 0.45) / 0.55)
            if self.temp:
                s.stroke_opacity = 1.0 - _smooth01((a - 0.62) / 0.38)
        else:
            s.draw_end = de * a

    def finish(self):
        s = self.node
        st, sw, so, fo, de = self.orig
        if self.reverse:
            s.visible = False
        s.stroke, s.stroke_width, s.stroke_opacity, s.fill_opacity, s.draw_end = st, sw, so, fo, de


class Wave(Anim):
    """Offset a property and return: value = base + amp * shape(a). Used by pulse / wiggle / shake."""

    default_ease = "linear"

    def __init__(self, node, key, amp, shape, dur=0.5, delay=0.0, mul=False):
        super().__init__(dur, None, delay)
        self.node, self.key, self.amp, self.shape, self.mul = node, key, amp, shape, mul

    def begin(self):
        n = self.node
        self.base = (n.sx, n.sy) if self.key == "scale" else getattr(n, self.key)

    def update(self, a):
        v = self.amp * self.shape(a)
        n = self.node
        if self.key == "scale":
            n.sx, n.sy = self.base[0] * (1 + v), self.base[1] * (1 + v)
        else:
            setattr(n, self.key, self.base + v)


class MoveAlong(Anim):
    """Move a node along a shape's outline (or through a list of points, joined by a smooth curve).

    rotate=True turns it to follow the tangent (a number adds that many degrees, e.g. rotate=-90 for an
    arrow drawn pointing up); turns are smoothed so sharp corners do not snap. start / end are fractions of
    the path; end > 1 keeps going round a closed path (end=3 = three laps).
    """

    def __init__(self, node, path, dur=2.0, ease=None, delay=0.0, rotate=False, start=0.0, end=1.0):
        super().__init__(dur, ease, delay)
        if not hasattr(path, "point_at"):
            from .shapes import Curve
            path = Curve([tuple(pt(p)) for p in path])
        self.node, self.path, self.rotate, self.range = node, path, rotate, (start, end)
        self._ang = None

    def nodes(self):
        return [self.node]

    def _at(self, t):
        if self.range[1] > 1.0 or self.range[0] < 0.0:
            t = t % 1.0
        return t

    def update(self, a):
        t = self._at(self.range[0] + (self.range[1] - self.range[0]) * a)
        self.node.move_to(self.path.point_at(t))
        if self.rotate is not False and self.rotate is not None:
            off = 0.0 if self.rotate is True else float(self.rotate)
            ang = self.path.angle_at(t) + off
            if self._ang is not None:                       # shortest way round, lightly smoothed
                d = (ang - self._ang + 180.0) % 360.0 - 180.0
                ang = self._ang + (d if abs(d) < 25.0 or a >= 1.0 else d * 0.35)
            self._ang = ang
            self.node.rotation = ang


class Var:
    """A tweenable number for driving custom logic: v = Var(0); play(v.to(10, dur=2)); read v.value"""

    def __init__(self, value=0.0):
        self.value = value

    def to(self, value, dur=1.0, ease=None, delay=0.0):
        return Tween(self, {"value": value}, dur=dur, ease=ease, delay=delay)

    def __float__(self):
        return float(self.value)

    def __repr__(self):
        return f"Var({self.value})"
