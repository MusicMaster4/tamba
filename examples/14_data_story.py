"""A 22-second data story in three chapters, each a ready-made story: stacked areas, a slope chart, a waffle.

    python -m tamba render examples/14_data_story.py --join
"""
from tamba import *

# World electricity generation by source, TWh. Approximate values from Ember's Global Electricity Review / IEA,
# rounded; "Other" = oil, bioenergy and other sources.
YEARS = [2000, 2005, 2010, 2015, 2020, 2023]
TWH = {"Coal": [5990, 7330, 8670, 9400, 9420, 10430],
       "Gas": [2750, 3700, 4800, 5600, 6300, 6630],
       "Other": [1400, 1450, 1350, 1550, 1400, 1490],
       "Nuclear": [2590, 2770, 2760, 2570, 2690, 2690],
       "Hydro": [2650, 2950, 3430, 3900, 4350, 4210],
       "Wind": [31, 104, 340, 830, 1590, 2300],
       "Solar": [1, 4, 32, 250, 840, 1630]}


class Generation(AreaStory):
    duration = 8.5
    palette = "ember"
    intro = "The world's electricity, 2000 to 2023 (TWh)."
    series, x = TWH, YEARS
    beats = [(("Wind", "Solar"), "[Wind and solar](accent2) grew from almost nothing.", "13% of all power")]


class Since2015(SlopeStory):
    duration = 7
    palette = "ember"
    intro = "How each source changed since 2015 (TWh)."
    left, right = 2015, 2023
    data = {k: (v[3], v[5]) for k, v in TWH.items() if k != "Other"}
    beats = [("Solar", "[Solar](accent2) grew more than sixfold.")]


class LowCarbon(WaffleStory):
    duration = 6.5
    palette = "ember"
    intro = "Where the world's electricity came from in 2023."
    data = {"Renewables": 30.3, "Nuclear": 9.1, "Fossil": 60.6}     # Ember 2024 review: 30.3% / 9.1% / 60.6%
    colors = [ACCENT2, ACCENT, LINE]
    unit = "1 square = 1% of the world's electricity"
    beats = [(("Renewables", "Nuclear"), "About [39 in every 100](accent2) units were low-carbon.")]
