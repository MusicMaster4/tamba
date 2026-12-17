"""Motion craft: a wordless study of weight — things land, are tossed along arcs, lean into a push, tick on twos."""
from tamba import *

G = -150                                                          # the ground line


class MotionCraft(Scene):
    duration = 15
    palette = "ember"

    def hop(self, n, x, y=None, arc=0.4, dur=0.6, pop=True, squash=0.16):
        """A toss along an arc that lands with weight (and a small pop of ticks fanned above the contact)."""
        move = n.to(x=x, arc=arc, dur=dur, ease="bezier(.3,.15,.7,.85)", **({} if y is None else {"y": y}))
        land = [n.squash(squash, dur=0.45)] + ([n.burst(5, angle=90, spread=150)] if pop else [])
        return Seq(move, Par(*land))

    def build(self):
        ball = Circle(44, fill=ACCENT2).move_to(-560, G + 44)
        block = Rect(170, 170, 14, fill=palette(5)[1]).move_to(40, G + 85)
        pebbles = Group(*[Rect(36, 36, 6, fill=ACCENT).move_to(380 + 62 * i, G + 18) for i in range(3)])
        ground = Line((-780, G), (780, G), stroke=MUTED, stroke_width=1.5)

        # 1 — the floor is drawn, then each thing falls onto it with its own weight
        self.play(ground.enter("draw", dur=0.9))
        self.play(ball.enter("land", height=320), ball.burst(5, angle=90, spread=150, delay=0.36))
        self.play(block.enter("land", height=260, squash=0.07), ball.squash(0.08, delay=0.36))
        self.play(pebbles.enter("land", height=180, squash=0.22, lag=0.1))
        self.wait(0.4)

        # 2 — the ball is tossed over the block; the block is pushed and leans into the shove, then rocks back
        self.play(self.hop(ball, 230, arc=0.45, dur=0.7))
        self.play(block.to(x=-400, lean=7, dur=1.2, ease="spring(0.3)"))
        self.wait(0.3)

        # 3 — on twos: the ball hops back up onto the block, the cadence of a hand-drawn take
        top = G + 170 + 44
        self.play(Seq(self.hop(ball, -80, arc=0.35, dur=0.5, pop=False, squash=0.12),
                      self.hop(ball, -400, top, arc=0.5, dur=0.6)).stepped(12))
        self.wait(0.3)

        # 4 — back to ones: the pebbles follow, one after another, each tilting into its hop
        spots = [-230 + 56 * i for i in range(3)]
        hops = [Seq(p.to(x=x, arc=0.3, lean=10, dur=0.55, ease="bezier(.3,.15,.7,.85)"), p.squash(0.2, dur=0.4))
                for p, x in zip(pebbles, spots)]
        self.play(stagger(*hops, lag=0.12))
        self.wait(0.5)

        # 5 — the ball rolls off the edge and drops to the floor; the rest settles away
        self.play(self.hop(ball, 160, G + 44, arc=0.25, dur=0.7))
        self.wait(0.6)
        self.play(block.exit("shrink"), pebbles.exit("shrink", lag=0.06), ground.exit("undraw", dur=0.8),
                  ball.squash(0.1, dur=0.4))
        self.play(ball.exit("shrink", delay=0.5))
