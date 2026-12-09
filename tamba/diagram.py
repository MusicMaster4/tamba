"""Diagrams that explain without words: icon tiles, clean connectors, travelling pulses, auto-laid-out graphs.

    g = Graph({"Client": "monitor", "API": "server", "DB": "database"}, [("Client", "API"), ("API", "DB")])
    self.play(g.enter())                 # nodes appear rank by rank, edges grow between them
    self.play(g.pulse("Client", "DB"))   # a light travels the route hop by hop, each node pings on arrival
    self.play(g.highlight("API"))        # focus: colour the API, dim the rest;  g.reset() undoes it

Everything is neutral grey until something happens; colour only marks activity.
"""
from __future__ import annotations

import math
from collections import deque

import numpy as np
import skia

from . import color as C
from .anim import Anim, Par, Seq, From, Draw
from .node import Node, Group, BBox, pt, UP, DOWN, LEFT, RIGHT, _bbox_of
from .shapes import Shape, Rect, Circle, Polygon
from .text import Text

__all__ = ["Tile", "Edge", "Send", "Graph", "Flow", "Tree", "Stack"]

_EDGE_COLOR = "#57534D"   # a touch quieter than DIM: connectors are structure, not content
_IDLE_STROKE = "#4A4743"
_QUIET = "#2E2C2A"
_PLANE = "#1C1B1A"         # opaque, so stacked planes hide what is behind them


def _smooth01(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _unit(v):
    v = np.asarray(v, dtype=float)
    n = float(np.hypot(*v))
    return v / n if n > 1e-9 else np.array([0.0, 0.0])


def _side(d):
    """Snap a direction to one of the four sides."""
    d = np.asarray(d, dtype=float)
    if abs(d[0]) >= abs(d[1]):
        return RIGHT if d[0] >= 0 else LEFT
    return UP if d[1] >= 0 else DOWN


def _named(anim, desc):
    """Label an animation for `tamba check --timeline`."""
    anim._desc = desc
    return anim


def _union(a, b):
    return BBox(min(a.left, b.left), min(a.bottom, b.bottom), max(a.right, b.right), max(a.top, b.top))


class _Temp(Anim):
    """Create a throw-away node when the animation starts, drive it, remove it at the end."""

    def __init__(self, parent, make, drive, dur, ease=None, delay=0.0, at=None):
        super().__init__(dur, ease, delay)
        self.parent, self.make, self.drive, self.at = parent, make, drive, at
        self.n = None

    def begin(self):
        self.n = self.make()
        self.parent.add(self.n)
        if self.at is not None:
            self.n.move_to(self.at() if callable(self.at) else self.at)

    def update(self, a):
        if self.n is not None:
            self.drive(self.n, a)

    def finish(self):
        if self.n is not None:
            self.n.remove_self()
            self.n = None


class _Blink(Anim):
    """Stroke swells toward a colour and settles back (fills are left alone: no solid blobs)."""

    default_ease = "linear"

    def __init__(self, shape, color, dur=0.6, delay=0.0):
        super().__init__(dur, None, delay)
        self.s, self.col = shape, color

    def begin(self):
        self.base = self.s.stroke

    def update(self, a):
        if self.base is None or isinstance(self.base, C.Gradient):
            return
        w = math.sin(math.pi * min(1.0, a)) ** 1.2
        self.s.stroke = C.mix(self.base, self.col, w) if a < 1 else self.base


# ------------------------------------------------------------------ tiles (icon-first nodes)
class Tile(Group):
    """Icon-first diagram node: Tile("database", "Postgres") = a line icon in a soft rounded frame + a short tag.

    shape: "square" (default with an icon) | "circle" | "dot" (default without one) | "box" (text= inside) | "none"
    tag: 1-2 words under the frame (tag_side=RIGHT/UP/LEFT moves it).  color: the hue used when it is active.
    .body (what edges attach to)  .icon  .tag  .label
    .activate(color) / .deactivate() / .ping(color) return animations. Default enter(): frame, icon, then tag.
    """

    def __init__(self, icon=None, tag=None, size=96.0, shape=None, color=None, text=None, tag_side=DOWN,
                 tag_size=None, fill=None, stroke=None, icon_color=None, **kw):
        super().__init__()
        self.size = float(size)
        self.hue = color if color is not None else C.ACCENT
        if shape is None:
            shape = "box" if text else ("square" if icon else "dot")
        self.shape = shape
        self.tag_side = np.asarray(tag_side, dtype=float)
        s = self.size
        self.icon = self.label = self.tag = None
        stroke = stroke if stroke is not None else _IDLE_STROKE
        fill_ = fill if fill is not None else C.alpha(C.FG, 0.03)
        if shape == "dot":
            self.body = Circle(s * 0.17, fill=fill if fill is not None else C.BG, stroke=stroke, stroke_width=2.0)
        elif shape == "circle":
            self.body = Circle(s / 2, fill=fill_, stroke=stroke, stroke_width=1.5)
        elif shape == "box":
            self.label = Text(text, size=s * 0.27, weight=500, color=C.SOFT)
            h = s * 0.66
            ic = None
            if icon:
                from .icons import Icon
                ic = Icon(icon, size=s * 0.3, color=icon_color or C.SOFT, weight=1.6)
                self.label.next_to(ic, RIGHT, s * 0.12)
                self.icon = ic
            inner = Group(*[n for n in (ic, self.label) if n is not None])
            w = max(h * 1.4, inner.width + s * 0.5)
            self.body = Rect(w, h, min(h * 0.3, 16.0), fill=fill_, stroke=stroke, stroke_width=1.5)
            inner.move_to(0, 0)
        elif shape == "none":
            self.body = Rect(s * 0.62, s * 0.62, 0, stroke=_IDLE_STROKE, stroke_width=0.0)
            self.body.fill = None
        else:  # square
            self.body = Rect(s, s, s * 0.24, fill=fill_, stroke=stroke, stroke_width=1.5)
        self.add(self.body)
        if icon and self.icon is None:
            from .icons import Icon
            k = 0.62 if shape == "none" else 0.44
            self.icon = Icon(icon, size=s * k, color=icon_color or C.SOFT, weight=1.5)
        for n in (self.icon, self.label):
            if n is not None:
                self.add(n)
        if tag:
            ts = tag_size or max(20.0, min(28.0, s * 0.25))
            self.tag = Text(tag, size=ts, weight=450, color=C.MUTED)
            gap = s * (0.16 if shape != "dot" else 0.14) + 2
            self.tag.next_to(self.body, self.tag_side, gap)
            self.add(self.tag)
        self._idle = {}
        if kw:
            self.set(**kw)

    # ---------------------------------------------------------------- geometry for connectors
    def port(self, side, gap=8.0):
        """Scene point where an edge leaving through `side` (UP/DOWN/LEFT/RIGHT) attaches."""
        side = np.asarray(side, dtype=float)
        b = self.body.bbox
        if self.tag is not None and np.allclose(side, self.tag_side):
            b = _union(b, self.tag.bbox)
        elif isinstance(self.body, Circle):
            r = self.body.bbox.width / 2
            return b.center + _unit(side) * (r + gap)
        return b.anchor(side) + side * gap

    def toward(self, p, gap=8.0):
        """Point on the frame (plus gap) in the direction of scene point p (for straight edges)."""
        b = self.body.bbox
        c = b.center
        d = pt(p) - c
        L = float(np.hypot(*d))
        if L < 1e-6:
            return c
        if isinstance(self.body, Circle):
            return c + d / L * (b.width / 2 + gap)
        b = b.pad(gap)
        tx = (b.width / 2) / abs(d[0]) if abs(d[0]) > 1e-9 else float("inf")
        ty = (b.height / 2) / abs(d[1]) if abs(d[1]) > 1e-9 else float("inf")
        return c + d * min(tx, ty, 1.0)

    # ---------------------------------------------------------------- states
    def _remember(self):
        if not self._idle:
            b = self.body
            self._idle = dict(stroke=b.stroke, fill=b.fill, glow=b.glow,
                              icon=self.icon.stroke if self.icon is not None else None,
                              label=self.label.color if self.label is not None else None,
                              tag=self.tag.color if self.tag is not None else None)

    def activate(self, color=None, dur=0.4, glow=None):
        """Light the node up in its hue (or `color`): frame, icon and tag take the colour."""
        self._remember()
        col = color if color is not None else self.hue
        b = self.body
        an = [] if self.shape == "none" else             [b.to(stroke=col, fill=C.mix(C.BG, col, 0.85) if self.shape == "dot" else C.alpha(col, 0.09),
                  glow=glow if glow is not None else (8.0 if self.shape == "dot" else 0.0), dur=dur)]
        if self.icon is not None:
            an.append(self.icon.to(stroke=col, dur=dur))
        if self.label is not None:
            an.append(self.label.to(color=C.FG, dur=dur))
        if self.tag is not None:
            an.append(self.tag.to(color=C.SOFT, dur=dur))
        return _named(Par(*an), f"{_tname(self)}.activate()")

    def deactivate(self, dur=0.4):
        """Back to the neutral look."""
        if not self._idle:
            return Par()
        i = self._idle
        an = [] if self.shape == "none" else [self.body.to(stroke=i["stroke"], fill=i["fill"], glow=i["glow"],
                                                          dur=dur)]
        if self.icon is not None:
            an.append(self.icon.to(stroke=i["icon"], dur=dur))
        if self.label is not None:
            an.append(self.label.to(color=i["label"], dur=dur))
        if self.tag is not None:
            an.append(self.tag.to(color=i["tag"], dur=dur))
        return Par(*an)

    def ping(self, color=None, dur=0.7, scale=1.3):
        """Arrival cue: a thin ring leaves the frame and fades, the frame flashes the colour."""
        col = color if color is not None else self.hue
        body = self.body

        def make():
            bb = body.bbox
            if isinstance(body, Circle):
                n = Circle(bb.width / 2, fill=None, stroke=col, stroke_width=1.6)
            else:
                n = Rect(bb.width, bb.height, getattr(body, "r", 0.0), fill=None, stroke=col, stroke_width=1.6)
            n.opacity = 0.0
            return n

        def drive(n, a):
            k = 1.0 + (scale - 1.0) * a
            n.sx = n.sy = k
            n.opacity = 0.85 * (1.0 - a) * min(1.0, a * 8.0)
        return _named(Par(_Temp(self, make, drive, dur, ease="out_cubic", at=lambda: body.center),
                          _Blink(body, col, dur * 0.9)), f"{_tname(self)}.ping()")

    def _enter(self, dur=None, lag=None, ease=None):
        d = dur or 0.6
        an = [From(self.body, opacity=0, scale=0.86, dur=d, ease=ease or "out_cubic")]
        for n in (self.icon, self.label):
            if n is not None:
                an.append(From(n, opacity=0, scale=0.8, dur=d, delay=0.08, ease=ease or "out_cubic"))
        if self.tag is not None:
            an.append(From(self.tag, opacity=0, dy=-8, dur=d * 0.9, delay=0.16))
        p = Par(*an)
        p._adds = (self,)
        return p


# ------------------------------------------------------------------ edges
class Edge(Shape):
    """Connector between two nodes (or points) that attaches cleanly to their borders.

    route: "curved" (S-curve leaving perpendicular to the sides) | "ortho" (right angles, rounded elbows) | "straight"
    axis: "h" / "v" forces horizontal / vertical exits (default: whichever way the target lies).
    via: waypoints [(x, y), ...] the route passes through (graphs use them to steer long edges around nodes).
    offset: px to slide the whole route sideways (a two-way pair of edges uses +-9 so the lines do not overlap).
    arrow / both: heads at the end / both ends.  gap: px left between the line and the node.  dash=(on, off).
    .send(color) -> a pulse of light travels along it.  .activate(color) / .deactivate().  Enter with "draw".
    """

    _color_target = "stroke"

    def __init__(self, a, b, route="curved", arrow=True, both=False, gap=8.0, color=None, width=1.75, axis=None,
                 radius=18.0, head=None, via=None, offset=0.0, follow=False, **kw):
        self.src, self.dst, self.via, self.offset = a, b, via, offset
        self.route, self.arrow, self.both, self.gap, self.axis, self.radius = route, arrow, both, gap, axis, radius
        self.head = head
        self.hue = C.ACCENT
        kw.setdefault("stroke", color if color is not None else _EDGE_COLOR)
        kw.setdefault("stroke_width", width)
        super().__init__(None, **kw)
        self.fill = None
        self._idle = None
        self.refresh()
        if follow:
            self.always(lambda e: e.refresh())

    # ---------------------------------------------------------------- geometry
    def _local(self, q):
        return self.parent.to_local(q) if self.parent is not None else np.asarray(q, float)

    def _axis_side(self, d):
        if self.axis == "h" or (self.axis is None and abs(d[0]) >= abs(d[1])):
            return RIGHT if d[0] >= 0 else LEFT
        return UP if d[1] >= 0 else DOWN

    def refresh(self):
        """Recompute the route from the nodes' current positions."""
        a, b = self.src, self.dst
        ca, cb = pt(a), pt(b)
        via = [np.asarray(v, float) for v in (self.via or [])]
        path = skia.Path()
        if self.route == "straight" and not via:
            pa = a.toward(cb, self.gap) if isinstance(a, Tile) else _border(a, cb, self.gap)
            pb = b.toward(ca, self.gap) if isinstance(b, Tile) else _border(b, ca, self.gap)
            pa, pb = self._local(pa), self._local(pb)
            path.moveTo(pa[0], -pa[1])
            path.lineTo(pb[0], -pb[1])
            self.path = path
            self._mark()
            return self
        la, lb = self._local(ca), self._local(cb)
        sa = self._axis_side((via[0] if via else lb) - la)
        sb = self._axis_side((via[-1] if via else la) - lb)
        if not via and self.axis is not None:
            sb = -sa
        pa = self._local(a.port(sa, self.gap) if isinstance(a, Tile) else _side_point(a, sa, self.gap))
        pb = self._local(b.port(sb, self.gap) if isinstance(b, Tile) else _side_point(b, sb, self.gap))
        if self.offset:
            o = (UP if abs(sa[0]) > 0 else RIGHT) * self.offset
            pa, pb, via = pa + o, pb + o, [v + o for v in via]
        P = [pa] + via + [pb]
        horiz = abs(sa[0]) > 0
        ax = 0 if horiz else 1
        path.moveTo(pa[0], -pa[1])
        if self.route in ("curved", "straight"):
            # tangents: out of a along its side, into b against its side, along the flow at waypoints
            tan = [sa] + [sa for _ in via] + [-sb]
            for i in range(len(P) - 1):
                p0, p1 = P[i], P[i + 1]
                if abs(p1[1 - ax] - p0[1 - ax]) < 0.5 and abs(tan[i][1 - ax]) < 1e-6                         and abs(tan[i + 1][1 - ax]) < 1e-6:
                    path.lineTo(p1[0], -p1[1])
                    continue
                k = max(30.0, abs(p1[ax] - p0[ax]) * 0.5)
                c1, c2 = p0 + tan[i] * k, p1 - tan[i + 1] * k
                path.cubicTo(c1[0], -c1[1], c2[0], -c2[1], p1[0], -p1[1])
        else:  # ortho: right angles with rounded elbows
            pts = [P[0]]
            for p0, p1 in zip(P, P[1:]):
                if horiz:
                    mx = (p0[0] + p1[0]) / 2
                    pts += [np.array([mx, p0[1]]), np.array([mx, p1[1]]), p1]
                else:
                    my = (p0[1] + p1[1]) / 2
                    pts += [np.array([p0[0], my]), np.array([p1[0], my]), p1]
            clean = [pts[0]]
            for q in pts[1:]:
                if float(np.hypot(*(q - clean[-1]))) > 0.5:
                    clean.append(q)
            pts = clean
            r = self.radius
            for i in range(1, len(pts) - 1):
                p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
                l1, l2 = float(np.hypot(*(p1 - p0))), float(np.hypot(*(p2 - p1)))
                rr = min(r, l1 / 2 if i > 1 else l1, l2 / 2 if i < len(pts) - 2 else l2)
                path.arcTo(p1[0], -p1[1], p2[0], -p2[1], max(0.0, rr))
            path.lineTo(pts[-1][0], -pts[-1][1])
        self.path = path
        self._mark()
        return self

    @property
    def start(self):
        """Scene point where the edge begins."""
        return self.point_at(0.0)

    @property
    def end(self):
        return self.point_at(1.0)

    # ---------------------------------------------------------------- drawing (line + crisp arrowheads)
    def _head_size(self):
        return self.head if self.head is not None else max(10.0, self.stroke_width * 5.2)

    def _paint(self, canvas, a, rc):
        path = self.path
        if self.stroke is None or self.draw_end <= self.draw_start or path is None:
            return
        m = skia.PathMeasure(path, False)
        L = m.getLength()
        if L <= 0:
            return
        hs = self._head_size() if self.arrow else 0.0
        d0, d1 = self.draw_start * L, self.draw_end * L
        vis = d1 - d0
        k = min(1.0, vis / (hs * 1.6)) if hs > 0 and vis < hs * 1.6 else 1.0
        hk = hs * k
        s0 = d0 + (hk * 0.6 if self.both and hs > 0 else 0.0)
        s1 = d1 - hk * 0.6
        paint = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=self.stroke_width)
        paint.setStrokeCap(skia.Paint.kButt_Cap if hs > 0 else skia.Paint.kRound_Cap)
        paint.setStrokeJoin(skia.Paint.kRound_Join)
        self._set_paint(paint, self.stroke, a * self.stroke_opacity)
        if self.dash:
            paint.setPathEffect(skia.DashPathEffect.Make([float(v) for v in self.dash], 0))
        seg = skia.Path()
        if s1 > s0:
            m.getSegment(s0, s1, seg, True)
        hp = skia.Path()
        if hk > 0:
            for dist, sign in [(d1, 1.0)] + ([(d0, -1.0)] if self.both else []):
                r = m.getPosTan(dist)
                if r is None:
                    continue
                pos, tan = r
                tx, ty = tan.x() * sign, tan.y() * sign
                nx, ny = -ty, tx
                bx, by = pos.x() - tx * hk, pos.y() - ty * hk
                w = hk * 0.42
                nb = 0.22 * hk   # notch: a slightly swept-back head reads as finished, not clip-art
                hp.moveTo(pos.x(), pos.y())
                hp.lineTo(bx + nx * w, by + ny * w)
                hp.lineTo(bx + tx * nb, by + ty * nb)
                hp.lineTo(bx - nx * w, by - ny * w)
                hp.close()
        if self.glow > 0:
            for sigma, kk in ((self.glow, 0.5), (self.glow * 0.35, 0.45)):
                g = skia.Paint(paint)
                g.setAlphaf(g.getAlphaf() * kk)
                g.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, sigma))
                g.setBlendMode(skia.BlendMode.kPlus)
                canvas.drawPath(seg, g)
        canvas.drawPath(seg, paint)
        if hk > 0:
            head = skia.Paint(AntiAlias=True)
            self._set_paint(head, self.stroke, a * self.stroke_opacity)
            head.setPathEffect(skia.CornerPathEffect.Make(hk * 0.1))
            canvas.drawPath(hp, head)

    # ---------------------------------------------------------------- states & signals
    def activate(self, color=None, dur=0.4, width=None):
        """Colour the connector (and thicken it a little)."""
        if self._idle is None:
            self._idle = (self.stroke, self.stroke_width, self.opacity)
        col = color if color is not None else self.hue
        return self.to(stroke=col, stroke_width=width or self._idle[1] * 1.2, opacity=1.0, dur=dur)

    def deactivate(self, dur=0.4):
        if self._idle is None:
            return Par()
        st, sw, op = self._idle
        return self.to(stroke=st, stroke_width=sw, opacity=op, dur=dur)

    def send(self, color=None, dur=None, reverse=False, ping=True, width=None, tail=None, glow=7.0, ease=None,
             delay=0.0):
        """A pulse of light travels the edge (reverse=True goes back); the node it reaches pings."""
        col = color if color is not None else self.hue
        s = Send(self, col, dur=dur, reverse=reverse, width=width, tail=tail, glow=glow, ease=ease, delay=delay)
        target = self.src if reverse else self.dst
        desc = f"send {_tname(self.dst if reverse else self.src)} -> {_tname(target)}"
        if ping and isinstance(target, Tile):
            p = Par(s, target.ping(col).after(delay + s.dur * 0.88))
            p.dur = s.total     # the hop is over when the light arrives; the ring fades on during what follows
            return _named(p, desc)
        return _named(s, desc)

    def stream(self, n=3, every=0.4, color=None, **kw):
        """n pulses in a row: a steady flow of data."""
        return Par(*[self.send(color, ping=(i == n - 1), **kw).after(i * every) for i in range(n)])


def _tname(n):
    k = getattr(n, "key", None)
    if k is not None:
        return str(k)
    t = getattr(n, "tag", None)
    return t.plain if isinstance(t, Text) else type(n).__name__


def _border(node, toward, gap):
    if not isinstance(node, Node):
        return pt(node)
    c = pt(node)
    d = pt(toward) - c
    L = float(np.hypot(*d))
    if L < 1e-6:
        return c
    if isinstance(node, Circle):
        return c + d / L * (node.width / 2 + gap)
    b = _bbox_of(node).pad(gap)
    tx = (b.width / 2) / abs(d[0]) if abs(d[0]) > 1e-9 else float("inf")
    ty = (b.height / 2) / abs(d[1]) if abs(d[1]) > 1e-9 else float("inf")
    return c + d * min(tx, ty, 1.0)


def _side_point(node, side, gap):
    if not isinstance(node, Node):
        return pt(node)
    if isinstance(node, Circle):
        return node.center + _unit(side) * (node.width / 2 + gap)
    return _bbox_of(node).anchor(side) + np.asarray(side) * gap


class _Comet(Node):
    """The travelling light: a bright head and a tapering tail along the edge's own path."""

    def __init__(self, edge, color, width, tail, glow, reverse):
        super().__init__()
        self.edge, self.col, self.w, self.tail, self.glow, self.rev = edge, color, width, tail, glow, reverse
        self.u = 0.0
        self.z = 5

    def _paint(self, canvas, a, rc):
        path = self.edge.path
        if path is None:
            return
        m = skia.PathMeasure(path, False)
        L = m.getLength()
        if L <= 0:
            return
        u = self.u
        env = a * min(1.0, u / 0.05) * (1.0 - 0.75 * _smooth01((u - 0.86) / 0.14))
        if env <= 0.002:
            return
        hd = (1.0 - u) * L if self.rev else u * L
        tl = min(self.tail, L * 0.7) * min(1.0, 0.25 + u * 3.0)
        t0 = min(L, hd + tl) if self.rev else max(0.0, hd - tl)
        r, g, b, al = C.rgba(self.col)
        N = 14
        for i in range(N):
            f0, f1 = i / N, (i + 1) / N
            x0, x1 = t0 + (hd - t0) * f0, t0 + (hd - t0) * f1
            if abs(x1 - x0) < 0.05:
                continue
            seg = skia.Path()
            m.getSegment(min(x0, x1), max(x0, x1), seg, True)
            p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=self.w * (0.2 + 0.8 * f1))
            p.setStrokeCap(skia.Paint.kButt_Cap)
            p.setColor4f(skia.Color4f(r, g, b, al * env * f1 ** 1.7))
            canvas.drawPath(seg, p)
        pos = m.getPosTan(hd)
        if pos is None:
            return
        x, y = pos[0].x(), pos[0].y()
        if self.glow > 0:
            gp = skia.Paint(AntiAlias=True, Color4f=skia.Color4f(r, g, b, al * env * 0.75))
            gp.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, self.glow))
            gp.setBlendMode(skia.BlendMode.kPlus)
            canvas.drawCircle(x, y, self.w * 1.6, gp)
        core = C.mix(self.col, C.WHITE, 0.55)
        canvas.drawCircle(x, y, self.w * 0.95, skia.Paint(AntiAlias=True, Color4f=C.sk(core, env)))


class Send(Anim):
    """Anim: a pulse of light along an Edge (or any Shape outline). Usually made by edge.send() / graph.pulse()."""

    default_ease = "in_out_sine"

    def __init__(self, edge, color=None, dur=None, reverse=False, width=None, tail=None, glow=7.0, ease=None,
                 delay=0.0):
        L = edge.length()
        if dur is None:
            dur = max(0.45, min(1.5, 0.3 + L / 950.0))
        super().__init__(dur, ease, delay)
        self.edge, self.col, self.rev, self.glow = edge, color if color is not None else C.ACCENT, reverse, glow
        self.w = width if width is not None else max(3.5, edge.stroke_width * 2.2)
        self.tail = tail if tail is not None else max(60.0, min(180.0, L * 0.35))
        self.c = None

    def nodes(self):
        return []

    def begin(self):
        self.c = _Comet(self.edge, self.col, self.w, self.tail, self.glow, self.rev)
        self.edge.add(self.c)

    def update(self, a):
        if self.c is not None:
            self.c.u = a

    def finish(self):
        if self.c is not None:
            self.c.remove_self()
            self.c = None


# ------------------------------------------------------------------ layouts
def _bfs_rank(keys, edges, roots=None):
    nb = {k: [] for k in keys}
    for u, v in edges:
        nb[u].append(v)
        nb[v].append(u)
    rank = {}
    for r in (roots or []) + list(keys):
        if r in rank:
            continue
        rank[r] = 0 if not rank else (max(rank.values()) + 1 if r not in (roots or []) else 0)
        q = deque([r])
        while q:
            x = q.popleft()
            for y in nb[x]:
                if y not in rank:
                    rank[y] = rank[x] + 1
                    q.append(y)
    return rank


def _layer_ranks(keys, edges):
    """Longest-path layering (cycles broken by DFS order)."""
    succ = {k: [] for k in keys}
    for u, v in edges:
        succ[u].append(v)
    state, back = {}, set()

    def dfs(x):
        stack = [(x, iter(succ[x]))]
        state[x] = 1
        while stack:
            n, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[n] = 2
                stack.pop()
            elif state.get(nxt) == 1:
                back.add((n, nxt))
            elif nxt not in state:
                state[nxt] = 1
                stack.append((nxt, iter(succ[nxt])))
    for k in keys:
        if k not in state:
            dfs(k)
    dag = [(u, v) for u, v in edges if (u, v) not in back and u != v]
    indeg = {k: 0 for k in keys}
    for u, v in dag:
        indeg[v] += 1
    rank = {k: 0 for k in keys}
    q = deque([k for k in keys if indeg[k] == 0])
    out = {k: [] for k in keys}
    for u, v in dag:
        out[u].append(v)
    while q:
        x = q.popleft()
        for y in out[x]:
            rank[y] = max(rank[y], rank[x] + 1)
            indeg[y] -= 1
            if indeg[y] == 0:
                q.append(y)
    # pull sources forward to sit just before their first child (shorter edges)
    for k in keys:
        if not any(v == k for _, v in dag) and out[k]:
            rank[k] = max(rank[k], min(rank[v] for v in out[k]) - 1)
    return rank


def _order_layers(layers, edges, sweeps=6):
    """Barycentre ordering to reduce crossings."""
    pred = {}
    succ = {}
    for u, v in edges:
        pred.setdefault(v, []).append(u)
        succ.setdefault(u, []).append(v)
    for it in range(sweeps):
        rng = range(1, len(layers)) if it % 2 == 0 else range(len(layers) - 2, -1, -1)
        for i in rng:
            ref = layers[i - 1] if it % 2 == 0 else layers[i + 1]
            pos = {k: j for j, k in enumerate(ref)}
            nbrs = pred if it % 2 == 0 else succ
            cur = layers[i]

            def bary(k, j):
                ps = [pos[p] for p in nbrs.get(k, []) if p in pos]
                return (sum(ps) / len(ps)) if ps else j * (len(ref) / max(1, len(cur)))
            layers[i] = [k for _, _, k in sorted((bary(k, j), j, k) for j, k in enumerate(cur))]
    return layers


def _force(keys, edges, seed=3, iters=400):
    n = len(keys)
    idx = {k: i for i, k in enumerate(keys)}
    rng = np.random.default_rng(seed)
    ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
    pos = np.c_[np.cos(ang), np.sin(ang)] * 0.6 + rng.normal(0, 0.05, (n, 2))
    E = np.array([(idx[u], idx[v]) for u, v in edges if u != v], dtype=int).reshape(-1, 2)
    k = math.sqrt(4.0 / max(n, 1))
    t = 0.2
    for it in range(iters):
        d = pos[:, None, :] - pos[None, :, :]
        dist = np.hypot(d[..., 0], d[..., 1]) + np.eye(n) + 1e-9
        disp = (d / dist[..., None] * (k * k / dist)[..., None]).sum(1)
        if len(E):
            de = pos[E[:, 0]] - pos[E[:, 1]]
            le = np.hypot(de[:, 0], de[:, 1])[:, None] + 1e-9
            f = de / le * (le * le / k)
            np.add.at(disp, E[:, 0], -f)
            np.add.at(disp, E[:, 1], f)
        disp -= pos * 0.02 * n   # gentle gravity keeps components together
        ln = np.hypot(disp[:, 0], disp[:, 1])[:, None] + 1e-9
        pos += disp / ln * np.minimum(ln, t)
        t = 0.2 * (1 - it / iters) + 0.002
    return {k_: pos[i] for k_, i in idx.items()}


def _tree_pos(roots, children):
    """Tidy tree: leaves get consecutive slots, parents sit centred over their children."""
    pos, depth = {}, {}
    nxt = [0.0]

    def place(k, d):
        depth[k] = d
        kids = children.get(k, [])
        if not kids:
            pos[k] = nxt[0]
            nxt[0] += 1.0
            return
        for c in kids:
            place(c, d + 1)
        pos[k] = (pos[kids[0]] + pos[kids[-1]]) / 2
    for r in roots:
        place(r, 0)
        nxt[0] += 0.5
    if pos:
        mid = (max(pos.values()) + min(pos.values())) / 2
        pos = {k: v - mid for k, v in pos.items()}
    return pos, depth


# ------------------------------------------------------------------ graph

def _spec(key, v, tags):
    if isinstance(v, Node):
        return v
    if v is None:
        d = {}
    elif isinstance(v, str):
        d = {"icon": v}
    elif isinstance(v, (tuple, list)):
        d = {"icon": v[0]}
        if len(v) > 1:
            d["tag"] = v[1]
    elif isinstance(v, dict):
        d = dict(v)
    else:
        raise TypeError(f"Graph node {key!r}: give an icon name, (icon, tag), a dict or a Node, not {v!r}")
    if "tag" not in d and tags and d.get("text") is None:
        d["tag"] = str(key)
    return d


class Graph(Group):
    """Auto-laid-out node-link diagram.

    nodes: {"Client": "monitor", "API": "server"} (key -> icon; the key is the tag)
           | {"k": dict(icon=, tag=, text=, color=, shape=, size=)} | {"k": any Node} | ["a", "b"] | 12 (dots)
    edges: [("a", "b"), ...] (a -> b).   layout: "layered" | "tree" | "force" | "circle" | "grid" | {key: (x, y)}
    direction: RIGHT / DOWN / LEFT / UP for layered and tree.  width / height: the box it fits into.
    route: "curved" | "ortho" | "straight" (default per layout).  size: node size.  arrows, tags: on / off.
    g["API"] is a node (Tile), g.edge("a", "b") an Edge.  g.route(a, b) -> keys on the shortest path.
    Animations: enter()  pulse(a, b)  path(a, b)  highlight(*keys)  reset()  stream(...)  send(a, b)  ping(k)
    """

    def __init__(self, nodes, edges=(), layout="layered", direction=RIGHT, width=1500.0, height=640.0, size=None,
                 route=None, arrows=None, tags=None, color=None, gap=None, rank_gap=None, edge_width=1.75,
                 shape=None, seed=3, **kw):
        super().__init__()
        if isinstance(nodes, int):
            nodes = list(range(nodes))
        if isinstance(nodes, dict):
            items = list(nodes.items())
            tags = True if tags is None else tags
        else:
            items = [(k, None) for k in nodes]
            tags = False if tags is None else tags
        edges = [tuple(e[:2]) for e in edges]
        keys = [k for k, _ in items]
        for u, v in edges:
            for x in (u, v):
                if x not in keys:
                    raise ValueError(f"Edge ({u!r}, {v!r}) names {x!r}, which is not a node. Nodes: {keys}")
        self.keys, self._edges_list = keys, edges
        self.direction = np.asarray(direction, dtype=float)
        lay = layout if isinstance(layout, str) else "manual"
        self.layout = lay
        any_icon = any(isinstance(v, (str, tuple, list)) or (isinstance(v, dict) and ("icon" in v or "text" in v))
                       for _, v in items)
        if size is None:
            size = 96.0 if any_icon else (64.0 if lay in ("force", "circle", "grid") else 72.0)
        self.hue = color if color is not None else C.ACCENT

        # ---- nodes
        self.nodes = {}
        self.node_layer = Group()
        self.edge_layer = Group()
        self.edge_layer.z = -1
        for k, v in items:
            sp = _spec(k, v, tags)
            if isinstance(sp, Node):
                n = sp
                if not hasattr(n, "body"):
                    n = _wrap(n)
            else:
                sp.setdefault("size", size)
                if shape is not None:
                    sp.setdefault("shape", shape)
                sp.setdefault("color", self.hue)
                if self.layout in ("layered", "tree") and abs(self.direction[1]) > 0 and sp.get("tag"):
                    sp.setdefault("tag_side", RIGHT if self.layout == "layered" else DOWN)
                n = Tile(**sp)
            n.key = k
            self.nodes[k] = n
            self.node_layer.add(n)

        # ---- positions
        self.rank, self._via = {}, {}
        pos = self._place(lay, layout, keys, edges, width, height, gap, rank_gap, seed)
        for k, p in pos.items():
            self.nodes[k].move_to(p[0], p[1]) if not isinstance(self.nodes[k], Tile) else \
                self.nodes[k].shift(np.asarray(p) - self.nodes[k].body.center)

        # ---- edges
        if route is None:
            route = {"layered": "curved", "tree": "ortho"}.get(lay, "straight")
        if arrows is None:
            arrows = lay not in ("tree",) and not (lay in ("force", "circle", "grid") and not any_icon)
        self.edges = {}
        axis_main = "h" if abs(self.direction[0]) > 0 else "v"
        for u, v in edges:
            ax = None
            if lay in ("layered", "tree") and self.rank.get(u) != self.rank.get(v):
                ax = axis_main
            off = 0.0
            if (v, u) in self.edges or (v, u) in edges:   # a two-way pair: pull the lines apart
                fwd = (self.rank.get(u, 0), keys.index(u)) < (self.rank.get(v, 0), keys.index(v))
                off = 9.0 if fwd else -9.0
            e = Edge(self.nodes[u], self.nodes[v], route=route, arrow=arrows, axis=ax, width=edge_width,
                     gap=6.0 if self.nodes[u].shape == "dot" else 9.0, via=self._via.get((u, v)), offset=off)
            e.hue = getattr(self.nodes[v], "hue", self.hue)
            e.key = (u, v)
            self.edges[(u, v)] = e
            self.edge_layer.add(e)
        self.add(self.edge_layer, self.node_layer)
        self.move_to(0, 0)
        if kw:
            self.set(**kw)

    # ---------------------------------------------------------------- layout
    def _place(self, lay, layout, keys, edges, width, height, gap, rank_gap, seed):
        nodes = self.nodes
        ext_w = max(n.bbox.width for n in nodes.values()) if nodes else 0
        ext_h = max(n.bbox.height for n in nodes.values()) if nodes else 0
        horiz = abs(self.direction[0]) > 0
        sgn = 1.0 if (self.direction[0] > 0 or self.direction[1] < 0) else -1.0
        if lay == "manual":
            for k in keys:
                self.rank[k] = 0
            r = _bfs_rank(keys, edges)
            self.rank.update(r)
            return {k: np.asarray(layout[k], float) for k in keys}
        if lay in ("layered", "tree"):
            if lay == "tree":
                children, has_parent = {}, set()
                for u, v in edges:
                    if v not in has_parent:
                        children.setdefault(u, []).append(v)
                        has_parent.add(v)
                roots = [k for k in keys if k not in has_parent]
                across, depth = _tree_pos(roots, children)
                self.rank = depth
                layers_n = max(depth.values()) + 1 if depth else 1
                slots = (max(across.values()) - min(across.values()) + 1) if across else 1
            else:
                rank = _layer_ranks(keys, edges)
                self.rank = rank
                L = max(rank.values()) + 1 if rank else 1
                layers = [[k for k in keys if rank[k] == i] for i in range(L)]
                # long edges get a placeholder in every layer they cross, so they route around nodes
                aug, self._chains = [], {}
                for u, v in edges:
                    ru, rv = rank[u], rank[v]
                    if abs(rv - ru) <= 1:
                        aug.append((u, v) if rv >= ru else (v, u))
                        continue
                    st = 1 if rv > ru else -1
                    prev, ds = u, []
                    for r in range(ru + st, rv, st):
                        d = ("__via", u, v, r)
                        layers[r].append(d)
                        ds.append(d)
                        aug.append((prev, d) if st > 0 else (d, prev))
                        prev = d
                    aug.append((prev, v) if st > 0 else (v, prev))
                    self._chains[(u, v)] = ds
                layers = _order_layers(layers, aug)
                across = {}
                for lyr in layers:
                    for j, k in enumerate(lyr):
                        across[k] = j - (len(lyr) - 1) / 2
                layers_n = L
                slots = max(len(l) for l in layers)
            # natural spacing, shrunk to fit the box
            g_across = gap if gap is not None else ((ext_h + 46) if horiz else (ext_w + 40))
            g_rank = rank_gap if rank_gap is not None else ((ext_w + 190) if horiz else (ext_h + 120))
            span_rank = (width if horiz else height) - (ext_w if horiz else ext_h)
            span_across = (height if horiz else width) - (ext_h if horiz else ext_w)
            # use the room you are given (up to 1.5x the natural spacing), shrink when it is not enough
            if layers_n > 1:
                g_rank = min(g_rank * (1.0 if rank_gap is not None else 1.5), span_rank / (layers_n - 1))
            if slots > 1:
                g_across = min(g_across * (1.0 if gap is not None else 1.5), span_across / (slots - 1))
            def place(r, c):
                r, c = r * g_rank * sgn, c * g_across
                return np.array([r, -c]) if horiz else np.array([c, -r])
            out = {k: place(self.rank[k], across[k]) for k in keys}
            self._via = {e: [place(d[3], across[d]) for d in ds] for e, ds in getattr(self, "_chains", {}).items()}
            return out
        self.rank = _bfs_rank(keys, edges)
        n = len(keys)
        if lay == "circle":
            R = max(10.0, min(width - ext_w, height - ext_h) / 2)
            return {k: np.array([R * math.sin(2 * math.pi * i / n), R * math.cos(2 * math.pi * i / n)])
                    for i, k in enumerate(keys)}
        if lay == "grid":
            cols = max(1, int(round(math.sqrt(n * width / max(height, 1)))))
            rows = math.ceil(n / cols)
            gx = min(ext_w + 120, (width - ext_w) / max(cols - 1, 1))
            gy = min(ext_h + 90, (height - ext_h) / max(rows - 1, 1))
            return {k: np.array([(i % cols - (cols - 1) / 2) * gx, -(i // cols - (rows - 1) / 2) * gy])
                    for i, k in enumerate(keys)}
        if lay == "force":
            p = _force(keys, edges, seed)
            arr = np.array(list(p.values()))
            lo, hi = arr.min(0), arr.max(0)
            span = np.maximum(hi - lo, 1e-6)
            box = np.array([width - ext_w, height - ext_h])
            k = min(box[0] / span[0], box[1] / span[1])
            mid = (lo + hi) / 2
            return {key: (v - mid) * k for key, v in p.items()}
        raise ValueError(f"layout={lay!r}: use layered, tree, force, circle, grid or a {{key: (x, y)}} dict")

    # ---------------------------------------------------------------- access
    def __getitem__(self, k):
        if isinstance(k, tuple) and len(k) == 2 and k in self.edges:
            return self.edges[k]
        if not isinstance(k, slice) and k in self.nodes:
            return self.nodes[k]
        return super().__getitem__(k)

    def node(self, k):
        if k not in self.nodes:
            raise KeyError(f"No node {k!r}. Nodes: {list(self.nodes)}")
        return self.nodes[k]

    def edge(self, a, b):
        """The Edge between a and b (either direction)."""
        e = self.edges.get((a, b))
        if e is None:
            e = self.edges.get((b, a))
        if e is None:
            raise KeyError(f"No edge between {a!r} and {b!r}")
        return e

    def route(self, a, b, directed=True):
        """Keys on the shortest path a -> b (follows arrows first, then ignores direction)."""
        self.node(a), self.node(b)
        for d in ((True, False) if directed else (False,)):
            nb = {k: [] for k in self.nodes}
            for u, v in self.edges:
                nb[u].append(v)
                if not d:
                    nb[v].append(u)
            prev = {a: None}
            q = deque([a])
            while q:
                x = q.popleft()
                if x == b:
                    out = []
                    while x is not None:
                        out.append(x)
                        x = prev[x]
                    return out[::-1]
                for y in nb[x]:
                    if y not in prev:
                        prev[y] = x
                        q.append(y)
        raise ValueError(f"No route from {a!r} to {b!r}")

    def _hops(self, keys):
        out = []
        for u, v in zip(keys, keys[1:]):
            if (u, v) in self.edges:
                out.append((self.edges[(u, v)], False))
            elif (v, u) in self.edges:
                out.append((self.edges[(v, u)], True))
            else:
                raise ValueError(f"No edge between {u!r} and {v!r}")
        return out

    # ---------------------------------------------------------------- animations
    def _enter(self, dur=None, lag=None, ease=None):
        ranks = self.rank or {k: 0 for k in self.nodes}
        nr = max(ranks.values()) + 1 if ranks else 1
        step = lag if lag is not None else max(0.18, min(0.5, 2.2 / max(nr, 1)))
        an = []
        T = {k: ranks.get(k, 0) * step for k in self.nodes}
        within = {}
        for k in self.nodes:
            r = ranks.get(k, 0)
            i = within.get(r, 0)
            within[r] = i + 1
            T[k] += i * min(0.06, step * 0.25)
        for k, n in self.nodes.items():
            an.append(n.enter(dur=dur).after(T[k]) if isinstance(n, Tile) else
                      From(n, opacity=0, scale=0.85, dur=dur or 0.6, delay=T[k]))
        for (u, v), e in self.edges.items():
            t0 = T[u] + 0.12
            d = max(0.35, T[v] - t0 + 0.05) if T[v] > t0 + 0.2 else 0.5
            an.append(Draw(e, dur=d, ease="in_out_sine", delay=t0))
        p = Par(*an)
        p._adds = (self,)
        return p

    def send(self, a, b, color=None, **kw):
        """Pulse along the single edge a-b (either direction)."""
        (e, rev), = self._hops([a, b])
        return e.send(color, reverse=rev, **kw)

    def pulse(self, a, b=None, color=None, dur=None, ping=True, hold=0.0, **kw):
        """A light travels the route a -> b hop by hop; each node pings on arrival.
        pulse(a) alone fires every edge leaving a at once."""
        if b is None:
            outs = [(e, False) for (u, v), e in self.edges.items() if u == a]
            return _named(Par(*[e.send(color, dur=dur, ping=ping, **kw) for e, _ in outs]), f"Graph.pulse({a})")
        hops = self._hops(self.route(a, b))
        return _named(Seq(*[e.send(color, dur=dur, reverse=r, ping=ping, **kw) for e, r in hops], gap=hold),
                      f"Graph.pulse({a} -> {b})")

    def ping(self, k, color=None):
        return self.node(k).ping(color)

    def path(self, a, b, color=None, dim=0.28, dur=None):
        """Trace the route a -> b: the rest dims, a pulse runs it, every node and edge it passes stays lit."""
        keys = self.route(a, b)
        hops = self._hops(keys)
        col = color
        first = self.nodes[keys[0]]
        seq = [Par(self._dim_except(keys, [e for e, _ in hops], dim),
                   first.activate(col) if isinstance(first, Tile) else Par())]
        for (e, rev), k in zip(hops, keys[1:]):
            s = e.send(col, dur=dur, reverse=rev)
            n = self.nodes[k]
            seq.append(Par(s, e.activate(col, dur=s.dur * 0.9),
                           (n.activate(col) if isinstance(n, Tile) else Par()).after(s.dur * 0.85)))
        return _named(Seq(*seq), f"Graph.path({a} -> {b})")

    def _dim_except(self, keys, edges, dim):
        an = [n.to(opacity=dim, dur=0.45) for k, n in self.nodes.items() if k not in keys]
        an += [e.to(opacity=dim * 0.8, dur=0.45) for e in self.edges.values() if e not in edges]
        return Par(*an)

    def highlight(self, *keys, color=None, dim=0.28):
        """Focus on some nodes: they light up, edges between them colour, everything else dims."""
        keys = [k for k in keys if self.node(k) is not None]
        ks = set(keys)
        es = [e for (u, v), e in self.edges.items() if u in ks and v in ks]
        an = [self._dim_except(keys, es, dim)]
        an += [self.nodes[k].activate(color) for k in keys if isinstance(self.nodes[k], Tile)]
        an += [self.nodes[k].to(opacity=1.0, dur=0.45) for k in keys]
        an += [e.activate(color) for e in es]
        return _named(Par(*an), f"Graph.highlight({', '.join(map(str, keys))})")

    def reset(self):
        """Undo highlight() / path(): everything neutral and fully visible."""
        an = [n.to(opacity=1.0, dur=0.45) for n in self.nodes.values()]
        an += [n.deactivate() for n in self.nodes.values() if isinstance(n, Tile)]
        an += [e.deactivate() for e in self.edges.values()]
        an += [e.to(opacity=1.0, dur=0.45) for e in self.edges.values() if e._idle is None]
        return _named(Par(*an), "Graph.reset()")

    def stream(self, dur=3.0, every=0.6, route=None, edges=None, color=None, hop=None, seed=1, **kw):
        """Steady traffic for `dur` seconds: route=(a, b) sends a pulse down that route every `every` s
        (each one runs the whole way); otherwise pulses leave along the edges (all, or a list of (a, b))
        at loosely random times. hop = seconds per edge. Use self.start(g.stream(4)) to run it underneath."""
        an = []
        kw["dur"] = hop
        if route is not None:
            hops = self._hops(self.route(*route))
            t = 0.0
            while t < dur:
                an.append(Seq(*[e.send(color, reverse=r, ping=False, **kw) for e, r in hops]).after(t))
                t += every
            return _named(Par(*an), f"Graph.stream({route[0]} -> {route[1]})")
        rng = np.random.default_rng(seed)
        es = [self.edge(*k) for k in edges] if edges else list(self.edges.values())
        for i, e in enumerate(es):
            t = every * ((i * 0.618) % 1.0)     # golden-ratio offsets: never in lock-step
            while t < dur:
                an.append(e.send(color, ping=False, **kw).after(t))
                t += every * float(rng.uniform(0.8, 1.25))
        return _named(Par(*an), f"Graph.stream({dur:g}s)")


def _wrap(n):
    """Give an arbitrary node the Tile surface that edges / pulses need."""
    n.body = n
    n.tag = None
    n.shape = "custom"
    return n


def Flow(*steps, direction=RIGHT, width=1500.0, height=600.0, **kw):
    """A pipeline left -> right (or any direction): Flow("monitor", ("server", "API"), ["cpu", "cpu"], "database").

    Each step is an icon name, (icon, tag), a dict(icon=, tag=, text=), or a list of those = parallel nodes that
    fan out from the step before and back into the step after. A step's key is its tag (or key= in a dict), else
    "s0", "s1", ... ("s1.0", "s1.1" inside lists). Returns a Graph (pulse, path, highlight ... all work).
    """
    nodes, edges, prev = {}, [], []
    for i, st in enumerate(steps):
        group = st if isinstance(st, list) else [st]
        cur = []
        for j, s in enumerate(group):
            if isinstance(s, str):
                s = {"icon": s}
            elif isinstance(s, tuple):
                s = {"icon": s[0], "tag": s[1] if len(s) > 1 else None}
            elif isinstance(s, dict):
                s = dict(s)
            else:
                raise TypeError(f"Flow step {s!r}: use an icon name, (icon, tag) or a dict")
            key = s.pop("key", None) or s.get("tag") or (f"s{i}" if len(group) == 1 else f"s{i}.{j}")
            while key in nodes:
                key = f"{key}'"
            s.setdefault("tag", None)
            nodes[key] = s
            cur.append(key)
        edges += [(a, b) for a in prev for b in cur]
        prev = cur
    kw.setdefault("tags", False)
    return Graph(nodes, edges, layout="layered", direction=direction, width=width, height=height, **kw)


def Tree(data, nodes=None, direction=DOWN, width=1500.0, height=700.0, **kw):
    """Tidy tree that grows from its root: Tree({"root": {"a": ["a1", "a2"], "b": None}}).

    data: nested dicts (values: dict, list of leaf names, or None).  nodes: {key: icon | (icon, tag) | dict} to
    dress some of them (the rest are dots tagged with their key).  route defaults to "ortho" (org-chart look);
    pass route="curved" for a softer one.  Returns a Graph.
    """
    order, edges = [], []

    def walk(d, parent):
        if d is None:
            return
        if isinstance(d, dict):
            items = d.items()
        else:
            items = [(k, None) for k in d]
        for k, sub in items:
            order.append(k)
            if parent is not None:
                edges.append((parent, k))
            walk(sub, k)
    walk(data, None)
    spec = {}
    for k in order:
        v = (nodes or {}).get(k)
        spec[k] = v
    return Graph(spec, edges, layout="tree", direction=direction, width=width, height=height, **kw)


# ------------------------------------------------------------------ stacked planes
class Stack(Group):
    """Stacked planes seen from above at an angle: layers of a system, without boxes of text.

    Stack(["App", "Runtime", "Kernel", "Hardware"])  or items of (icon, tag) / dict(icon=, tag=, color=).
    The first item is the top plane. width = plane width, gap = vertical distance between planes (default: they
    overlap like a deck).  .planes[i] (.plane .icon .tag).  enter(): planes settle in from the bottom up.
    focus(i): that plane slides out and takes the colour, the rest go quiet.  spread(k): more air.  reset().
    """

    def __init__(self, items, width=520.0, gap=None, color=None, tags=True, size=None, **kw):
        super().__init__()
        self.hue = color if color is not None else C.ACCENT
        a, b = width / 2, width / 2 * 0.42
        self.gap = gap if gap is not None else b * 2 * 0.62
        self.w = width
        self.planes = []
        n = len(items)
        for i, it in enumerate(items):
            if isinstance(it, str):
                d = {"tag": it}
            elif isinstance(it, (tuple, list)):
                d = {"icon": it[0], "tag": it[1] if len(it) > 1 else None}
            else:
                d = dict(it)
            g = Group()
            g.plane = Polygon([(-a, 0), (0, b), (a, 0), (0, -b)], fill=_PLANE, stroke=_IDLE_STROKE,
                              stroke_width=1.5, round=6)
            g.add(g.plane)
            g.icon = g.tag = None
            g.hue = d.get("color", self.hue)
            if d.get("icon"):
                from .icons import Icon
                g.icon = Icon(d["icon"], size=size or b * 0.62, color=C.SOFT, weight=1.5)
                g.add(g.icon)
            if tags and d.get("tag"):
                g.tag = Text(d["tag"], size=26, weight=450, color=C.MUTED)
                g.tag.move_to(a + 36, 0, anchor=LEFT)
                g.add(g.tag)
            g.y = (n - 1) / 2 * self.gap - i * self.gap
            g.z = n - i
            self.planes.append(g)
            self.add(g)
        if kw:
            self.set(**kw)

    def _enter(self, dur=None, lag=None, ease=None):
        an = [From(p, opacity=0, dy=-40, dur=dur or 0.8, ease=ease or "out_cubic") for p in reversed(self.planes)]
        p = Par(*an, lag=lag if lag is not None else 0.14)
        p._adds = (self,)
        return p

    def _look(self, p, mode, col, dur):
        st = {"on": (col, C.mix(C.BG, col, 0.16), col, C.FG), "off": (_QUIET, _PLANE, C.DIM, C.DIM),
              "idle": (_IDLE_STROKE, _PLANE, C.SOFT, C.MUTED)}[mode]
        an = [p.plane.to(stroke=st[0], fill=st[1], dur=dur)]
        if p.icon is not None:
            an.append(p.icon.to(stroke=st[2], dur=dur))
        if p.tag is not None:
            an.append(p.tag.to(color=st[3], dur=dur))
        return an

    def focus(self, i, color=None, slide=None, dur=0.6):
        """Slide plane i out of the deck and colour it; the others go quiet."""
        col = color if color is not None else self.planes[i].hue
        dx = -self.w * 0.22 if slide is None else slide
        an = []
        for j, p in enumerate(self.planes):
            on = j == i
            an.append(p.to(x=dx if on else 0.0, dur=dur, ease="in_out_cubic"))
            an += self._look(p, "on" if on else "off", col, dur)
        return _named(Par(*an), f"Stack.focus({i})")

    def spread(self, k=1.6, dur=0.8):
        """Pull the planes apart (k > 1) or together (k < 1)."""
        self.gap *= k
        return _named(Par(*[p.to(y=y, dur=dur) for p, y in zip(self.planes, self._base())]), f"Stack.spread({k:g})")

    def reset(self, dur=0.6):
        an = []
        for p, y in zip(self.planes, self._base()):
            an.append(p.to(x=0.0, y=y, dur=dur))
            an += self._look(p, "idle", None, dur)
        return _named(Par(*an), "Stack.reset()")

    def _base(self):
        n = len(self.planes)
        return [(n - 1) / 2 * self.gap - i * self.gap for i in range(n)]
