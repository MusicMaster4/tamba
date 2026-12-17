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
from .anim import Par, Call
from .charts import (Axes, BarChart, LineChart, PieChart, Timeline, AreaChart, ScatterChart, Waffle, SlopeChart,
                     Histogram, Sankey, BumpChart)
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
    lint_ignore = ("dead-air",)     # a chart holds still while its caption is read: that is the format

    def slots(self, n, tail=1.4):
        """Absolute times at which each of n remaining steps should end, so the story finishes on time.
        Use: `for when, beat in zip(self.slots(len(beats)), beats): self.play(...); self.wait_until(when)`."""
        start = self.t
        end = max(start, self.duration - tail - (0.7 if self._joined else 0.0))
        return [start + (end - start) * (k + 1) / max(n, 1) for k in range(n)]

    @staticmethod
    def beat(b):
        """(key, caption[, note]) -> (keys tuple, caption, note or None)."""
        b = tuple(b)
        key, line = b[0], b[1] if len(b) > 1 else None
        keys = tuple(key) if isinstance(key, (tuple, list)) else (key,)
        return keys, line, b[2] if len(b) > 2 else None

    def run_beats(self, beats, show, tail=1.4):
        """Play the beats evenly over the remaining time: show(keys, caption, note) -> list of animations."""
        for when, b in zip(self.slots(len(beats), tail=tail), beats):
            keys, line, note = self.beat(b)
            self.play(*show(keys, line, note), self.caption(line))
            self.wait_until(when)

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
    data = {1960: {"A": 1, "B": 2}, 1980: {...}}     -> race through the steps (bars swap rows as they pass), then beats
    A beat may carry a short on-chart note: ("B", "caption", "3x the average").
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
        numeric = race and all(_isnum(k) for k, _ in steps)
        if race:
            if numeric:
                tag = Counter(float(steps[0][0]), "{:.0f}", size=200, weight=700, color=C.SURFACE2, anchor="right")
            else:
                tag = Text(str(steps[0][0]), size=200, weight=700, color=C.SURFACE2, anchor="right", tabular=True)
            tag.move_to(frame.right - 110, -250, anchor=RIGHT)
            tag.z = -1
        self.play(chart.enter(), tag.enter("fade", dur=1.0) if tag else None, self.caption(self.intro))
        if race:
            n = len(steps) - 1
            per = max(0.8, min(3.0, (self.duration - self.t - 1.0 - len(self.beats) * 2.2) / max(n, 1) - 0.25))
            self.wait(0.4)
            for label, d in steps[1:]:
                if numeric:
                    self.play(chart.set_values(d, dur=per), tag.to(value=float(label), dur=per, ease="in_out_cubic"))
                else:
                    new = Text(str(label), size=200, weight=700, color=C.SURFACE2, anchor="right", tabular=True)
                    new.move_to(tag.right, anchor=RIGHT)
                    new.z = -1
                    self.play(chart.set_values(d, dur=per), tag.exit("fade", dur=per * 0.5),
                              new.enter("fade", dur=per * 0.5, delay=per * 0.5))
                    tag = new
                self.wait(0.25)
        else:
            self.wait(min(1.2, (self.duration - self.t) / (len(self.beats) + 2)))
        state = {"note": None}

        def show(keys, line, note):
            an = [chart.highlight(*keys, color=None if (race or self.accent) else C.ACCENT2)]
            if state["note"] is not None:
                an.append(state["note"].exit("fade", dur=0.3))
                state["note"] = None
            if note:
                state["note"] = chart.annotate(keys[0], note)
                an.append(state["note"].enter().after(0.3))
            return an
        self.run_beats(self.beats, show)
        self.finish(chart.unhighlight() if self.beats and not race else None, keep=bool(race))


def _isnum(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


class LineStory(Story):
    """Line chart with called-out points.   series = {"name": [values]}   x = [years or labels]
    beats = [(x, "caption"[, "short note"]), ...] marks that point on the first series (the note is drawn beside it).
    Options: fmt, y=(min,max,step).  Numeric x (years) are spaced truly.
    """

    series = {}
    x = None
    fmt = None
    y = None

    def build(self):
        chart = LineChart(self.series, x=self.x, width=1350, height=600, fmt=self.fmt, y=self.y).move_to(-60, 70)
        self.chart = chart
        self.play(chart.enter(), self.caption(self.intro))
        state = {"mark": None}

        def show(keys, line, note):
            at = keys[0]
            p = chart.point(at)
            base = chart.ax.c2p(chart.xi(at), chart.ax.y0)
            dot = Circle(10, fill=C.ACCENT2, stroke=C.BG, stroke_width=5, glow=8).move_to(p)
            guide = Line((p[0], base[1]), p, stroke=C.ACCENT2, stroke_width=2, dash=(7, 7))
            parts = [guide, dot]
            an = [guide.enter("draw", dur=0.5), dot.enter("pop", delay=0.3)]
            if note:
                n = chart.annotate(at, note, dot=False)
                parts.append(n)
                an.append(n.enter().after(0.5))
            if state["mark"] is not None:
                an.append(Par(*[m.exit("fade", dur=0.3) for m in state["mark"]]))
            state["mark"] = parts
            return an
        self.run_beats(self.beats, show)
        self.finish()          # end on the last insight (still marked)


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


class AreaStory(Story):
    """Stacked areas over time (an energy mix, a population by region), then layers in focus.
    series = {"Coal": [...], "Solar": [...]}  (first = bottom)   x = [2000, 2005, ...]
    beats = [("Solar", "caption"[, "short note"]), (("Wind", "Solar"), "caption"), ...] fade the other layers back.
    Options: mode = "stack" | "share" (100%) | "stream", fmt (end labels; None hides values), y, colors.
    """

    series = {}
    x = None
    mode = "stack"
    fmt = "{:,.0f}"
    y = None
    colors = None

    def build(self):
        chart = AreaChart(self.series, x=self.x, mode=self.mode, width=1300, height=600, fmt=self.fmt, y=self.y,
                          colors=self.colors).move_to(-90, 75)
        self.chart = chart
        self.play(chart.enter(), self.caption(self.intro))
        self.wait(min(0.8, (self.duration - self.t) / (len(self.beats) + 3)))
        state = {"note": None}

        def show(keys, line, note):
            an = [chart.highlight(*keys)]
            if state["note"] is not None:
                an.append(state["note"].exit("fade", dur=0.3))
                state["note"] = None
            if note:
                k = chart.index(keys[0])
                th = chart.tops[k] - chart.bottoms[k]
                i = int(np.argmax(th[:-1])) if len(th) > 2 else len(th) - 1
                i = max(i, int(len(th) * 0.55))          # right half: the story is usually the recent part
                xv = chart.xs[min(i, len(th) - 2)]
                mid = (float(np.interp(xv, chart.xs, chart.tops[k])) + float(np.interp(xv, chart.xs, chart.bottoms[k]))) / 2
                top = float(np.interp(xv, chart.xs, chart.tops[-1]))
                gap = chart.ax.l(0, top)[1] - chart.ax.l(0, mid)[1]
                n = chart.ax.annotate(xv, mid, note, direction=UP, length=gap + 46, dot=True)
                state["note"] = n
                an.append(n.enter().after(0.35))
            return an
        self.run_beats(self.beats, show)
        self.finish()          # end on the last insight (still highlighted)


class ScatterStory(Story):
    """Bubbles on two axes — optionally gliding through time (Gapminder style) — then named points in focus.
    data = {"China": (x, y[, size[, group]]), ...}   or   {1990: {...}, 2020: {...}} (states, glided in order)
    beats = [("India", "caption"[, "short note"]), (("A", "B"), "caption"), ...]
    Options: x / y = (lo, hi[, step]), log_x, log_y, x_label, y_label, labels (names to label), colors {group: c}.
    """

    data = {}
    x = None
    y = None
    log_x = False
    log_y = False
    x_label = None
    y_label = None
    labels = None
    colors = None

    def build(self):
        states = isinstance(next(iter(self.data.values()), None), dict)
        steps = list(self.data.items()) if states else [("", self.data)]
        allv = [v for _, d in steps for v in d.values()]
        xs = [tuple(v)[0] if not isinstance(v, dict) else v["x"] for v in allv]
        ys = [tuple(v)[1] if not isinstance(v, dict) else v["y"] for v in allv]
        xr = self.x or ((min(xs) * 0.8, max(xs) * 1.25) if self.log_x else None)
        yr = self.y or ((min(ys) * 0.8, max(ys) * 1.25) if self.log_y else None)
        if xr is None:
            from .charts import nice_range
            pad = (max(xs) - min(xs)) * 0.08
            xr = nice_range(min(xs) - pad if min(xs) - pad < 0 or min(xs) > (max(xs) - min(xs)) else 0, max(xs) + pad, 5)
        if yr is None:
            from .charts import nice_range
            pad = (max(ys) - min(ys)) * 0.08
            yr = nice_range(min(ys) - pad if min(ys) - pad < 0 or min(ys) > (max(ys) - min(ys)) else 0, max(ys) + pad, 5)
        chart = ScatterChart(steps[0][1], x=xr, y=yr, log_x=self.log_x, log_y=self.log_y, width=1300, height=600,
                             x_label=self.x_label, y_label=self.y_label, labels=self.labels,
                             colors=self.colors).move_to(0, 80)
        self.chart = chart
        tag = None
        if states:
            numeric = all(_isnum(k) for k, _ in steps)
            tag = Counter(float(steps[0][0]), "{:.0f}", size=300, weight=700, color=C.SURFACE2) if numeric else \
                Text(str(steps[0][0]), size=300, weight=700, color=C.SURFACE2)
            tag.move_to(chart.ax.to_world((0, 0)))
            tag.z = -5
            tag._nolint = True        # a deliberate watermark behind the bubbles
        self.play(chart.enter(), tag.enter("fade", dur=1.0) if tag else None, self.caption(self.intro))
        if states:
            n = len(steps) - 1
            per = max(1.2, min(3.5, (self.duration - self.t - 1.2 - len(self.beats) * 2.4) / max(n, 1) - 0.3))
            self.wait(0.3)
            for label, d in steps[1:]:
                if isinstance(tag, Counter):
                    an = tag.to(value=float(label), dur=per, ease="in_out_cubic")
                else:
                    an = Call(lambda t=tag, s=str(label): setattr(t, "text", s))
                self.play(chart.set_data(d, dur=per), an)
                self.wait(0.3)
        state = {"note": None}

        def show(keys, line, note):
            an = [chart.highlight(*keys)]
            if state["note"] is not None:
                an.append(state["note"].exit("fade", dur=0.3))
                state["note"] = None
            if note:
                state["note"] = chart.annotate(keys[0], note)
                an.append(state["note"].enter().after(0.4))
            return an
        self.run_beats(self.beats, show)
        self.finish()          # end on the last insight (still highlighted)


class WaffleStory(Story):
    """A share made countable: 100 squares (or dots), then categories in focus.
    data = {"Coal": 35.4, "Gas": 22.5, ...}  or one share against the rest: data = {"Low-carbon": 39}, total = 100
    beats = [("Coal", "caption"), (("Wind", "Solar"), "caption")]
    Options: unit = "1 square = 1% of ...", total, cols / rows (10 x 10), shape = "square" | "dot", fmt, colors.
    """

    data = {}
    unit = None
    total = None
    cols = 10
    rows = 10
    shape = "square"
    fmt = "{:.0f}%"
    colors = None

    def build(self):
        cell = min(46.0, 560.0 / max(self.rows, 1) - 9)
        w = Waffle(self.data, cols=self.cols, rows=self.rows, cell=cell, gap=max(5.0, cell * 0.2), shape=self.shape,
                   total=self.total, unit=self.unit, fmt=self.fmt, colors=self.colors, size=34).move_to(0, 75)
        self.waffle = w
        self.play(w.enter(), self.caption(self.intro))
        self.wait(min(0.8, (self.duration - self.t) / (len(self.beats) + 3)))
        self.run_beats(self.beats, lambda keys, line, note: [w.highlight(*keys)])
        self.finish()          # end on the last insight (still highlighted)


class SlopeStory(Story):
    """Before and after, one line per item.   data = {"Coal": (9400, 10430), "Solar": (250, 1630), ...}
    left = "2015"   right = "2023"   beats = [("Solar", "caption"), (("Wind", "Solar"), "caption")]
    Options: change = True (adds +12% to the right labels), fmt, zero, colors.
    """

    data = {}
    left = "Before"
    right = "After"
    change = True
    fmt = None
    zero = False
    colors = None

    def build(self):
        s = SlopeChart(self.data, left=self.left, right=self.right, width=760, height=600, fmt=self.fmt,
                       zero=self.zero, change=self.change, colors=self.colors, size=30, stroke_width=3.0).move_to(0, 60)
        self.slope = s
        self.play(s.enter(), self.caption(self.intro))
        self.wait(min(0.8, (self.duration - self.t) / (len(self.beats) + 3)))
        self.run_beats(self.beats, lambda keys, line, note: [s.highlight(*keys, color=C.ACCENT2)])
        self.finish()          # end on the last insight (still highlighted)


class HistogramStory(Story):
    """A distribution where every observation is a dot ("1 dot = 1 country").
    values = [...]   labels = [names, same order] (optional)   step / bins / range   unit = "1 dot = 1 country"
    beats = [((lo, hi), "caption"), ("Japan", "caption"[, "short note"])]   mark = (value, "World average")
    """

    values = ()
    labels = None
    bins = 12
    step = None
    range = None
    unit = None
    mark = None
    fmt = None

    def build(self):
        h = Histogram(self.values, bins=self.bins, step=self.step, range=self.range, labels=self.labels,
                      unit=self.unit, fmt=self.fmt, width=1300, height=560, size=26).move_to(0, 60)
        self.histogram = h
        self.play(h.enter(), self.caption(self.intro))
        if self.mark:
            self.play(h.ref(*self.mark))
        state = {"note": None}

        def show(keys, line, note):
            if len(keys) == 1 and isinstance(keys[0], (tuple, list)):
                keys = tuple(keys[0])
            an = [h.highlight(*keys, color=C.ACCENT2 if isinstance(keys[0], str) else None)]
            if state["note"] is not None:
                an.append(state["note"].exit("fade", dur=0.3))
                state["note"] = None
            if note and isinstance(keys[0], str):
                state["note"] = h.annotate(keys[0], note)
                an.append(state["note"].enter().after(0.4))
            return an
        self.run_beats(self.beats, show)
        self.finish()          # end on the last insight (still highlighted)


class SankeyStory(Story):
    """Where a quantity goes: sources flow through stages into uses.   flows = [("Coal", "Electricity", 35), ...]
    beats = [("Coal", "caption"), (("Electricity", "Losses"), "caption")]: a node keeps everything flowing into and
    out of it in colour; an (a, b) flow lights that one ribbon; either way a light then runs along the flow.
    Options: fmt (value labels), colors = {"Coal": ...}.  Fits landscape and vertical frames.
    """

    flows = ()
    fmt = None
    colors = None

    def build(self):
        tall = frame.h > frame.w
        w = min(1640.0, frame.w - 140)
        h = min(1250.0, frame.h - 640) if tall else min(640.0, frame.h - 440)
        s = Sankey(self.flows, width=w, height=h, fmt=self.fmt, colors=self.colors, size=28 if tall else 26)
        s.move_to(0, 60)
        self.sankey = s
        self.play(s.enter(dur=max(1.6, min(2.8, self.duration * 0.15))), self.caption(self.intro))
        self.wait(min(0.8, (self.duration - self.t) / (len(self.beats) + 3)))
        budget = (self.duration - self.t - 1.4) / max(len(self.beats), 1)

        def show(keys, line, note):
            link = len(keys) == 2 and (str(keys[0]), str(keys[1])) in s._link
            an = [s.highlight(tuple(keys)) if link else s.highlight(*keys)]
            room = budget - 1.3          # a light runs along the flow only when the beat has time for it
            if room >= 0.7:
                an.append((s.pulse(*keys, dur=min(1.8, room)) if link else s.pulse(keys[0], dur=min(1.6, room)))
                          .after(0.45))
            return an
        self.run_beats(self.beats, show)
        self.finish()          # end on the last insight (still highlighted)


class BumpStory(Story):
    """A ranking over time, then a few items in focus.   data = {"Python": [4, 3, 1, 1], ...}   x = [2015, 2018, ...]
    Ranks (1 = top) by default; rank = True ranks raw values per column (largest first).
    beats = [("Python", "caption"[, "short note"]), (("Go", "Rust"), "caption")] lift those lines, grey the rest;
    a note is drawn where the first item makes its biggest move.   Options: left = "names" | "ranks", colors.
    """

    data = {}
    x = None
    rank = False
    left = "names"
    colors = None

    def build(self):
        tall = frame.h > frame.w
        w = min(1600.0, frame.w - 120)
        h = min(1200.0, frame.h - 680) if tall else min(660.0, frame.h - 400)
        b = BumpChart(self.data, x=self.x, rank=self.rank, width=w, height=h, left=self.left, colors=self.colors,
                      size=28 if tall else 26, stroke_width=3.5)
        b.move_to(0, 60 if tall else 55)
        self.bump = b
        self.play(b.enter(dur=max(1.4, min(2.4, self.duration * 0.13))), self.caption(self.intro))
        self.wait(min(0.8, (self.duration - self.t) / (len(self.beats) + 3)))
        state = {"note": None}

        def show(keys, line, note):
            an = [b.highlight(*keys)]
            if state["note"] is not None:
                an.append(state["note"].exit("fade", dur=0.3))
                state["note"] = None
            if note:
                r = b.ranks[b.index(keys[0])]
                d = np.abs(np.diff(r))
                j = int(np.argmax(d)) + 1 if len(d) and d.max() > 0 else len(r) - 1
                state["note"] = b.annotate(j, note, series=keys[0])
                an.append(state["note"].enter().after(0.45))
            return an
        self.run_beats(self.beats, show)
        self.finish()          # end on the last insight (still highlighted)
