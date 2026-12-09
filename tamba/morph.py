"""Shape morphing: morph(a, b) turns any node into any other (shapes, text, icons, groups)."""
from __future__ import annotations

import numpy as np
import skia

from . import color as C
from .anim import Anim
from .node import Node, Group
from .shapes import Shape

K = 144  # samples per contour


def _contours(shape):
    """World-space contours of a shape as (K, 2) arrays plus whether each is closed."""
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
            out.append(_C(pts, closed))
        if not m.nextContour():
            break
    return out


class _C(np.ndarray):
    """A sampled contour that remembers whether it is closed."""

    def __new__(cls, pts, closed=True):
        o = np.asarray(pts, dtype=float).view(cls)
        o.closed = closed
        return o

    def __array_finalize__(self, obj):
        self.closed = getattr(obj, "closed", True)


def _area(c):
    x, y = c[:, 0], c[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _xcorr(f, g):
    """r -> sum_i f[i] * g[(i + r) % n], for every shift r at once."""
    return np.real(np.fft.ifft(np.conj(np.fft.fft(f)) * np.fft.fft(g)))


def _match(a, b):
    """Correspond contour b to a: best start point, direction and rotation (penalised so shapes only turn
    when that clearly fits better). Returns (b re-indexed and centred, rotation angle, centroids)."""
    ca, cb = a.mean(axis=0), b.mean(axis=0)
    A, B0 = np.asarray(a - ca), np.asarray(b - cb)
    sab = float((A ** 2).sum() + (B0 ** 2).sum()) or 1.0
    best = None
    closed = getattr(a, "closed", True) or getattr(b, "closed", True)
    for B in (B0, B0[::-1]):
        if closed:
            D = _xcorr(A[:, 0], B[:, 0]) + _xcorr(A[:, 1], B[:, 1])
            X = _xcorr(A[:, 0], B[:, 1]) - _xcorr(A[:, 1], B[:, 0])
        else:
            D = np.array([float((A * B).sum())])
            X = np.array([float((A[:, 0] * B[:, 1] - A[:, 1] * B[:, 0]).sum())])
        th = np.arctan2(X, D)
        cost = sab - 2 * np.hypot(D, X) + 0.12 * sab * th ** 2
        cost0 = sab - 2 * D                                  # same shift, no rotation at all
        use0 = cost0 <= cost + 0.02 * sab
        cost = np.where(use0, cost0, cost)
        r = int(np.argmin(cost))
        cand = (float(cost[r]), np.roll(B, -r, axis=0), 0.0 if use0[r] else float(th[r]))
        if best is None or cand[0] < best[0]:
            best = cand
    return best[1], best[2], ca, cb


def _rot(P, th):
    c, s = np.cos(th), np.sin(th)
    return np.column_stack([P[:, 0] * c - P[:, 1] * s, P[:, 0] * s + P[:, 1] * c])


def _pair(ca, cb):
    """Pair contours by size (outlines with outlines, holes with holes); extras grow from / shrink to a point
    at their own centre, so nothing flies across the shape."""
    ca = sorted(ca, key=lambda c: -abs(_area(c)))
    cb = sorted(cb, key=lambda c: -abs(_area(c)))
    out = []
    for i in range(max(len(ca), len(cb))):
        a = ca[i] if i < len(ca) else None
        b = cb[i] if i < len(cb) else None
        if a is None:
            a = _C(np.tile(b.mean(axis=0), (K, 1)), b.closed)
        if b is None:
            b = _C(np.tile(a.mean(axis=0), (K, 1)), a.closed)
        out.append((a, b))
    return out


class _Pair:
    """Interpolates one contour: centroid travels straight, the shape turns by the matched angle and blends."""

    def __init__(self, a, b):
        Bm, th, ca, cb = _match(a, b)
        self.A = np.asarray(a - ca)
        self.Bu = _rot(Bm, -th)            # b's shape expressed in a's orientation
        self.th, self.ca, self.cb = th, ca, cb
        self.closed = (getattr(a, "closed", True), getattr(b, "closed", True))

    def at(self, t):
        P = self.A + (self.Bu - self.A) * t
        if self.th:
            P = _rot(P, self.th * t)
        return P + self.ca + (self.cb - self.ca) * t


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
        self.pairs = [_Pair(a, b) for a, b in _pair(list(ca), list(cb))]
        self.sa, self.sb = sa, sb
        self.mix(0.0)

    def mix(self, t):
        p = skia.Path()
        for pr in self.pairs:
            pts = pr.at(t)
            p.moveTo(pts[0][0], pts[0][1])
            for x, y in pts[1:]:
                p.lineTo(x, y)
            if pr.closed[t >= 0.5]:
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
