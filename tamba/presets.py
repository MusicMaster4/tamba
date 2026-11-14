"""Ready-made entrances, exits and emphasis. node.enter("rise"), text.enter("write"), node.exit("fade") ...

ENTER presets (any node):  fade rise drop from_left from_right from_top from_bottom pop grow zoom blur spin
                           draw wipe wipe_left wipe_up wipe_down show
Text-only:                 chars words lines typewriter write mask scramble  (plus any preset with by="chars"|"words"|"lines")
EXIT presets:              fade fall rise shrink zoom blur to_left to_right to_top to_bottom wipe undraw
Options: dur, ease, delay, lag (stagger), by ("chars"|"words"|"lines"|"children"|"leaves"),
         reverse / order="center"|"edges"|"random" (stagger order)
"""
from __future__ import annotations

import math
import random

from . import color as C
from .anim import Anim, Par, From, Out, Draw, Wave, Tween

# name -> From kwargs.  d = travel distance factor (scaled to the unit's size, clamped).
ENTER = {
    "fade": dict(opacity=0, dur=0.5, ease="out_cubic"),
    "rise": dict(opacity=0, d=(0, -1), dur=0.7),
    "drop": dict(opacity=0, d=(0, 1), dur=0.7),
    "from_left": dict(opacity=0, d=(-2.6, 0), dur=0.8),
    "from_right": dict(opacity=0, d=(2.6, 0), dur=0.8),
    "from_top": dict(opacity=0, d=(0, 2.6), dur=0.8),
    "from_bottom": dict(opacity=0, d=(0, -2.6), dur=0.8),
    "pop": dict(opacity=0, scale=0.55, dur=0.6, ease="out_back"),
    "grow": dict(opacity=0, scale=0.0, dur=0.6, ease="out_cubic"),
    "zoom": dict(opacity=0, scale=1.5, dur=0.7, ease="out_expo"),
    "blur": dict(opacity=0, blur=22, scale=1.06, dur=0.85, ease="out_cubic"),
    "spin": dict(opacity=0, rotation=-140, scale=0.4, dur=0.8, ease="out_back"),
    "wipe": dict(reveal=(0, 0, 0, 1), dur=0.8, ease="in_out_cubic"),
    "wipe_left": dict(reveal=(1, 0, 1, 1), dur=0.8, ease="in_out_cubic"),
    "wipe_up": dict(reveal=(0, 0, 1, 0), dur=0.8, ease="in_out_cubic"),
    "wipe_down": dict(reveal=(0, 1, 1, 1), dur=0.8, ease="in_out_cubic"),
    "show": dict(opacity=0, dur=0.001),
}
EXIT = {
    "fade": dict(opacity=0, dur=0.4),
    "fall": dict(opacity=0, d=(0, -1), dur=0.45),
    "rise": dict(opacity=0, d=(0, 1), dur=0.45),
    "shrink": dict(opacity=0, scale=0.6, dur=0.4),
    "zoom": dict(opacity=0, scale=1.5, dur=0.45),
    "blur": dict(opacity=0, blur=22, dur=0.5),
    "to_left": dict(opacity=0, d=(-2.6, 0), dur=0.5),
    "to_right": dict(opacity=0, d=(2.6, 0), dur=0.5),
    "to_top": dict(opacity=0, d=(0, 2.6), dur=0.5),
    "to_bottom": dict(opacity=0, d=(0, -2.6), dur=0.5),
    "wipe": dict(reveal=(1, 0, 1, 1), dur=0.6, ease="in_out_cubic"),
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
    if not f:
        return 0.0
    b = node._local_bounds()
    h = b.height() * abs(node.sy) if b is not None else 60
    return f * max(26.0, min(64.0, h * 0.75))


def _order(units, order):
    """Stagger order: None (as listed) | "center" (middle first) | "edges" (ends first) | "random"."""
    if not order or len(units) < 3:
        return units
    n = len(units)
    if order == "random":
        idx = list(range(n))
        random.Random(11).shuffle(idx)
    elif order in ("center", "edges"):
        idx = sorted(range(n), key=lambda i: abs(i - (n - 1) / 2), reverse=order == "edges")
    else:
        raise ValueError(f"order={order!r}: use center, edges or random")
    return [units[i] for i in idx]


def _lag(n, by, lag):
    if lag is None:
        lag = LAG.get(by, 0.0)
    if n > 1 and lag * (n - 1) > 1.4:
        lag = 1.4 / (n - 1)
    return lag


def _unknown(kind, name, table, extra=()):
    return ValueError(f"Unknown {kind} preset {name!r}. Options: {', '.join(sorted(list(table) + list(extra)))}")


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
    if by is None and lag is not None and node.children and not node.is_text:
        by = "children"
    if preset == "draw":
        units = node.leaves() if by is None else [l for u in _units(node, by) for l in u.leaves()]
        units = [u for u in units if hasattr(u, "draw_end")]
        if reverse:
            units = units[::-1]
        n = len(units)
        d = dur if dur is not None else (1.0 if n <= 1 else 0.9)
        lg = lag if lag is not None else (0.0 if n <= 1 else min(0.05, 1.2 / n))
        par = Par(*[Draw(u, dur=d, ease=ease, **over) for u in units], lag=lg, delay=delay)
        par._adds = (node,)
        return par
    if preset not in ENTER:
        raise _unknown("enter", preset, ENTER, ("draw", "mask", "scramble", *TEXT_ALIASES))
    spec = {**ENTER[preset], **over}
    d = spec.pop("d", None)
    if dur is not None:
        spec["dur"] = dur
    if ease is not None:
        spec["ease"] = ease
    units = _order(_units(node, by), order)
    if reverse:
        units = units[::-1]
    anims = []
    for u in units:
        kw = dict(spec)
        if d:
            kw["dx"], kw["dy"] = _dist(u, d[0]), _dist(u, d[1])
        anims.append(From(u, **kw))
    if by is None:
        anims[0].delay += delay
        return anims[0]
    par = Par(*anims, lag=_lag(len(anims), by, lag), delay=delay)
    par._adds = (node,)
    return par


def exit_(node, preset=None, by=None, lag=None, dur=None, ease=None, delay=0.0, reverse=False, **over):
    preset = preset or "fade"
    if preset == "undraw":
        units = [u for u in node.leaves() if hasattr(u, "draw_end")]
        return Par(*[Draw(u, dur=dur or 0.6, ease=ease, reverse=True) for u in units],
                   lag=lag or 0.0, delay=delay)
    if preset in ("chars", "words", "lines"):
        by, preset = preset, "fall"
    if preset not in EXIT:
        raise _unknown("exit", preset, EXIT, ("undraw",))
    spec = {**EXIT[preset], **over}
    d = spec.pop("d", None)
    if dur is not None:
        spec["dur"] = dur
    if ease is not None:
        spec["ease"] = ease
    if by is None and lag is not None and node.children and not node.is_text:
        by = "children"
    units = _units(node, by)
    if reverse:
        units = units[::-1]
    anims = []
    for u in units:
        kw = dict(spec)
        if d:
            kw["dx"], kw["dy"] = _dist(u, d[0]), _dist(u, d[1])
        anims.append(Out(u, **kw))
    if by is None:
        anims[0].delay += delay
        return anims[0]
    par = Par(*anims, lag=_lag(len(anims), by, lag) * 0.6, delay=delay)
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
