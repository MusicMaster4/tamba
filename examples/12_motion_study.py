"""Motion study: a wordless reel of the motion vocabulary — springs, spatial waves, follow-through, idle loops."""
from tamba import *


class MotionStudy(Scene):
    duration = 16
    palette = "dusk"

    def build(self):
        a, b, hot = palette(5)[0], palette(5)[3], ACCENT2
        # 1 — one dot lands on a spring and pings
        seed = Circle(16, fill=FG)
        self.play(seed.enter("pop", dur=0.7))
        self.start(seed.ripple(spread=110))
        self.wait(0.6)

        # 2 — a field of tiles opens out of it as a wave, then a ripple turns every tile from one corner
        tiles = Group(*[Rect(54, 54, 10, fill=mix(a, b, (i // 7 + i % 7) / 12)) for i in range(49)]).grid(7, 34)
        self.play(seed.exit("shrink", dur=0.3), tiles.enter("pop", order="out", lag=0.016))
        self.play(stagger(*[t.to(rotation=90, dur=0.9, ease="spring") for t in tiles], lag=0.022, order=tiles[0]))
        self.play(stagger(*[t.to(r=27, scale=0.7, dur=0.6, ease="emphasized") for t in tiles], lag=0.012,
                          order="out"))

        # 3 — follow-through: the field gathers into a ring, then keeps turning on its own
        ring = sorted(tiles, key=lambda t: math.atan2(t.center[1], t.center[0]))     # each goes to its own side
        spot = [(330 * math.cos(TAU * (k + 0.5) / 49 - PI), 330 * math.sin(TAU * (k + 0.5) / 49 - PI)) for k in range(49)]
        moves = [t.animate(1.3, ease="swift").scale_by(0.6).move_to(p) for t, p in zip(ring, spot)]
        self.play(stagger(*moves, lag=0.008, order="in"))
        tiles.spin(-40)
        for t in tiles:
            t.float(5, 2.6)
        halo = Circle(420, fill=None, stroke=LINE, stroke_width=1.5)
        sat = Circle(9, fill=hot, glow=10).move_to(420, 0)
        sat.orbit((0, 0), period=6)
        self.add(Trail(sat, length=60, width=6))
        self.play(halo.enter("draw", dur=1.2), sat.enter("pop", delay=0.5), halo.trace(color=hot, delay=0.9))

        # 4 — attention: everything else steps back while one mark speaks
        star = ring[30]
        self.play(spotlight(star, sat), star.to(fill=hot, scale=0.66, dur=0.6, ease="spring"),
                  star.ripple(color=hot, spread=60, delay=0.3))
        self.play(spotlight())

        # 5 — the ring breathes, then folds back into a single point
        tiles.breathe(0.05, 2.4)
        self.wait(0.8)
        self.play(tiles.exit("shrink", order=star, lag=0.02), halo.exit("undraw"), sat.exit("fade"))
        end = Circle(16, fill=FG)
        self.play(end.enter("pop"))
        self.play(end.exit("shrink", delay=0.5))
