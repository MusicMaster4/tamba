"""A 68-second explainer built only from stories: data + a few lines of narration per chapter, no layout code.

    python -m tamba render examples/stories.py --join        # -> out/stories.mp4 (all chapters, joined)
"""
from tamba import *


class Hook(NumberStory):
    duration = 8
    palette = "ember"
    value, fmt = 30_000, "{:,.0f} TWh"
    label = "of electricity, every year"
    intro = "The world runs on a staggering amount of power."


class Mix(PieStory):
    duration = 14
    palette = "ember"
    intro = "Where it came from in 2023."
    data = {"Coal": 35.4, "Gas": 22.5, "Hydro": 14.3, "Wind & solar": 13.3, "Nuclear": 9.1, "Other": 5.4}
    fmt = "{:.1f}%"
    beats = [("Coal", "[Coal](accent2) is still the largest source."),
             ("Wind & solar", "[Wind and solar](accent2) are the fastest-growing slice.")]


class Growth(LineStory):
    duration = 12
    palette = "meadow"
    intro = "Solar generation, in terawatt-hours."
    x = [2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023]
    series = {"Solar": [256, 328, 445, 574, 704, 851, 1040, 1310, 1630]}
    beats = [(2019, "By 2019 it had nearly tripled."), (2023, "Four years later it had more than doubled again.")]


class Leaders(BarStory):
    duration = 12
    palette = "glacier"
    intro = "Solar generation by country, 2023 (TWh)."
    data = {"China": 584, "United States": 238, "India": 113, "Japan": 97, "Germany": 62, "Brazil": 52}
    beats = [("China", "[China](accent2) generates more than the next four combined.")]


class Learning(PlotStory):
    duration = 12
    palette = "dusk"
    intro = "Why it keeps accelerating: each doubling makes panels cheaper."
    x, y = (0, 6, 1), (0, 100, 20)
    formula = r"c(n) = 100 \cdot 0.8^{\,n}"
    beats = [(1, "One doubling of capacity: about 20% cheaper."), (5, "Five doublings: a third of the cost.")]

    def f(self, x):
        return 100 * 0.8 ** x


class Close(QuoteStory):
    duration = 10
    palette = "paper"
    text = "The stone age did not end for lack of stone."
    author = "Ahmed Zaki Yamani"
    highlight = "lack of stone"
