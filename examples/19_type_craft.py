"""Type craft: a typed line, a title that opens up, a word swapped in place, an odometer, a real quotation."""
from tamba import *


class TypeCraft(Scene):
    duration = 18
    palette = "paper"

    def build(self):
        # a line typed by hand: uneven rhythm, a caret that waits, then leaves
        line = Text("Good type doesn't shout...", size=76, weight=400, align="left").move_to(0, 0)
        self.play(typewrite(line, cps=16))
        self.play(line.exit("fade", dur=0.4))

        # a film title: the letters drift apart, slowly
        title = Text("AFTERLIGHT", size=150, weight=300, tracking=0.04)
        self.play(title.enter("fade", dur=0.9), title.to(tracking=0.34, dur=2.6, ease="out_cubic"))
        self.play(title.exit("blur", dur=0.6))

        # one word changes, the rest of the line makes room for it
        claim = Text("Design for [speed](accent2)", size=96, weight=500)
        self.play(claim.enter("mask"))
        self.wait(0.3)
        self.play(swap(claim, "Design for [clarity](accent2)"))
        self.wait(0.3)
        self.play(swap(claim, "Design for [people](accent2)"))
        self.wait(0.4)
        self.play(claim.exit("fade", dur=0.4))

        # a number that rolls into place
        n = Roll(86400, size=230, weight=600).move_to(0, 30)
        unit = Caption("seconds in a day", size=34).next_to(n, DOWN, 46)
        self.play(n.enter(dur=2.0), unit.enter("fade", delay=1.0))
        self.wait(0.4)
        self.play(n.exit("fade", dur=0.4), unit.exit("fade", dur=0.4))

        # a quotation set properly: curly quotes, apostrophes, an em dash
        q = Quote('"It\'s not what you look at that matters, it\'s what you see."', size=78, max_width=1400)
        who = Caption("-- Henry David Thoreau", size=32).next_to(q, DOWN, 54)
        self.play(q.enter("lines", dur=0.9), who.enter("fade", delay=0.6))
