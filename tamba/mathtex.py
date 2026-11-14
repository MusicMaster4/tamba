"""LaTeX-style math without a LaTeX install (matplotlib mathtext -> vector glyphs).

    Math(r"\\int_0^\\infty e^{-x^2}\\,dx = \\frac{\\sqrt{\\pi}}{2}", size=72)
    eq = Math("a^2", "+", "b^2", "=", "c^2")     # several args -> eq.parts[i] to colour / animate each
Supports fractions, roots, sub/superscripts, sums, integrals, greek, \\mathbf, \\vec, \\left( \\right) ...
(not \\begin{...} environments).
"""
from __future__ import annotations

import os
import pickle

import skia

from . import color as C
from .node import Group, Selection
from .shapes import Shape

_ttp = None
_prop = None
_cache: dict = {}


def _disk(tex):
    import hashlib
    import tempfile
    d = os.path.join(tempfile.gettempdir(), "tamba_math")
    return d, os.path.join(d, hashlib.sha1(("v1|" + tex).encode()).hexdigest() + ".pkl")


def _parse(tex):
    global _ttp, _prop
    hit = _cache.get(tex)
    if hit is not None:
        return hit
    folder, path = _disk(tex)
    try:
        with open(path, "rb") as fh:
            hit = _cache[tex] = pickle.load(fh)
        return hit
    except Exception:
        pass
    if _ttp is None:
        from matplotlib.textpath import TextToPath
        from matplotlib.font_manager import FontProperties
        _ttp = TextToPath()
        _prop = FontProperties(size=100, math_fontfamily="cm")
    try:
        info, gmap, rects = _ttp.get_glyphs_mathtext(_prop, "$" + tex + "$")
    except Exception as e:
        msg = str(e).strip().splitlines()
        raise ValueError(f"Math could not parse {tex!r}: {msg[-1] if msg else e}") from None
    used = {g[0] for g in info}
    out = ([(gid, float(x), float(y), float(s)) for gid, x, y, s in info],
           {k: ([(float(a), float(b)) for a, b in v], [int(c) for c in codes]) for k, (v, codes) in gmap.items()
            if k in used},
           [([(float(a), float(b)) for a, b in v], [int(c) for c in codes]) for v, codes in rects])
    _cache[tex] = out
    try:
        os.makedirs(folder, exist_ok=True)
        with open(path, "wb") as fh:
            pickle.dump(out, fh)
    except Exception:
        pass
    return out


def _to_path(verts, codes, k, ox=0.0, oy=0.0):
    p = skia.Path()
    i, n = 0, len(codes)
    while i < n:
        c = int(codes[i])
        if c == 1:
            p.moveTo(verts[i][0] * k + ox, -(verts[i][1] * k + oy))
            i += 1
        elif c == 2:
            p.lineTo(verts[i][0] * k + ox, -(verts[i][1] * k + oy))
            i += 1
        elif c == 3:
            p.quadTo(verts[i][0] * k + ox, -(verts[i][1] * k + oy),
                     verts[i + 1][0] * k + ox, -(verts[i + 1][1] * k + oy))
            i += 2
        elif c == 4:
            p.cubicTo(verts[i][0] * k + ox, -(verts[i][1] * k + oy),
                      verts[i + 1][0] * k + ox, -(verts[i + 1][1] * k + oy),
                      verts[i + 2][0] * k + ox, -(verts[i + 2][1] * k + oy))
            i += 3
        else:  # 79 close
            p.close()
            i += 1
    return p


class Math(Group):
    """Math(tex, ...more tex parts, size=64, color=FG). .parts[i] / .part("b^2") select sub-expressions; .glyphs lists all."""

    def __init__(self, *tex, size=64.0, color=None, **kw):
        super().__init__()
        self.tex = list(tex)
        self.size = size
        col = color if color is not None else C.FG
        full = " ".join(self.tex)
        info, gmap, rects = _parse(full)
        k = size / 100.0
        shapes = []
        for gid, x, y, s in info:
            verts, codes = gmap[gid]
            p = _to_path(verts, codes, k * s, x * k, y * k)
            shapes.append(p)
        for verts, codes in rects:
            shapes.append(_to_path(verts, codes, k))
        # centre the whole formula on its ink box
        b = None
        for p in shapes:
            r = p.computeTightBounds()
            if b is None:
                b = skia.Rect.MakeLTRB(r.left(), r.top(), r.right(), r.bottom())
            else:
                b.join(r)
        cx, cy = (b.centerX(), b.centerY()) if b is not None else (0, 0)
        self.glyphs = []
        for p in shapes:
            r = p.computeTightBounds()
            q = skia.Path()
            p.transform(skia.Matrix.Translate(-r.centerX(), -r.centerY()), q)
            g = Shape(q, fill=col, stroke_width=2.0)
            g.x, g.y = r.centerX() - cx, -(r.centerY() - cy)
            self.add(g)
            self.glyphs.append(g)
        self.rules = self.glyphs[len(info):]
        self.parts = []
        if len(self.tex) > 1:
            i = 0
            for t in self.tex:
                try:
                    n = len(_parse(t)[0])
                except ValueError:
                    n = 0
                self.parts.append(Selection(self.glyphs[i:i + n]))
                i += n
        else:
            self.parts = [Selection(self.glyphs[:len(info)])]
        if kw:
            self.set(**kw)

    @property
    def color(self):
        return self.glyphs[0].fill if self.glyphs else None

    @color.setter
    def color(self, c):
        for g in self.glyphs:
            g.fill = c

    def part(self, tex, nth=0):
        idx = [i for i, t in enumerate(self.tex) if t == tex]
        if len(idx) <= nth:
            raise ValueError(f"{tex!r} is not one of the parts {self.tex}")
        return self.parts[idx[nth]]

    def _after_copy(self, src):
        self.glyphs = list(self.children)
        self.rules = self.glyphs[len(self.glyphs) - len(src.rules):] if src.rules else []
        self.parts = [Selection([self.glyphs[src.glyphs.index(g)] for g in sel.children]) for sel in src.parts]
