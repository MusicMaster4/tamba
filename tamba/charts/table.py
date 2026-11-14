"""Simple data table."""
from __future__ import annotations

import re

import skia

from .. import color as C
from ..anim import Par, From
from ..node import Group
from ..shapes import Shape, Rect
from ..text import Text

_NUM = re.compile(r"^[\s$€£+\-−]*[\d.,]+\s*[%KMBkx×]?\s*$")


class Table(Group):
    """Table([["Name", "Score"], ["Ada", 98], ["Linus", 91]], header=True)

    Numeric columns right-align automatically. .rows[r] (Group of cells)  .cell(r, c)  highlight_row(r)
    Default enter(): rows rise in one after another.
    """

    def __init__(self, rows, header=True, size=30.0, row_h=None, pad=44.0, widths=None, align=None, **kw):
        super().__init__()
        rows = [[str(c) for c in r] for r in rows]
        nc = max(len(r) for r in rows)
        rh = row_h or size * 2.2
        self.rh = rh
        body = rows[1:] if header else rows
        if align is None:
            align = ["right" if body and all(_NUM.match(r[c]) for r in body if c < len(r)) else "left"
                     for c in range(nc)]
        cells = []
        for ri, r in enumerate(rows):
            line = []
            for ci in range(nc):
                s = r[ci] if ci < len(r) else ""
                head = header and ri == 0
                line.append(Text(s, size=size * (0.78 if head else 1.0), color=C.MUTED if head else C.FG,
                                 weight=600 if head else 450, upper=head, tracking=0.08 if head else None,
                                 tabular=True, markup=not head))
            cells.append(line)
        cw = widths or [max(cells[r][c].bbox.width for r in range(len(rows))) for c in range(nc)]
        W = sum(cw) + pad * (nc - 1)
        self.w = W
        H = rh * len(rows)
        self.rows = []
        lines = skia.Path()
        for ri, line in enumerate(cells):
            y = H / 2 - rh * (ri + 0.5)
            x = -W / 2
            g = Group()
            for ci, t in enumerate(line):
                if align[ci] == "right":
                    t.move_to(x + cw[ci], y, anchor=(1, 0))
                elif align[ci] == "center":
                    t.move_to(x + cw[ci] / 2, y)
                else:
                    t.move_to(x, y, anchor=(-1, 0))
                x += cw[ci] + pad
                g.add(t)
            self.rows.append(g)
            if ri > 0:
                yy = -(H / 2 - rh * ri)
                lines.moveTo(-W / 2 - 16, yy)
                lines.lineTo(W / 2 + 16, yy)
        self.rules = Shape(lines, stroke=C.GRID, stroke_width=1.5)
        self.marks = Group()
        self.add(self.marks, self.rules, *self.rows)
        self._H = H
        if kw:
            self.set(**kw)

    def cell(self, r, c):
        return self.rows[r].children[c]

    def _enter(self, dur=None, lag=None, ease=None):
        p = Par(From(self.rules, opacity=0, dur=0.6),
                Par(*[From(r, opacity=0, dy=-20, dur=dur or 0.55) for r in self.rows],
                    lag=lag if lag is not None else 0.08))
        p._adds = (self,)
        return p

    def highlight_row(self, r, color=None, dur=0.5):
        """Tinted band behind row r (returns its entrance animation)."""
        y = self._H / 2 - self.rh * (r + 0.5)
        band = Rect(self.w + 56, self.rh - 6, 12, fill=C.alpha(color or C.ACCENT, 0.16))
        band.y = y
        self.marks.add(band)
        return From(band, opacity=0, scale=0.96, dur=dur)
