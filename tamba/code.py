"""Syntax-highlighted code blocks."""
from __future__ import annotations

from . import color as C
from .anim import Par, From
from .node import Group, LEFT
from .shapes import Rect, Circle
from .text import Text

_THEME = [
    ("Comment", C.DIM), ("Keyword", C.PINK), ("Name.Function", C.BLUE), ("Name.Class", C.YELLOW),
    ("Name.Builtin", C.CYAN), ("Name.Decorator", C.PURPLE), ("Name.Tag", C.PINK), ("Name.Attribute", C.CYAN),
    ("String", C.GREEN), ("Number", C.ORANGE), ("Operator", C.SOFT), ("Punctuation", C.SOFT),
]


def _tokens(src, lang):
    try:
        from pygments import lex
        from pygments.lexers import get_lexer_by_name
        lexer = get_lexer_by_name(lang, stripnl=False, ensurenl=False)
    except Exception:
        return [(src, {})]
    out = []
    for tok, val in lex(src, lexer):
        name = str(tok).replace("Token.", "")
        col = next((c for k, c in _THEME if name.startswith(k)), None)
        st = {"color": col} if col else {}
        if name.startswith("Comment"):
            st["italic"] = True
        out.append((val, st))
    return out


class Code(Group):
    """Code('def f(x):\\n    return x * 2', lang="python", size=30)

    .text (the Text; .text.lines for per-line animation)  .panel   highlight_lines(first, last) -> animation
    Default enter(): panel fades in, lines rise one by one.  enter("typewriter") types it out.
    """

    def __init__(self, src, lang="python", size=30.0, panel=True, chrome=True, pad=44.0, width=None, **kw):
        super().__init__()
        src = src.strip("\n")
        self.text = Text(src, size=size, font="mono", weight=450, align="left", line_height=1.55,
                         spans=_tokens(src, lang), markup=False)
        b = self.text.bbox
        self.panel = None
        top = (pad * 0.9 if chrome else 0)
        if panel:
            W = (width or b.width + 2 * pad)
            H = b.height + 2 * pad + top
            self.panel = Rect(W, H, 22, fill=C.SURFACE, stroke=C.GRID, stroke_width=2)
            self.add(self.panel)
            if chrome:
                dots = Group(*[Circle(8, fill=c) for c in ("#FF5F57", "#FEBC2E", "#28C840")]).arrange(gap=12)
                dots.move_to(-W / 2 + pad, H / 2 - pad * 0.82, anchor=LEFT)
                self.add(dots)
                self.dots = dots
            self.text.move_to(-W / 2 + pad, -top / 2, anchor=LEFT)
        self.marks = Group()
        self.add(self.marks, self.text)
        if kw:
            self.set(**kw)

    def _enter(self, dur=None, lag=None, ease=None):
        an = []
        if self.panel is not None:
            an.append(From(self.panel, opacity=0, scale=0.97, dur=0.6))
            if hasattr(self, "dots"):
                an.append(From(self.dots, opacity=0, dur=0.5, delay=0.2))
        an.append(Par(*[From(l, opacity=0, dx=-24, dur=dur or 0.5) for l in self.text.lines],
                      lag=lag if lag is not None else 0.07, delay=0.25))
        p = Par(*an)
        p._adds = (self,)
        return p

    def highlight_lines(self, first, last=None, color=None, dur=0.5):
        """Tinted band behind lines first..last (1-based, inclusive)."""
        last = last or first
        ls = self.text.lines[first - 1:last]
        t, b = ls[0].bbox.top, ls[-1].bbox.bottom
        me = self.bbox
        W = (self.panel.w - 24) if self.panel is not None else me.width + 30
        band = Rect(W, (t - b) + self.text.size * 0.75, 10, fill=C.alpha(color or C.YELLOW, 0.14))
        self.marks.add(band)
        band.move_to((me.left + me.right) / 2, (t + b) / 2)
        return From(band, opacity=0, dur=dur)
