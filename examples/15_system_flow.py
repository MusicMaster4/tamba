"""How a web request travels: the first trip goes all the way to the database, the second is answered by the cache.

Graph lays the system out, pulses carry the story (blue = request, gold = answer), two timers make the point.
"""
from tamba import *


class SystemFlow(Scene):
    duration = 15
    palette = "glacier"

    def build(self):
        g = Graph({"You": "monitor", "Edge": "globe", "API": "server", "Cache": "zap", "Database": "database"},
                  [("You", "Edge"), ("Edge", "API"), ("API", "Cache"), ("API", "Database")]).move_to(0, 50)
        req, res = ACCENT, ACCENT2
        first = Counter(0, "{:.0f} ms", size=34, weight=500, color=SOFT).next_to(g["You"].body, UP, 44)
        self.play(g.enter(), self.caption("A request travels from your screen to the data."))

        # trip 1: the cache is empty (the request bounces off it), so the database answers, and the cache keeps a copy
        trip = Seq(g.pulse("You", "API", req, dur=0.5),
                   g.send("API", "Cache", req, dur=0.45), g.send("Cache", "API", DIM, dur=0.4),
                   g.send("API", "Database", req, dur=0.6), g.send("Database", "API", res, dur=0.6),
                   Par(g.send("API", "Cache", res, dur=0.5), g["Cache"].activate(res).after(0.45),
                       g.pulse("API", "You", res, dur=0.5)))
        self.play(first.enter("fade", dur=0.3))
        self.play(trip, first.to(value=240, dur=trip.total, ease="linear"))
        self.wait(0.5)

        # trip 2: the cache already holds the answer
        second = Counter(0, "{:.0f} ms", size=34, weight=500, color=res).move_to(first)
        self.play(first.to(color=DIM, dy=52, dur=0.5), second.enter("fade", dur=0.3).after(0.2),
                  self.caption("The second time, the cache answers on its own."))
        trip = Seq(g.pulse("You", "Cache", req, dur=0.32), g.pulse("Cache", "You", res, dur=0.32))
        self.play(trip, second.to(value=12, dur=trip.total, ease="linear"))
        self.wait(0.3)
        self.play(g.highlight("You", "Edge", "API", "Cache", color=res))
        self.play(g.stream(2.0, every=0.4, route=("You", "Cache"), color=req, hop=0.3))
