"""Can the viewer read it: type size on screen, contrast with what is behind it, time on screen, words at once,
and the nits a typesetter would fix."""
from __future__ import annotations

import re
from functools import lru_cache

import skia

from . import Issue, Probe, Track, label
from .. import color as C

_NUM = re.compile(r"[^A-Za-z]*\d[^A-Za-z]*(?:[A-Za-z]{1,3}[^A-Za-z]*)?")    # 1960  35.4%  $12B  2.1K  -3 °C  x2


def lum(c):
    """WCAG relative luminance of a colour."""
    r, g, b = C.rgba(c)[:3]
    f = lambda u: u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ratio(a, b):
    """WCAG contrast ratio (1..21) of two colours."""
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def over(top, under, a):
    """rgb of colour `top` painted at opacity a over the opaque colour `under` (sRGB blending, like Skia)."""
    t, u = C.rgba(top), C.rgba(under)
    a = max(0.0, min(1.0, a * t[3]))
    return tuple(t[i] * a + u[i] * (1 - a) for i in range(3)) + (1.0,)


def flat(paint):
    """A single colour standing in for a paint: the paint itself, the mean of a gradient's stops, or None."""
    if paint is None:
        return None
    if isinstance(paint, C.Gradient):
        cs = paint.colors
        return tuple(sum(c[i] for c in cs) / len(cs) for i in range(4))
    try:
        return C.rgba(paint)
    except (ValueError, TypeError):
        return None


def kind(node, memo):
    """'code' | 'table' | 'caption' | 'text' for a text node (cached in memo by id): code / table cells are read
    differently from narration and labels."""
    hit = memo.get(id(node))
    if hit is not None and hit[0] is node:      # the node is kept in the memo, so its id is never recycled
        return hit[1]
    from ..charts.table import Table
    from ..code import Code
    k, n = "caption" if node.__dict__.get("_caption") else "text", node
    while n is not None:
        if isinstance(n, (Code, Table)):
            k = "code" if isinstance(n, Code) else "table"
            break
        n = n.__dict__.get("parent")
    memo[id(node)] = (node, k)
    return k


@lru_cache(4096)
def words(s, letters=False):
    """Words in a string (letters=True: only those with a letter, so the numbers of a label do not count)."""
    return sum(1 for w in s.split() if any(ch.isalpha() if letters else ch.isalnum() for ch in w))


@lru_cache(4096)
def _numlike(s):
    return bool(_NUM.fullmatch(s.strip()))


def numeric(node):
    """True for numbers and number-like labels (1960, 35.4%, $12B, a Counter): read at a glance."""
    from ..text import Counter
    return isinstance(node, Counter) or _numlike(getattr(node, "plain", ""))


_SCAN, _WORLD = {}, {}


def rect(ctx, it):
    """it.rect, with the parents' world matrices shared across siblings for this sample (a chart's bars share one
    walk up the tree). Fills the Item's cache, so every other probe gets it for free."""
    if it._rect is not False:
        return it._rect
    if _SCAN.get("wctx") is not ctx or _SCAN.get("wi") != ctx.i:
        _WORLD.clear()
        _SCAN.update(wctx=ctx, wi=ctx.i)

    def world(n):
        p = n.parent
        if p is None:
            return n._world()
        m = _WORLD.get(id(p))
        if m is None:
            m = _WORLD[id(p)] = world(p)
        return skia.Matrix.Concat(m, n._matrix())
    n = it.node
    b = n._local_bounds()
    if b is None or b.width() < 1:
        it._rect = None
    else:
        w = world(n)
        it._rect = (w if it.hud else skia.Matrix.Concat(ctx.view(), w)).mapRect(b)
    return it._rect


def scan(ctx):
    """[(item, px)] for the readable text of this sample (Text and Math, not icons): px = on-screen size of the
    type (font size x every scale x camera zoom). Shared by the probes of this module and style."""
    if _SCAN.get("ctx") is ctx and _SCAN["i"] == ctx.i:
        return _SCAN["v"]
    out = []
    for it in ctx.texts():
        n = it.node
        size = getattr(n, "size", None)
        if not isinstance(size, (int, float)) or not (n.is_text or getattr(n, "tex", None) is not None):
            continue
        r = it.rect
        if ctx.outside(r):
            continue
        d = n.__dict__
        if n.is_text and d.get("text_path") is None and d.get("_cap"):
            # screen box height / layout height: no second matrix walk (rotation only overestimates, never flags)
            out.append((it, size * r.height() / ((len(d["lines"]) - 1) * d["_lh"] + d["_cap"])))
            continue
        m = ctx.matrix(n, it.hud)
        out.append((it, size * abs(m.getScaleX() * m.getScaleY() - m.getSkewX() * m.getSkewY()) ** 0.5))
    _SCAN.update(ctx=ctx, i=ctx.i, v=out)
    return out


def _few(labs, n=3):
    labs = list(dict.fromkeys(labs))
    return ", ".join(labs[:n]) + (f" (+{len(labs) - n} more)" if len(labs) > n else "")


class TextSmall(Probe):
    """Type too small to read on a phone: under 14px on screen is a problem, under 20px advice."""
    name = "text-small"
    sevs = "!~"
    order = 20
    BAD, WEAK = 14.0, 20.0

    def begin(self, ctx):
        self.tr, self.px = Track(), {}

    def sample(self, ctx):
        for it, px in scan(ctx):
            if px < self.WEAK and not it.clipped:
                self.tr.hit(id(it.node), ctx.t, px, (it, it.rect))
                self.px.setdefault(id(it.node), []).append(px)

    def end(self, ctx):
        groups = {}
        for key, s, e, _, (it, r) in self.tr.spans(ctx.step, ctx.min_dur):
            pxs = sorted(self.px[key])
            px = pxs[len(pxs) // 2]          # typical size, not the first frame of an entrance that scales it up
            sev = "!" if px < self.BAD else "~"
            g = groups.setdefault((sev, round(px)), [None, None, [], []])
            g[0] = s if g[0] is None else min(g[0], s)
            g[1] = e if g[1] is None else max(g[1], e)
            g[2].append(label(it.node))
            g[3].append(r)
        out = []
        for (sev, px), (s, e, labs, rects) in sorted(groups.items(), key=lambda kv: kv[0][1]):
            need = self.BAD if sev == "!" else self.WEAK
            out.append(Issue(sev, f"{_few(labs)} {'is' if len(set(labs)) == 1 else 'are'} {px}px on screen: "
                                  f"{'unreadable' if sev == '!' else 'small'} on a phone (use size >= {need + 4:.0f})",
                             s, e, rects[:12]))
        return out


class TextContrast(Probe):
    """Text whose ink is too close to what is behind it (the background or the filled shape it sits on)."""
    name = "text-contrast"
    sevs = "!~"
    order = 21
    BAD, WEAK = 1.7, 2.3      # WCAG ratio; the house greys: FG 15.6  SOFT 10.6  MUTED 5.3  DIM 2.7 on #151515

    def begin(self, ctx):
        self.tr, self.memo = Track(), {}
        bg = ctx.scene.bg
        self.bg = flat(bg) or C.rgba(C.BG)

    def behind(self, ctx, it, fills):
        """Opaque colour right behind a text item: the scene background with every filled shape painted before
        the text that contains its centre composited on top, in paint order."""
        r = it.rect
        cx, cy = r.centerX(), r.centerY()
        bg = self.bg
        for f in fills:
            if f.order >= it.order:
                break
            fr = rect(ctx, f)
            if fr is None or fr.left() > r.left() + 2 or fr.right() < r.right() - 2 or not fr.top() < cy < fr.bottom():
                continue
            n = f.node
            inv = skia.Matrix()
            if not ctx.matrix(n, f.hud).invert(inv):
                continue
            p = inv.mapXY(cx, cy)
            path = n.path
            if path is None or not path.contains(p.x(), p.y()):
                continue
            col = flat(n.fill)
            if col is not None:
                bg = over(col, bg, f.alpha * n.fill_opacity)
        return bg

    def sample(self, ctx):
        texts = [(it, px) for it, px in scan(ctx) if it.alpha >= 0.5]
        if not texts:
            return
        fills = None
        for it, px in texts:
            n = it.node
            ink = getattr(n, "_color", None) if n.is_text else getattr(n, "_base", None)
            if ink is None or isinstance(ink, C.Gradient):
                continue
            r = it.rect
            key = (flat(ink), round(it.alpha, 2), round(r.left()), round(r.top()), round(r.right()))
            hit = self.memo.get(id(n))
            if hit is not None and hit[0] == key and ctx.i - hit[1] < 4 * ctx.step * ctx.scene.fps:
                k, under = hit[2]           # unchanged text: re-test what is behind it once a second
            else:
                if fills is None:
                    from ..shapes import Shape
                    fills = [f for f in ctx.items() if not f.text and isinstance(f.node, Shape) and
                             f.node.__dict__.get("fill") is not None and f.alpha * f.node.fill_opacity > 0.05]
                under = self.behind(ctx, it, fills)
                k = ratio(over(ink, under, it.alpha), under)
                self.memo[id(n)] = (key, ctx.i, (k, under))
            if k < self.WEAK and px < 100:      # huge faint type is a deliberate watermark (a year, a chapter number)
                self.tr.hit(id(n), ctx.t, -k, (it, k, under, it.rect))

    def end(self, ctx):
        out = []
        for _, s, e, _, (it, k, under, r) in self.tr.spans(ctx.step, ctx.min_dur):
            bad = k < self.BAD
            on = "the background" if under == self.bg else C.to_hex(under)
            out.append(Issue("!" if bad else "~", f"{label(it.node)} has contrast {k:.1f}:1 against {on}: "
                             f"{'unreadable' if bad else 'weak'} (aim for 3:1 or more: FG / SOFT / MUTED on the dark "
                             f"background, dark ink on a light fill)", s, e, [r]))
        return out


class ReadTime(Probe):
    """Text that leaves the screen before it can be read (~0.3s a word + 0.5s; short labels and numbers faster)."""
    name = "read-time"
    sevs = "!~"
    order = 22

    def begin(self, ctx):
        self.seen, self.memo = {}, {}

    def sample(self, ctx):
        for it, px in scan(ctx):
            if it.alpha < 0.5 or px < 10:
                continue
            n = it.node
            rec = self.seen.get(id(n))
            if rec is None:
                rec = self.seen[id(n)] = [n, ctx.t, 0, 0, it.rect]
            rec[2] += 1
            rec[3] = max(rec[3], words(getattr(n, "plain", "") or " ".join(getattr(n, "tex", []))))

    @staticmethod
    def need(n, w):
        """Seconds a viewer needs for a text node of w words."""
        if numeric(n) or getattr(n, "tex", None) is not None and w <= 3:
            return 0.6
        return 0.25 * w + 0.35 if w <= 3 else 0.3 * w + 0.5

    def end(self, ctx):
        out = []
        for n, t0, k, w, r in self.seen.values():
            if w == 0 or kind(n, self.memo) in ("code", "table"):
                continue
            need = self.need(n, w)
            up, most = k * ctx.step, (k + 1) * ctx.step       # sampled: the true time lies in [up - step, up + step]
            if most >= 0.8 * need:
                continue
            bad = most < 0.5 * need
            out.append(Issue("!" if bad else "~", f"{label(n)} is up for about {up:.2f}s but {w} word"
                             f"{'s' if w > 1 else ''} need{'s' if w == 1 else ''} {need:.1f}s to read: hold it longer"
                             f"{' or cut words' if w > 6 else ''}", t0, t0 + up, [r]))
        return out


class WordBudget(Probe):
    """Too many words on screen at once (code, tables and numbers do not count)."""
    name = "word-budget"
    order = 23
    BUDGET = 30

    def begin(self, ctx):
        self.memo, self.peak, self.over = {}, (0, None, []), []

    def sample(self, ctx):
        tot, rects = 0, []
        for it, px in scan(ctx):
            n = it.node
            if it.alpha < 0.5 or not n.is_text or kind(n, self.memo) in ("code", "table") or numeric(n):
                continue
            w = words(n.plain, True)
            tot += w
            if w:
                rects.append(it.rect)
        if tot > self.BUDGET:
            self.over.append(ctx.t)
            if tot > self.peak[0]:
                self.peak = (tot, ctx.t, rects)

    def end(self, ctx):
        if not self.over or len(self.over) * ctx.step < ctx.min_dur:
            return []
        n, t, rects = self.peak
        return [Issue("~", f"up to {n} words on screen at once (peak at {t:.1f}s; aim for <= {self.BUDGET}): "
                           f"one caption line and short labels, let the graphic speak", self.over[0], self.over[-1],
                      rects[:12])]


class Typography(Probe):
    """Typesetting nits: straight quotes, -- and ..., double spaces, long ALL CAPS, lines over ~70 chars, 4+ lines."""
    name = "typography"
    order = 24
    RULES = (("quotes", "straight quotes in {}: use curly ones (“ ” ’)"),
             ("dash", "'--' in {}: use an en dash – or em dash —"),
             ("ellipsis", "'...' in {}: use the ellipsis character …"),
             ("spaces", "double spaces in {}"),
             ("caps", "a long sentence in ALL CAPS: {}: caps are for 1-4 word labels, set the rest in sentence case"),
             ("measure", "{} has lines over 70 characters: set max_width= so lines stay under ~60"),
             ("para", "{} is a paragraph of 4+ lines: cut it to one or two lines of narration"))

    def begin(self, ctx):
        self.done, self.memo, self.hits = {}, {}, {}

    def sample(self, ctx):
        for it, px in scan(ctx):
            n = it.node
            if not n.is_text or self.done.get(id(n)) is n:
                continue
            self.done[id(n)] = n
            if kind(n, self.memo) == "code":
                continue
            s = n.plain
            found = []
            if n.font != "mono":
                if '"' in s or re.search(r"\w'|'\w", s):
                    found.append("quotes")
                if "--" in s:
                    found.append("dash")
                if "..." in s:
                    found.append("ellipsis")
                if re.search(r"[^\W\d]\S*  +[^\W\d]", s):
                    found.append("spaces")
            letters = [ch for ch in s if ch.isalpha()]
            if len(letters) >= 2 and all(ch.isupper() for ch in letters) and (words(s) >= 6 or len(s) > 40):
                found.append("caps")
            k = kind(n, self.memo)
            if n.text_path is None and k != "table":
                if k != "caption" and any(sum(len(w.children) + 1 for w in ln.children) > 71 for ln in n.lines):
                    found.append("measure")       # captions wrap themselves: their fix is fewer words, not max_width
                if len(n.lines) >= 4:
                    found.append("para")
            for f in found:
                self.hits.setdefault(f, []).append((ctx.t, label(n), it.rect))

    def end(self, ctx):
        out = []
        for key, msg in self.RULES:
            h = self.hits.get(key)
            if h:
                out.append(Issue("~", msg.format(_few(lab for _, lab, _ in h)), h[0][0], None, [r for *_, r in h][:12]))
        return out
