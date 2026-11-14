"""Fourier series: rotating circles add up to a square wave as more terms switch on."""
from tamba import *


class Fourier(Scene):
    duration = 15
    palette = "dusk"

    def build(self):
        N = 9
        w = [Var(0.0) for _ in range(N)]          # how "switched on" each term is
        cols = palette(N)
        R, cx, cy, x0, speed = 165.0, -600.0, 60.0, -210.0, 2.4
        amp = [R * 4 / np.pi / (2 * k + 1) for k in range(N)]

        def draw(t):
            t = t * speed
            g, p = Group(), np.array([cx, cy])
            for k in range(N):
                r = amp[k] * w[k].value
                if r < 0.5:
                    break
                q = p + r * np.array([np.cos((2 * k + 1) * t), np.sin((2 * k + 1) * t)])
                g.add(Circle(r, fill=None, stroke=alpha(cols[k], 0.45), stroke_width=1.5).move_to(p),
                      Line(p, q, stroke=cols[k], stroke_width=2.5))
                p = q
            # the wave: the tip's height, replayed backwards in time along x
            xs = np.linspace(0, 1080, 520)
            ys = sum(amp[k] * w[k].value * np.sin((2 * k + 1) * (t - xs / 150)) for k in range(N)) + cy
            g.add(Line(p, (x0, p[1]), stroke=DIM, stroke_width=1.5, dash=(6, 8)),
                  Curve(np.c_[xs + x0, ys], smooth=False, stroke=gradient(FG, alpha(FG, 0.1)), stroke_width=3.5),
                  Dot(7, fill=FG, glow=14).move_to(p), Dot(6, fill=FG).move_to(x0, p[1]))
            return g

        rig = Dynamic(draw)
        eq = Math(r"f(t) = \frac{4}{\pi}\sum_{k=1}^{n} \frac{\sin\,(2k-1)\,t}{2k-1}", size=48).to_corner(UR, 100)
        count = Counter(1, "n = {:.0f}", size=72, weight=600, anchor="left").to_corner(UL, 100)

        self.add(rig)
        self.play(w[0].to(1.0, dur=1.2, ease="out_cubic"), count.enter("blur"), eq.enter("write", dur=1.2),
                  self.caption("One rotating circle traces a sine wave."))
        self.wait(1.6)
        self.play(self.caption("Add smaller, faster circles and the wave squares off."))
        for k in range(1, N):
            self.play(w[k].to(1.0, dur=0.7, ease="out_back"), count.to(value=k + 1, dur=0.2), count.pulse(1.06, dur=0.4))
            self.wait(0.4 if k < 4 else 0.15)
