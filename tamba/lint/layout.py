"""Layout problems involving graphics: shapes the frame cuts by accident, lines through text, text half on a shape or
hidden under one, components piled on each other. Bounding boxes first, then the paths themselves; no pixels.

Deliberate decoration needs no flag: a mark that hugs a piece of text (underline, strike, marker, outline) is part of
it, leader lines stop at the text's edge, backdrops and frame-spanning lines may bleed, fields and trails are free.
"""
from __future__ import annotations

import numpy as np
import skia

from . import Issue, Probe, Track, label

_FREE = ("tamba.generative", "tamba.particles", "tamba.charts.surface", "tamba.motion")   # fields, trails: bleed freely
_FLAT = {}


def _alpha(spec):
    """Opacity of a paint spec: a gradient's mean, a radial one's weakest stop (a glow fading out is no surface)."""
    if spec is None:
        return 0.0
    from .. import color as C
    if isinstance(spec, C.Gradient):
        a = [c[3] for c in spec.colors]
        return min(a) if spec.kind == "radial" else sum(a) / len(a)
    try:
        return C.rgba(spec)[3]
    except (TypeError, ValueError):
        return 1.0


def _contrast(spec, bg):
    """How far a paint stands out from the background: luminance difference x opacity (hairline grids ~0.08)."""
    from .. import color as C
    try:
        cs = spec.colors if isinstance(spec, C.Gradient) else [C.rgba(spec)]
    except (TypeError, ValueError):
        return 1.0
    lum = lambda c: 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    return sum(abs(lum(c) - bg) * c[3] for c in cs) / len(cs)


def _who(n, top):
    """'Rect' of 'BarChart' — the culprit and the component it belongs to (or the first words inside it)."""
    if n is top:
        return label(n)
    t = label(top)
    if t == "'Group'":
        w = next((c for c in top.walk() if getattr(c, "plain", None)), None)
        if w is not None:
            t = f"the group with {label(w)}"
    return f"{label(n)} of {t}"


def _inter(a, b):
    """Overlap (w, h) of two (l, t, r, b) boxes; negative when apart."""
    return min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])


def _within(a, b, pad):
    return a[0] >= b[0] - pad and a[1] >= b[1] - pad and a[2] <= b[2] + pad and a[3] <= b[3] + pad


class _G:
    """A drawn shape at this sample: screen box r (stroke included, clip applied), stroke / fill opacity sa / fa,
    stroke contrast sc (against the background, opacity included), matrix m (local -> screen), clip (screen box or
    None)."""
    __slots__ = ("it", "node", "m", "r", "sa", "fa", "sc", "clip", "area")


def _world(ctx, n, hud, memo):
    """ctx.matrix(n, hud) with the ancestors' matrices shared through memo (one dict per sample)."""
    m = memo.get(id(n))
    if m is None:
        p = n.__dict__["parent"]
        m = memo[id(n)] = skia.Matrix.Concat(_world(ctx, p, hud, memo) if p is not None else
                                             skia.Matrix() if hud else ctx.view(), n._matrix())
    return m


def _clip(ctx, it, memo):
    """Screen box a clipped item is confined to, or False when the clip is not a plain rectangle (mask, reveal)."""
    box = None
    n = it.node
    while n is not None:
        d = n.__dict__
        if d.get("mask") is not None or d.get("reveal") is not None:
            return False
        c = d.get("clip")
        if c is not None:
            if not isinstance(c, skia.Rect):
                return False
            r = _world(ctx, n, it.hud, memo).mapRect(c)
            r = (r.left(), r.top(), r.right(), r.bottom())
            box = r if box is None else (max(box[0], r[0]), max(box[1], r[1]), min(box[2], r[2]), min(box[3], r[3]))
        n = d.get("parent")
    return box


def _geo(ctx):
    """[_G] for every visible Shape in paint order, shared by the probes of this module for the current sample."""
    c = ctx.__dict__.get("_layout")
    if c is not None and c[0] == (ctx.i, ctx.t):
        return c[1]
    from ..shapes import Shape
    from .. import color as C
    bg = C.rgba(getattr(ctx.scene, "bg", None) or C.BG)
    bg = 0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]
    out, memo = [], {}
    for it in ctx.items():
        n = it.node
        if it.text or not isinstance(n, Shape):
            continue
        d = n.__dict__
        sw = d["stroke_width"]
        sa = _alpha(d["stroke"]) * d["stroke_opacity"] * it.alpha if sw > 0 and d["draw_end"] > d["draw_start"] else 0.0
        fa = _alpha(d["fill"]) * d["fill_opacity"] * it.alpha
        if sa < 0.2 and fa < 0.2:
            continue
        b = n._own_bounds()
        if b is None or b.width() + b.height() < 1:
            continue
        m = _world(ctx, n, it.hud, memo)
        r = m.mapRect(b.makeOutset(sw / 2, sw / 2) if sa >= 0.2 else b)
        r = (r.left(), r.top(), r.right(), r.bottom())
        cl = None
        if it.clipped:
            cl = _clip(ctx, it, memo)
            if cl is False:
                continue
            if cl is not None:
                r = (max(r[0], cl[0]), max(r[1], cl[1]), min(r[2], cl[2]), min(r[3], cl[3]))
                if r[2] - r[0] < 1 and r[3] - r[1] < 1:
                    continue
        g = _G()
        g.it, g.node, g.m, g.r, g.sa, g.fa, g.clip = it, n, m, r, sa, fa, cl
        g.sc = _contrast(d["stroke"], bg) * d["stroke_opacity"] * it.alpha if sa >= 0.2 else 0.0
        g.area = max(r[2] - r[0], 1.0) * max(r[3] - r[1], 1.0)
        out.append(g)
    ctx.__dict__["_layout"] = ((ctx.i, ctx.t), out)
    return out


def _flat(path):
    """Polyline of a path in its local space: (points N x 2, arc length at each, True where a contour starts, length).
    Cached by path generation, so a path that does not change is measured once."""
    k = path.getGenerationID()
    f = _FLAT.get(k)
    if f is None:
        if len(_FLAT) > 3000:
            _FLAT.clear()
        pts, at, first = [], [], []
        pm = skia.PathMeasure(path, False)
        base = 0.0
        while True:
            L = pm.getLength()
            if L > 0:
                n = max(2, min(400, int(L / 6) + 2))
                for i in range(n):
                    r = pm.getPosTan(L * i / (n - 1))
                    if r is not None:
                        pts.append((r[0].x(), r[0].y()))
                        at.append(base + L * i / (n - 1))
                        first.append(i == 0)
                base += L
            if not pm.nextContour():
                break
        f = _FLAT[k] = (np.array(pts, float).reshape(-1, 2), np.array(at), np.array(first, bool), base)
    return f


def _segments(g):
    """Screen-space segments (x0, y0, x1, y1 arrays) of the DRAWN part of a stroked shape (draw_start / draw_end)."""
    path = g.node.path
    if path is None or path.countVerbs() > 4000:
        return None
    pts, at, first, L = _flat(path)
    if len(pts) < 2:
        return None
    m = g.m
    x = pts[:, 0] * m.getScaleX() + pts[:, 1] * m.getSkewX() + m.getTranslateX()
    y = pts[:, 0] * m.getSkewY() + pts[:, 1] * m.getScaleY() + m.getTranslateY()
    keep = ~first[1:]
    d = g.node.__dict__
    if d["draw_start"] > 0 or d["draw_end"] < 1:
        mid = (at[:-1] + at[1:]) / 2
        keep &= (mid >= d["draw_start"] * L) & (mid <= d["draw_end"] * L)
    x0, y0, x1, y1 = x[:-1][keep], y[:-1][keep], x[1:][keep], y[1:][keep]
    return x0, y0, x1, y1, np.minimum(x0, x1), np.maximum(x0, x1), np.minimum(y0, y1), np.maximum(y0, y1)


def _cross(seg, box):
    """True when any segment passes through the box (l, t, r, b): box test first, then Liang-Barsky on the few left."""
    x0, y0, x1, y1, lx, hx, ly, hy = seg
    near = (hx >= box[0]) & (lx <= box[2]) & (hy >= box[1]) & (ly <= box[3])
    if not near.any():
        return False
    x0, y0, x1, y1 = x0[near], y0[near], x1[near], y1[near]
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = np.zeros_like(x0), np.ones_like(x0)
    ok = np.ones(len(x0), bool)
    with np.errstate(divide="ignore", invalid="ignore"):
        for p, q in ((-dx, x0 - box[0]), (dx, box[2] - x0), (-dy, y0 - box[1]), (dy, box[3] - y0)):
            z = p == 0
            ok &= ~(z & (q < 0))
            r = q / np.where(z, 1.0, p)
            t0 = np.where(~z & (p < 0), np.maximum(t0, r), t0)
            t1 = np.where(~z & (p > 0), np.minimum(t1, r), t1)
    return bool(np.any(ok & (t0 <= t1)))


def _core(r):
    """The inside of a text box: its middle band, clear of the margins that leader ends and underlines touch."""
    h = r[3] - r[1]
    ix, iy = min(0.15 * h + 2, (r[2] - r[0]) * 0.3), 0.28 * h
    return r[0] + ix, r[1] + iy, r[2] - ix, r[3] - iy


def _grid(r, nx=7, ny=3):
    """Sample points over a text's core: (xs, ys) with nx columns of ny rows."""
    c = _core(r)
    xs = np.linspace(c[0], c[2], nx)
    ys = np.linspace(c[1], c[3], ny)
    return np.repeat(xs, ny), np.tile(ys, nx)


def _covers(g, xs, ys):
    """Boolean mask: which screen points lie inside the filled shape g (fill rule and clip respected)."""
    inv = skia.Matrix()
    if not g.m.invert(inv):
        return np.zeros(len(xs), bool)
    path = g.node.path
    out = np.zeros(len(xs), bool)
    l, t, r, b = g.r
    for i in range(len(xs)):
        x, y = xs[i], ys[i]
        if l <= x <= r and t <= y <= b:
            p = inv.mapXY(x, y)
            out[i] = path.contains(p.x(), p.y())
    return out


def _texts(ctx):
    """[(item, screen box (l, t, r, b), height)] for the readable text of this sample whose box is its shape: text set
    on a curve or turned at a slant has a box mostly made of empty corners, and is left out."""
    c = ctx.__dict__.get("_ltexts")
    if c is not None and c[0] == (ctx.i, ctx.t):
        return c[1]
    cam = 0.0 if ctx.home() else ctx.scene.camera._view()[3]
    out = []
    for it in ctx.texts():
        if getattr(it.node, "text_path", None) is not None:
            continue
        rot, n = (0.0 if it.hud else cam), it.node
        while n is not None:
            rot += n.__dict__["rotation"]
            n = n.__dict__["parent"]
        if 2 < rot % 90 < 88:
            continue
        r = it.rect
        out.append((it, (r.left(), r.top(), r.right(), r.bottom()), r.height()))
    ctx.__dict__["_ltexts"] = ((ctx.i, ctx.t), out)
    return out


def _deco(g, tr, h):
    """A mark that hugs the text (underline, strike, marker, outline): part of the text, not a collision."""
    return _within(g.r, tr, max(24.0, 0.6 * h))


def _haloed(node):
    """Text drawn over a background-coloured outline of itself (chart notes): legible over the marks behind it."""
    for p in (node.parent, getattr(node.parent, "parent", None)):       # the halo sits beside the words or their group
        if p is not None and any(c.__dict__.get("_nolint") for c in p.children):
            return True
    return False


def _onshape(ctx):
    """Per readable text that touches a filled shape: (item, box, under, on, over, share, mark, cover) — shared by
    text-straddle and text-hidden. on = column profile of the big filled shapes drawn before it (7 columns: how many
    of 3 rows are on a shape), under = the main one; share = part of its core hidden by opaque shapes drawn AFTER it,
    over = the main one; mark / cover = a dot or small mark inside the words, drawn before / after them."""
    c = ctx.__dict__.get("_onshape")
    if c is not None and c[0] == (ctx.i, ctx.t):
        return c[1]
    full = 4 * ctx.W * ctx.H
    fills = [g for g in _geo(ctx) if g.fa >= 0.3]
    out = []
    for it, tr, h in _texts(ctx) if fills else ():
        core = _core(tr)
        if core[2] <= core[0] or core[3] <= core[1]:
            continue
        xs = ys = None
        on, over = np.zeros(21, bool), np.zeros(21, bool)
        best = hid = (0, None)
        mark = cover = None
        for g in fills:
            ix, iy = _inter(g.r, core)
            if ix <= 0 or iy <= 0:
                continue
            after = g.it.order > it.order
            if after and (g.fa < 0.75 or g.area > 0.9 * full):
                continue                    # see-through, or a curtain over everything (a transition)
            w, gh = g.r[2] - g.r[0], g.r[3] - g.r[1]
            if w < 0.6 * (tr[2] - tr[0]) or gh < 0.6 * h:
                # smaller than the words: a mark, not a container. A swatch beside the text never reaches its core
                if (cover if after else mark) is None and g.fa >= 0.6 and g.area >= 16 and ix >= 0.3 * w \
                        and iy >= 0.5 * min(gh, core[3] - core[1]) \
                        and _covers(g, [max(g.r[0], core[0]) + ix / 2], [max(g.r[1], core[1]) + iy / 2])[0]:
                    if after:
                        cover = g
                    else:
                        mark = g
                if not after:
                    continue
            elif not after and _deco(g, tr, h):
                continue                    # a highlight hugging the text
            if xs is None:
                xs, ys = _grid(tr)
            m = _covers(g, xs, ys)
            k = int(m.sum())
            if after:
                over |= m
                if k > hid[0]:
                    hid = (k, g)
            else:
                on |= m
                if k > best[0]:
                    best = (k, g)
        if best[1] or hid[1] or mark or cover:
            out.append((it, tr, best[1], on.reshape(7, 3).sum(axis=1), hid[1], float(over.mean()), mark, cover))
    ctx.__dict__["_onshape"] = ((ctx.i, ctx.t), out)
    return out


# ---------------------------------------------------------------------------------------------------------- probes
class GraphicOffFrame(Probe):
    """A shape that is mostly inside the frame but loses a sliver to its edge (camera at home)."""
    name = "graphic-off-frame"
    order = 12

    def begin(self, ctx):
        self.tr, self.who = Track(), {}

    def sample(self, ctx):
        W, H = ctx.W, ctx.H
        home = ctx.home()
        geo = {id(g.it): g for g in _geo(ctx)}
        span, cut = {}, []
        for it in ctx.items():
            if it.alpha < 0.35 or not (home or it.hud) or type(it.node).__module__.startswith(_FREE):
                continue
            g = geo.get(id(it))
            if g is not None:
                if g.clip is not None:
                    continue
                r = g.r
            elif it.clipped or it.node.__dict__.get("_live") or it.rect is None:
                continue
            else:
                q = it.rect
                r = (q.left(), q.top(), q.right(), q.bottom())
            w, h = r[2] - r[0], r[3] - r[1]
            if w * h > 2 * W * H:
                continue                    # a backdrop
            u = span.get(id(it.top))
            span[id(it.top)] = r if u is None else (min(u[0], r[0]), min(u[1], r[1]), max(u[2], r[2]), max(u[3], r[3]))
            if it.text or r[2] < -W or r[0] > W or r[3] < -H or r[1] > H:
                continue                    # text has its own check; parked off-screen
            cuts = (("left", -W - r[0]), ("right", r[2] - W), ("top", -H - r[1]), ("bottom", r[3] - H))
            if (cuts[0][1] > 0 and cuts[1][1] > 0) or (cuts[2][1] > 0 and cuts[3][1] > 0):
                continue                    # spans the frame on purpose
            side, ex = max(cuts, key=lambda c: c[1])
            if ex > 3:
                cut.append((it, r, side, ex))
        worst = {}
        for it, r, side, ex in cut:
            u = span[id(it.top)]
            vis = max(0.0, min(u[2], W) - max(u[0], -W)) * max(0.0, min(u[3], H) - max(u[1], -H))
            ext = u[2] - u[0] if side in ("left", "right") else u[3] - u[1]
            if vis < 0.6 * (u[2] - u[0]) * (u[3] - u[1]) or ext >= 1.8 * (W if side in ("left", "right") else H):
                continue                    # the whole thing is arriving / leaving, or bigger than the frame
            key = (id(it.top), side)
            if ex > worst.get(key, (0,))[0]:
                worst[key] = (ex, it, r)
        for key, (ex, it, r) in worst.items():
            self.tr.hit(key, ctx.t, ex, r)
            if ex >= self.who.get(key, (0,))[0]:
                self.who[key] = (ex, _who(it.node, it.top))

    def end(self, ctx):
        return [Issue("!", f"{self.who[k][1]} is cut by the {k[1]} edge ({px:.0f}px): move it in, or bleed it clearly",
                      s, e, [r]) for k, s, e, px, r in self.tr.spans(ctx.step, ctx.min_dur)]


class TextCrossed(Probe):
    """A line, curve, arrow or outline that runs through the middle of a piece of text."""
    name = "text-crossed"
    order = 13

    def begin(self, ctx):
        self.tr, self.who = Track(), {}

    def sample(self, ctx):
        texts = _texts(ctx)
        if not texts:
            return
        lines = [g for g in _geo(ctx) if g.sc >= 0.11 and g.area < 0.5 * 4 * ctx.W * ctx.H]
        segs = {}
        for it, tr, h in texts:
            core = _core(tr)
            if core[2] <= core[0] or core[3] <= core[1]:
                continue
            halo = None
            for g in lines:
                ix, iy = _inter(g.r, core)
                if ix <= 0 or iy <= 0 or _deco(g, tr, h):
                    continue
                if g.it.order < it.order:
                    if halo is None:
                        halo = _haloed(it.node)
                    if halo:
                        continue
                box = core if g.clip is None else (max(core[0], g.clip[0]), max(core[1], g.clip[1]),
                                                   min(core[2], g.clip[2]), min(core[3], g.clip[3]))
                if box[2] <= box[0] or box[3] <= box[1]:
                    continue
                s = segs.get(id(g))
                if s is None:
                    s = segs[id(g)] = _segments(g) or (np.zeros(0),) * 8
                if _cross(s, box):
                    key = (id(it.node), label(it.node))
                    self.tr.hit(key, ctx.t, 1.0, tr)
                    self.who.setdefault(key, _who(g.node, g.it.top))
                    break

    def end(self, ctx):
        return [Issue("!", f"{k[1]} has a line through it ({self.who[k]}): move the text off the line", s, e, [r])
                for k, s, e, _, r in self.tr.spans(ctx.step, ctx.min_dur)]


class TextStraddle(Probe):
    """Text half on, half off a filled shape (it overflows its card, sits across the end of a bar), or a dot / small
    mark inside the words."""
    name = "text-straddle"
    order = 14

    def begin(self, ctx):
        self.tr, self.who = Track(), {}

    def sample(self, ctx):
        for it, tr, g, cols, _, _, mark, _ in _onshape(ctx):
            if g is not None and (cols >= 2).any() and (cols == 0).any():
                if _haloed(it.node):        # made to sit across marks (chart notes, Sankey labels)
                    continue
                key = (id(it.node), label(it.node), "hangs over the edge of", "fit it inside or move it clear")
            elif mark is not None:
                g = mark
                key = (id(it.node), label(it.node), "sits on", "move the text clear of the mark")
            else:
                continue
            self.tr.hit(key, ctx.t, 1.0, tr)
            self.who.setdefault(key, (_who(g.node, g.it.top), g.r))

    def end(self, ctx):
        return [Issue("!", f"{k[1]} {k[2]} {self.who[k][0]}: {k[3]}", s, e, [r, self.who[k][1]])
                for k, s, e, _, r in self.tr.spans(ctx.step, ctx.min_dur)]


class TextHidden(Probe):
    """Text covered by an opaque shape drawn after it, mostly or partly (a card slid over it, a dot on a word);
    "~" under 20%."""
    name = "text-hidden"
    order = 15

    def begin(self, ctx):
        self.tr, self.who = Track(), {}

    def sample(self, ctx):
        for it, tr, _, _, g, share, _, cover in _onshape(ctx):
            if share < 0.1 and cover is not None:
                g, share = cover, 0.1
            if g is not None and share >= 0.1:
                key = (id(it.node), label(it.node))
                self.tr.hit(key, ctx.t, share, tr)
                self.who.setdefault(key, (_who(g.node, g.it.top), g.r))

    def end(self, ctx):
        return [Issue("!" if v >= 0.2 else "~", f"{k[1]} is {'hidden under' if v >= 0.5 else 'partly covered by'} "
                      f"{self.who[k][0]} ({v:.0%}): move one of them, or raise the text's z", s, e, [r, self.who[k][1]])
                for k, s, e, v, r in self.tr.spans(ctx.step, ctx.min_dur)]


class Overlap(Probe):
    """Two separate components (charts, groups, legends) partly on top of each other."""
    name = "overlap"
    order = 16

    def begin(self, ctx):
        self.tr, self.who = Track(), {}

    def sample(self, ctx):
        full = 4 * ctx.W * ctx.H
        geo = {id(g.it): g for g in _geo(ctx)}
        comps = {}
        for it in ctx.items():
            if it.alpha < 0.35:
                continue
            g = geo.get(id(it))
            if g is not None:
                if g.area > 0.5 * full or g.clip is not None:
                    continue
                box, kind = g.r, "f" if g.fa >= 0.6 else "o" if not g.node.path.isLastContourClosed() else "s"
            elif it.clipped or it.rect is None or not it.text:
                continue
            else:
                q = it.rect
                box, kind = (q.left(), q.top(), q.right(), q.bottom()), "t"
            comps.setdefault(id(it.top), [it.top, []])[1].append((box, kind, (box[2] - box[0]) * (box[3] - box[1])))
        cs = []
        for top, parts in comps.values():
            kinds = [p[1] for p in parts]
            if "t" not in kinds or len(kinds) - kinds.count("t") < 2 or ("o" in kinds and len(kinds) <= 6):
                continue                    # bare text, a lone shape, or an annotation (leader + label)
            r = (min(p[0][0] for p in parts), min(p[0][1] for p in parts), max(p[0][2] for p in parts),
                 max(p[0][3] for p in parts))
            a = (r[2] - r[0]) * (r[3] - r[1])
            if a < 0.5 * full:
                cs.append((top, parts, r, a))
        for i in range(len(cs)):
            ta, pa, ra, aa = cs[i]
            for j in range(i + 1, len(cs)):
                tb, pb, rb, ab = cs[j]
                ix, iy = _inter(ra, rb)
                if ix < 8 or iy < 8:
                    continue
                box = (max(ra[0], rb[0]), max(ra[1], rb[1]), min(ra[2], rb[2]), min(ra[3], rb[3]))
                qa = [p for p in pa if min(_inter(p[0], box)) > 0]
                qb = [p for p in pb if min(_inter(p[0], box)) > 0]
                hit = sure = 0
                for x in qa:
                    for y in qb:
                        w, h = _inter(x[0], y[0])
                        if w > 4 and h > 4:
                            hit = 1
                            if x[1] in "ft" and y[1] in "ft" and w * h >= 0.3 * min(x[2], y[2]):
                                sure = 1      # marks or words of one sit on marks or words of the other
                if hit:
                    key = (id(ta), id(tb), _who(ta, ta), _who(tb, tb))
                    self.tr.hit(key, ctx.t, sure, box)
                    self.who[key] = (ra, rb)

    def end(self, ctx):
        return [Issue("!" if v else "~", f"{k[2]} and {k[3]} overlap: move them apart", s, e,
                      [r, *self.who[k]]) for k, s, e, v, r in self.tr.spans(ctx.step, ctx.min_dur)]
