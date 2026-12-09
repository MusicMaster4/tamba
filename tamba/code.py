"""Syntax-highlighted code blocks: line-by-line reveal, focus on lines, animated diffs."""
from __future__ import annotations

import difflib

from . import color as C
from .anim import Anim, Par, From
from .node import Group, LEFT, UL
from .shapes import Rect, Circle
from .text import Text

# Restrained by default: two palette hues carry the syntax, everything else is ink.
_THEMES = {
    "palette": [
        ("Comment", C.DIM), ("Keyword", C.ACCENT), ("Name.Decorator", C.ACCENT), ("Name.Tag", C.ACCENT),
        ("Name.Function", C.FG), ("Name.Class", C.FG), ("Name.Builtin", C.FG), ("Name.Attribute", C.SOFT),
        ("String", C.ACCENT2), ("Number", C.ACCENT2), ("Operator.Word", C.ACCENT), ("Operator", C.MUTED),
        ("Punctuation", C.MUTED),
    ],
    "rainbow": [
        ("Comment", C.DIM), ("Keyword", C.PINK), ("Name.Function", C.BLUE), ("Name.Class", C.YELLOW),
        ("Name.Builtin", C.CYAN), ("Name.Decorator", C.PURPLE), ("Name.Tag", C.PINK), ("Name.Attribute", C.CYAN),
        ("String", C.GREEN), ("Number", C.ORANGE), ("Operator", C.SOFT), ("Punctuation", C.SOFT),
    ],
}
_THEME = _THEMES["rainbow"]


def _tokens(src, lang, theme="palette"):
    rules = _THEMES.get(theme, theme) if isinstance(theme, str) else theme
    try:
        from pygments import lex
        from pygments.lexers import get_lexer_by_name
        lexer = get_lexer_by_name(lang, stripnl=False, ensurenl=False)
    except Exception:
        return [(src, {})]
    out = []
    for tok, val in lex(src, lexer):
        name = str(tok).replace("Token.", "")
        col = next((c for k, c in rules if name.startswith(k)), None)
        st = {"color": col} if col else {}
        if name.startswith("Comment"):
            st["italic"] = True
        out.append((val, st))
    return out


def _span(lines, n):
    """1-based line spec -> 0-based indices: 3 | (2, 4) inclusive range | [1, 3, 5]."""
    if isinstance(lines, int):
        lines = [lines]
    elif isinstance(lines, tuple) and len(lines) == 2:
        lines = range(lines[0], lines[1] + 1)
    out = [i - 1 for i in lines if 1 <= i <= n]
    if not out:
        raise ValueError(f"lines={lines!r}: this block has lines 1..{n}")
    return out


class Code(Group):
    """Code('def f(x):\\n    return x * 2', lang="python", size=30)

    theme: "palette" (keywords ACCENT, strings ACCENT2, the rest ink; default) | "rainbow" | [(token, colour)].
    .text (the Text; .text.lines per line)  .panel
    Default enter(): panel fades in, lines rise one by one.  enter("typewriter") types it out.
    reveal_lines(3) / reveal_lines((4, 6)): bring lines in a few at a time (the first call brings the panel).
    highlight((2, 3)): focus those lines, dim the rest.  reset() undoes it.  diff(other): animate into a new version.
    """

    def __init__(self, src, lang="python", size=30.0, panel=True, chrome=True, pad=44.0, width=None,
                 theme="palette", color=None, **kw):
        super().__init__()
        src = src.strip("\n")
        self.src, self.lang, self.size, self.theme = src, lang, size, theme
        self._opts = dict(lang=lang, size=size, panel=panel, chrome=chrome, pad=pad, width=width, theme=theme,
                          color=color)
        self.text = Text(src, size=size, font="mono", weight=450, align="left", line_height=1.55,
                         spans=_tokens(src, lang, theme), markup=False, color=color or C.SOFT, wrap="greedy")
        b = self.text.bbox
        self.panel = None
        top = (pad * 0.9 if chrome else 0)
        if panel:
            W = (width or b.width + 2 * pad)
            H = b.height + 2 * pad + top
            self.panel = Rect(W, H, 18, fill=C.SURFACE, stroke=C.GRID, stroke_width=1.5)
            self.add(self.panel)
            if chrome:
                dots = Group(*[Circle(6.5, fill=C.SURFACE2, stroke=C.LINE, stroke_width=1) for _ in range(3)])
                dots.arrange(gap=10)
                dots.move_to(-W / 2 + pad, H / 2 - pad * 0.82, anchor=LEFT)
                self.add(dots)
                self.dots = dots
            self.text.move_to(-W / 2 + pad, -top / 2, anchor=LEFT)
        self.marks = Group()
        self.add(self.marks, self.text)
        self._shown = set()
        if kw:
            self.set(**kw)

    @property
    def lines(self):
        return self.text.lines

    def _enter(self, dur=None, lag=None, ease=None):
        an = []
        if self.panel is not None:
            an.append(From(self.panel, opacity=0, scale=0.97, dur=0.6))
            if hasattr(self, "dots"):
                an.append(From(self.dots, opacity=0, dur=0.5, delay=0.2))
        an.append(Par(*[From(l, opacity=0, dx=-24, dur=dur or 0.5) for l in self.text.lines],
                      lag=lag if lag is not None else 0.07, delay=0.25))
        self._shown = set(range(len(self.text.lines)))
        p = Par(*an)
        p._adds = (self,)
        return p

    def reveal_lines(self, lines, lag=0.08, dur=0.5):
        """Bring in some lines (1-based: 3, (4, 6) or [1, 5]); lines not revealed yet stay hidden.
        The first call also brings in the panel."""
        idx = _span(lines, len(self.text.lines))
        first = not self._shown
        an = [_HideUnshown(self)]
        if first and self.panel is not None:
            an.append(From(self.panel, opacity=0, scale=0.97, dur=0.6))
            if hasattr(self, "dots"):
                an.append(From(self.dots, opacity=0, dur=0.5, delay=0.2))
        self._shown |= set(idx)
        an.append(Par(*[From(self.text.lines[i], opacity=0, dx=-22, dur=dur) for i in idx], lag=lag,
                      delay=0.2 if first else 0.0))
        p = Par(*an)
        p._adds = (self,)
        p._desc = f"Code.reveal_lines({lines})"
        return p

    def _band(self, idx, color, opacity):
        ls = [self.text.lines[i] for i in idx]
        boxes = [l.bbox for l in ls if l.children]
        cy = [l.to_world((0, 0))[1] for l in ls]
        half = self.text.size * 0.78
        t, b = max(cy) + half, min(cy) - half
        me = self.bbox
        if self.panel is not None:
            pb = self.panel.bbox
            L, R = pb.left + 10, pb.right - 10
        else:
            L = min((bx.left for bx in boxes), default=me.left) - 14
            R = max((bx.right for bx in boxes), default=me.right) + 14
        band = Rect(R - L, t - b, 8, fill=C.alpha(color, opacity))
        self.marks.add(band)
        band.move_to((L + R) / 2, (t + b) / 2)
        return band

    def highlight(self, lines, color=None, dim=0.32, band=True, dur=0.5):
        """Focus lines (1-based: 3, (2, 4) or [1, 5]): a soft band behind them, every other line dims."""
        idx = _span(lines, len(self.text.lines))
        an = []
        for i, l in enumerate(self.text.lines):
            an.append(l.to(opacity=1.0 if i in idx else dim, dur=dur))
        for m in list(self.marks.children):
            an.append(m.to(opacity=0.0, dur=dur * 0.6))
        if band:
            bd = self._band(idx, color or C.ACCENT, 0.12)
            an.append(From(bd, opacity=0, dur=dur))
        p = Par(*an)
        p._desc = f"Code.highlight({lines})"
        return p

    def highlight_lines(self, first, last=None, color=None, dur=0.5):
        """Tinted band behind lines first..last (1-based, inclusive), nothing dims (see highlight())."""
        return self.highlight((first, last or first), color=color or C.YELLOW, dim=1.0, dur=dur)

    def reset(self, dur=0.5):
        """Undo highlight(): every line back to full strength, bands fade."""
        an = [l.to(opacity=1.0, dur=dur) for l in self.text.lines]
        an += [m.to(opacity=0.0, dur=dur) for m in self.marks.children]
        return Par(*an)

    def diff(self, other, dur=1.3):
        """Animate into another Code (a string works too): unchanged lines glide to their new place, removed
        lines tint red and fade, added lines tint green and fade in. `other` takes this block's top-left corner."""
        if isinstance(other, str):
            other = Code(other, **self._opts)
        other.move_to(self.corner(UL), anchor=UL)
        a = _CodeDiff(self, other, dur)
        a._desc = "Code.diff()"
        return a


class _HideUnshown(Anim):
    def __init__(self, code):
        super().__init__(0.0)
        self.code = code

    def _prepare(self, scene):
        for i, l in enumerate(self.code.text.lines):
            if i not in self.code._shown:
                l.visible = False


class _CodeDiff(Anim):
    default_ease = "in_out_cubic"

    def __init__(self, a, b, dur):
        super().__init__(dur)
        self.a, self.b = a, b

    def nodes(self):
        return [self.b]

    def _prepare(self, scene):
        self.b.visible = False

    def begin(self):
        a, b = self.a, self.b
        b.visible = True
        la, lb = a.src.split("\n"), b.src.split("\n")
        sm = difflib.SequenceMatcher(None, la, lb, autojunk=False)
        self.moves, self.gone, self.new = [], [], []
        kept_b = set()
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for i, j in zip(range(i1, i2), range(j1, j2)):
                    A, B = a.text.lines[i], b.text.lines[j]
                    d = B.to_world((0, 0)) - A.to_world((0, 0))
                    self.moves.append((A, A.x, A.y, d))
                    kept_b.add(j)
            else:
                if i2 > i1:
                    self.gone.append((list(range(i1, i2)), a._band(list(range(i1, i2)), C.CRITICAL, 0.16)))
                if j2 > j1:
                    self.new.append(b._band(list(range(j1, j2)), C.GOOD, 0.13))
        self.gone_lines = [a.text.lines[i] for idx, _ in self.gone for i in idx]
        self.new_lines = [l for j, l in enumerate(b.text.lines) if j not in kept_b]
        self.kept_b = [b.text.lines[j] for j in kept_b]
        for l in self.kept_b:
            l.opacity = 0.0
        for l in self.new_lines:
            l.opacity = 0.0
        for bd in self.new:
            bd.opacity = 0.0
        self.pan = None
        if a.panel is not None and b.panel is not None:
            self.pan = (a.panel.w, a.panel.h, a.panel.center, b.panel.w, b.panel.h, b.panel.center)
            b.panel.opacity = 0.0
            if hasattr(b, "dots"):
                b.dots.opacity = 0.0

    def update(self, u):
        a, b = self.a, self.b
        for A, x0, y0, d in self.moves:
            A.x, A.y = x0, y0
            A.shift(d * u)
        fo = max(0.0, 1.0 - u * 1.8)
        for l in self.gone_lines:
            l.opacity = fo
        for _, bd in self.gone:
            bd.opacity = min(1.0, u * 6.0) * fo
        fi = max(0.0, min(1.0, (u - 0.45) / 0.55))
        for l in self.new_lines:
            l.opacity = fi
        for bd in self.new:
            bd.opacity = fi
        if self.pan is not None:
            w0, h0, c0, w1, h1, c1 = self.pan
            a.panel.w, a.panel.h = w0 + (w1 - w0) * u, h0 + (h1 - h0) * u
            a.panel.move_to(c0 + (c1 - c0) * u)

    def finish(self):
        a, b = self.a, self.b
        for A, x0, y0, d in self.moves:
            A.x, A.y = x0, y0
        for l in self.gone_lines:
            l.opacity = 1.0
        for _, bd in self.gone:
            bd.remove_self()
        for l in self.kept_b + self.new_lines:
            l.opacity = 1.0
        if self.pan is not None:
            w0, h0, c0, *_ = self.pan
            a.panel.w, a.panel.h = w0, h0
            a.panel.move_to(c0)
            b.panel.opacity = 1.0
            if hasattr(b, "dots"):
                b.dots.opacity = 1.0
        a.visible = False
