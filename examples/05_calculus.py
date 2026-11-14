"""Calculus in 15 seconds: the derivative as a sliding tangent, the integral as rectangles that refine into area."""
from tamba import *


class Calculus(Scene):
    duration = 15
    palette = "dusk"

    def build(self):
        f = lambda x: np.sin(x) + 0.3 * x + 1.5
        ax = Axes(x=(0, 8, 1), y=(0, 5, 1), width=1120, height=600, x_label="x", y_label="y").move_to(-310, 60)
        curve = ax.plot(f, stroke=gradient(*palette()), stroke_width=5)
        fx = Math(r"f(x) = \sin x + 0.3x + 1.5", size=50).move_to(frame.right - 110, 330, anchor=RIGHT)
        self.play(ax.enter(), fx.enter("write").after(0.9))

        # derivative: the tangent slides along the curve and its slope updates live
        tan = ax.tangent(f, 0.8, stroke=ACCENT2, length=400, stroke_width=3)
        dot = ax.tracker(f, 0.8, fill=ACCENT2, glow=14)
        dfx = Math(r"f'(x) =", size=64, color=ACCENT2)
        slope = Counter(0, "{:+.2f}", size=64, color=ACCENT2, anchor="left").next_to(dfx, RIGHT, 22)
        slope.always(lambda s: setattr(s, "value", tan.slope()))
        row = Group(dfx, slope).move_to(fx.left + DOWN * 140, anchor=LEFT)
        self.play(tan.enter("draw", dur=0.6), dot.enter("pop"), row.enter("blur"),
                  self.caption("The derivative is the slope of the tangent."))
        self.play(tan.to(u=7.2, dur=4.0, ease="in_out_sine"), dot.to(u=7.2, dur=4.0, ease="in_out_sine"))
        self.play(tan.exit("fade"), dot.exit("shrink"), row.exit("fade"))

        # integral: rectangles refine into the exact area
        integ = Math(r"\int_1^7 f(x)\,dx", size=60, color=ACCENT).move_to(fx.left + DOWN * 150, anchor=LEFT)
        approx = Counter(0, "≈ {:.2f}", size=58, color=ACCENT, anchor="left").next_to(integ, RIGHT, 26)
        rects = None
        for n in (6, 14, 40):
            new = ax.riemann(f, 1, 7, n, fill=alpha(ACCENT, 0.22), stroke=ACCENT, stroke_width=1.5)
            total = sum(float(f(1 + k * 6 / n)) * 6 / n for k in range(n))
            if rects is None:
                self.play(new.enter("grow", lag=0.05, dur=0.5), integ.enter("write", dur=0.9), approx.enter("fade"),
                          approx.to(value=total, dur=0.9), self.caption("The integral is the area underneath."))
            else:
                self.play(rects.exit("fade", dur=0.35), new.enter("fade", dur=0.5), approx.to(value=total, dur=0.6))
            rects = new
            self.wait(0.5)
        area = ax.area(f, 1, 7, fill=gradient(alpha(ACCENT, 0.08), alpha(ACCENT, 0.5), angle=90))
        exact = 6.0 * 1.5 + 0.15 * (49 - 1) + (np.cos(1) - np.cos(7))
        approx.fmt = "= {:.2f}"
        self.play(rects.exit("fade"), area.enter("fade"), approx.to(value=exact, dur=0.7))
        self.play(approx.pulse(1.1))
