"""Kepler's second law: the camera rides a comet as it whips around its star, then pulls back to show why."""
from tamba import *

A, E, T = 700, 0.82, 7.5                     # semi-major axis, eccentricity, orbital period (seconds of video)
B = A * (1 - E * E) ** 0.5
SUN = np.array([A * E, 40.0])            # the orbit is centred in the frame


def orbit(t):
    """Comet position at time t (Kepler's equation), the star at a focus; t = 0 is aphelion."""
    m = TAU * t / T + PI
    e = m
    for _ in range(8):
        e -= (e - E * np.sin(e) - m) / (1 - E * np.cos(e))
    return SUN + [A * (np.cos(e) - E), B * np.sin(e)]


class CameraMotion(Scene):
    duration = 15
    palette = "glacier"

    def build(self):
        rng = self.rng
        stars = Points(np.c_[rng.uniform(-1900, 1900, 700), rng.uniform(-1100, 1100, 700)],
                       size=rng.uniform(1.0, 2.6, 700), color=DIM, add=False)
        path = Ellipse(2 * A, 2 * B, fill=None, stroke=alpha(FG, 0.13), stroke_width=1.5).move_to(SUN + [-A * E, 0])
        sun = Circle(30, fill=radial("#FFFFFF", ACCENT2, "#F08A3A"), glow=14, glow_color=ACCENT2).move_to(SUN)
        comet = Dot(8, fill=FG, glow=8).always(lambda n, t: n.move_to(orbit(t)))
        tail = Trail(comet, length=70, width=7, color=ACCENT)
        sweep = Dynamic(lambda t: Polygon([SUN] + [orbit(u) for u in np.linspace(t - T / 8, t, 24)],
                                          fill=alpha(ACCENT, 0.16), stroke=alpha(ACCENT, 0.5), stroke_width=1.5))
        self.camera.drift(1)
        self.add(stars, tail, comet)
        self.play(path.enter("draw", dur=1.6), sun.enter("grow"))

        # ride along: the camera trails the comet on a spring, banks into the fall and gets flung around the star
        self.play(self.camera.follow(comet, zoom=1.7, lag=0.18, dur=1.4), self.camera.to(rotation=-8, dur=3.2))
        self.wait_until(5.4)

        # pull back and show what the comet sweeps out in equal slices of time
        wedges = Group(*[Polygon([SUN] + [orbit(u) for u in np.linspace(k * T / 8, (k + 1) * T / 8, 32)],
                                 fill=alpha(ACCENT, 0.04 + 0.05 * (k % 2)), stroke=alpha(ACCENT, 0.3), stroke_width=1.2)
                         for k in range(8)])
        self.play(self.camera.unfollow(), self.camera.reset(dur=2.2))
        self.play(wedges.enter("fade", lag=0.12), sweep.enter("fade"),
                  self.caption("Equal times sweep out [equal areas](accent)."))
        self.play(self.camera.to(zoom=1.04, dur=5.4, ease="in_out_sine"))
