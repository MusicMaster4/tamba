"""Stories: complete, paced mini-videos. Subclass one, fill in data and a few lines of narration — done.

    class Energy(PieStory):
        palette = "ember"
        intro = "Where the world's electricity came from in 2023."
        data = {"Coal": 35.4, "Gas": 22.5, "Hydro": 14.3, "Wind & solar": 13.3, "Nuclear": 9.1, "Other": 5.4}
        beats = [("Coal", "[Coal](accent2) is still the largest source."),
                 ("Wind & solar", "[Wind and solar](accent2) doubled since 2018.")]

Timing is automatic: the beats are spread over `duration`. Several stories in one file make a longer video:
`python -m tamba render file.py --join`.
"""
from __future__ import annotations

import numpy as np

from . import color as C
from .anim import Par
from .charts import Axes, BarChart, LineChart, PieChart, Timeline
from .mathtex import Math
from .motion import Pen
from .node import Group, frame, DOWN, LEFT, RIGHT, UP, UL, UR
from .scene import Scene
from .shapes import Circle, Line
from .text import Counter, Text, Caption, Quote, Title
from .ui import marker


class Story(Scene):
    """Base for the ready-made stories. Shared fields: duration, palette, intro, outro, beats."""

    duration = 15
    intro = None        # caption shown while the graphic appears
    outro = None        # caption for the closing moment
    beats = ()          # the narration steps; each story documents their shape

    def slots(self, n, tail=1.4):
        """Absolute times at which each of n remaining steps should end, so the story finishes on time.
        Use: `for when, beat in zip(self.slots(len(beats)), beats): self.play(...); self.wait_until(when)`."""
        start = self.t
        end = max(start, self.duration - tail - (0.7 if self._joined else 0.0))
        return [start + (end - start) * (k + 1) / max(n, 1) for k in range(n)]

    def finish(self, *anims, keep=True):
        """Closing move: optional animations + outro caption (keep=False drops the last caption);
        clears the frame when the story is one chapter of a joined video."""
        cap = self.caption(self.outro) if (self.outro or not keep) else None
        if cap is not None or any(a is not None for a in anims):
            self.play(*anims, cap)
        if self._joined:
            self.wait_until(self.duration - 0.6)
            self.play(self.clear(dur=0.5))


class PieStory(Story):
    """Ring chart that steps through slices.   data = {"A": 40, ...}   beats = [("A", "caption"), ...]

    Options: inner (0 = pie, 0.8 = thin ring), fmt ("{:.0f}%"), center = ("label", value, "{:.0f}%").
    """

    data = {}
    inner = 0.8
    fmt = "{:.0f}%"
    center = None

    def build(self):
        kw = {"center": self.center} if self.center else {}
        pie = PieChart(self.data, radius=330, inner=self.inner, fmt=self.fmt, size=34, **kw).move_to(0, 50)
        self.pie = pie
        self.play(pie.enter(dur=1.8), self.caption(self.intro))
        self.wait(min(1.4, (self.duration - self.t) / (len(self.beats) + 2)))
        for when, (key, line) in zip(self.slots(len(self.beats)), self.beats):
            self.play(pie.highlight(key), self.caption(line))
            self.wait_until(when)
        self.finish(pie.reset(), keep=False)


class BarStory(Story):
    """Bars with highlights, or a bar race.

    data = {"A": 12, "B": 30}                          -> one chart;  beats = [("B", "caption"), (("A", "C"), "caption")]
    data = {"1960": {"A": 1, "B": 2}, "1980": {...}}   -> race through the steps (bars re-rank), then the beats
    Options: horizontal (default: True for races / more than 7 bars), fmt, accent = {"B": ACCENT2} fixed colours.
    """

    data = {}
    horizontal = None
    fmt = "{:,.0f}"
    accent = None

    def build(self):
        race = bool(self.data) and isinstance(next(iter(self.data.values())), dict)
        steps = list(self.data.items()) if race else [("", self.data)]
        first = steps[0][1]
        horiz = self.horizontal if self.horizontal is not None else (race or len(first) > 7)
        vmax = max(max(d.values()) for _, d in steps) * 1.04
        if horiz:
            chart = BarChart(first, horizontal=True, sort=race, width=1150, height=640, vmax=vmax, fmt=self.fmt,
                             colors=self.accent, size=32, grid=False).move_to(-110 if race else 0, 70)
        else:
            chart = BarChart(first, width=1300, height=600, vmax=vmax, fmt=self.fmt, colors=self.accent,
                             size=30).move_to(0, 70)
        self.chart = chart
        tag = None
        if race:
            tag = Text(str(steps[0][0]), size=200, weight=700, color=C.SURFACE2, anchor="right", tabular=True)
            tag.move_to(frame.right - 110, -250, anchor=RIGHT)
            tag.z = -1
        self.play(chart.enter(), tag.enter("fade", dur=1.0) if tag else None, self.caption(self.intro))
        if race:
            n = len(steps) - 1
            per = max(0.8, min(3.0, (self.duration - self.t - 1.0 - len(self.beats) * 2.2) / max(n, 1) - 0.25))
            self.wait(0.4)
            for label, d in steps[1:]:
                new = Text(str(label), size=200, weight=700, color=C.SURFACE2, anchor="right", tabular=True)
                new.move_to(tag.right, anchor=RIGHT)
                new.z = -1
                self.play(chart.set_values(d, dur=per), tag.exit("fade", dur=per * 0.5),
                          new.enter("fade", dur=per * 0.5, delay=per * 0.5))
                tag = new
                self.wait(0.25)
        else:
            self.wait(min(1.2, (self.duration - self.t) / (len(self.beats) + 2)))
        for when, (keys, line) in zip(self.slots(len(self.beats)), self.beats):
            keys = keys if isinstance(keys, (tuple, list)) else (keys,)
            self.play(chart.highlight(*keys, color=None if (race or self.accent) else C.ACCENT2), self.caption(line))
            self.wait_until(when)
        self.finish(chart.unhighlight() if self.beats and not race else None, keep=bool(race))


class LineStory(Story):
    """Line chart with called-out points.   series = {"name": [values]}   x = [labels]
    beats = [(index_or_x_label, "caption"), ...] marks that point on the first series.   Options: fmt, y=(min,max,step).
    """

    series = {}
    x = None
    fmt = None
    y = None

    def build(self):
        chart = LineChart(self.series, x=self.x, width=1350, height=600, fmt=self.fmt, y=self.y).move_to(-60, 70)
        self.chart = chart
        self.play(chart.enter(), self.caption(self.intro))
        vals = list(self.series.values())[0] if isinstance(self.series, dict) else list(self.series)
        labels = [str(v) for v in self.x] if self.x is not None else []
        mark = None
        for when, (at, line) in zip(self.slots(len(self.beats)), self.beats):
            i = labels.index(str(at)) if str(at) in labels else int(at)
            p = chart.ax.c2p(i, vals[i])
            dot = Circle(11, fill=C.ACCENT2, stroke=C.BG, stroke_width=5, glow=8).move_to(p)
            guide = Line((p[0], chart.ax.c2p(0, chart.ax.y0)[1]), p, stroke=C.ACCENT2, stroke_width=2, dash=(7, 7))
            new = Group(guide, dot)
            self.play(mark.exit("fade", dur=0.3) if mark else None, guide.enter("draw", dur=0.5),
                      dot.enter("pop", delay=0.3), self.caption(line))
            mark = new
            self.wait_until(when)
        self.finish(mark.exit("fade") if mark else None)


class PlotStory(Story):
    """A function on axes with a point that visits places.   def f(self, x): return np.sin(x)
    x = (min, max, step)   y = (min, max, step)   formula = r"f(x) = \\sin x"   beats = [(x_value, "caption"), ...]
    """

    x = (-6, 6, 2)
    y = (-2, 2, 1)
    formula = None

    def f(self, x):
        return np.sin(x)

    def build(self):
        ax = Axes(x=self.x, y=self.y, width=1250, height=640).move_to(-150 if self.formula else 0, 60)
        curve = ax.plot(self.f, stroke=C.gradient(*C.palette()), stroke_width=5)
        self.ax, self.curve = ax, curve
        eq = Math(self.formula, size=56).to_corner(UR, 100) if self.formula else None
        self.play(ax.enter(), eq.enter("write").after(0.8) if eq else None, self.caption(self.intro))
        if self.beats:
            dot = ax.tracker(self.f, self.beats[0][0], fill=C.ACCENT2, glow=12)
            self.dot = dot
            for k, (when, (xv, line)) in enumerate(zip(self.slots(len(self.beats), tail=0.8), self.beats)):
                self.play(dot.enter("pop") if k == 0 else dot.to(u=xv, dur=1.2, ease="in_out_sine"), self.caption(line))
                self.wait_until(when)
        self.finish()


class TimelineStory(Story):
    """Events along a line; the camera travels when there are many.
    events = [("1969", "Moon landing", "optional detail"), ...]  (or dicts with when / title / sub / icon)
    """

    events = ()

    def build(self):
        n = len(self.events)
        wide = n > 5
        W = 460 * n if wide else 1560
        tl = Timeline(self.events, width=W, size=38 if wide else 32, text_width=400 if wide else 290).move_to(0, 40)
        self.timeline = tl
        dur = max(2.5, self.duration - 2.6 - (0.7 if self._joined else 0))
        if wide:
            self.camera.x = -W / 2 + 700
            self.play(tl.enter(dur=dur), self.camera.to(x=W / 2 - 760, dur=dur, ease="in_out_sine"),
                      self.caption(self.intro))
        else:
            self.play(tl.enter(dur=dur), self.caption(self.intro))
        self.finish()


class NumberStory(Story):
    """One big number that counts up.   value = 8.1e9   label = "people alive today"   fmt = "compact" | "{:,.0f}"
    start = 0 (where the count begins).   beats = ["caption", ...] narrate while it holds.
    """

    value = 0
    start = 0
    label = None
    fmt = "{:,.0f}"

    def build(self):
        num = Counter(self.start, self.fmt, size=260, weight=700, color=C.gradient(*C.palette()[-3:], angle=20))
        num.move_to(0, 110)
        lab = Text(self.label, size=46, color=C.SOFT).next_to(num, DOWN, 70) if self.label else None
        self.number = num
        self.play(num.enter("blur", dur=0.9), num.to(value=self.value, dur=2.6, ease="out_cubic"),
                  lab.enter("rise", by="words", delay=0.5) if lab else None, self.caption(self.intro))
        for when, line in zip(self.slots(len(self.beats), tail=0.8), self.beats):
            self.play(self.caption(line), num.pulse(1.03, dur=0.7))
            self.wait_until(when)
        self.finish()


class QuoteStory(Story):
    """A quotation written on, with an optional highlighted phrase.
    text = "..."   author = "Name"   highlight = "phrase inside text"
    """

    text = ""
    author = None
    highlight = None

    def build(self):
        q = Quote(self.text, size=104 if len(self.text) < 70 else 78, max_width=1500).move_to(0, 60)
        self.quote = q
        self.play(q.enter("write", dur=1.1), self.caption(self.intro))
        self.wait(0.5)
        an = []
        if self.highlight:
            an.append(marker(q.find(self.highlight), color=C.ACCENT2, opacity=0.3).enter("wipe", dur=0.8))
        self.play(*an, self.caption("— " + self.author, size=32) if self.author else None)
        self.finish()
