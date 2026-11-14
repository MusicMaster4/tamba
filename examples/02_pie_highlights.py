"""A thin luminous ring that steps through its slices while a caption narrates each one."""
from tamba import *


class PieHighlights(Scene):
    duration = 15
    palette = "ember"

    def build(self):
        pie = PieChart({"Coal": 35.4, "Gas": 22.5, "Hydro": 14.3, "Wind & solar": 13.3, "Nuclear": 9.1,
                        "Other": 5.4}, radius=330, inner=0.8, fmt="{:.1f}%", size=34,
                       center=("of the world's electricity", 100, "{:.0f}%"))
        pie.move_to(0, 50)

        self.play(pie.enter(dur=1.8), self.caption("Where the world's electricity came from in 2023."))
        self.wait(1.0)
        for name, line in [("Coal", "[Coal](accent2) is still the largest source — more than a third of all power."),
                           ("Wind & solar", "[Wind and solar](accent2) are the fastest-growing slice: doubled since 2018."),
                           ("Nuclear", "[Nuclear](accent2) holds steady, a shrinking share of a growing total.")]:
            self.play(pie.highlight(name), self.caption(line))
            self.wait(2.1)
        self.play(pie.reset(), self.caption())
