"""Horizontal timeline with events that pop in as the line reaches them."""
from __future__ import annotations

import numpy as np

from .. import color as C
from ..anim import Par, From, Draw
from ..node import Group, UP, DOWN
from ..shapes import Line, Circle
from ..text import Text


class Timeline(Group):
    """Timeline([("1969", "Moon landing", "Apollo 11"), ("1990", "Web"), ...], width=1500)

    Each event: (when, title[, subtitle]) or a dict(when, title, sub, pos, color, icon).
    spacing="even" (default) or "linear" (uses numeric `pos`, or `when` if it is a number).
    .events[i] (Group: dot, stem, texts)  .dots  .point(i) -> scene point on the line  .line / .progress
    Default enter(): the line draws left to right and each event appears as it is reached.
    Long timelines: make width large (e.g. 5000) and pan with self.camera.focus(tl.events[i]).
    """

    def __init__(self, events, width=1500.0, spacing="even", color=None, stem=86.0, size=30.0, alternate=True,
                 text_width=300.0, **kw):
        super().__init__()
        ev = []
        for e in events:
            if isinstance(e, dict):
                ev.append(dict(e))
            else:
                e = tuple(e)
                ev.append(dict(when=e[0], title=e[1] if len(e) > 1 else "", sub=e[2] if len(e) > 2 else None))
        n = len(ev)
        W = float(width)
        self.w = W
        cols = [color] * n if color else C.palette(max(n, 2))
        if spacing == "linear":
            pos = np.array([float(e.get("pos", e["when"])) for e in ev])
            lo, hi = pos.min(), pos.max()
            fr = (pos - lo) / max(hi - lo, 1e-9)
            pad = 0.04
            fr = pad + fr * (1 - 2 * pad)
        else:
            fr = (np.arange(n) + 0.5) / n
        self.fracs = fr.tolist()
        self.line = Line((-W / 2, 0), (W / 2, 0), stroke=C.GRID, stroke_width=3)
        self.progress = Line((-W / 2, 0), (W / 2, 0), stroke=C.gradient(*cols), stroke_width=4)
        self.add(self.line, self.progress)
        self.events, self.dots = [], []
        for i, (e, f) in enumerate(zip(ev, self.fracs)):
            x = -W / 2 + f * W
            up = (i % 2 == 0) or not alternate
            sgn = 1 if up else -1
            c = e.get("color", cols[i])
            dot = Circle(10, fill=c, stroke=C.BG, stroke_width=5)
            stem_ln = Line((0, sgn * 16), (0, sgn * stem), stroke=C.LINE, stroke_width=2.5)
            parts = [stem_ln]
            y = sgn * (stem + 14)
            texts = []
            if e.get("icon"):
                from ..icons import Icon
                texts.append(Icon(e["icon"], size=size * 1.7, color=c, weight=1.5))
            texts.append(Text(str(e["when"]), size=size * 0.82, weight=600, color=c))
            if e.get("title"):
                texts.append(Text(e["title"], size=size * 1.08, weight=600, color=C.FG, max_width=text_width,
                                  line_height=1.18))
            if e.get("sub"):
                texts.append(Text(e["sub"], size=size * 0.78, color=C.MUTED, max_width=text_width, line_height=1.25))
            if not up:
                pass
            block = Group(*texts)
            for a, b in zip(texts, texts[1:]):
                b.next_to(a, DOWN, size * 0.42)
            block.move_to(0, y, anchor=DOWN if up else UP)
            g = Group(*parts, block, dot)
            g.x = x
            g.dot, g.stem, g.texts, g.block = dot, stem_ln, texts, block
            self.events.append(g)
            self.dots.append(dot)
            self.add(g)
        if kw:
            self.set(**kw)

    def point(self, i):
        """Scene point of event i on the line."""
        return self.to_world((-self.w / 2 + self.fracs[i] * self.w, 0))

    def _event_in(self, g, delay):
        return [From(g.dot, opacity=0, scale=0.2, dur=0.45, ease="out_back", delay=delay),
                Draw(g.stem, dur=0.4, delay=delay + 0.05),
                Par(*[From(t, opacity=0, dy=-18 if g.block.y > 0 else 18, dur=0.55) for t in g.texts],
                    lag=0.08, delay=delay + 0.18)]

    def _enter(self, dur=None, lag=None, ease=None):
        n = len(self.events)
        d = dur or max(1.6, 0.55 * n)
        an = [From(self.line, opacity=0, dur=0.5), Draw(self.progress, dur=d, ease=ease or "in_out_sine")]
        import math
        for g, f in zip(self.events, self.fracs):
            # invert in_out_sine so each event fires when the line tip reaches it
            t = math.acos(1 - 2 * f) / math.pi * d if ease is None else f * d
            an += self._event_in(g, max(0.0, t - 0.05))
        p = Par(*an)
        p._adds = (self,)
        return p

    def reveal(self, i, delay=0.0):
        """Entrance of a single event (when you want to pace events yourself)."""
        return Par(*self._event_in(self.events[i], delay))
