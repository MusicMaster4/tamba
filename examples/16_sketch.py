"""Sketch: a small chart drawn, hatched and annotated by hand — sketch(), Hatch, scribble, hand_arrow, line boil."""
from tamba import *


class Sketch(Scene):
    duration = 13
    palette = "paper"

    def build(self):
        pen = ACCENT2
        values = [3.2, 4.1, 3.6, 5.0, 7.6, 6.2]
        base, unit, step = -230.0, 62.0, 150.0
        xs = [(i - 2.5) * step for i in range(6)]
        floor = Line((-480, base), (480, base), stroke=SOFT, stroke_width=2.5)
        bars = Group(*[Rect(84, v * unit, fill=None, stroke=SOFT, stroke_width=2.5).move_to(x, base, anchor=DOWN)
                       for x, v in zip(xs, values)])
        months = Group(*[Text(m, size=26, color=MUTED).move_to(x, base - 42) for m, x in zip("JFMAMJ", xs)])
        sketch(Group(floor, bars), boil=6)

        # the chart is drawn by hand, bar by bar
        self.play(floor.enter("draw", dur=0.8), bars.enter("draw", lag=0.16, dur=0.7, delay=0.3),
                  months.enter("fade", lag=0.06, delay=0.6))
        self.wait(0.4)

        # one bar is the story: it takes the pen colour and is hatched stroke by stroke
        best = bars[4]
        hatch = sketch(Hatch(best, angle=50, gap=13, color=pen, width=2), boil=6)
        self.play(best.to(stroke=pen, dur=0.5), hatch.enter("draw", dur=1.6, ease="linear"))
        value = Text("7.6", size=46, weight=500, color=FG).next_to(best, UP, 34)
        loop = sketch(scribble(value, pad=18, color=pen, width=3.5), boil=6)
        self.play(value.enter("fade", dur=0.4), loop.enter("draw", dur=0.9, delay=0.25))

        # a note in the margin, an arrow pulled to the circled number
        note = Text("best month", size=32, color=SOFT).move_to(-330, 300)
        arrow = sketch(hand_arrow(note, loop, bend=-0.22, gap=18, color=pen, width=3), boil=6)
        self.play(note.enter("fade", dur=0.5), arrow.enter("draw", dur=0.9, delay=0.3))
        line = sketch(squiggle(note, gap=12, color=pen, width=2.5, amp=4), boil=6)
        self.play(line.enter("draw", dur=0.6))

        # the trend, sketched across the tops, then the page is left to breathe
        tops = [(x, base + v * unit + 20) for x, v in zip(xs, values)]
        trend = sketch(Curve(tops, stroke=FG, stroke_width=2, dash=(10, 9)), boil=6)
        self.play(trend.enter("draw", dur=1.3, ease="in_out_sine"))
        self.wait(2.8)
        self.play(*[n.exit("undraw", dur=0.5) for n in (trend, arrow, line, loop)],
                  *[n.exit("fade", dur=0.5) for n in (note, value, months)], hatch.exit("fade", dur=0.6))
        self.play(bars.exit("undraw", lag=0.08, dur=0.5), floor.exit("undraw", dur=0.6, delay=0.3))
