"""Ready-made entrances, exits and emphasis. node.enter("rise"), text.enter("write"), node.exit("fade") ...

ENTER presets (any node):  fade rise drop from_left from_right from_top from_bottom pop grow zoom blur spin
                           draw wipe wipe_left wipe_up wipe_down slide slide_up/down/left/right show
                           land (falls in under gravity, squashes on contact, settles)
Text-only:                 chars words lines typewriter write mask scramble  (plus any preset with by="chars"|"words"|"lines")
EXIT presets:              fade fall rise shrink zoom blur to_left to_right to_top to_bottom wipe slide_* undraw
Options: dur, ease, delay, lag (stagger), by ("chars"|"words"|"lines"|"children"|"leaves"),
         reverse / order= stagger order: "center" "edges" "random" "reverse" (by list position) or
         "left" "right" "top" "bottom" "out" "in" / a point / a node (a spatial wave; order alone implies by="children")
Emphasis: pulse wiggle shake flash ripple trace spotlight squash burst;  choreography: follow (+ anim.stagger(order=))
Craft:    node.to(.., arc=0.25) bends a move into an arc, lean=8 tilts into it, smear=0.3 stretches along it;
          ease="steps(6)" holds poses, anim.stepped(12) runs any animation "on twos"
"""
from __future__ import annotations

import math
import random

from . import color as C
from .anim import Anim, Par, From, Out, Draw, Wave, Tween

# name -> From kwargs.  d = travel distance factor (scaled to the unit's size, clamped).
# Tuned for a calm, decisive feel: short travel, fast ease-out landings, a hint of spring on scale-ins,
# exits shorter than entrances. Durations are part of the contract (scenes time against them): keep them.
ENTER = {
    "fade": dict(opacity=0, dur=0.5, ease="out_cubic"),
    "rise": dict(opacity=0, d=(0, -1), dur=0.7, ease="out_quint"),
    "drop": dict(opacity=0, d=(0, 1), dur=0.7, ease="out_quint"),
    "from_left": dict(opacity=0, d=(-2.2, 0), dur=0.8, ease="emphasized"),
    "from_right": dict(opacity=0, d=(2.2, 0), dur=0.8, ease="emphasized"),
    "from_top": dict(opacity=0, d=(0, 2.2), dur=0.8, ease="emphasized"),
    "from_bottom": dict(opacity=0, d=(0, -2.2), dur=0.8, ease="emphasized"),
    "pop": dict(opacity=0, scale=0.6, dur=0.6, ease="spring"),
    "grow": dict(opacity=0, scale=0.0, dur=0.6, ease="out_quint"),
    "zoom": dict(opacity=0, scale=1.3, dur=0.7, ease="out_expo"),
    "blur": dict(opacity=0, blur=18, scale=1.04, dur=0.85, ease="out_cubic"),
    "spin": dict(opacity=0, rotation=-75, scale=0.6, dur=0.8, ease="spring"),
    "wipe": dict(reveal=(0, 0, 0, 1), dur=0.8, ease="swift"),
    "wipe_left": dict(reveal=(1, 0, 1, 1), dur=0.8, ease="swift"),
    "wipe_up": dict(reveal=(0, 0, 1, 0), dur=0.8, ease="swift"),
    "wipe_down": dict(reveal=(0, 1, 1, 1), dur=0.8, ease="swift"),
    # masked reveals: the node slides out from behind an invisible edge at its own border
    "slide": dict(slide=(0, -1), dur=0.8, ease="emphasized"),
    "slide_up": dict(slide=(0, -1), dur=0.8, ease="emphasized"),
    "slide_down": dict(slide=(0, 1), dur=0.8, ease="emphasized"),
    "slide_left": dict(slide=(1, 0), dur=0.8, ease="emphasized"),
    "slide_right": dict(slide=(-1, 0), dur=0.8, ease="emphasized"),
    "show": dict(opacity=0, dur=0.001),
}
EXIT = {
    "fade": dict(opacity=0, dur=0.4, ease="in_quad"),
    "fall": dict(opacity=0, d=(0, -0.8), dur=0.45),
    "rise": dict(opacity=0, d=(0, 0.8), dur=0.45),
    "shrink": dict(opacity=0, scale=0.7, dur=0.4),
    "zoom": dict(opacity=0, scale=1.25, dur=0.45),
    "blur": dict(opacity=0, blur=18, scale=1.03, dur=0.5),
    "to_left": dict(opacity=0, d=(-2.2, 0), dur=0.5, ease="accelerate"),
    "to_right": dict(opacity=0, d=(2.2, 0), dur=0.5, ease="accelerate"),
    "to_top": dict(opacity=0, d=(0, 2.2), dur=0.5, ease="accelerate"),
    "to_bottom": dict(opacity=0, d=(0, -2.2), dur=0.5, ease="accelerate"),
    "wipe": dict(reveal=(1, 0, 1, 1), dur=0.6, ease="swift"),
    "slide": dict(slide=(0, 1), dur=0.5, ease="in_out_cubic", opacity=None),
    "slide_up": dict(slide=(0, 1), dur=0.5, ease="in_out_cubic", opacity=None),
    "slide_down": dict(slide=(0, -1), dur=0.5, ease="in_out_cubic", opacity=None),
    "slide_left": dict(slide=(-1, 0), dur=0.5, ease="in_out_cubic", opacity=None),
    "slide_right": dict(slide=(1, 0), dur=0.5, ease="in_out_cubic", opacity=None),
}
# text aliases -> (preset, by, lag)
TEXT_ALIASES = {
    "chars": ("rise", "chars", None), "words": ("rise", "words", None), "lines": ("rise", "lines", None),
    "typewriter": ("show", "chars", 0.04), "write": ("draw", "chars", None),
}
LAG = {"chars": 0.028, "words": 0.075, "lines": 0.15, "children": 0.08, "leaves": 0.03}


def _units(node, by):
    if by is None:
        return [node]
    if by in ("chars", "words", "lines"):
        if not node.is_text:
            texts = [n for n in node.walk() if n.is_text]
            if not texts:
                return list(node.children) or [node]
            out = []
            for t in texts:
                out.extend(getattr(t, by))
            return out
        return list(getattr(node, by))
    if by == "children":
        return list(node.children) or [node]
    if by == "leaves":
        return node.leaves()
    raise ValueError(f"by={by!r}: use chars, words, lines, children or leaves")


def _dist(node, f):
    """Travel for a unit: proportional to its height, but short (big things should not fly far)."""
    if not f:
        return 0.0
    b = node._local_bounds()
    h = b.height() * abs(node.sy) if b is not None else 60
    return f * max(22.0, min(52.0, h * 0.6))


# order="left": starts at the left edge and sweeps right (and so on); "up" = from the bottom, "down" = from the top
_SIDES = {"left": (1, 0), "right": (-1, 0), "top": (0, -1), "bottom": (0, 1), "up": (0, 1), "down": (0, -1)}
ORDERS = ("center", "edges", "random", "reverse", "left", "right", "top", "bottom", "out", "in", "a point or node")


def _order(units, order):
    """Stagger order by list position: None (as listed) | "center" | "edges" | "random" | "reverse"."""
    if not order or len(units) < 3 and order != "reverse":
        return units
    n = len(units)
    if order == "random":
        idx = list(range(n))
        random.Random(11).shuffle(idx)
    elif order in ("center", "edges"):
        idx = sorted(range(n), key=lambda i: abs(i - (n - 1) / 2), reverse=order == "edges")
    elif order == "reverse":
        idx = list(range(n))[::-1]
    else:
        raise ValueError(f"order={order!r}: use {', '.join(ORDERS)}")
    return [units[i] for i in idx]


def _spatial(order):
    return not isinstance(order, str) or order in _SIDES or order in ("out", "in", "radial")


def _wave(units, order, spread):
    """Start offsets proportional to position: a wavefront from a side, from the middle ("out"), towards it
    ("in") or out from any point / node. Total spread equals the index stagger it replaces."""
    import numpy as np
    from .node import pt
    c = np.array([u.center for u in units])
    if isinstance(order, str) and order in _SIDES:
        d = c @ np.array(_SIDES[order], dtype=float)      # the direction in which the wave travels
    else:
        origin = c.mean(axis=0) if isinstance(order, str) else pt(order)
        d = np.hypot(*(c - origin).T)
        if order == "in":
            d = -d
    d = d - d.min()
    span = float(d.max())
    return [0.0] * len(units) if span < 1e-6 else [float(spread * v / span) for v in d]


def _lag(n, by, lag):
    if lag is None:
        lag = LAG.get(by, 0.0)
    if n > 1 and lag * (n - 1) > 1.4:
        lag = 1.4 / (n - 1)
    return lag


def _unknown(kind, name, table, extra=()):
    return ValueError(f"Unknown {kind} preset {name!r}. Options: {', '.join(sorted(list(table) + list(extra)))}")


def _staggered(units, anims, order, reverse, lag, delay, n_by):
    """Par of per-unit anims, started in `order` (index orders or a spatial wave) with `lag` between starts."""
    n = len(anims)
    if order is not None and _spatial(order) and n > 1:
        offs = _wave(units, "out" if order == "radial" else order, lag * (n - 1))
        if reverse:
            top = max(offs)
            offs = [top - o for o in offs]
        return Par(*anims, offsets=offs, delay=delay)
    idx = list(range(n))
    if order is not None:
        idx = _order(idx, order)
    if reverse:
        idx = idx[::-1]
    return Par(*[anims[i] for i in idx], lag=lag, delay=delay)


def _auto_by(node, by, lag, order):
    if by is None and (lag is not None or order is not None) and node.children and not node.is_text:
        return "children"
    return by


def enter(node, preset=None, by=None, lag=None, dur=None, ease=None, delay=0.0, reverse=False, order=None,
          **over):
    custom = getattr(node, "_enter", None)
    if preset is None and custom is not None and by is None:
        a = custom(**{k: v for k, v in dict(dur=dur, lag=lag, ease=ease).items() if v is not None})
        a.delay += delay
        return a
    if preset is None:
        preset = "rise"
        if node.is_text and by is None:
            by = "chars" if len(node.chars) <= 44 else "words"
    if preset in TEXT_ALIASES:
        preset, by2, lag2 = TEXT_ALIASES[preset]
        by = by or by2
        lag = lag if lag is not None else lag2
    if preset == "mask":
        return _mask(node, dur, ease, delay, lag)
    if preset == "scramble":
        return Scramble(node, dur or 1.2, delay=delay)
    if preset == "land":
        by = _auto_by(node, by, lag, order)
        units = _units(node, by)
        anims = [Land(u, dur=dur or 0.8, **over) for u in units]
        if by is None:
            anims[0].delay += delay
            return anims[0]
        par = _staggered(units, anims, order, reverse, _lag(len(anims), by, lag), delay, len(anims))
        par._adds = (node,)
        return par
    by = _auto_by(node, by, lag, order)
    if preset == "draw":
        units = node.leaves() if by is None else [l for u in _units(node, by) for l in u.leaves()]
        units = [u for u in units if hasattr(u, "draw_end")]
        n = len(units)
        d = dur if dur is not None else (1.0 if n <= 1 else 0.9)
        lg = lag if lag is not None else (0.0 if n <= 1 else min(0.05, 1.2 / n))
        par = _staggered(units, [Draw(u, dur=d, ease=ease, **over) for u in units], order, reverse, lg, delay, n)
        par._adds = (node,)
        return par
    if preset not in ENTER:
        raise _unknown("enter", preset, ENTER, ("draw", "land", "mask", "scramble", *TEXT_ALIASES))
    spec = {**ENTER[preset], **over}
    d = spec.pop("d", None)
    if dur is not None:
        spec["dur"] = dur
    if ease is not None:
        spec["ease"] = ease
    units = _units(node, by)
    anims = []
    for u in units:
        kw = dict(spec)
        if d:
            kw["dx"], kw["dy"] = _dist(u, d[0]), _dist(u, d[1])
        anims.append(From(u, **kw))
    if by is None:
        anims[0].delay += delay
        return anims[0]
    par = _staggered(units, anims, order, reverse, _lag(len(anims), by, lag), delay, len(anims))
    par._adds = (node,)
    return par


def exit_(node, preset=None, by=None, lag=None, dur=None, ease=None, delay=0.0, reverse=False, order=None,
          **over):
    preset = preset or "fade"
    if preset == "undraw":
        units = [u for u in node.leaves() if hasattr(u, "draw_end")]
        return _staggered(units, [Draw(u, dur=dur or 0.6, ease=ease, reverse=True) for u in units],
                          order, reverse, lag or 0.0, delay, len(units))
    if preset in ("chars", "words", "lines"):
        by, preset = preset, "fall"
    if preset not in EXIT:
        raise _unknown("exit", preset, EXIT, ("undraw", "chars", "words", "lines"))
    spec = {**EXIT[preset], **over}
    d = spec.pop("d", None)
    if dur is not None:
        spec["dur"] = dur
    if ease is not None:
        spec["ease"] = ease
    by = _auto_by(node, by, lag, order)
    units = _units(node, by)
    anims = []
    for u in units:
        kw = dict(spec)
        if d:
            kw["dx"], kw["dy"] = _dist(u, d[0]), _dist(u, d[1])
        anims.append(Out(u, **kw))
    if by is None:
        anims[0].delay += delay
        return anims[0]
    par = _staggered(units, anims, order, reverse, _lag(len(anims), by, lag) * 0.6, delay, len(anims))
    par.anims.append(_HideAfter(node, units, par.dur))
    par.offsets.append(0.0)
    par._span()
    return par


class _HideAfter(Anim):
    """After a staggered exit: hide the parent and un-hide its units so it can re-enter cleanly."""

    def __init__(self, node, units, dur):
        super().__init__(dur)
        self.node, self.units = node, units

    def finish(self):
        self.node.visible = False
        for u in self.units:
            u.visible = True


def _mask(text, dur, ease, delay, lag):
    """Lines slide up from behind an invisible edge (kinetic-type reveal)."""
    import skia
    lines = text.lines if text.is_text else [text]
    anims = []
    for ln in lines:
        b = ln._local_bounds()
        if b is None:
            continue
        h = b.height()
        ln.clip = skia.Rect.MakeLTRB(b.left() - 40, b.top() - h * 0.45, b.right() + 40, b.bottom() + h * 0.42)
        units = list(ln.children) or [ln]
        sub = [From(u, dur=dur or 0.9, ease=ease or "out_expo", dy=-h * 1.75) for u in units]
        anims.append(Par(*sub, lag=0.035 if len(units) > 1 else 0))
    par = Par(*anims, lag=lag if lag is not None else 0.12, delay=delay)
    par._adds = (text,)
    par.anims.append(_Unclip(lines, par.dur))
    par.offsets.append(0.0)
    return par


class _Unclip(Anim):
    def __init__(self, nodes, dur):
        super().__init__(dur)
        self.ns = nodes

    def finish(self):
        for n in self.ns:
            n.clip = None


class Scramble(Anim):
    """Glyphs flicker through random characters, then lock in left to right."""

    default_ease = "linear"
    POOL = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789#%&$@"

    def __init__(self, text, dur=1.2, delay=0.0):
        super().__init__(dur, None, delay)
        self.text = text

    def nodes(self):
        return [self.text]

    def _prepare(self, scene):
        from .text import get_face
        t = self.text
        t.visible = True
        self.gl = list(t.chars)
        self.final = [g.path for g in self.gl]
        face = get_face(t.font, t.weight, t.italic, t.size)
        k = t.size / face.upem
        self.alts = []
        rnd = random.Random(7)
        for ch in rnd.sample(self.POOL, 18):
            gid = face.font.get_nominal_glyph(ord(ch))
            adv = face.font.get_glyph_h_advance(gid) * k
            self.alts.append(face.glyph(gid, t.size, adv, t._cap))
        self.rnd = rnd
        self.step = -1
        for g in self.gl:
            g.opacity = 0.0

    def update(self, a):
        n = len(self.gl)
        step = int(a * self.dur * 24)
        change = step != self.step
        self.step = step
        for i, g in enumerate(self.gl):
            start = (i / max(n, 1)) * 0.55
            lock = start + 0.4
            if a < start:
                g.opacity = 0.0
            elif a >= lock:
                g.opacity = 1.0
                g.path = self.final[i]
            else:
                g.opacity = 0.75
                if change:
                    g.path = self.rnd.choice(self.alts)

    def finish(self):
        for g, p in zip(self.gl, self.final):
            g.path = p
            g.opacity = 1.0


# ------------------------------------------------------------------ emphasis
def pulse(node, scale=1.12, dur=0.5, delay=0.0):
    return Wave(node, "scale", scale - 1.0, lambda a: math.sin(math.pi * a) ** 1.4, dur, delay)


def wiggle(node, deg=6, dur=0.6, delay=0.0):
    return Wave(node, "rotation", deg, lambda a: math.sin(a * math.tau * 2.5) * (1 - a), dur, delay)


def shake(node, amount=14, dur=0.5, delay=0.0):
    return Wave(node, "x", amount, lambda a: math.sin(a * math.tau * 4) * (1 - a), dur, delay)


class _Flash(Anim):
    default_ease = "linear"

    def __init__(self, node, color, dur, delay):
        super().__init__(dur, None, delay)
        self.node, self.color = node, color

    def begin(self):
        self.items = []
        for k in ("fill", "stroke"):
            for o in self.node._leaves_with(k):
                v = getattr(o, k)
                if v is not None and not isinstance(v, C.Gradient):
                    self.items.append((o, k, v))

    def update(self, a):
        w = math.sin(math.pi * a) ** 1.2
        for o, k, v in self.items:
            setattr(o, k, C.mix(v, self.color, w) if a < 1 else v)


def flash(node, color=None, dur=0.6, delay=0.0):
    return _Flash(node, color or C.WHITE, dur, delay)


# ------------------------------------------------------------------ richer emphasis
def _world_outline(node, pad=None, radius=None):
    """skia.Path of a node's outline in scene space: its own path for a single shape, else a rounded box."""
    import skia
    from .shapes import Shape
    if pad is None and isinstance(node, Shape) and not node.children and node.path is not None \
            and not node.path.isEmpty() and not node.is_text:
        p = skia.Path()
        node.path.transform(node._world(), p)
        return p
    b = node.bbox.pad(14.0 if pad is None else pad)
    r = min(b.width, b.height) * 0.5 if radius is None else radius
    p = skia.Path()
    p.addRRect(skia.RRect.MakeRectXY(skia.Rect.MakeLTRB(b.left, -b.top, b.right, -b.bottom), r, r))
    return p


def _host(scene, node):
    from .motion import _is_fixed
    return scene.hud if _is_fixed(node) else scene.root


def _ink(node, color):
    if color is not None:
        return color
    for leaf in node.leaves():
        for k in ("stroke", "fill", "color"):
            v = getattr(leaf, k, None)
            if v is not None and not isinstance(v, C.Gradient):
                return v
    return C.FG


class Ripple(Anim):
    """Thin rings expand from a node's outline and fade (a 'ping'): node.ripple(), ripple(dot, rings=2).

    spread = px the ring grows; rings = how many, `gap` seconds apart. color defaults to the node's own ink.
    """

    default_ease = "linear"

    def __init__(self, node, color=None, rings=2, spread=70.0, width=2.5, gap=0.22, glow=6.0, dur=1.1, delay=0.0):
        super().__init__(dur + gap * (rings - 1), None, delay)
        self.node, self.color, self.rings, self.spread, self.width = node, color, int(rings), spread, width
        self.gap, self.one, self.glow = gap, dur, glow
        self.shapes = []

    def _prepare(self, scene):
        self.scene = scene

    def begin(self):
        from .shapes import Shape
        path = _world_outline(self.node)
        col = _ink(self.node, self.color)
        b = path.computeTightBounds()
        self.k = 2.0 * self.spread / max(8.0, max(b.width(), b.height()))
        host = _host(self.scene, self.node)
        for _ in range(self.rings):
            s = Shape(path, fill=None, stroke=col, stroke_width=self.width, glow=self.glow)
            s.opacity = 0.0
            s.z = getattr(self.node, "z", 0) - 0.5
            host.add(s)
            self.shapes.append(s)

    def update(self, a):
        t = a * self.dur
        for i, s in enumerate(self.shapes):
            u = (t - i * self.gap) / self.one
            if u <= 0.0 or u >= 1.0:
                s.opacity = 0.0
                continue
            e = 1 - (1 - u) ** 3                      # fast out, slow fade
            s.sx = s.sy = 1.0 + self.k * e
            s.stroke_width = self.width * (1.0 - 0.7 * e)
            s.opacity = min(1.0, u * 10.0) * (1 - u) ** 1.5 * (0.9 if i == 0 else 0.55)

    def finish(self):
        for s in self.shapes:
            s.remove_self()
        self.shapes = []


def ripple(node, color=None, rings=2, spread=70.0, dur=1.1, delay=0.0, **kw):
    """Rings expand from a node's outline and fade: self.play(ripple(dot)) or dot.ripple(color=ACCENT2)."""
    return Ripple(node, color=color, rings=rings, spread=spread, dur=dur, delay=delay, **kw)


class Trace(Anim):
    """A bright comet runs once around a node's outline (its own path for a shape, else a rounded box).

    node.trace(), trace(box, color=ACCENT2, length=0.3, dur=1.4). keep=True leaves the outline drawn.
    """

    default_ease = "in_out_sine"

    def __init__(self, node, color=None, dur=1.4, ease=None, delay=0.0, length=0.28, width=3.0, glow=8.0,
                 pad=None, keep=False):
        super().__init__(dur, ease, delay)
        self.node, self.color, self.length, self.width, self.glow = node, color, length, width, glow
        self.pad, self.keep, self.shape = pad, keep, None

    def _prepare(self, scene):
        self.scene = scene

    def begin(self):
        from .shapes import Shape
        col = _ink(self.node, self.color)
        s = Shape(_world_outline(self.node, self.pad), fill=None, stroke=col, stroke_width=self.width,
                  glow=self.glow)
        s.draw_start = s.draw_end = 0.0
        s.z = getattr(self.node, "z", 0) + 0.5
        _host(self.scene, self.node).add(s)
        self.shape = s

    def update(self, a):
        s, L = self.shape, self.length
        head = a * (1.0 + L)
        s.draw_end = max(0.0, min(1.0, head))
        s.draw_start = 0.0 if self.keep else max(0.0, min(1.0, head - L))
        if not self.keep:
            s.opacity = min(1.0, a * 8.0, (1.0 - a) * 8.0 + 0.0001)

    def finish(self):
        if self.shape is not None and not self.keep:
            self.shape.remove_self()
        elif self.shape is not None:
            self.shape.draw_start, self.shape.draw_end, self.shape.opacity = 0.0, 1.0, 1.0


def trace(node, color=None, dur=1.4, delay=0.0, **kw):
    """A bright comet runs once around the outline: box.trace(color=ACCENT2), length=0.28, keep=False."""
    return Trace(node, color=color, dur=dur, delay=delay, **kw)


class Spotlight(Anim):
    """Dim everything on screen except the given nodes (and restore whatever an earlier spotlight dimmed).

    self.play(spotlight(card)) ... self.play(spotlight()) brings everything back. Captions (fixed) are untouched.
    """

    default_ease = "in_out_sine"

    def __init__(self, *nodes, dim=0.18, dur=0.6, ease=None, delay=0.0):
        super().__init__(dur, ease, delay)
        from .node import _flat
        self.targets, self.k = _flat(nodes), dim

    def _prepare(self, scene):
        self.scene = scene

    def begin(self):
        sc = self.scene
        prev = sc.__dict__.setdefault("_spot", {})       # id -> (node, original opacity)
        keep, path = set(), set()
        for t in self.targets:
            for d in t.walk():
                keep.add(id(d))
            p = t
            while p is not None:
                path.add(id(p))
                p = p.parent
        dim = []

        def rec(node):
            for c in node.children:
                if id(c) in keep or not c.visible:
                    continue
                if id(c) in path:
                    rec(c)
                else:
                    dim.append(c)
        if self.targets:
            rec(sc.root)
        want = {}
        for c in dim:
            orig = prev[id(c)][1] if id(c) in prev else c.opacity
            want[id(c)] = (c, orig, orig * self.k)
        for i, (c, orig) in prev.items():
            if i not in want:
                want[i] = (c, orig, orig)
        self.items = [(c, c.opacity, end) for c, _, end in want.values()]
        sc.__dict__["_spot"] = {i: (c, orig) for i, (c, orig, _) in want.items() if any(c is x for x in dim)}

    def update(self, a):
        for c, s, e in self.items:
            c.opacity = s + (e - s) * a


def spotlight(*nodes, dim=0.18, dur=0.6, delay=0.0):
    """Dim everything else on screen: self.play(spotlight(a, b)); self.play(spotlight()) restores."""
    return Spotlight(*nodes, dim=dim, dur=dur, delay=delay)


# ------------------------------------------------------------------ weight
def _jelly(u):
    """Squash after an impact, 0..1 -> 0: a fast squash, one small stretch past rest (~25%), then still."""
    if u <= 0.0 or u >= 1.0:
        return 0.0
    return math.exp(-3.5 * u) * math.sin(2.6 * math.pi * u) * (1.0 - u) * 2.075


def _footing(n):
    """Half the node's height in its parent's units (to keep its base on the ground while it squashes)."""
    b = n._local_bounds()
    return 0.5 * b.height() * abs(n.sy) if b is not None else 0.0


class Squash(Anim):
    """A quick jelly settle in place: the node squashes (volume kept, standing on its base), stretches back a
    little past rest and settles. node.squash(0.18) — amount is the vertical squash at its deepest."""

    default_ease = "linear"

    def __init__(self, node, amount=0.18, dur=0.5, delay=0.0):
        super().__init__(dur, None, delay)
        self.node, self.amount = node, amount

    def begin(self):
        n = self.node
        self.base = (n.y, n.sx, n.sy, _footing(n))

    def update(self, a):
        _squashed(self.node, self.base, 1.0 - self.amount * _jelly(a) if a < 1.0 else 1.0)


def _squashed(n, base, k):
    y, sx, sy, hh = base
    if k == 1.0:
        n.y, n.sx, n.sy = y, sx, sy
    else:
        n.y, n.sx, n.sy = y - (1.0 - k) * hh, sx / k, sy * k            # area kept: it spreads as it flattens


class Land(Anim):
    """Entrance with weight: the node drops in under gravity, stretching a touch as it falls, squashes on
    contact (standing on its base) and recovers with one small overshoot. enter("land"); height = fall in px."""

    default_ease = "linear"

    def __init__(self, node, dur=0.8, delay=0.0, height=None, squash=0.16, contact=0.45):
        super().__init__(dur, None, delay)
        self.node, self.height, self.amount, self.contact = node, height, squash, contact

    def nodes(self):
        return list(self._adds) or [self.node]

    def _prepare(self, scene):
        n = self.node
        n.visible = True
        hh = _footing(n)
        self.base = (n.y, n.sx, n.sy, hh)
        self.op = n.opacity
        self.drop = self.height if self.height is not None else max(120.0, min(340.0, 5.0 * hh))
        self.update(0.0)

    def update(self, a):
        n, c = self.node, self.contact
        y, sx, sy, hh = self.base
        if a < c:
            f = a / c                                            # free fall: y ~ t^2, fastest at contact
            n.opacity = self.op * min(1.0, f * 4.0)
            k = 1.0 + 0.4 * self.amount * f * f                  # stretch along the fall
            n.y, n.sx, n.sy = y + self.drop * (1.0 - f * f), sx / k, sy * k
        else:
            n.opacity = self.op
            _squashed(n, self.base, 1.0 - self.amount * _jelly((a - c) / (1.0 - c)) if a < 1.0 else 1.0)


class Burst(Anim):
    """A few short thin ticks pop out around a node and vanish: the hand-drawn 'pop' mark next to something that
    just landed or changed. burst(node, n=8) / node.burst(). spread=140, angle=90 fans them upward only;
    length (px) and gap (px from the node's edge) default to its size; color defaults to its own ink."""

    default_ease = "linear"

    def __init__(self, node, n=8, color=None, dur=0.55, delay=0.0, length=None, gap=None, width=2.5, angle=90.0,
                 spread=360.0, glow=0.0):
        super().__init__(dur, None, delay)
        self.node, self.n, self.color, self.length, self.gap, self.width = node, int(n), color, length, gap, width
        self.angle, self.spread, self.glow = angle, spread, glow
        self.lines = []

    def _prepare(self, scene):
        self.scene = scene

    def begin(self):
        from .shapes import Line
        b = self.node.bbox
        cx, cy = b.center
        rx, ry = b.width / 2, b.height / 2
        size = max(rx, ry)
        gap = self.gap if self.gap is not None else max(10.0, min(28.0, 0.3 * size))
        L = self.length if self.length is not None else max(12.0, min(44.0, 0.55 * size))
        col = _ink(self.node, self.color)
        full = self.spread >= 359.0
        host = _host(self.scene, self.node)
        for i in range(self.n):
            f = i / self.n if full else (i / max(1, self.n - 1) - 0.5 if self.n > 1 else 0.0)
            th = math.radians(self.angle + f * self.spread)
            c, s = math.cos(th), math.sin(th)
            r0 = math.hypot(rx * c, ry * s) + gap                # just outside the node's box, all round
            ln = Line((cx + r0 * c, cy + r0 * s), (cx + (r0 + 1.8 * L) * c, cy + (r0 + 1.8 * L) * s), stroke=col,
                      stroke_width=self.width, glow=self.glow)
            ln.draw_start = ln.draw_end = 0.0
            ln.z = getattr(self.node, "z", 0) + 0.5
            host.add(ln)
            self.lines.append(ln)

    def update(self, a):
        head = 1.0 - (1.0 - min(1.0, a / 0.6)) ** 3              # shoots out fast ...
        tail = max(0.0, (a - 0.18) / 0.82) ** 0.8                # ... and the back end catches up
        for ln in self.lines:
            ln.draw_end, ln.draw_start = head, min(head, tail)

    def finish(self):
        for ln in self.lines:
            ln.remove_self()
        self.lines = []


def burst(node, n=8, color=None, dur=0.55, delay=0.0, **kw):
    """Short ticks pop out radially around a node and vanish: self.play(burst(ball)) or ball.burst(n=6)."""
    return Burst(node, n=n, color=color, dur=dur, delay=delay, **kw)


def follow(node, lag=0.05, dur=0.8, ease="standard", delay=0.0, order=None, **props):
    """Move a group's children with follow-through: the leading child goes first, the rest trail behind.

    follow(row, dx=400) — the order follows the direction of travel unless order= is given.
    """
    kids = list(node.children) or [node]
    if order is None:
        dx, dy = float(props.get("dx", 0.0)), float(props.get("dy", 0.0))
        if dx or dy:
            import numpy as np
            order = tuple(np.array(node.center) + np.array([dx, dy]) * 1e4)
    anims = [Tween(k, dict(props), dur=dur, ease=ease) for k in kids]
    return _staggered(kids, anims, order, False, lag, delay, len(kids))
