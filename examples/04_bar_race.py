"""Ranked bars race through six decades of population; they re-sort themselves as the values change."""
from tamba import *

DATA = {  # millions (UN World Population Prospects, rounded)
    1960: {"China": 667, "India": 446, "United States": 181, "Japan": 94, "Indonesia": 88, "Brazil": 73,
           "Pakistan": 45, "Nigeria": 45},
    1980: {"China": 982, "India": 697, "United States": 227, "Japan": 117, "Indonesia": 148, "Brazil": 122,
           "Pakistan": 80, "Nigeria": 73},
    2000: {"China": 1264, "India": 1060, "United States": 282, "Japan": 127, "Indonesia": 214, "Brazil": 176,
           "Pakistan": 154, "Nigeria": 123},
    2023: {"China": 1426, "India": 1429, "United States": 340, "Japan": 124, "Indonesia": 278, "Brazil": 216,
           "Pakistan": 240, "Nigeria": 224},
}


class BarRace(Scene):
    duration = 15
    palette = "glacier"

    def build(self):
        chart = BarChart(DATA[1960], horizontal=True, sort=True, width=1150, height=640, vmax=1500,
                         colors={"India": ACCENT2}, size=32, grid=False).move_to(-110, 70)
        year = Counter(1960, "{:.0f}", size=210, weight=700, color=SURFACE2, anchor="right")
        year.move_to(frame.right - 110, -250, anchor=RIGHT)
        year.z = -1

        self.play(chart.enter(), year.enter("fade", dur=1.0), self.caption("Population of the largest countries, in millions."))
        self.wait(0.6)
        for y in (1980, 2000, 2023):
            self.play(chart.set_values(DATA[y], dur=2.3), year.to(value=y, dur=2.3, ease="in_out_cubic"))
            self.wait(0.3)
        self.play(chart.highlight("India", "China"), year.to(color=MUTED, dur=0.6),
                  self.caption("In 2023, [India](accent2) overtakes China for the first time."))
        self.play(chart.bars[chart.index("India")].pulse(1.04, dur=0.8))
