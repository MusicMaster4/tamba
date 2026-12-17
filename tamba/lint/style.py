"""House style: the tells of a generated-looking video (bloom, vignette, gradient backdrops, heavy glow, drop-shadowed
cards, a rainbow of hues, a zoo of typefaces, the eyebrow + title + subtitle header block)."""
from __future__ import annotations

import math
from functools import lru_cache

from . import Issue, Probe
from .legibility import flat, numeric, scan, words
from .. import color as C

_HUES = ("red", "orange", "yellow", "lime", "green", "teal", "cyan", "blue", "indigo", "purple", "pink")


def lch(c):
    """(lightness, chroma, hue in degrees) of a colour in OKLCh."""
    L, a, b = C._to_lab(C.rgba(c))
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def gap(h1, h2):
    d = abs(h1 - h2) % 360
    return min(d, 360 - d)


_NAMED = [(n, lch(C.NAMES[n])[2]) for n in _HUES]


def hue_name(h):
    return min(_NAMED, key=lambda nh: gap(nh[1], h))[0]


@lru_cache(256)
def family(font):
    """Type family behind a Text.font value (alias, family name or font file)."""
    from ..text import ALIASES
    f = ALIASES.get(str(font), str(font))
    return f.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0] if f.lower().endswith((".ttf", ".otf")) else f


def _short(n):
    b = n._local_bounds()
    return min(b.width(), b.height()) if b is not None else 0.0


class Style(Probe):
    """House style: header blocks, bloom / vignette / gradient bg, heavy glow, shadowed cards, rainbows, 3+ typefaces.

    The style it holds a scene to: flat #151515, no bloom / vignette, glow as a small accent, no drop-shadowed cards,
    one palette (+ one accent), at most two type families, and no eyebrow + title + subtitle header block."""
    name = "style"
    order = 60
    GLOW, GLOW_SOME, GLOW_MANY = 24.0, 14.0, 5
    CHROMA = 0.10               # OKLCh chroma that makes a hue (warm greys ~0.01, the named hues 0.11-0.19)

    def begin(self, ctx):
        self.seen = {}          # key -> [first t, last t, samples, rects, detail]
        self.hue_memo = {}
        pal = [lch(c) for c in C.ramp(C.palette(), 48) + [C.rgba("accent"), C.rgba("accent2")]]
        hs = [h for L, ch, h in pal if ch >= self.CHROMA * 0.6]
        self.on = [False] * 360                     # degree -> a palette hue (within 15 degrees)
        for h in hs:
            for d in range(int(h) - 14, int(h) + 16):
                self.on[d % 360] = True

    def note(self, key, t, rects=(), detail=None):
        s = self.seen.get(key)
        if s is None:
            self.seen[key] = [t, t, 1, list(rects), detail]
        else:
            s[1] = t
            s[2] += 1
            if detail is not None and (s[4] is None or detail[0] > s[4][0]):
                s[3], s[4] = list(rects), detail

    def hue(self, paint):
        """OKLCh hue of a paint when it is saturated enough to count, else None (gradients: their most vivid stop)."""
        if paint is None:
            return None
        k = paint if isinstance(paint, (str, tuple)) else None
        if k is not None and k in self.hue_memo:
            return self.hue_memo[k]
        try:
            cols = paint.colors if isinstance(paint, C.Gradient) else [C.rgba(paint)]
        except (ValueError, TypeError):
            cols = []
        best = max((lch(c) for c in cols if c[3] > 0.25), key=lambda v: v[1], default=None)
        h = best[2] if best is not None and best[1] >= self.CHROMA and best[0] > 0.35 else None
        if k is not None and len(self.hue_memo) < 4096:
            self.hue_memo[k] = h
        return h

    def sample(self, ctx):
        t, W, H = ctx.t, ctx.W, ctx.H
        glowing, shadows, hues = [], [], []
        for it in ctx.items():
            n = it.node
            d = n.__dict__
            if it.alpha < 0.3:
                continue
            g = d.get("glow")
            if isinstance(g, (int, float)) and g > self.GLOW_SOME:
                glowing.append((g, it))
            sh = d.get("shadow")
            if not it.text and isinstance(sh, (int, float)) and sh > 0:
                shadows.append(it)
            if it.text:
                h = self.hue(d.get("_color") if n.is_text else None)
            else:
                fill = d.get("fill")
                h = self.hue(fill) if fill is not None and d.get("fill_opacity", 1) > 0.3 else None
                if h is None and d.get("stroke") is not None and d.get("stroke_width", 0) > 0:
                    h = self.hue(d["stroke"])
                if isinstance(fill, C.Gradient) and fill.kind != "along" and it.rect is not None:
                    r = it.rect
                    cw, ch = min(r.right(), W) - max(r.left(), -W), min(r.bottom(), H) - max(r.top(), -H)
                    if cw > 0 and ch > 0 and cw * ch > 0.6 * 4 * W * H:
                        self.note("backdrop", t, [r])
            if h is not None:
                hues.append((h, it))
        heavy = [it for g, it in glowing if g > self.GLOW and g > 0.5 * _short(it.node)]   # a halo bigger than the mark
        if heavy:
            self.note("glow", t, [it.rect for it in heavy[:6]], (max(g for g, _ in glowing), len(heavy)))
        if len(glowing) > self.GLOW_MANY:
            self.note("glows", t, [it.rect for _, it in glowing[:12]], (len(glowing),))
        if len(shadows) >= 3:
            self.note("shadow", t, [it.rect for it in shadows[:12]], (len(shadows),))
        self.colours(t, hues)
        self.type(ctx, t)

    def colours(self, t, hues):
        """Hue clusters off the palette (and its accents): three worn by 2+ marks each, or four in all, is a rainbow.
        The palette plus an accent or two never counts."""
        off = sorted(((h, it) for h, it in hues if not self.on[int(h) % 360]), key=lambda v: v[0])
        if len(off) < 4:
            return
        groups, cur = [], [off[0]]
        for a, b in zip(off, off[1:]):
            if b[0] - a[0] < 24:
                cur.append(b)
            else:
                groups.append(cur)
                cur = [b]
        if groups and gap(cur[-1][0], groups[0][0][0]) < 24:
            groups[0] = cur + groups[0]
        else:
            groups.append(cur)
        if len(groups) >= 4 or sum(len(g) >= 2 for g in groups) >= 3:
            names = [hue_name(math.degrees(math.atan2(sum(math.sin(math.radians(h)) for h, _ in g),
                                                      sum(math.cos(math.radians(h)) for h, _ in g)))) for g in groups]
            self.note("hues", t, [it.rect for g in groups for _, it in g[:3]],
                      (len(groups), sorted(set(names), key=names.index)))

    def type(self, ctx, t):
        texts = [(it, px) for it, px in scan(ctx) if it.node.is_text]
        fams = {}
        for it, px in texts:
            fams.setdefault(family(it.node.font), it)
        if len(fams) > 2:
            self.note("fonts", t, [it.rect for it in fams.values()], (len(fams), sorted(fams)))
        self.header(ctx, t, texts)

    def header(self, ctx, t, texts):
        """A small label / big title / subtitle stacked in the top third, aligned left or centred."""
        top = [(it, px) for it, px in texts if it.rect.centerY() < -ctx.H * 0.33
               and not it.node.__dict__.get("_caption") and words(it.node.plain, True) <= 20]
        if len(top) < 2:
            return
        top.sort(key=lambda v: v[0].rect.top())
        best = None
        for i in range(len(top)):
            chain = [top[i]]
            for j in range(i + 1, len(top)):
                a, b = chain[-1][0].rect, top[j][0].rect
                lead = max(a.height(), b.height())
                if -4 <= b.top() - a.bottom() <= 1.4 * lead + 24 and (abs(a.left() - b.left()) < 14 or
                                                                      abs(a.centerX() - b.centerX()) < 14):
                    chain.append(top[j])
                    if len(chain) == 3:
                        break
            if len(chain) < 2:
                continue
            title = max(chain, key=lambda v: v[1])
            small = min(v[1] for v in chain)
            if title[1] >= 48 and small <= 0.7 * title[1] and not numeric(title[0].node) \
                    and words(title[0].node.plain, True) <= 10 and (best is None or len(chain) > len(best[0])):
                best = (chain, title)
        if best is not None:
            chain, title = best
            self.note(("header", id(title[0].node)), t, [it.rect for it, _ in chain], (len(chain), title[0].node))

    def end(self, ctx):
        from . import label
        out, sc, step = [], ctx.scene, ctx.step
        if isinstance(sc.bg, C.Gradient) or "backdrop" in self.seen:
            s = self.seen.get("backdrop", [None, None, 0, []])
            out.append(Issue("~", "gradient background: keep it flat #151515 and let the graphic carry the colour",
                             s[0], s[1], s[3] or [(-ctx.W, -ctx.H, ctx.W, ctx.H)]))
        if (sc.bloom or 0) > 0:
            out.append(Issue("~", f"bloom = {sc.bloom:g}: turn it off (glow= on one or two marks is the accent)"))
        if (sc.vignette or 0) > 0:
            out.append(Issue("~", f"vignette = {sc.vignette:g}: turn it off, the background stays perfectly flat"))

        def span(key):
            s = self.seen.get(key)
            return s if s is not None and s[2] * step >= ctx.min_dur else None
        if s := span("glow"):
            out.append(Issue("~", f"glow up to {s[4][0]:g} on {s[4][1]} mark{'s' if s[4][1] > 1 else ''}: keep glow= "
                                  f"between 4 and 14, as an accent", s[0], s[1], s[3]))
        if s := span("glows"):
            out.append(Issue("~", f"{s[4][0]} marks glow (glow > {self.GLOW_SOME:g}) at once: glow only the one or "
                                  f"two that matter", s[0], s[1], s[3]))
        if s := span("shadow"):
            out.append(Issue("~", f"drop shadows on {s[4][0]} shapes at once (the UI-dashboard look): drop shadow=, "
                                  f"separate with space and hairlines", s[0], s[1], s[3]))
        if s := span("hues"):
            out.append(Issue("~", f"{s[4][0]} extra hues on screen besides the palette ({', '.join(s[4][1])}): colour "
                                  f"with ACCENT / ACCENT2 / palette(n) and keep one accent", s[0], s[1], s[3]))
        if s := span("fonts"):
            out.append(Issue("~", f"{s[4][0]} type families at once ({', '.join(s[4][1])}): use at most two",
                             s[0], s[1], s[3]))
        for key, s in self.seen.items():
            if isinstance(key, tuple) and key[0] == "header" and s[2] * step >= max(3.0, 0.45 * ctx.seconds):
                out.append(Issue("~", f"header block: {s[4][0]} stacked texts at the top around {label(s[4][1])} "
                                      f"stay on screen: drop it, say it with one caption line and let the graphic "
                                      f"lead", s[0], s[1], s[3]))
        return out
