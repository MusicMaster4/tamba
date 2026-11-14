"""The Lorenz attractor: 14,000 line segments traced in 3D while the camera orbits (GPU instanced)."""
from tamba import *


def lorenz(n=14000, dt=0.006, s=10.0, r=28.0, b=8 / 3):
    p = np.empty((n, 3))
    x, y, z = 0.1, 0.0, 0.0
    for i in range(n):
        x, y, z = x + s * (y - x) * dt, y + (x * (r - z) - y) * dt, z + (x * y - b * z) * dt
        p[i] = (x, y, z - 25)
    return p


class Attractor(Scene):
    duration = 15
    palette = "ember"

    def build(self):
        path = lorenz()
        speed = np.linalg.norm(np.gradient(path, axis=0), axis=1)
        curve = Points(path, values=speed / speed.max(), connect=True, size=1.8, unit=14, glow=5, add=False, pitch=12,
                       draw_end=0.0).move_to(0, 10)
        curve.always(lambda c, t: setattr(c, "yaw", 20 + t * 11))
        head = Dot(7, fill=FG, glow=18)
        head.always(lambda d: d.move_to(curve.to_world(curve.points()[0][max(0, int(curve.draw_end * len(path)) - 1)])))
        eqs = Group(Math(r"\dot{x} = \sigma (y - x)", size=40), Math(r"\dot{y} = x(\rho - z) - y", size=40),
                    Math(r"\dot{z} = xy - \beta z", size=40)).arrange(DOWN, 26, align=LEFT).to_corner(UL, 100)
        eqs.set(color=SOFT)

        self.add(curve, head)
        self.play(curve.to(draw_end=1.0, dur=9.5, ease="in_out_sine"), eqs.enter("write", lag=0.3),
                  self.caption("Three simple equations."))
        self.play(head.exit("fade"), self.caption("Order that never repeats: the [Lorenz attractor](accent2)."),
                  curve.to(pitch=40, dur=4.5, ease="in_out_sine"))
