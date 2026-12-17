"""Scene graph core: Node, Group, bounding boxes and layout.

Coordinates: the canvas is 1920x1080 units, origin at the centre, +x right, +y UP.
Every layout method (move_to, next_to, to_edge, bbox, .top, .center ...) speaks scene
coordinates regardless of nesting; x / y / scale / rotation are local to the parent.
"""
from __future__ import annotations

import copy as _copy
import inspect

import numpy as np
import skia

UP = np.array([0.0, 1.0])
DOWN = np.array([0.0, -1.0])
LEFT = np.array([-1.0, 0.0])
RIGHT = np.array([1.0, 0.0])
CENTER = ORIGIN = np.array([0.0, 0.0])
UL, UR, DL, DR = UP + LEFT, UP + RIGHT, DOWN + LEFT, DOWN + RIGHT


EPOCH = [0]   # bumped once per drawn frame; nodes stamp it when they change
UPDATERS = {}  # id -> node, for every node with an always() function (so frames never walk the whole tree)


class Frame:
    """The visible canvas. `frame.top`, `frame.left`, `frame.w` ... (scene units)."""
    w = 1920.0
    h = 1080.0
    margin = 90.0

    left = property(lambda s: -s.w / 2)
    right = property(lambda s: s.w / 2)
    top = property(lambda s: s.h / 2)
    bottom = property(lambda s: -s.h / 2)
    center = property(lambda s: np.array([0.0, 0.0]))


frame = Frame()


class BBox:
    """Axis-aligned box in scene coordinates (y up)."""
    __slots__ = ("left", "bottom", "right", "top")

    def __init__(self, left, bottom, right, top):
        self.left, self.bottom, self.right, self.top = left, bottom, right, top

    width = property(lambda s: s.right - s.left)
    height = property(lambda s: s.top - s.bottom)
    center = property(lambda s: np.array([(s.left + s.right) / 2, (s.bottom + s.top) / 2]))

    def anchor(self, d):
        """Point on the box for a direction: anchor(UP) = top centre, anchor(UL) = top-left corner."""
        return np.array([(self.left + self.right) / 2 + d[0] * self.width / 2,
                         (self.bottom + self.top) / 2 + d[1] * self.height / 2])

    def pad(self, p):
        return BBox(self.left - p, self.bottom - p, self.right + p, self.top + p)

    def __repr__(self):
        return f"BBox(x {self.left:.0f}..{self.right:.0f}, y {self.bottom:.0f}..{self.top:.0f})"


def pt(p):
    """Anything point-like -> np.array([x, y]). A Node resolves to its centre."""
    if isinstance(p, Node):
        return p.center
    if isinstance(p, BBox):
        return p.center
    a = np.asarray(p, dtype=float)
    return a[:2]


def _bbox_of(o) -> BBox:
    if isinstance(o, Node):
        return o.bbox
    if isinstance(o, BBox):
        return o
    p = pt(o)
    return BBox(p[0], p[1], p[0], p[1])


class Node:
    """Base of everything drawable. Transform + opacity + children."""

    _props = ("x", "y", "sx", "sy", "rotation", "opacity", "blur")
    _paint_props = ()        # names whose values are colours / gradients
    is_text = False
    _live = False            # True = redraw every frame (time-dependent drawing)

    def __init__(self, **kw):
        self.__dict__.update(
            parent=None, children=[], x=0.0, y=0.0, sx=1.0, sy=1.0, rotation=0.0, opacity=1.0, blur=0.0, z=0,
            visible=True,
            pivot=None,        # None = centre of own bounds; or (x, y) local
            reveal=None,       # (x0, y0, x1, y1) fractions of own bounds that stay visible
            clip=None,         # skia.Rect in local space, or a Shape (scene coords): draw only inside it
            mask=None,         # any node (scene coords): its alpha masks this one (soft edges, gradient fades)
            flatten=False,     # True = fade as one image (no see-through overlaps)
            blend=None,        # "add" | "screen" | "multiply" ...
            fixed=False,       # True = ignore the camera (HUD / titles)
            name=None, _updaters=[],
            _ch=EPOCH[0], _rv=-1, _pic=None, _pa=-1.0, _la=-1.0)   # change stamp, render stamp, cached picture
        if kw:
            self.set(**kw)

    def __setattr__(self, k, v):
        object.__setattr__(self, k, v)
        if k[0] != "_":
            e = EPOCH[0]
            n = self
            while n is not None:
                d = n.__dict__
                if d.get("_ch") == e:
                    break
                d["_ch"] = e
                n = d.get("parent")

    def _mark(self):
        """Flag this node (and its ancestors) as changed, so cached drawings are rebuilt."""
        e = EPOCH[0]
        n = self
        while n is not None:
            d = n.__dict__
            if d.get("_ch") == e:
                break
            d["_ch"] = e
            n = d.get("parent")

    # ------------------------------------------------------------ properties
    @property
    def scale(self):
        return self.sx

    @scale.setter
    def scale(self, v):
        if isinstance(v, (tuple, list, np.ndarray)):
            self.sx, self.sy = float(v[0]), float(v[1])
        else:
            self.sx = self.sy = float(v)

    @property
    def pos(self):
        return np.array([self.x, self.y])

    @pos.setter
    def pos(self, p):
        self.x, self.y = float(p[0]), float(p[1])

    def _owns(self, k):
        return k in self.__dict__ or hasattr(type(self), k)

    def _set_prop(self, k, v) -> bool:
        if self._owns(k):
            setattr(self, k, v)
            return True
        hit = False
        for c in self.children:
            hit = c._set_prop(k, v) or hit
        return hit

    def set(self, **kw):
        """Set any properties; style props on a Group reach every descendant. Chainable."""
        for k, v in kw.items():
            if k == "at":
                self.move_to(v)
            elif not self._set_prop(k, v) and (not self.children or not _is_style(k)):
                raise AttributeError(f"{type(self).__name__} has no property {k!r}")
        return self

    def _leaves_with(self, k):
        """Nodes (self or descendants) that own property k."""
        if self._owns(k):
            return [self]
        out = []
        for c in self.children:
            out.extend(c._leaves_with(k))
        return out

    # ------------------------------------------------------------ tree
    def add(self, *nodes):
        for n in _flat(nodes):
            if n.parent is not None:
                n.parent.children.remove(n)
            n.__dict__["parent"] = self
            self.children.append(n)
            n.__dict__["_ch"] = -2
            n._mark()
        return self

    def remove(self, *nodes):
        for n in _flat(nodes):
            if n.parent is self:
                self.children.remove(n)
                self._mark()
                n.parent = None
        return self

    def remove_self(self):
        if self.parent is not None:
            self.parent.remove(self)
        return self

    def leaves(self):
        if not self.children:
            return [self]
        out = []
        for c in self.children:
            out.extend(c.leaves())
        return out

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def copy(self):
        new = _copy.copy(self)
        new.__dict__ = dict(self.__dict__)
        new.parent = None
        new._updaters = list(self._updaters)
        if new._updaters:
            UPDATERS[id(new)] = new
        new.children = []
        for c in self.children:
            cc = c.copy()
            cc.parent = new
            new.children.append(cc)
        new._after_copy(self)
        return new

    def _after_copy(self, src):
        pass

    def __iter__(self):
        return iter(self.children)

    def __len__(self):
        return len(self.children)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return Selection(self.children[i])
        return self.children[i]

    # ------------------------------------------------------------ transforms
    def _pivot_local(self):
        if self.pivot is not None:
            return float(self.pivot[0]), -float(self.pivot[1])
        b = self._local_bounds()
        return (b.centerX(), b.centerY()) if b is not None else (0.0, 0.0)

    def _matrix(self) -> skia.Matrix:
        m = skia.Matrix.Translate(self.x, -self.y)
        if self.rotation != 0.0 or self.sx != 1.0 or self.sy != 1.0:
            px, py = self._pivot_local()
            m.preTranslate(px, py)
            if self.rotation:
                m.preRotate(-self.rotation)
            m.preScale(self.sx, self.sy)
            m.preTranslate(-px, -py)
        return m

    def _world(self) -> skia.Matrix:
        m = self._matrix()
        p = self.parent
        while p is not None:
            m = skia.Matrix.Concat(p._matrix(), m)
            p = p.parent
        return m

    def _parent_world(self) -> skia.Matrix:
        return self.parent._world() if self.parent is not None else skia.Matrix()

    def _own_bounds(self):
        return None

    def _local_bounds(self):
        r = self._own_bounds()
        r = skia.Rect.MakeLTRB(r.left(), r.top(), r.right(), r.bottom()) if r is not None else None
        for c in self.children:
            cb = c._local_bounds()
            if cb is None:
                continue
            cb = c._matrix().mapRect(cb)
            if r is None:
                r = cb
            else:
                r.join(cb)
        return r

    @property
    def bbox(self) -> BBox:
        b = self._local_bounds()
        w = self._world()
        if b is None:
            p = w.mapXY(0, 0)
            return BBox(p.x(), -p.y(), p.x(), -p.y())
        r = w.mapRect(b)
        return BBox(r.left(), -r.bottom(), r.right(), -r.top())

    center = property(lambda s: s.bbox.center)
    top = property(lambda s: s.bbox.anchor(UP))
    bottom = property(lambda s: s.bbox.anchor(DOWN))
    left = property(lambda s: s.bbox.anchor(LEFT))
    right = property(lambda s: s.bbox.anchor(RIGHT))
    width = property(lambda s: s.bbox.width)
    height = property(lambda s: s.bbox.height)

    def corner(self, d):
        return self.bbox.anchor(d)

    def to_world(self, p):
        """Local point (y up) -> scene coordinates."""
        q = self._world().mapXY(float(p[0]), -float(p[1]))
        return np.array([q.x(), -q.y()])

    def to_local(self, p):
        """Scene point -> this node's local coordinates."""
        ok, inv = _invert(self._world())
        q = inv.mapXY(float(p[0]), -float(p[1]))
        return np.array([q.x(), -q.y()])

    # ------------------------------------------------------------ layout (scene coords)
    def shift(self, *d):
        """shift(dx, dy) or shift(vector) in scene units."""
        v = pt(d[0]) if len(d) == 1 else np.array([float(d[0]), float(d[1])])
        if self.parent is not None:
            pw = self.parent._world()
            if not pw.isIdentity():
                ok, inv = _invert(pw)
                a = inv.mapVector(float(v[0]), -float(v[1]))
                v = np.array([a.x(), -a.y()])
        self.x += float(v[0])
        self.y += float(v[1])
        return self

    def move_to(self, *target, anchor=CENTER):
        """Put this node's centre (or the given anchor of its box) at a point / node."""
        t = pt(target[0]) if len(target) == 1 else np.array([float(target[0]), float(target[1])])
        return self.shift(t - self.bbox.anchor(anchor))

    at = move_to

    def next_to(self, other, direction=RIGHT, gap=24.0, align=CENTER):
        """Place beside `other`. align=UP/DOWN/LEFT/RIGHT lines up that edge instead of centres."""
        d = np.asarray(direction, dtype=float)
        ob = _bbox_of(other)
        al = np.asarray(align, dtype=float)
        return self.shift(ob.anchor(d + al) + _unit(d) * gap - self.bbox.anchor(-d + al))

    def align_to(self, other, direction):
        """Line up one edge (direction=LEFT/RIGHT/UP/DOWN) or the centre axis with `other`."""
        d = np.asarray(direction, dtype=float)
        delta = _bbox_of(other).anchor(d) - self.bbox.anchor(d)
        if d[0] == 0 and d[1] != 0:
            delta[0] = 0
        elif d[1] == 0 and d[0] != 0:
            delta[1] = 0
        return self.shift(delta)

    def to_edge(self, direction, margin=None):
        d = np.asarray(direction, dtype=float)
        m = frame.margin if margin is None else margin
        b = self.bbox
        delta = np.array([0.0, 0.0])
        if d[0]:
            delta[0] = d[0] * (frame.w / 2 - m) - b.anchor(d)[0]
        if d[1]:
            delta[1] = d[1] * (frame.h / 2 - m) - b.anchor(d)[1]
        return self.shift(delta)

    to_corner = to_edge

    def set_x(self, x):
        return self.shift(x - self.center[0], 0)

    def set_y(self, y):
        return self.shift(0, y - self.center[1])

    def fit(self, width=None, height=None):
        """Scale uniformly so the box fits inside width and/or height (never upscales past both)."""
        b = self.bbox
        f = []
        if width is not None and b.width > 0:
            f.append(width / b.width)
        if height is not None and b.height > 0:
            f.append(height / b.height)
        if f:
            k = min(f)
            self.sx *= k
            self.sy *= k
        return self

    def rotate(self, deg):
        self.rotation += deg
        return self

    def scale_by(self, k):
        self.sx *= k
        self.sy *= k
        return self

    def show(self):
        self.visible = True
        return self

    def hide(self):
        self.visible = False
        return self

    # ------------------------------------------------------------ per-frame logic
    def always(self, fn):
        """Run fn every frame. fn(node), fn(node, t) or fn(node, t, dt)."""
        n = len([p for p in inspect.signature(fn).parameters.values()
                 if p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)])
        self._updaters.append((fn, max(1, min(3, n))))
        UPDATERS[id(self)] = self
        return self

    def clear_always(self):
        self._updaters.clear()
        UPDATERS.pop(id(self), None)
        return self

    def _update(self, t, dt):
        for fn, n in self._updaters:
            fn(*((self, t, dt)[:n]))

    # ------------------------------------------------------------ animation entry points
    def to(self, dur=0.6, ease=None, delay=0.0, **props):
        """Tween properties: node.to(x=200, opacity=0.5, fill="red", dur=0.8)."""
        from .anim import Tween
        a = Tween(self, props, dur=dur, ease=ease, delay=delay)
        a._desc = f"{_label(self)}.to({', '.join(props)})"
        return a

    def animate(self, dur=0.6, ease=None, delay=0.0, arc=0.0):
        """Tween the result of layout calls: node.animate(0.8).next_to(other, DOWN).set(fill=RED). arc=0.25 bows the move."""
        from .anim import MethodAnim
        return MethodAnim(self, dur=dur, ease=ease, delay=delay, arc=arc)

    def enter(self, preset=None, **kw):
        """Entrance animation. See PRESETS in AGENTS.md (rise, fade, pop, draw, blur, wipe ...)."""
        from .presets import enter
        a = enter(self, preset, **kw)
        a._desc = f"{_label(self)}.enter({preset or ''})"
        return a

    def exit(self, preset=None, **kw):
        from .presets import exit_
        a = exit_(self, preset, **kw)
        a._desc = f"{_label(self)}.exit({preset or ''})"
        return a

    def pulse(self, scale=1.12, dur=0.5, **kw):
        from .presets import pulse
        return pulse(self, scale=scale, dur=dur, **kw)

    def wiggle(self, deg=6, dur=0.6, **kw):
        from .presets import wiggle
        return wiggle(self, deg=deg, dur=dur, **kw)

    def shake(self, amount=14, dur=0.5, **kw):
        from .presets import shake
        return shake(self, amount=amount, dur=dur, **kw)

    def flash(self, color=None, dur=0.6, **kw):
        from .presets import flash
        return flash(self, color=color, dur=dur, **kw)

    def ripple(self, color=None, rings=2, spread=70.0, **kw):
        """Animation: thin rings expand from the outline and fade (a 'ping')."""
        from .presets import ripple
        return ripple(self, color=color, rings=rings, spread=spread, **kw)

    def trace(self, color=None, dur=1.4, **kw):
        """Animation: a bright comet runs once around the outline (keep=True leaves it drawn)."""
        from .presets import trace
        return trace(self, color=color, dur=dur, **kw)

    def squash(self, amount=0.18, dur=0.5, **kw):
        """Animation: a quick jelly settle in place (squashes on its base, volume kept, one small rebound)."""
        from .presets import Squash
        return Squash(self, amount=amount, dur=dur, **kw)

    def burst(self, n=8, color=None, **kw):
        """Animation: short thin ticks pop out around the node and vanish (spread=140 fans them upward)."""
        from .presets import burst
        return burst(self, n=n, color=color, **kw)

    def spotlight(self, dim=0.18, dur=0.6, **kw):
        """Animation: dim everything else on screen; spotlight() (the function) with no nodes restores."""
        from .presets import spotlight
        return spotlight(self, dim=dim, dur=dur, **kw)

    # idle loops: start now, run until .still(); chainable, they compose with tweens and layout
    def float(self, amp=10.0, period=4.0, tilt=0.0):
        """Idle: gentle hovering drift until .still(). Returns the node."""
        from .motion import float_
        return float_(self, amp=amp, period=period, tilt=tilt)

    def breathe(self, amount=0.04, period=3.0):
        """Idle: slow scale in and out by +-amount. Returns the node."""
        from .motion import breathe
        return breathe(self, amount=amount, period=period)

    def sway(self, deg=4.0, period=4.0):
        """Idle: rock by +-deg degrees. Returns the node."""
        from .motion import sway
        return sway(self, deg=deg, period=period)

    def spin(self, period=8.0):
        """Idle: turn continuously, one turn per period seconds (negative = clockwise). Returns the node."""
        from .motion import spin
        return spin(self, period=period)

    def orbit(self, center=(0, 0), period=8.0, squash=1.0, turn=False, clockwise=False):
        """Idle: circle a point / node at the current distance (squash<1 = ellipse). Returns the node."""
        from .motion import orbit
        return orbit(self, center=center, period=period, squash=squash, turn=turn, clockwise=clockwise)

    def still(self, dur=0.6):
        """Ease every idle loop on this node to a stop. Returns the node."""
        from .motion import still
        return still(self, dur=dur)

    # ------------------------------------------------------------ drawing
    def _paint(self, canvas, alpha, rc):
        pass

    def _render(self, canvas, alpha, rc):
        if not self.visible:
            return
        a = alpha * self.opacity
        if a <= 0.003:
            return
        d = self.__dict__
        e = EPOCH[0]
        if d["_ch"] < d["_rv"] and not self._live and not _mask_moved(d):
            # unchanged since it was last drawn: replay (or record) a cached picture, skipping all Python work
            pic = d["_pic"]
            if pic is not None and d["_pa"] == a:
                canvas.drawPicture(pic)
                d["_rv"] = e
                return
            if not rc.rec and d["_la"] == a:
                rec = skia.PictureRecorder()
                rc.rec = True
                try:
                    self._draw(rec.beginRecording(_HUGE), a, rc)
                finally:
                    rc.rec = False
                pic = rec.finishRecordingAsPicture()
                d["_pic"], d["_pa"], d["_rv"] = pic, a, e
                canvas.drawPicture(pic)
                return
        else:
            d["_pic"] = None
        d["_la"], d["_rv"] = a, e
        self._draw(canvas, a, rc)
        if self._live:
            d["_ch"] = -2
            self._mark()

    def _draw(self, canvas, a, rc):
        n = canvas.save()
        canvas.concat(self._matrix())
        if self.clip is not None:
            if isinstance(self.clip, Node):
                _clip_to(canvas, self, self.clip)
            else:
                canvas.clipRect(self.clip, skia.ClipOp.kIntersect, True)
        if self.reveal is not None:
            b = self._local_bounds()
            if b is not None:
                x0, y0, x1, y1 = self.reveal
                p = 40 + 0.1 * max(b.width(), b.height())
                L, T, W, H = b.left() - p, b.top() - p, b.width() + 2 * p, b.height() + 2 * p
                canvas.clipRect(skia.Rect.MakeLTRB(L + x0 * W, T + (1 - y1) * H, L + x1 * W, T + (1 - y0) * H),
                                skia.ClipOp.kIntersect, True)
        if self.blur > 0.05 or self.blend or (self.flatten and a < 0.997):
            p = skia.Paint()
            if self.blur > 0.05:
                p.setImageFilter(skia.ImageFilters.Blur(self.blur, self.blur))
            if self.blend:
                p.setBlendMode(_BLEND[self.blend])
            if self.flatten:
                p.setAlphaf(a)
                a = 1.0
            # a tight layer (content + blur spread) instead of the whole frame: far cheaper, above all on CPU
            lb = self._local_bounds()
            if lb is not None:
                m = 3.0 * self.blur + 12.0 + (self.reveal is None and 40.0 or 0.0)
                lb = skia.Rect.MakeLTRB(lb.left() - m, lb.top() - m, lb.right() + m, lb.bottom() + m)
            canvas.saveLayer(lb, p)
        mask = self.__dict__.get("mask")
        if mask is not None:
            canvas.saveLayer(None, None)
        self._paint(canvas, a, rc)
        ch = self.children
        if ch:
            if any(c.z for c in ch):
                ch = sorted(ch, key=_zkey)
            for c in ch:
                c._render(canvas, a, rc)
        if mask is not None:
            _apply_mask(canvas, self, mask, rc)
        canvas.restoreToCount(n)

    def __repr__(self):
        return f"<{type(self).__name__}{' ' + self.name if self.name else ''}>"


def _label(n):
    s = getattr(n, "plain", None)
    if s:
        s = s.replace(chr(10), " ")
        return '"' + (s if len(s) <= 22 else s[:20] + "..") + '"'
    return n.name or type(n).__name__


_HUGE = skia.Rect.MakeLTRB(-1e6, -1e6, 1e6, 1e6)
_BLEND = {
    "add": skia.BlendMode.kPlus, "plus": skia.BlendMode.kPlus, "screen": skia.BlendMode.kScreen,
    "multiply": skia.BlendMode.kMultiply, "overlay": skia.BlendMode.kOverlay,
    "lighten": skia.BlendMode.kLighten, "darken": skia.BlendMode.kDarken,
    "difference": skia.BlendMode.kDifference, "soft_light": skia.BlendMode.kSoftLight,
}

_STYLE = {"fill", "stroke", "stroke_width", "color", "glow", "glow_color", "draw_start", "draw_end",
          "fill_opacity", "stroke_opacity", "dash", "shadow", "cap", "join"}


def _is_style(k):
    return k in _STYLE


def _zkey(n):
    return n.z


def _invert(m):
    inv = skia.Matrix()
    ok = m.invert(inv)
    return ok, inv


def _rel(node, other):
    """Matrix from `other`'s parent space to `node`'s drawing space (clip / mask nodes live in scene coords)."""
    ok, inv = _invert(node._world())
    return skia.Matrix.Concat(inv, other._parent_world())


def _clip_to(canvas, node, shape):
    m = skia.Matrix.Concat(_rel(node, shape), shape._matrix())
    path = getattr(shape, "path", None)
    if path is None:
        b = shape._local_bounds()
        path = skia.Path()
        if b is not None:
            path.addRect(b)
    out = skia.Path()
    path.transform(m, out)
    canvas.clipPath(out, skia.ClipOp.kIntersect, True)


def _apply_mask(canvas, node, mask, rc):
    """Keep what was drawn since the matching saveLayer only where `mask` is opaque (DstIn)."""
    canvas.save()
    canvas.concat(_rel(node, mask))
    canvas.saveLayer(None, skia.Paint(BlendMode=skia.BlendMode.kDstIn))
    mask._render(canvas, 1.0, rc)
    canvas.restore()
    canvas.restore()


def _mask_moved(d):
    """True when a clip / mask node changed since this node was last drawn (its cached picture is stale)."""
    rv = d["_rv"]
    for k in ("clip", "mask"):
        m = d.get(k)
        if m is not None and isinstance(m, Node) and (m._live or not m.__dict__["_ch"] < rv):
            return True
    return False


def _unit(d):
    # Diagonals keep their (1, 1) magnitude so gap applies on both axes.
    return np.array([np.sign(d[0]), np.sign(d[1])], dtype=float)


def _flat(items):
    out = []
    for i in items:
        if i is None:
            continue
        if isinstance(i, Node):
            out.append(i)
        else:
            out.extend(_flat(i))
    return out


class Group(Node):
    """Container. Group(a, b, c).arrange(DOWN, gap=30)"""

    def __init__(self, *children, **kw):
        super().__init__()
        self.add(*children)
        if kw:
            self.set(**kw)

    def arrange(self, direction=RIGHT, gap=24.0, align=CENTER):
        """Lay children out in a row/column, keeping the group where it is."""
        if not self.children:
            return self
        c0 = self.center
        prev = None
        for c in self.children:
            if prev is not None:
                c.next_to(prev, direction, gap, align)
            prev = c
        return self.move_to(c0) if len(self.children) > 1 else self

    def grid(self, cols, gap=24.0, align=CENTER):
        """Lay children out in a grid with `cols` columns. gap may be (gx, gy)."""
        if not self.children:
            return self
        gx, gy = (gap, gap) if np.isscalar(gap) else gap
        c0 = self.center
        boxes = [c.bbox for c in self.children]
        rows = [self.children[i:i + cols] for i in range(0, len(self.children), cols)]
        cw = [max(boxes[r * cols + c].width for r in range(len(rows)) if r * cols + c < len(boxes))
              for c in range(min(cols, len(boxes)))]
        rh = [max(boxes[r * cols + c].height for c in range(len(row))) for r, row in enumerate(rows)]
        y = 0.0
        for r, row in enumerate(rows):
            x = 0.0
            for c, node in enumerate(row):
                cell = BBox(x, y - rh[r], x + cw[c], y)
                node.move_to(cell.anchor(align), anchor=align)
                x += cw[c] + gx
            y -= rh[r] + gy
        return self.move_to(c0)


class Selection(Group):
    """A view over nodes that already live elsewhere (slices, text.find ...). Does not reparent."""

    def __init__(self, nodes=()):
        Node.__init__(self)
        self.__dict__["children"] = list(_flat(nodes))

    def add(self, *nodes):
        self.children.extend(_flat(nodes))
        return self

    def _matrix(self):
        return skia.Matrix()

    def _world(self):
        return skia.Matrix()

    def _local_bounds(self):
        r = None
        for c in self.children:
            cb = c._local_bounds()
            if cb is None:
                continue
            cb = c._world().mapRect(cb)
            if r is None:
                r = cb
            else:
                r.join(cb)
        return r

    def shift(self, *d):
        for c in self.children:
            c.shift(*d)
        return self

    def _set_prop(self, k, v):
        hit = False
        for c in self.children:
            hit = c._set_prop(k, v) or hit
        return hit

    def _leaves_with(self, k):
        out = []
        for c in self.children:
            out.extend(c._leaves_with(k))
        return out

    def _render(self, canvas, alpha, rc):
        pass

    def copy(self):
        return Group(*[c.copy() for c in self.children])
