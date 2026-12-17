"""Flow and rank: a Sankey of where energy goes, then a bump chart of who overtook whom.

    python -m tamba render examples/20_flows.py --join
"""
from tamba import *

# US primary energy use in 2023, in quads, simplified and rounded after LLNL's energy flow chart (illustrative).
ENERGY = [("Petroleum", "Transport", 25.0), ("Petroleum", "Industry", 9.0), ("Petroleum", "Buildings", 1.4),
          ("Natural gas", "Electricity", 13.0), ("Natural gas", "Industry", 10.5), ("Natural gas", "Buildings", 8.5),
          ("Natural gas", "Transport", 1.4), ("Coal", "Electricity", 7.4), ("Coal", "Industry", 0.8),
          ("Nuclear", "Electricity", 8.1), ("Renewables", "Electricity", 4.0), ("Renewables", "Industry", 2.3),
          ("Renewables", "Transport", 1.5), ("Renewables", "Buildings", 0.6),
          ("Electricity", "Buildings", 9.5), ("Electricity", "Industry", 3.3), ("Electricity", "Transport", 0.1),
          ("Electricity", "Wasted", 19.6), ("Buildings", "Useful", 13.0), ("Buildings", "Wasted", 7.0),
          ("Industry", "Useful", 12.7), ("Industry", "Wasted", 13.2), ("Transport", "Useful", 5.9),
          ("Transport", "Wasted", 22.1)]


class Energy(SankeyStory):
    duration = 15
    palette = "ember"
    intro = "Where America's energy went in 2023 (quads, simplified)."
    flows = ENERGY
    colors = {"Useful": ACCENT2, "Wasted": MUTED}
    beats = [("Electricity", "Power plants deliver only [about 40%](accent2) of the fuel they burn."),
             ("Transport", "Engines lose [nearly four fifths](accent2) of theirs as heat."),
             ("Wasted", "In all, [two thirds](accent2) of the energy is never used.")]


# Nominal GDP rank among these eight economies, from IMF World Economic Outlook figures (rounded).
class Economies(BumpStory):
    duration = 14
    palette = "dusk"
    intro = "The largest economies, ranked by GDP."
    x = [1990, 2000, 2010, 2020, 2024]
    data = {"United States": [1, 1, 1, 1, 1], "China": [7, 6, 2, 2, 2], "Japan": [2, 2, 3, 3, 4],
            "Germany": [3, 3, 4, 4, 3], "India": [8, 8, 8, 6, 5], "United Kingdom": [6, 4, 6, 5, 6],
            "France": [4, 5, 5, 7, 7], "Italy": [5, 7, 7, 8, 8]}
    beats = [("China", "[China](accent2) climbed from seventh to second.", "2nd since 2010"),
             ("India", "[India](accent2) passed Italy, France and the UK."),
             (("Germany", "Japan"), "And in 2024 [Germany](accent2) overtook Japan.")]
