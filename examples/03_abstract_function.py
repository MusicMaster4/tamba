"""An abstract, living graph of z = f(x, y, t): a rippling wireframe that morphs into a second function."""
from tamba import *


class AbstractFunction(Scene):
    duration = 15
    palette = "aurora"

    def build(self):
        m = Var(0.0)   # 0 = ripple, 1 = interference field

        def f(x, y, t):
            r = np.hypot(x, y)
            ripple = np.sin(r * 1.15 - t * 2.2) * np.exp(-r * 0.13)
            field = 0.55 * (np.sin(x * 0.9 + t * 1.4) * np.cos(y * 0.9 - t * 1.1) + np.sin((x + y) * 0.5 - t))
            return ripple * (1 - m.value) + field * m.value

        surf = Surface(f, x=(-9, 9), y=(-9, 9), size=1500, lines=46, zscale=2.4, pitch=62, yaw=30, glow=12,
                       line_width=2.2).move_to(0, -130)
        surf.always(lambda s, t: setattr(s, "yaw", 30 + t * 7))
        surf.reveal_r = 0.0
        eq1 = Math(r"z = e^{-r/8}\,\sin(r - \omega t)", size=62).to_corner(UL, 100)
        eq2 = Math(r"z = \sin x \,\cos y + \sin\!\left(\frac{x+y}{2}\right)", size=62).move_to(eq1.left, anchor=LEFT)

        self.add(surf)
        self.play(eq1.enter("write", dur=1.1), surf.to(reveal_r=1.0, dur=3.0, ease="out_cubic"))
        self.wait(3.2)
        self.play(m.to(1.0, dur=3.2, ease="in_out_cubic"), morph(eq1, eq2, dur=1.6).after(0.6),
                  surf.to(pitch=57, zscale=2.5, scale=0.86, y=-110, dur=3.2))
        self.wait(1.6)
        self.play(surf.to(pitch=72, scale=1.0, dur=3.0, ease="in_out_sine"))
