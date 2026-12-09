"""Vector shapes. Everything is a Shape: a path + fill + stroke (+ glow, trim, dash)."""
from __future__ import annotations

import math
import re

import numpy as np
import skia

from . import color as C
from .node import Node, Group, pt, frame

TAU = math.tau

_CAP = {"round": skia.Paint.kRound_Cap, "butt": skia.Paint.kButt_Cap, "square": skia.Paint.kSquare_Cap}
_JOIN = {"round": skia.Paint.kRound_Join, "miter": skia.Paint.kMiter_Join, "bevel": skia.Paint.kBevel_Join}


class P:
    """Geometry parameter: assigning it rebuilds the path (so it can be tweened)."""

    def __set_name__(self, owner, name):
        self.n = "_" + name

    def __get__(self, o, t=None):
        return self if o is None else getattr(o, self.n)

    def __set__(self, o, v):
        d = o.__dict__
        d[self.n] = v
        d["_dirty"] = True
        o._mark()


class Shape(Node):
    """Base vector shape.

    fill / stroke: colour, Gradient or None.   stroke_width: px.   glow: blur radius of an additive halo.
    draw_start / draw_end: 0..1 portion of the outline that is drawn (animate for draw-on effects).
    dash: (on, off) px.   dash_offset: px (tween it to slide the dashes).   flow: px/s, dashes travel by themselves.
    round: corner rounding radius applied to the whole path.   cap / join: "round" (default) | "butt" | "square".
    stroke=along(a, b, ..): colour changes along the line (start -> end) instead of across the box.
    taper: width profile along the line — 0.3 (both ends thin over 30%), (0, 1) thin -> full (comet),
           (1, 0.2, 1) any number of stops, or fn(u) -> multiplier for u in 0..1.
    """

    _props = Node._props + ("stroke_width", "draw_start", "draw_end", "glow", "fill_opacity", "stroke_opacity", "round",
                            "dash_offset")
    _paint_props = ("fill", "stroke", "glow_color")
    _color_target = "fill"

    def __init__(self, path=None, fill=None, stroke=None, stroke_width=4.0, color=None, glow=0.0, **kw):
        super().__init__()
        self.__dict__.update(_path=path, _dirty=path is None, _bounds=None, fill=fill, stroke=stroke,
                             stroke_width=stroke_width, fill_opacity=1.0, stroke_opacity=1.0, draw_start=0.0,
                             draw_end=1.0, glow=glow, glow_color=None, dash=None, round=0.0, cap="round",
                             join="round", shadow=0.0, dash_offset=0.0, _flow=0.0, taper=None)
        if color is not None:
            self.color = color
        elif fill is None and stroke is None:
            self.color = C.FG
        if kw:
            self.set(**kw)

    # ---------------------------------------------------------------- style
    @property
    def color(self):
        return self.fill if self.fill is not None else self.stroke

    @color.setter
    def color(self, v):
        if self.fill is not None and self.stroke is None:
            self.fill = v
        elif self.stroke is not None and self.fill is None:
            self.stroke = v
        elif self._color_target == "fill":
            self.fill = v
        else:
            self.stroke = v

    # ---------------------------------------------------------------- geometry
    def _build(self):
        return self._path

    @property
    def path(self) -> skia.Path:
        d = self.__dict__
        if d["_dirty"]:
            d["_path"] = self._build()
            d["_dirty"] = False
            d["_bounds"] = None
        return d["_path"]

    @path.setter
    def path(self, p):
        d = self.__dict__
        d["_path"], d["_dirty"], d["_bounds"] = p, False, None

    def _own_bounds(self):
        p = self.path
        if p is None:
            return None
        if self._bounds is None:
            self._bounds = p.computeTightBounds() if p.countVerbs() < 400 else p.getBounds()
        return self._bounds

    def length(self):
        m = skia.PathMeasure(self.path, False)
        total = 0.0
        while True:
            total += m.getLength()
            if not m.nextContour():
                break
        return total

    def point_at(self, t):
        """Scene-space point at fraction t (0..1) along the outline (first contour)."""
        m = skia.PathMeasure(self.path, False)
        r = m.getPosTan(max(0.0, min(1.0, t)) * m.getLength())
        if r is None:
            return self.center
        p = r[0]
        return self.to_world((p.x(), -p.y()))

    def angle_at(self, t):
        m = skia.PathMeasure(self.path, False)
        r = m.getPosTan(max(0.0, min(1.0, t)) * m.getLength())
        if r is None:
            return 0.0
        v = r[1]
        return math.degrees(math.atan2(-v.y(), v.x()))

    # ---------------------------------------------------------------- stroke craft
    @property
    def flow(self):
        """px per second the dash pattern travels along the line (needs dash=(on, off)); negative = backwards."""
        return self.__dict__.get("_flow", 0.0)

    @flow.setter
    def flow(self, v):
        self.__dict__["_flow"] = float(v or 0.0)
        self.__dict__["_live"] = bool(v) or type(self)._live
        self._mark()

    def _phase(self):
        # Skia's dash phase moves the pattern backwards; offset / flow are "forward along the line"
        return -(self.dash_offset + self.flow * self.__dict__.get("_t", 0.0))

    def _width_at(self, u):
        """Stroke width (px) at fractions u (array) along the outline, from stroke_width and taper."""
        tp, sw = self.taper, self.stroke_width
        if tp is None:
            return np.full_like(u, sw)
        if callable(tp):
            return sw * np.clip(np.broadcast_to(np.asarray(tp(u), float), u.shape), 0.0, None)
        if np.ndim(tp) == 0:
            k = max(float(tp), 1e-4)
            e = np.clip(np.minimum(u, 1.0 - u) / k, 0.0, 1.0)
            return sw * np.sqrt(e * (2.0 - e))            # round-ish ends, like a brush lifting off
        st = np.asarray(tp, float)
        return sw * np.interp(u, np.linspace(0.0, 1.0, len(st)), st)

    def _intervals(self, L, d0, d1):
        """Visible [a, b] distance intervals of a contour of length L, after trim and dash."""
        if d1 <= d0:
            return []
        if not self.dash:
            return [(d0, d1)]
        pat = [max(float(v), 0.0) for v in self.dash]
        if len(pat) % 2:
            pat = pat * 2
        per = sum(pat)
        if per <= 1e-6:
            return [(d0, d1)]
        out = []
        s = -(self._phase() % per)
        while s < d1:
            for i in range(0, len(pat), 2):
                a, b = s, s + pat[i]
                if b > d0 and a < d1 and pat[i] > 0:
                    out.append((max(a, d0), min(b, d1)))
                s += pat[i] + pat[i + 1]
        return out

    def _ribbon(self, canvas, a, spec, glow=False, span=None):
        """Draw the stroke as a filled outline: variable width (taper) and / or colour along the line."""
        path = self.path
        m = canvas.getTotalMatrix()
        dev = abs(m.getScaleX() * m.getScaleY() - m.getSkewX() * m.getSkewY()) ** 0.5 or 1.0
        meas = skia.PathMeasure(path, False)
        contours = []
        while True:
            L = meas.getLength()
            if L > 1e-6:
                contours.append((L, meas.isClosed()))
            if not meas.nextContour():
                break
        total = sum(c[0] for c in contours)
        if total <= 0:
            return
        if span is None:
            span = (max(0.0, self.draw_start) * total, min(1.0, self.draw_end) * total)
        meas = skia.PathMeasure(path, False)
        outline = skia.Path()
        strips = []          # (left pts, right pts, u values) per visible piece, for colour-along
        cap = self.cap
        base = 0.0
        ci = 0
        while ci < len(contours):
            while meas.getLength() <= 1e-6:
                meas.nextContour()
            L, closed = contours[ci]
            lo, hi = max(span[0] - base, 0.0), min(span[1] - base, L)
            full_loop = closed and lo <= 1e-6 and hi >= L - 1e-6 and not self.dash
            for s0, s1 in self._intervals(L, lo, hi):
                n = int(min(4000, max(6, (s1 - s0) * dev / 2.5)))
                ds = np.linspace(s0, s1, n + 1)
                if full_loop:
                    ds = ds[:-1]
                pos = np.empty((len(ds), 2))
                tan = np.empty((len(ds), 2))
                for i, d in enumerate(ds.tolist()):
                    r = meas.getPosTan(d)
                    if r is None:
                        pos[i], tan[i] = pos[i - 1] if i else (0, 0), tan[i - 1] if i else (1, 0)
                        continue
                    pos[i] = (r[0].x(), r[0].y())
                    tan[i] = (r[1].x(), r[1].y())
                u = (base + ds) / total
                hw = self._width_at(u) * 0.5
                nrm = np.c_[-tan[:, 1], tan[:, 0]]
                left = pos + nrm * hw[:, None]
                right = pos - nrm * hw[:, None]
                if full_loop:
                    outline.addPoly([skia.Point(*q) for q in left.tolist()], True)
                    outline.addPoly([skia.Point(*q) for q in right[::-1].tolist()], True)
                    strips.append((np.vstack([left, left[:1]]), np.vstack([right, right[:1]]), np.r_[u, (base + L) / total]))
                    continue
                ring = [left]
                ring.append(_cap_pts(pos[-1], tan[-1], hw[-1], cap, 1.0))
                ring.append(right[::-1])
                ring.append(_cap_pts(pos[0], tan[0], hw[0], cap, -1.0))
                outline.addPoly([skia.Point(*q) for q in np.vstack(ring).tolist()], True)
                if cap != "butt":   # the colour strip runs past the ends so caps are covered
                    ext = hw + 2.0 / dev
                    left = np.vstack([left[:1] - tan[:1] * ext[0], left, left[-1:] + tan[-1:] * ext[-1]])
                    right = np.vstack([right[:1] - tan[:1] * ext[0], right, right[-1:] + tan[-1:] * ext[-1]])
                    u = np.r_[u[0], u, u[-1]]
                strips.append((left, right, u))
            base += L
            ci += 1
            if not meas.nextContour():
                break
        if outline.isEmpty():
            return
        p = skia.Paint(AntiAlias=True)
        is_along = isinstance(spec, C.Gradient) and spec.kind == "along"
        if not is_along:
            self._set_paint(p, spec, a)
            if glow:
                return outline, p
            canvas.drawPath(outline, p)
            return
        # colour along the line: an AA clip of the outline, filled with a mesh that carries the gradient in u
        cols, ps = spec.oklab_stops(a)
        p.setShader(skia.GradientShader.MakeLinear([skia.Point(0, 0), skia.Point(1000, 0)], cols, ps))
        p.setDither(True)
        pts, texs, idx = [], [], []
        pad = 1.5 / dev
        for left, right, u in strips:
            d = left - right
            k = pad / np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-6)
            left2, right2 = left + d * k[:, None], right - d * k[:, None]
            o = len(pts)
            for (lx, ly), (rx, ry), uu in zip(left2.tolist(), right2.tolist(), (u * 1000).tolist()):
                pts += [skia.Point(lx, ly), skia.Point(rx, ry)]
                texs += [skia.Point(uu, 0), skia.Point(uu, 0)]
            for i in range(len(u) - 1):
                j = o + 2 * i
                idx += [j, j + 1, j + 2, j + 1, j + 3, j + 2]
        verts = skia.Vertices(skia.Vertices.kTriangles_VertexMode, pts, texs, None, idx)
        if glow:
            return outline, (verts, p)
        canvas.save()
        canvas.clipPath(outline, skia.ClipOp.kIntersect, True)
        canvas.drawVertices(verts, p)
        canvas.restore()

    def _ribbon_glow(self, canvas, a, spec, has_fill):
        res = self._ribbon(canvas, a, spec, glow=True)
        if not res:
            return
        outline, p = res
        for sigma, k in ((self.glow, 0.55), (self.glow * 0.35, 0.5)):
            lp = skia.Paint(ImageFilter=skia.ImageFilters.Blur(sigma, sigma), BlendMode=skia.BlendMode.kPlus)
            lp.setAlphaf(k)
            b = outline.getBounds()
            e = sigma * 3 + 2
            canvas.saveLayer(skia.Rect.MakeLTRB(b.left() - e, b.top() - e, b.right() + e, b.bottom() + e), lp)
            if isinstance(p, tuple):
                canvas.clipPath(outline, skia.ClipOp.kIntersect, True)
                canvas.drawVertices(p[0], p[1])
            else:
                canvas.drawPath(outline, p)
            canvas.restore()

    # ---------------------------------------------------------------- drawing
    def _effect(self, trim=True):
        fx = None
        if self.round > 0:
            fx = skia.CornerPathEffect.Make(self.round)
        if self.dash:
            d = skia.DashPathEffect.Make([float(v) for v in self.dash], self._phase())
            fx = d if fx is None else skia.PathEffect.MakeCompose(d, fx)
        if trim and (self.draw_start > 0.0 or self.draw_end < 1.0):
            t = skia.TrimPathEffect.Make(max(0.0, self.draw_start), max(0.0, min(1.0, self.draw_end)))
            fx = t if fx is None else skia.PathEffect.MakeCompose(fx, t)
        return fx

    def _set_paint(self, paint, spec, a):
        if isinstance(spec, C.Gradient):
            paint.setShader(spec.shader(self._own_bounds(), a))
            paint.setDither(True)
        else:
            paint.setColor4f(C.sk(spec, a))

    def _stroke_paint(self, a, spec=None):
        p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=self.stroke_width)
        p.setStrokeCap(_CAP[self.cap])
        p.setStrokeJoin(_JOIN[self.join])
        self._set_paint(p, self.stroke if spec is None else spec, a * self.stroke_opacity)
        fx = self._effect()
        if fx is not None:
            p.setPathEffect(fx)
        return p

    def _fill_paint(self, a, spec=None):
        p = skia.Paint(AntiAlias=True)
        self._set_paint(p, self.fill if spec is None else spec, a * self.fill_opacity)
        if self.round > 0:
            p.setPathEffect(skia.CornerPathEffect.Make(self.round))
        return p

    def _paint(self, canvas, a, rc):
        path = self.path
        if path is None or path.isEmpty():
            return
        self.__dict__["_t"] = rc.t
        has_stroke = self.stroke is not None and self.stroke_width > 0 and self.stroke_opacity > 0 \
            and self.draw_end > self.draw_start
        has_fill = self.fill is not None and self.fill_opacity > 0
        if not (has_stroke or has_fill):
            return
        if has_stroke and (self.taper is not None or (isinstance(self.stroke, C.Gradient) and self.stroke.kind == "along")):
            # brush-like stroke: Skia cannot vary width / colour along a path, so it is drawn as a filled outline
            fp = self._fill_paint(a) if has_fill else None
            if self.glow > 0:
                gc = self.glow_color
                self._ribbon_glow(canvas, a * self.stroke_opacity, self.stroke if gc is None else gc, has_fill)
            if fp is not None:
                canvas.drawPath(path, fp)
            self._ribbon(canvas, a * self.stroke_opacity, self.stroke)
            return
        sp = self._stroke_paint(a) if has_stroke else None
        fp = self._fill_paint(a) if has_fill else None
        if self.shadow > 0:
            s = self._fill_paint(a, (0, 0, 0, 0.55)) if has_fill else self._stroke_paint(a, (0, 0, 0, 0.55))
            s.setImageFilter(skia.ImageFilters.Blur(self.shadow, self.shadow))
            canvas.save()
            canvas.translate(0, self.shadow * 0.5)
            canvas.drawPath(path, s)
            canvas.restore()
        if self.glow > 0:
            gc = self.glow_color
            fast = not has_stroke and self.round <= 0 and (path.isOval(None) or path.isRect(None))
            for sigma, k in ((self.glow, 0.55), (self.glow * 0.35, 0.5)):
                if gc is not None:
                    g = self._stroke_paint(a, gc) if has_stroke else self._fill_paint(a, gc)
                else:
                    g = skia.Paint(sp if has_stroke else fp)
                g.setAlphaf(g.getAlphaf() * k)
                if fast:   # analytic blur: no off-screen pass
                    g.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, sigma))
                else:
                    g.setImageFilter(skia.ImageFilters.Blur(sigma, sigma))
                g.setBlendMode(skia.BlendMode.kPlus)
                canvas.drawPath(path, g)
        if fp is not None:
            canvas.drawPath(path, fp)
        if sp is not None:
            canvas.drawPath(path, sp)


# ------------------------------------------------------------------ path helpers
def _cap_pts(p, t, hw, cap, sign):
    """Points of a stroke cap at p (tangent t, half width hw), going from the left edge to the right edge.

    sign=+1 for the end cap, -1 for the start cap (which runs right -> left)."""
    t = np.asarray(t, float) * sign
    n = np.array([-t[1], t[0]])
    if cap == "butt" or hw <= 1e-3:
        return np.empty((0, 2))
    if cap == "square":
        return np.array([p + n * hw + t * hw, p - n * hw + t * hw])
    k = int(min(24, max(4, hw * 1.5)))
    th = np.linspace(0.0, math.pi, k + 2)[1:-1]
    # sweep from +n through +t to -n
    return p + np.outer(np.cos(th), n * hw) + np.outer(np.sin(th), t * hw)


def _poly(points, closed=False):
    p = skia.Path()
    pts = np.asarray(points, dtype=float)
    if len(pts) == 0:
        return p
    p.moveTo(pts[0][0], -pts[0][1])
    for x, y in pts[1:]:
        p.lineTo(x, -y)
    if closed:
        p.close()
    return p


def _smooth(points, closed=False, tension=1.0):
    """Catmull-Rom spline through the points, as cubic beziers."""
    pts = np.asarray(points, dtype=float)
    n = len(pts)
    p = skia.Path()
    if n == 0:
        return p
    if n < 3:
        return _poly(pts, closed)
    q = pts * np.array([1.0, -1.0])
    if closed:
        prev, nxt = np.roll(q, 1, axis=0), np.roll(q, -1, axis=0)
    else:
        prev = np.vstack([q[0], q[:-1]])
        nxt = np.vstack([q[1:], q[-1]])
    tan = (nxt - prev) * (tension / 6.0)
    p.moveTo(q[0][0], q[0][1])
    last = n if closed else n - 1
    for i in range(last):
        j = (i + 1) % n
        c1 = q[i] + tan[i]
        c2 = q[j] - tan[j]
        p.cubicTo(c1[0], c1[1], c2[0], c2[1], q[j][0], q[j][1])
    if closed:
        p.close()
    return p


_NUM = re.compile(r"[\s,]*(-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)")
_FLAG = re.compile(r"[\s,]*([01])")
_CMD = re.compile(r"[\s,]*([MmLlHhVvCcSsQqTtAaZz])")
_ARGC = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2}


def svg_path(d: str) -> skia.Path:
    """Parse an SVG path `d` string (y down, as authored) into a skia.Path."""
    p = skia.Path()
    i, n, cmd = 0, len(d), None
    cx = cy = sx = sy = 0.0
    lcx = lcy = None
    lastc = ""

    def num():
        nonlocal i
        m = _NUM.match(d, i)
        if not m:
            raise ValueError(f"Bad SVG path near {d[i:i + 20]!r}")
        i = m.end()
        return float(m.group(1))

    def flag():
        nonlocal i
        m = _FLAG.match(d, i)
        if not m:
            raise ValueError(f"Bad SVG arc flag near {d[i:i + 20]!r}")
        i = m.end()
        return m.group(1) == "1"

    while True:
        m = _CMD.match(d, i)
        if m:
            cmd = m.group(1)
            i = m.end()
            if cmd in "Zz":
                p.close()
                cx, cy = sx, sy
                lastc = "Z"
                continue
        elif not _NUM.match(d, i):
            break
        elif cmd is None:
            raise ValueError("SVG path must start with a command")
        elif cmd in "Zz":
            break
        U, rel = cmd.upper(), cmd.islower()
        ox, oy = (cx, cy) if rel else (0.0, 0.0)
        if U == "A":
            rx, ry, rot = num(), num(), num()
            large, sweep = flag(), flag()
            x, y = num() + ox, num() + oy
            p.arcTo(rx, ry, rot, skia.Path.ArcSize.kLarge_ArcSize if large else skia.Path.ArcSize.kSmall_ArcSize,
                    skia.PathDirection.kCW if sweep else skia.PathDirection.kCCW, x, y)
            cx, cy = x, y
        else:
            a = [num() for _ in range(_ARGC[U])]
            if U == "M":
                cx, cy = a[0] + ox, a[1] + oy
                p.moveTo(cx, cy)
                sx, sy = cx, cy
                cmd = "l" if rel else "L"
            elif U == "L":
                cx, cy = a[0] + ox, a[1] + oy
                p.lineTo(cx, cy)
            elif U == "H":
                cx = a[0] + ox
                p.lineTo(cx, cy)
            elif U == "V":
                cy = a[0] + oy
                p.lineTo(cx, cy)
            elif U == "C":
                p.cubicTo(a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy, a[4] + ox, a[5] + oy)
                lcx, lcy = a[2] + ox, a[3] + oy
                cx, cy = a[4] + ox, a[5] + oy
            elif U == "S":
                x1, y1 = (2 * cx - lcx, 2 * cy - lcy) if lastc in ("C", "S") else (cx, cy)
                p.cubicTo(x1, y1, a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy)
                lcx, lcy = a[0] + ox, a[1] + oy
                cx, cy = a[2] + ox, a[3] + oy
            elif U == "Q":
                p.quadTo(a[0] + ox, a[1] + oy, a[2] + ox, a[3] + oy)
                lcx, lcy = a[0] + ox, a[1] + oy
                cx, cy = a[2] + ox, a[3] + oy
            elif U == "T":
                x1, y1 = (2 * cx - lcx, 2 * cy - lcy) if lastc in ("Q", "T") else (cx, cy)
                p.quadTo(x1, y1, a[0] + ox, a[1] + oy)
                lcx, lcy = x1, y1
                cx, cy = a[0] + ox, a[1] + oy
        lastc = U
    return p


def _recenter(path: skia.Path, size=None):
    b = path.computeTightBounds()
    m = skia.Matrix.Translate(-b.centerX(), -b.centerY())
    if size is not None and max(b.width(), b.height()) > 0:
        k = size / max(b.width(), b.height())
        m.postScale(k, k)
    out = skia.Path()
    path.transform(m, out)
    return out


# ------------------------------------------------------------------ primitives
class Path(Shape):
    """Shape from an SVG path string. Path("M0 0 L100 0 ...", size=300) recentres and scales."""

    def __init__(self, d, size=None, center=True, **kw):
        p = svg_path(d) if isinstance(d, str) else d
        if center or size is not None:
            p = _recenter(p, size)
        if "fill" not in kw and "stroke" not in kw and "color" not in kw:
            kw["fill"] = C.FG
        super().__init__(p, **kw)


class Circle(Shape):
    r = P()

    def __init__(self, r=100.0, **kw):
        self._r = r
        super().__init__(**kw)

    def _build(self):
        p = skia.Path()
        p.addCircle(0, 0, max(self._r, 0.0))
        return p


class Dot(Circle):
    def __init__(self, r=8.0, **kw):
        super().__init__(r, **kw)


class Ellipse(Shape):
    w = P()
    h = P()

    def __init__(self, w=300.0, h=180.0, **kw):
        self._w, self._h = w, h
        super().__init__(**kw)

    def _build(self):
        p = skia.Path()
        p.addOval(skia.Rect.MakeLTRB(-self._w / 2, -self._h / 2, self._w / 2, self._h / 2))
        return p


class Rect(Shape):
    """Rect(w, h, r=corner_radius). Centred on its position."""
    w = P()
    h = P()
    r = P()

    def __init__(self, w=300.0, h=180.0, r=0.0, **kw):
        self._w, self._h, self._r = w, h, r
        super().__init__(**kw)

    def _build(self):
        p = skia.Path()
        rect = skia.Rect.MakeLTRB(-self._w / 2, -self._h / 2, self._w / 2, self._h / 2)
        r = max(0.0, min(self._r, abs(self._w) / 2, abs(self._h) / 2))
        if r > 0:
            p.addRoundRect(rect, r, r)
        else:
            p.addRect(rect)
        return p


class Square(Rect):
    def __init__(self, s=200.0, r=0.0, **kw):
        super().__init__(s, s, r, **kw)


class Bar(Shape):
    """A rect that grows from a fixed edge: Bar(w, h, r, grow=UP). Animate w or h; the base stays put."""
    w = P()
    h = P()
    r = P()

    def __init__(self, w=60.0, h=200.0, r=6.0, grow="up", **kw):
        self._w, self._h, self._r = w, h, r
        self.grow = grow
        super().__init__(**kw)
        self.pivot = (0, 0)

    def _build(self):
        w, h = self._w, self._h
        p = skia.Path()
        if abs(w) < 1e-6 or abs(h) < 1e-6:
            return p
        if self.grow == "up":
            rect = skia.Rect.MakeLTRB(-w / 2, -max(h, 0), w / 2, -min(h, 0))
            r = min(self._r, abs(w) / 2, abs(h))
            radii = [(r, r), (r, r), (0, 0), (0, 0)] if h >= 0 else [(0, 0), (0, 0), (r, r), (r, r)]
        else:  # right
            rect = skia.Rect.MakeLTRB(min(w, 0), -h / 2, max(w, 0), h / 2)
            r = min(self._r, abs(h) / 2, abs(w))
            radii = [(0, 0), (r, r), (r, r), (0, 0)] if w >= 0 else [(r, r), (0, 0), (0, 0), (r, r)]
        rr = skia.RRect()
        rr.setRectRadii(rect, [skia.Point(*q) for q in radii])
        p.addRRect(rr)
        return p


class Line(Shape):
    """Line((x1, y1), (x2, y2)). Endpoints are tweenable via .a and .b"""
    _color_target = "stroke"
    a = P()
    b = P()

    def __init__(self, a=(-100, 0), b=(100, 0), **kw):
        self._a, self._b = pt(a), pt(b)
        if "stroke" not in kw and "color" not in kw:
            kw["stroke"] = C.FG
        super().__init__(**kw)

    def _build(self):
        return _poly([self._a, self._b])


class Arrow(Shape):
    """Arrow from a to b. bend curves it (fraction of length, +left / -right). both=True for two heads.

    The head rides the tip while the arrow draws on (animate draw_end).
    """
    _color_target = "stroke"
    a = P()
    b = P()
    bend = P()

    def __init__(self, a=(-100, 0), b=(100, 0), bend=0.0, head=None, both=False, **kw):
        self._a, self._b, self._bend = pt(a), pt(b), bend
        self.head = head
        self.both = both
        if "stroke" not in kw and "color" not in kw:
            kw["stroke"] = C.FG
        super().__init__(**kw)

    def _build(self):
        a, b = np.asarray(self._a, float), np.asarray(self._b, float)
        p = skia.Path()
        p.moveTo(a[0], -a[1])
        if self._bend:
            d = b - a
            n = np.array([-d[1], d[0]])
            c = (a + b) / 2 + n * self._bend
            p.quadTo(c[0], -c[1], b[0], -b[1])
        else:
            p.lineTo(b[0], -b[1])
        return p

    def _paint(self, canvas, a, rc):
        path = self.path
        if self.stroke is None or self.draw_end <= self.draw_start:
            return
        m = skia.PathMeasure(path, False)
        L = m.getLength()
        if L <= 0:
            return
        self.__dict__["_t"] = rc.t
        hs = self.head if self.head is not None else max(16.0, self.stroke_width * 4.4)
        d0, d1 = self.draw_start * L, self.draw_end * L
        vis = d1 - d0
        k = min(1.0, vis / (hs * 1.6)) if hs > 0 and vis < hs * 1.6 else 1.0
        hs_k = hs * k
        seg = skia.Path()
        s0 = d0 + (hs_k * 0.6 if self.both else 0)
        s1 = d1 - hs_k * 0.6
        along = isinstance(self.stroke, C.Gradient) and self.stroke.kind == "along"
        solid = not isinstance(self.stroke, C.Gradient)
        # translucent arrows are drawn opaque into one layer that is then faded, so the shaft / head overlap
        # never shows as a darker blob
        layer_a = a * self.stroke_opacity * (C.rgba(self.stroke)[3] if solid else 1.0)
        layered = layer_a < 0.999
        spec = (*C.rgba(self.stroke)[:3], 1.0) if solid and layered else self.stroke
        sa = 1.0 if layered else a * self.stroke_opacity
        paint = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=self.stroke_width)
        paint.setStrokeCap(skia.Paint.kRound_Cap)
        self._set_paint(paint, spec, sa)
        if self.dash:
            paint.setPathEffect(skia.DashPathEffect.Make([float(v) for v in self.dash], self._phase()))
        head = skia.Paint(AntiAlias=True)
        heads = []
        hp = skia.Path()
        for dist, sign in ([(d1, 1.0)] + ([(d0, -1.0)] if self.both else [])) if hs > 0 else []:
            r = m.getPosTan(dist)
            if r is None:
                continue
            pos, tan = r
            tx, ty = tan.x() * sign, tan.y() * sign
            nx, ny = -ty, tx
            bx, by = pos.x() - tx * hs_k, pos.y() - ty * hs_k
            w = hs_k * 0.5
            # a slightly swept-back head: reads as drawn, not as a stamped triangle
            hp.moveTo(pos.x(), pos.y())
            hp.lineTo(bx + nx * w, by + ny * w)
            hp.lineTo(pos.x() - tx * hs_k * 0.78, pos.y() - ty * hs_k * 0.78)
            hp.lineTo(bx - nx * w, by - ny * w)
            hp.close()
            heads.append(sign)
        if along:
            cs = self.stroke.colors
            self._set_paint(head, cs[-1] if heads and heads[0] > 0 else cs[0], sa)
        else:
            self._set_paint(head, spec, sa)
        if s1 > s0:
            m.getSegment(s0, s1, seg, True)
        if layered:
            b = path.getBounds()
            e = hs + self.stroke_width + 3 * self.glow + 4
            lp = skia.Paint()
            lp.setAlphaf(max(0.0, layer_a))
            canvas.saveLayer(skia.Rect.MakeLTRB(b.left() - e, b.top() - e, b.right() + e, b.bottom() + e), lp)
        if self.glow > 0:
            for sigma, kk in ((self.glow, 0.55), (self.glow * 0.35, 0.5)):
                for src, pth in ((paint, seg), (head, hp)):
                    g = skia.Paint(src)
                    g.setAlphaf(g.getAlphaf() * kk)
                    g.setImageFilter(skia.ImageFilters.Blur(sigma, sigma))
                    g.setBlendMode(skia.BlendMode.kPlus)
                    canvas.drawPath(pth, g)
        if along and s1 > s0:
            self._ribbon(canvas, sa, self.stroke, span=(s0, s1))
        else:
            canvas.drawPath(seg, paint)
        if hs_k > 0 and not hp.isEmpty():
            fx = skia.CornerPathEffect.Make(hs_k * 0.1)
            if fx is not None:
                head.setPathEffect(fx)
            canvas.drawPath(hp, head)
        if layered:
            canvas.restore()


class Polygon(Shape):
    """Closed polygon through points [(x, y), ...]. round=12 softens the corners."""
    points = P()

    def __init__(self, points, **kw):
        self._points = np.asarray(points, dtype=float)
        super().__init__(**kw)

    def _build(self):
        return _poly(self._points, closed=True)


class RegularPolygon(Shape):
    n = P()
    r = P()

    def __init__(self, n=6, r=100.0, **kw):
        self._n, self._r = n, r
        super().__init__(**kw)

    def _build(self):
        n = int(self._n)
        a = np.arange(n) * TAU / n + math.pi / 2
        return _poly(np.c_[np.cos(a), np.sin(a)] * self._r, closed=True)


class Triangle(RegularPolygon):
    def __init__(self, r=100.0, **kw):
        super().__init__(3, r, **kw)


class Star(Shape):
    n = P()
    r = P()
    inner = P()

    def __init__(self, n=5, r=100.0, inner=0.45, **kw):
        self._n, self._r, self._inner = n, r, inner
        super().__init__(**kw)

    def _build(self):
        n = int(self._n)
        a = np.arange(2 * n) * math.pi / n + math.pi / 2
        rad = np.where(np.arange(2 * n) % 2 == 0, self._r, self._r * self._inner)
        return _poly(np.c_[np.cos(a) * rad, np.sin(a) * rad], closed=True)


class Arc(Shape):
    """Circular arc, angles in degrees counter-clockwise from +x. Arc(r, start=0, end=270)."""
    _color_target = "stroke"
    r = P()
    start = P()
    end = P()

    def __init__(self, r=100.0, start=0.0, end=180.0, **kw):
        self._r, self._start, self._end = r, start, end
        if "stroke" not in kw and "color" not in kw:
            kw["stroke"] = C.FG
        super().__init__(**kw)
        self.pivot = (0, 0)

    def _build(self):
        p = skia.Path()
        r = self._r
        sw = self._end - self._start
        if abs(sw) >= 360:
            p.addCircle(0, 0, r)
        elif abs(sw) > 1e-4:
            p.addArc(skia.Rect.MakeLTRB(-r, -r, r, r), -self._start, -sw)
        return p


class Sector(Shape):
    """Pie slice / donut segment. Angles in degrees CCW from +x; inner=radius of the hole; gap=px between slices."""
    r = P()
    inner = P()
    start = P()
    end = P()
    gap = P()

    def __init__(self, r=200.0, start=0.0, end=90.0, inner=0.0, gap=0.0, **kw):
        self._r, self._inner, self._start, self._end, self._gap = r, inner, start, end, gap
        super().__init__(**kw)
        self.pivot = (0, 0)

    def _build(self):
        p = skia.Path()
        r, ri = self._r, max(0.0, self._inner)
        a0, a1 = self._start, self._end
        if a1 < a0:
            a0, a1 = a1, a0
        sw = a1 - a0
        if sw <= 1e-4 or r <= 0:
            return p
        if sw >= 359.999:
            p.addCircle(0, 0, r)
            if ri > 0:
                p.addCircle(0, 0, ri, skia.PathDirection.kCCW)
            return p
        g = self._gap / 2
        do = math.degrees(math.asin(min(1.0, g / r))) if g > 0 else 0.0
        o0, o1 = a0 + do, a1 - do
        if o1 <= o0:
            return p
        p.arcTo(skia.Rect.MakeLTRB(-r, -r, r, r), -o0, -(o1 - o0), True)
        if ri > max(g, 0.5):
            di = math.degrees(math.asin(min(1.0, g / ri))) if g > 0 else 0.0
            i0, i1 = a0 + di, a1 - di
            if i1 > i0:
                p.arcTo(skia.Rect.MakeLTRB(-ri, -ri, ri, ri), -i1, (i1 - i0), False)
            else:
                mid = math.radians((a0 + a1) / 2)
                p.lineTo(ri * math.cos(mid), -ri * math.sin(mid))
        else:
            if g > 0:  # apex pulled out so neighbouring gaps stay parallel
                mid = math.radians((a0 + a1) / 2)
                half = math.radians(sw / 2)
                d = g / max(math.sin(half), 1e-3)
                p.lineTo(min(d, r * 0.9) * math.cos(mid), -min(d, r * 0.9) * math.sin(mid))
            else:
                p.lineTo(0, 0)
        p.close()
        return p

    def mid_point(self, k=1.0):
        """Scene point at the middle angle, k * radius from the centre (k=1 on the rim)."""
        a = math.radians((self._start + self._end) / 2)
        rr = (self._inner + (self._r - self._inner) * k) if self._inner > 0 and k <= 1 else self._r * k
        return self.to_world((rr * math.cos(a), rr * math.sin(a)))


class Ring(Sector):
    """Full ring: Ring(r=200, width=24)."""

    def __init__(self, r=200.0, width=24.0, **kw):
        super().__init__(r, 0, 360, inner=r - width, **kw)


class Curve(Shape):
    """Smooth curve through points (Catmull-Rom). smooth=False for a polyline; closed=True to loop."""
    _color_target = "stroke"
    points = P()

    def __init__(self, points, smooth=True, closed=False, **kw):
        self._points = np.asarray(points, dtype=float)
        self.smooth, self.closed = smooth, closed
        if "stroke" not in kw and "color" not in kw and "fill" not in kw:
            kw["stroke"] = C.FG
        super().__init__(**kw)

    def _build(self):
        return (_smooth if self.smooth else _poly)(self._points, self.closed)


def Polyline(points, **kw):
    return Curve(points, smooth=False, **kw)


class Bezier(Shape):
    _color_target = "stroke"

    def __init__(self, p0, p1, p2, p3, **kw):
        p = skia.Path()
        p.moveTo(p0[0], -p0[1])
        p.cubicTo(p1[0], -p1[1], p2[0], -p2[1], p3[0], -p3[1])
        if "stroke" not in kw and "color" not in kw:
            kw["stroke"] = C.FG
        super().__init__(p, **kw)


class Parametric(Curve):
    """Curve of fn(t) -> (x, y) for t in (t0, t1). live=True re-samples every frame (fn may read Vars)."""

    def __init__(self, fn, t=(0.0, TAU), n=400, live=False, **kw):
        self.fn, self.t_range, self.n = fn, t, n
        kw.setdefault("smooth", n < 600)
        super().__init__(self._sample(), **kw)
        if live:
            self.always(lambda s: setattr(s, "points", s._sample()))

    def _sample(self):
        ts = np.linspace(self.t_range[0], self.t_range[1], self.n)
        try:
            out = self.fn(ts)
            arr = np.stack([np.broadcast_to(np.asarray(out[0], float), ts.shape),
                            np.broadcast_to(np.asarray(out[1], float), ts.shape)], axis=1)
        except Exception:
            arr = np.array([self.fn(float(v)) for v in ts], dtype=float)
        return arr


class Brace(Shape):
    """Curly brace spanning from a to b, bulging to the left of a->b. Brace((x1,y),(x2,y), depth=28)."""
    _color_target = "stroke"

    def __init__(self, a, b, depth=28.0, **kw):
        a, b = pt(a), pt(b)
        d = b - a
        L = float(np.hypot(*d))
        u = d / max(L, 1e-6)
        n = np.array([-u[1], u[0]])
        q = min(depth, L / 4)

        def P_(s, h):
            v = a + u * s + n * h
            return v[0], -v[1]

        p = skia.Path()
        p.moveTo(*P_(0, 0))
        p.cubicTo(*P_(0, depth * 0.6), *P_(q * 0.2, depth * 0.5), *P_(q, depth * 0.5))
        p.lineTo(*P_(L / 2 - q, depth * 0.5))
        p.cubicTo(*P_(L / 2 - q * 0.3, depth * 0.5), *P_(L / 2, depth * 0.6), *P_(L / 2, depth))
        p.cubicTo(*P_(L / 2, depth * 0.6), *P_(L / 2 + q * 0.3, depth * 0.5), *P_(L / 2 + q, depth * 0.5))
        p.lineTo(*P_(L - q, depth * 0.5))
        p.cubicTo(*P_(L - q * 0.2, depth * 0.5), *P_(L, depth * 0.6), *P_(L, 0))
        self.tip = a + u * (L / 2) + n * depth
        if "stroke" not in kw and "color" not in kw:
            kw["stroke"] = C.SOFT
        kw.setdefault("stroke_width", 3)
        super().__init__(p, **kw)


class Custom(Node):
    """Escape hatch: draw with raw Skia. fn(canvas, t) in local coords (y DOWN, origin at node position)."""

    _live = True

    def __init__(self, fn, bounds=None, **kw):
        self.fn = fn
        self._b = bounds
        super().__init__(**kw)

    def _own_bounds(self):
        if self._b is None:
            return None
        w, h = self._b
        return skia.Rect.MakeLTRB(-w / 2, -h / 2, w / 2, h / 2)

    def _paint(self, canvas, a, rc):
        if a < 0.997:
            canvas.saveLayerAlpha(None, int(a * 255))
            self.fn(canvas, rc.t)
            canvas.restore()
        else:
            self.fn(canvas, rc.t)


class Image(Node):
    """Bitmap image: Image("photo.png", width=600). r = corner radius."""

    def __init__(self, src, width=None, height=None, r=0.0, **kw):
        self.image = skia.Image.open(src) if isinstance(src, str) else src
        iw, ih = self.image.width(), self.image.height()
        if width is None and height is None:
            width = iw
        if width is None:
            width = height * iw / ih
        if height is None:
            height = width * ih / iw
        self.w, self.h, self.r = width, height, r
        super().__init__(**kw)

    def _own_bounds(self):
        return skia.Rect.MakeLTRB(-self.w / 2, -self.h / 2, self.w / 2, self.h / 2)

    def _paint(self, canvas, a, rc):
        dst = self._own_bounds()
        p = skia.Paint(AntiAlias=True)
        p.setAlphaf(a)
        if self.r > 0:
            canvas.save()
            canvas.clipRRect(skia.RRect.MakeRectXY(dst, self.r, self.r), skia.ClipOp.kIntersect, True)
        canvas.drawImageRect(self.image, dst, skia.SamplingOptions(skia.CubicResampler.Mitchell()), p)
        if self.r > 0:
            canvas.restore()


class Dynamic(Group):
    """Rebuilds its content every frame: Dynamic(lambda: Line(a.center, b.center, stroke=BLUE))."""

    def __init__(self, fn, **kw):
        super().__init__(**kw)
        self.fn = fn
        self._n = len([p for p in __import__("inspect").signature(fn).parameters.values() if p.default is p.empty])
        self._refresh(0.0)
        self.always(lambda s, t: s._refresh(t))

    def _refresh(self, t):
        for c in self.children:
            c.parent = None
        self.children = []
        out = self.fn(t) if self._n else self.fn()
        if out is not None:
            self.add(out)
