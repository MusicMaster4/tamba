"""The hand-made line: sketch() redraws any shape as if by a confident pen; Hatch fills; hand annotations."""
from __future__ import annotations

import math
import zlib

import numpy as np
import skia

from . import color as C
from .node import Node, pt, _bbox_of
from .shapes import Shape, _poly, _smooth

TAU = math.tau
_CLASSES = {}


def _hash(*v):
    return zlib.crc32(" ".join(f"{float(x):.1f}" for x in v).encode())


def _rng(b, seed, *extra):
    return np.random.default_rng(_hash(b.left, b.bottom, b.width, b.height, seed or 0, *extra))


# ------------------------------------------------------------------ the rough line
def _sample(path, rough, seed, k, loose):
    """Walk a path the way a hand would redraw it: each contour resampled every ~2.5 px (positions, tangents) and
    the hand's choices for it (bow per straight run, wobble wavelengths, overshoot). A closed loop is left open and
    runs on past its start (straight on if it starts on a corner, or starts a little before it); loose=False keeps
    loops closed (a fill-only shape has no pen line to overshoot). k = local units per screen px, so the hand is the
    same size however the shape is scaled. Done once per geometry: a boil step only re-runs _displace."""
    out = []
    m = skia.PathMeasure(path, False)
    ci = 0
    while True:
        L = m.getLength()
        if L > 1e-6:
            rs = np.random.default_rng([seed, ci])
            closed = m.isClosed()
            Lp = L / k
            over = min(max(0.03 * Lp, 8.0), 24.0) * min(rough, 1.5) * k if loose and closed and Lp > 60 else 0.0
            corner = False
            if over:
                ta, tb = m.getPosTan(min(0.5 * k, L / 4)), m.getPosTan(max(L - 0.5 * k, L * 3 / 4))
                corner = ta is not None and tb is not None and ta[1].x() * tb[1].x() + ta[1].y() * tb[1].y() < 0.9
                over *= rs.uniform(0.2, 0.55) if corner else 1.0
            early = over if corner and rs.random() < 0.5 else 0.0
            n = int(min(4000, max(10, (L + over) / (2.5 * k))))
            s = np.linspace(0.0, L + over, n + 1) - early
            pos, tan = np.empty((n + 1, 2)), np.empty((n + 1, 2))
            for i, dd in enumerate((s % L if closed and not corner else np.clip(s, 0.0, L - 1e-4)).tolist()):
                r = m.getPosTan(dd)
                if r is None:
                    pos[i], tan[i] = (pos[i - 1], tan[i - 1]) if i else ((0, 0), (1, 0))
                    continue
                pos[i] = (r[0].x(), r[0].y())
                tan[i] = (r[1].x(), r[1].y())
            if corner:
                past = (s > L) if not early else (s < 0)
                pos[past] += tan[past] * (s[past] - (0.0 if early else L))[:, None]
            s = s + early
            sp = s / k
            # each straight run (between corners) bows on its own, as a hand pulls a line
            ang = np.unwrap(np.arctan2(tan[:, 1], tan[:, 0]))
            cuts = np.r_[0, np.nonzero(np.abs(np.diff(ang)) > 0.45)[0] + 1, n + 1]
            runs = []
            for j in range(len(cuts) - 1):
                a, b = cuts[j], cuts[j + 1]
                run = sp[b - 1] - sp[a] if b - a > 2 else 0.0
                if run > 4:
                    runs.append((a, b, min(3.0, 0.008 * run) * np.sin(np.pi * (sp[a:b] - sp[a]) / run)))
            out.append(dict(pos=pos, nrm=np.c_[-tan[:, 1], tan[:, 0]] * k, s=s, sp=sp, L=L, closed=closed, runs=runs,
                            f=rough * min(1.0, Lp / 400.0) ** 0.7,          # a small dot gets a small wobble
                            bows=rs.uniform(0.45, 1.0, len(runs)) * rs.choice((-1.0, 1.0), len(runs)),
                            drift=rs.uniform(1.3, 2.6) * rs.choice((-1.0, 1.0)),
                            lam=rs.uniform((260, 80), (420, 120)), ph=rs.uniform(0, TAU, 2)))
        ci += 1
        if not m.nextContour():
            break
    return out


def _displace(contours, rough, seed, step, loose, fill_type):
    """The sampled contours pushed along their normals by a smooth low-frequency wobble (wavelengths of ~100-400 px,
    never per-sample noise) plus each run's bow; a boil step nudges the wobble's phase and the bows a little."""
    out = skia.Path()
    out.setFillType(fill_type)
    rb = np.random.default_rng([seed, step + 1])
    for c in contours:
        s, sp, L, (l1, l2) = c["s"], c["sp"], c["L"], c["lam"]
        ph = c["ph"] + (rb.uniform(-1.0, 1.0, 2) if step else 0.0)
        g = lambda x: 1.3 * np.sin(TAU * x / l1 + ph[0]) + 0.3 * np.sin(TAU * x / l2 + ph[1])
        closed = c["closed"] and not loose
        if closed:                      # blend into its own start, so a closed fill has no seam
            w = s / L
            disp = c["f"] * ((1 - w) * g(sp) + w * g(sp - sp[-1]))
        else:
            disp = c["f"] * g(sp)
        if c["runs"]:
            jit = rb.uniform(0.7, 1.3, len(c["runs"])) if step else np.ones(len(c["runs"]))
            for (a, b, prof), bw, jj in zip(c["runs"], c["bows"], jit):
                disp[a:b] += rough * bw * jj * prof
        if c["closed"] and loose:
            disp += c["f"] * c["drift"] * s / L
        q = c["pos"] + c["nrm"] * disp[:, None]
        if closed:
            q = q[:-1]
        out.addPoly([skia.Point(x, y) for x, y in q.tolist()], closed)
    return out


def _sketch_class(cls):
    """A subclass whose path is the hand-drawn version of the original (cached until geometry or boil step change)."""
    if getattr(cls, "_is_sketch", False):
        return cls
    sub = _CLASSES.get(cls)
    if sub is None:
        prop = cls.path

        def _get(self):
            src = prop.fget(self)
            d = self.__dict__
            if src is None or d.get("_sk_rough", 0.0) <= 0.0 or src.isEmpty():
                return src
            loose = self.stroke is not None and self.stroke_width > 0
            geo = (d["_sk_rough"], d["_sk_seed"], self.round, loose)
            key = (d.get("_sk_step", 0), geo)
            if d.get("_sk_src") is not src or d.get("_sk_key") != key:
                if d.get("_sk_src") is not src or d.get("_sk_geo") != geo:
                    base = src
                    if self.round > 0:      # round the corners first: once resampled, CornerPathEffect could not
                        base = skia.Path()
                        skia.Paint(PathEffect=skia.CornerPathEffect.Make(self.round)).getFillPath(src, base)
                    d["_sk_samp"] = _sample(base, d["_sk_rough"], d["_sk_seed"], d["_sk_k"], loose)
                    d["_sk_geo"] = geo
                d["_sk_src"], d["_sk_key"] = src, key
                d["_sk_path"] = _displace(d["_sk_samp"], d["_sk_rough"], d["_sk_seed"], key[0], loose,
                                          src.getFillType())
                d["_bounds"] = None
            return d["_sk_path"]

        sub = type(cls.__name__, (cls,), {"path": property(_get, prop.fset), "_is_sketch": True,
                                          "__doc__": cls.__doc__, "__module__": cls.__module__})
        _CLASSES[cls] = sub
    return sub


def _boil(n, t):
    d = n.__dict__
    # snap to a 1/120 s grid first: motion-blur sub-frames then share their frame's step (no double lines)
    step = int(math.floor(math.ceil(t * 120.0 - 1e-6) / 120.0 * d["_sk_boil"])) if d["_sk_boil"] > 0 else 0
    if d.get("_sk_step", 0) != step:
        d["_sk_step"] = step
        n._mark()


def _shapes(node, text):
    from .mathtex import Math
    out = []

    def walk(n, in_text):
        in_text = in_text or n.is_text or isinstance(n, Math)
        if isinstance(n, Shape) and (text or not in_text):
            out.append(n)
        for c in n.children:
            walk(c, in_text)
    walk(node, False)
    return out


def sketch(node, rough=1.0, boil=0, seed=None, text=False):
    """Draw every shape inside `node` as if by hand; returns the node. sketch(diagram), sketch(chart, boil=8).

    Lines bow slightly and wobble at low frequency, corners are a little loose, closed outlines run on past their
    start instead of meeting. rough scales it (1 = a confident pen that still reads as a precise diagram; 2 = loose).
    boil=8 redraws the wobble 8 times a second (the "line boil" of hand-drawn animation); 0 = drawn once, cached.
    Same every run and in every render process (seeded from the geometry; seed=n picks another hand).
    Works with enter("draw"), fills, dash, taper, tweened geometry, morph and copies. Text glyphs stay crisp
    unless text=True. Shapes added to the node later are not sketched (call it again).
    """
    for i, s in enumerate(_shapes(node, text)):
        d = s.__dict__
        if "_sk_seed" not in d or seed is not None:
            b = s.bbox
            w = s._world()
            sc = abs(w.getScaleX() * w.getScaleY() - w.getSkewX() * w.getSkewY()) ** 0.5 or 1.0
            d["_sk_seed"] = _hash(b.left, b.bottom, b.width, b.height, i, seed or 0)
            d["_sk_k"] = 1.0 / sc
        if not getattr(type(s), "_is_sketch", False):
            object.__setattr__(s, "__class__", _sketch_class(type(s)))
        d["_sk_rough"] = max(0.0, float(rough))
        d["_sk_boil"] = max(0.0, float(boil))
        if boil and not d.get("_sk_tick"):
            d["_sk_tick"] = True
            s.always(_boil)
        s._mark()
    return node


# ------------------------------------------------------------------ hatching
class Hatch(Shape):
    """Pen hatching clipped to any shape: self.play(Hatch(circle, angle=45, gap=14).enter("draw", dur=1.5)).

    Strokes are a little uneven in spacing, angle and length and stop short of the outline, like a careful hand;
    "draw" lays them down one by one. color defaults to the shape's colour; width = px; cross=True adds a second
    pass at angle + 90; inset = px kept clear of the outline; rough scales the irregularity (0 = ruled).
    The hatching is computed where the shape is now (scene coordinates); it does not follow later changes.
    """
    _color_target = "stroke"

    def __init__(self, shape, angle=45.0, gap=14.0, color=None, width=2.0, cross=False, inset=5.0, rough=1.0,
                 seed=None, **kw):
        area = skia.Path()
        for s in shape.leaves():
            if isinstance(s, Shape) and s.path is not None:
                area.addPath(s.path, s._world())
        if color is None:
            col = getattr(shape, "color", None)
            color = col if col is not None and not isinstance(col, C.Gradient) else C.ACCENT
        b = shape.bbox
        rng = _rng(b, seed, angle, gap)
        p = skia.Path()
        r = area.computeTightBounds()
        box = np.array([(r.left(), r.top()), (r.right(), r.top()), (r.right(), r.bottom()), (r.left(), r.bottom())])
        for ang in (angle, angle + 90.0) if cross else (angle,):
            a = math.radians(ang)
            u, v = np.array([math.cos(a), -math.sin(a)]), np.array([math.sin(a), math.cos(a)])   # along / across
            pu, pv = box @ u, box @ v
            ts = np.arange(pu.min() - 2, pu.max() + 2, 2.0)
            o = pv.min() + gap * rng.uniform(0.35, 0.75)
            while o < pv.max():
                q = o * v + ts[:, None] * u
                inside = np.array([area.contains(x, y) for x, y in q.tolist()], dtype=int)
                e = np.diff(np.r_[0, inside, 0])
                for i0, i1 in zip(np.nonzero(e == 1)[0], np.nonzero(e == -1)[0] - 1):
                    t0 = ts[i0] + inset + rough * rng.uniform(0, 7)
                    t1 = ts[i1] - inset - rough * rng.uniform(0, 7)
                    if t1 - t0 < 6:
                        continue
                    tw = math.radians(rough * rng.uniform(-1.4, 1.4))
                    uu = u * math.cos(tw) + v * math.sin(tw)
                    mid, half = o * v + (t0 + t1) / 2 * u, (t1 - t0) / 2
                    c = mid + v * rough * rng.uniform(-1, 1) * min(2.5, 0.012 * half * 2)
                    p.moveTo(*(mid - uu * half))
                    p.quadTo(*c, *(mid + uu * half))
                o += gap * (1.0 + rough * rng.uniform(-0.16, 0.16))
        super().__init__(p, fill=None, stroke=color, stroke_width=width, **kw)
        sketch(self, rough * 0.6, seed=seed)


# ------------------------------------------------------------------ hand annotations
class Ink(Shape):
    """A hand-drawn mark (what scribble / squiggle / hand_arrow / cross_out / tick return). Enter it with "draw"."""
    _color_target = "stroke"


def _ink(path, color, width, rough, seed, kw):
    kw.setdefault("cap", "round")
    s = Ink(path, fill=None, stroke=color or C.ACCENT, stroke_width=width, **kw)
    return sketch(s, rough, seed=seed)


def scribble(node, pad=20.0, turns=1.12, color=None, width=4.0, rough=1.0, seed=None, **kw):
    """A loose loop drawn around a node or point, about 1.1 turns so it overshoots its own start. Enter with "draw"."""
    b = _bbox_of(node)
    rng = _rng(b, seed, 1)
    rx, ry = b.width / 2 + pad, b.height / 2 + pad
    e = 2.0 + 0.6 * min(1.0, max(rx / ry, ry / rx) / 3 - 1 / 3)     # long boxes get a squarer loop, to hug them
    k = ((b.width / 2 / rx) ** e + (b.height / 2 / ry) ** e) ** (1 / e)
    if k > 0.93:
        rx, ry = rx * k / 0.93, ry * k / 0.93
    n = 240
    th = math.radians(rng.uniform(100, 135)) + np.linspace(0.0, turns * TAU, n)
    u = np.linspace(0.0, 1.0, n) * turns
    ph = rng.uniform(0, TAU, 2)
    # the second pass runs just outside the first, so the overshoot reads as a second stroke
    rad = 1.0 + rough * (0.085 * (u - 0.5) + 0.025 * np.sin(2 * th + ph[0]) + 0.012 * np.sin(3 * th + ph[1]))
    c, s = np.cos(th), np.sin(th)
    x = rx * np.sign(c) * np.abs(c) ** (2 / e) * rad
    y = ry * np.sign(s) * np.abs(s) ** (2 / e) * rad
    tw = math.radians(rough * rng.uniform(-4, 4))
    pts = np.c_[x * math.cos(tw) - y * math.sin(tw), x * math.sin(tw) + y * math.cos(tw)] + b.center
    kw.setdefault("taper", (0.45, 1, 1, 1, 1, 0.6))
    return _ink(_smooth(pts), color, width, rough, seed, kw)


def squiggle(node, gap=14.0, amp=5.0, wave=30.0, color=None, width=3.5, rough=1.0, seed=None, **kw):
    """Wavy hand underline under a node or text selection (one per text row). Enter with "draw"."""
    from .ui import _per_line

    def make(b):
        rng = _rng(b, seed, 2)
        x0, x1 = b.left - 6, b.right + 6
        x = np.linspace(x0, x1, max(12, int((x1 - x0) / 3)))
        u = (x - x0) / max(x1 - x0, 1e-6)
        lam = wave * (1 + rough * 0.08 * np.sin(TAU * u * rng.uniform(0.8, 1.6) + rng.uniform(0, TAU)))
        phase = np.r_[0.0, np.cumsum(np.diff(x) / lam[1:])] * TAU
        env = np.clip(np.minimum(u, 1 - u) / 0.06, 0, 1) ** 0.5 * (1 - 0.2 * u) \
            * (1 + rough * 0.15 * np.sin(TAU * u * rng.uniform(1.5, 2.5) + rng.uniform(0, TAU)))
        y = b.bottom - gap + amp * env * np.sin(phase) + rough * rng.uniform(-3, 3) * (u - 0.5)
        return _ink(_poly(np.c_[x, y]), color, width, rough, seed, dict(kw))
    return _per_line(node, make)


def hand_arrow(a, b, bend=0.2, gap=14.0, head=None, color=None, width=3.5, rough=1.0, seed=None, **kw):
    """Hand-drawn arrow from a to b (nodes or points): one gently curved stroke, then a two-stroke head.

    bend > 0 curves it to the left of a->b; gap = px kept from node edges; head = barb length px. Enter with "draw".
    """
    from .ui import _edge_point
    pa = _edge_point(a, b, gap) if isinstance(a, Node) else pt(a)
    pb = _edge_point(b, a, gap) if isinstance(b, Node) else pt(b)
    d = pb - pa
    L = float(np.hypot(*d)) or 1.0
    nrm = np.array([-d[1], d[0]]) / L
    rng = np.random.default_rng(_hash(*pa, *pb, seed or 0))
    c1 = pa + d * 0.3 + nrm * L * bend * 0.95           # a hand bends more early, then aims straight at the target
    c2 = pa + d * 0.72 + nrm * L * bend * 0.5
    p = skia.Path()
    p.moveTo(pa[0], -pa[1])
    p.cubicTo(c1[0], -c1[1], c2[0], -c2[1], pb[0], -pb[1])
    t = (pb - c2) / max(float(np.hypot(*(pb - c2))), 1e-6)
    hs = head if head is not None else max(22.0, width * 6.5)
    for sgn, k in ((1, 1.0), (-1, rng.uniform(0.82, 0.94))):
        ang = math.radians(sgn * rng.uniform(24, 31))
        ca, sa = math.cos(ang), math.sin(ang)
        tip = pb - np.array([t[0] * ca - t[1] * sa, t[0] * sa + t[1] * ca]) * hs * k
        a0, a1 = (tip, pb) if sgn > 0 else (pb, tip)        # first barb drawn into the tip, the second out of it
        p.moveTo(a0[0], -a0[1])
        p.lineTo(a1[0], -a1[1])
    return _ink(p, color, width, rough, seed, kw)


def cross_out(node, pad=12.0, color=None, width=4.0, rough=1.0, seed=None, **kw):
    """Two quick hand strokes crossing a node out. Enter with "draw"."""
    b = _bbox_of(node).pad(pad)
    rng = _rng(b, seed, 3)
    j = lambda: rng.uniform(-1, 1, 2) * rough * min(10.0, 0.06 * max(b.width, b.height))
    p = skia.Path()
    for p0, p1 in (((b.left, b.top), (b.right, b.bottom)), ((b.right, b.top), (b.left, b.bottom))):
        q0, q1 = np.asarray(p0) + j(), np.asarray(p1) + j()
        p.moveTo(q0[0], -q0[1])
        p.lineTo(q1[0], -q1[1])
    return _ink(p, color or C.ACCENT2, width, rough, seed, kw)


def tick(target, size=48.0, color=None, width=4.5, rough=1.0, seed=None, **kw):
    """Hand-drawn check mark centred on a node or point (size = px). Enter with "draw"."""
    c = pt(target)
    rng = np.random.default_rng(_hash(*c, size, seed or 0))
    s = size * (1 + rough * rng.uniform(-0.05, 0.05))
    p0, p1, p2 = c + np.array([-0.42, 0.02]) * s, c + np.array([-0.12, -0.34]) * s, c + np.array([0.5, 0.44]) * s
    m = (p1 + p2) / 2 + np.array([-0.06, 0.03]) * s     # the long stroke curves a little, as a flick does
    p = skia.Path()
    p.moveTo(p0[0], -p0[1])
    p.lineTo(p1[0], -p1[1])
    p.quadTo(m[0], -m[1], p2[0], -p2[1])
    kw.setdefault("join", "round")
    kw.setdefault("taper", (0.7, 1, 1, 0.5))
    return _ink(p, color, width, rough, seed, kw)


check_mark = tick
