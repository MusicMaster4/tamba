"""Shape morphing: morph(a, b) turns any node into any other (shapes, text, icons, groups)."""
from __future__ import annotations

import numpy as np
import skia

from . import color as C
from .anim import Anim
from .node import Node, Group
from .shapes import Shape

K = 72  # samples per contour


def _contours(shape):
    """World-space contours of a shape as (K, 2) arrays."""
    path = shape.path
    if path is None or path.isEmpty():
        return []
    wp = skia.Path()
    path.transform(shape._world(), wp)
    m = skia.PathMeasure(wp, False)
    out = []
    while True:
        L = m.getLength()
        if L > 0.5:
            pts = np.empty((K, 2))
            closed = m.isClosed()
            for i in range(K):
                r = m.getPosTan(L * i / (K if closed else K - 1))
                pts[i] = (r[0].x(), r[0].y())
            out.append(pts)
        if not m.nextContour():
            break
    return out


def _align(a, b):
    """Rotate/reverse contour b so it matches a with the least travel."""
    best, bd = b, None
    for cand in (b, b[::-1]):
        for s in range(0, K, 3):
            r = np.roll(cand, s, axis=0)
            d = float(((a - r) ** 2).sum())
            if bd is None or d < bd:
                best, bd = r, d
    return best


def _style(s):
    return (s.fill, s.stroke, s.stroke_width if s.stroke is not None else 0.0, s.opacity * _inherit(s), s.glow)


def _inherit(n):
    a, p = 1.0, n.parent
    while p is not None:
        a *= p.opacity
        p = p.parent
    return a


class _Blob(Shape):
    def __init__(self, ca, cb, sa, sb):
        super().__init__(skia.Path(), fill=None, stroke=None)
        n = max(len(ca), len(cb))
        ca, cb = list(ca), list(cb)
        ctr_a = np.mean(np.vstack(ca), axis=0) if ca else np.mean(np.vstack(cb), axis=0)
        ctr_b = np.mean(np.vstack(cb), axis=0) if cb else ctr_a
        while len(ca) < n:
            ca.append(np.tile(ctr_a, (K, 1)))
        while len(cb) < n:
            cb.append(np.tile(ctr_b, (K, 1)))
        self.pairs = [(a, _align(a, b)) for a, b in zip(ca, cb)]
        self.sa, self.sb = sa, sb
        self.mix(0.0)

    def mix(self, t):
        p = skia.Path()
        for a, b in self.pairs:
            pts = a + (b - a) * t
            p.moveTo(pts[0][0], pts[0][1])
            for x, y in pts[1:]:
                p.lineTo(x, y)
            p.close()
        p.setFillType(skia.PathFillType.kEvenOdd)
        self.path = p
        (fa, sa, wa, oa, ga), (fb, sb, wb, ob, gb) = self.sa, self.sb
        self.fill = C.lerp_paint(fa, fb, t)
        self.stroke = C.lerp_paint(sa, sb, t)
        self.stroke_width = wa + (wb - wa) * t
        self.opacity = oa + (ob - oa) * t
        self.glow = ga + (gb - ga) * t


class Morph(Anim):
    """Morph node `a` into node `b` (place b where it should end up; it need not be in the scene)."""

    default_ease = "in_out_cubic"

    def __init__(self, a, b, dur=1.0, ease=None, delay=0.0):
        super().__init__(dur, ease, delay)
        self.a, self.b = a, b
        self.scene = None

    def _prepare(self, scene):
        self.scene = scene
        ok, _ = scene._in_scene(self.b)
        if not ok:
            scene.add(self.b)
        self._bvis = True
        self.b.visible = False

    def begin(self):
        a, b = self.a, self.b
        la = [s for s in a.leaves() if isinstance(s, Shape) and s.visible]
        b.visible = True
        lb = [s for s in b.leaves() if isinstance(s, Shape)]
        ia = [(s, _contours(s)) for s in la]
        ib = [(s, _contours(s)) for s in lb]
        ia = [x for x in ia if x[1]]
        ib = [x for x in ib if x[1]]
        b.visible = False
        self.layer = Group()
        n = max(len(ia), len(ib))
        if n and ia and ib:
            for i in range(n):
                sa, ca = ia[min(i * len(ia) // n, len(ia) - 1)] if len(ia) < n else ia[i]
                sb, cb = ib[min(i * len(ib) // n, len(ib) - 1)] if len(ib) < n else ib[i]
                self.layer.add(_Blob(ca, cb, _style(sa), _style(sb)))
        host = self.scene.hud if _fixed(a) else self.scene.root
        # blobs are in world space already: draw them in an identity-transform layer
        self.layer._matrix = lambda: skia.Matrix()
        host.add(self.layer)
        a.visible = False

    def update(self, t):
        for blob in self.layer.children:
            blob.mix(t)

    def finish(self):
        self.layer.remove_self()
        self.b.visible = True


def _fixed(n):
    while n is not None:
        if n.fixed:
            return True
        n = n.parent
    return False


def _texty(n):
    from .mathtex import Math
    return n.is_text or isinstance(n, Math)


def morph(a, b, dur=1.0, ease=None, delay=0.0, match=None):
    """Turn node a into node b. Text / Math pairs keep the glyphs they share and cross-fade the rest
    (match=False forces a pure shape morph; match=True forces glyph matching)."""
    if match or (match is None and _texty(a) and _texty(b)):
        from .motion import Rewrite
        return Rewrite(a, b, dur=dur, ease=ease, delay=delay)
    return Morph(a, b, dur=dur, ease=ease, delay=delay)
