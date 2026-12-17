"""What the lint catches: the same 9 seconds twice. `Before` makes the usual mistakes on purpose; `After` fixes them.

    python -m tamba check examples/lint_demo.py              # the report, as text
    python -m tamba sheet examples/lint_demo.py Before --issues     # one image: every finding boxed and numbered
    python -m tamba render examples/lint_demo.py --join --guides    # the video, with the findings drawn on it
"""
from tamba import *

SALES = {"North": 42, "South": 28, "East": 35, "West": 51}


class Before(Scene):
    duration = 9
    palette = "glacier"

    def build(self):
        # a header block parked at the top for the whole video
        eyebrow = Label("MARKET REPORT", size=24, color=MUTED).to_corner(UL, 80)
        title = Title("Revenue by region", size=72).next_to(eyebrow, DOWN, 14, align=LEFT)
        sub = Subtitle("All figures in millions", size=30).next_to(title, DOWN, 12, align=LEFT)
        self.play(eyebrow.enter("fade"), title.enter("fade"), sub.enter("fade"))

        # a chart pushed too far right and too low: it leaves the frame and meets the caption
        chart = BarChart(SALES, width=1300, height=600).move_to(360, -150)
        self.play(chart.enter("fade"))
        self.play(self.caption("West is the largest region by a wide margin, and it has grown faster than every "
                               "other region in each of the last four quarters."))

        # a footnote nobody can read, dropped in without an entrance
        note = Text("Source: internal figures -- unaudited", size=15, color="#3a3a3a").move_to(-560, -40)
        self.add(note)
        self.wait(0.8)

        # a marker that slides at constant speed, with a heavy halo
        dot = Circle(22, fill=ACCENT2, glow=44).move_to(-700, 120)
        self.play(dot.enter("fade"))
        self.play(dot.to(x=-200, dur=1.2, ease="linear"), self.caption("Then a second line."))
        self.wait(3.5)


class After(Scene):
    duration = 9
    palette = "glacier"

    def build(self):
        # the chart is the hero: centred, inside the frame, clear of the caption
        chart = BarChart(SALES, width=1200, height=560).move_to(0, 70)
        self.play(chart.enter(), self.caption("Revenue by region, in millions."))
        self.wait(1.2)

        # one idea at a time, in words that fit the time they are on screen
        self.play(chart.highlight("West", color=ACCENT2), self.caption("[West](accent2) is the largest region."))
        self.play(chart.annotate("West", "4 quarters of growth"))
        self.wait(1.4)

        # the marker arrives with weight, and something keeps moving while the caption is read
        dot = Circle(14, fill=ACCENT2, glow=10).next_to(chart.bars[chart.index("North")], UP, 60)
        self.play(chart.highlight("North", "West"), dot.enter("land"), self.caption("[North](accent2) is next."))
        self.play(dot.burst(6, spread=150))
        dot.float(5, 3)
        self.wait(1.2)
