"""Into the deep: five beats joined by an iris, colour panels, a clock sweep and a split, one number carried across
a cut, and a slow descent through layers of water at different depths (parallax)."""
from tamba import *

TRENCHES = {"Puerto Rico": 8376, "Java": 7290, "Tonga": 10882, "Mariana": 11034, "Kermadec": 10047}


def swell(y, amp, phase, color, width):
    xs = np.linspace(-1500, 1500, 64)
    return Curve([(x, y + amp * np.sin(x / 280 + phase)) for x in xs], fill=None, stroke=color, stroke_width=width)


class Transitions(Scene):
    duration = 16
    palette = "tide"

    def build(self):
        # 1. a sonar ping: rings open from one point
        ping = Dot(14, fill=ACCENT2)
        rings = Group(*[Circle(r, fill=None, stroke=alpha(ACCENT, 0.9 - 0.25 * i), stroke_width=2)
                        for i, r in enumerate((120, 230, 340))])
        self.play(ping.enter("pop"), rings.enter("draw", lag=0.15, dur=1.2))
        self.play(*[r.to(scale=1.12, opacity=0.5, dur=1.0, ease="in_out_sine") for r in rings])

        # 2. the iris opens from the ping onto the number
        depth = Counter(0, "{:,.0f} m", size=168, weight=300, color=FG).move_to(0, 20)
        self.play(self.transition("iris", origin=ping), depth.enter("fade"))
        self.play(depth.to(value=11034, dur=1.6, ease="out_cubic"))
        self.wait(0.2)

        # 3. colour panels sweep the screen; the number stays, then settles onto its bar as the label
        chart = BarChart(TRENCHES, width=1200, height=440, colors={"Mariana": ACCENT2}).move_to(0, -60)
        label = chart.values[chart.index("Mariana")]
        spot, k = label.center + [18, 0], 1.25 * label.height / depth.height
        label.remove_self()         # the carried number takes its place
        self.play(self.transition("panels", keep=[depth]), chart.enter().after(0.6),
                  depth.animate(0.9, ease="emphasized").scale(k).move_to(spot).after(0.4))
        self.play(self.caption("The [Mariana Trench](accent2) is deeper than Everest is tall."))
        self.wait(1.6)

        # 4. a clock sweep into the descent: swells at three depths, the camera sinks through them
        layers = []
        for k, (dp, c, w) in enumerate([(0.35, GRID, 1.2), (0.7, LINE, 1.5), (1.3, alpha(ACCENT, 0.5), 2.0)]):
            g = Group(*[swell(430 - 300 * i + 100 * k, 12 + 8 * k, 1.7 * i + k, c, w) for i in range(9)])
            g.depth = dp
            layers.append(g)
        diver = Dot(9, fill=ACCENT2, glow=8)
        self.play(self.transition("clock"), *[g.enter("fade") for g in layers], diver.enter("pop"))
        self.play(self.camera.to(y=-900, zoom=1.12, dur=3.2, ease="in_out_sine"),
                  diver.to(y=-900, dur=3.2, ease="in_out_sine"))

        # 5. the water parts on the end mark
        end = Text("11 km down", size=88, weight=300, color=FG)
        self.play(self.transition("split", direction=UP), end.enter("rise"))
        self.wait_until(15.9)
