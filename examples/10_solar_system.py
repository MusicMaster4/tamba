"""The solar system with true relative orbital periods; the camera pulls back from the rocky planets to the giants."""
from tamba import *

#          name, orbit radius (px, compressed), period (Earth years), size, colour, start angle
PLANETS = [("Mercury", 110, 0.241, 7, "#B9B3A8", 40), ("Venus", 170, 0.615, 12, "#E9C47C", 200),
           ("Earth", 236, 1.0, 13, "#4A93EA", 120), ("Mars", 310, 1.881, 10, "#E0704A", 300),
           ("Jupiter", 500, 11.86, 54, "#D9A774", 205), ("Saturn", 680, 29.46, 44, "#E6D29A", 25),
           ("Uranus", 850, 84.01, 30, "#8FD6E0", 335), ("Neptune", 1000, 164.8, 29, "#5B7FE8", 160)]
YEAR = 3.2     # seconds of video per Earth year
TAIL = 14      # segments in each fading orbit trail


class SolarSystem(Scene):
    duration = 15
    palette = "paper"

    def build(self):
        rng = self.rng
        stars = Points(np.c_[rng.uniform(-2300, 2300, 900), rng.uniform(-1300, 1300, 900)],
                       size=rng.uniform(1.2, 3.6, 900), values=rng.uniform(0, 1, 900), colors=[DIM, SOFT], add=False)
        sun = Circle(46, fill=radial("#FFF6D8", "#FFC53D", "#FF8A3D"), glow=44, glow_color="#FF9A3D")
        self.add(stars)

        orbits, bodies, labels, trails = Group(), Group(), Group(), Group()
        for k, (name, r, period, size, col, deg) in enumerate(PLANETS):
            big = k >= 4
            ph, w = np.radians(deg), TAU / (period * YEAR)
            orbits.add(Circle(r, fill=None, stroke=alpha(FG, 0.14), stroke_width=1.5 if not big else 3))
            p = Circle(size, fill=radial(lighten(col, 0.35), col, darken(col, 0.45)))
            if name == "Saturn":
                p = Group(Ellipse(size * 4.4, size * 1.3, fill=None, stroke=alpha("#E6D29A", 0.75), stroke_width=6), p)
            p.always(lambda n, t, r=r, w=w, ph=ph: n.move_to(r * np.cos(ph + w * t), r * np.sin(ph + w * t)))
            lab = Caption(name, size=26 if not big else 54, color=SOFT)      # sits radially outside its planet
            lab.always(lambda n, t, r=r + size + (30 if not big else 66), w=w, ph=ph:
                       n.move_to(r * np.cos(ph + w * t), r * np.sin(ph + w * t)))
            span = min(150.0, 26 + 900 / r * 20)                             # fading tail behind the planet
            tail = Group(*[Arc(r, 0, 0, stroke=alpha(col, 0.6 * (1 - i / TAIL) ** 1.5), cap="butt",
                               stroke_width=3 if not big else 7) for i in range(TAIL)])

            def sweep_tail(g, t, w=w, ph=ph, span=span):
                a = np.degrees(ph + w * t)
                for i, seg in enumerate(g.children):
                    seg.end, seg.start = a - span * i / TAIL, a - span * (i + 1) / TAIL - 0.4
            tail.always(sweep_tail)
            bodies.add(p)
            labels.add(lab)
            trails.add(tail)
        clock = Counter(0, "{:.1f} Earth years", size=40, weight=600, anchor="right")
        clock.always(lambda c, t: setattr(c, "value", t / YEAR))
        clock.fixed = True
        clock.to_corner(UR, 90)

        self.camera.zoom = 1.5
        self.play(sun.enter("grow", dur=1.2), orbits[:4].enter("draw", dur=1.4, lag=0.15), clock.enter("fade"),
                  self.caption("Orbital periods are to scale. Sizes and distances are not."))
        self.play(*[b.enter("pop") for b in bodies[:4]], *[l.enter("fade") for l in labels[:4]],
                  *[t.enter("fade") for t in trails[:4]], lag=0.06)
        self.wait(2.8)

        # pull back to reveal the giants
        self.play(self.camera.to(zoom=0.5, dur=4.0, ease="in_out_cubic"),
                  orbits[4:].enter("draw", dur=2.4, lag=0.3).after(0.6),
                  Par(*[b.enter("pop") for b in bodies[4:]], *[l.enter("fade") for l in labels[4:]],
                      *[t.enter("fade") for t in trails[4:]], lag=0.12).after(1.5),
                  Par(*[l.exit("fade") for l in labels[:4]]).after(0.6), self.caption())
        self.play(self.caption("Neptune has completed [one orbit](accent2) since it was discovered in 1846."),
                  bodies[7].pulse(1.5, dur=1.0))
        self.play(bodies[7].pulse(1.5, dur=1.0))
