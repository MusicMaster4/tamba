"""A camera travels along 230 million years, then the whole span is squeezed into a single day."""
from tamba import *

EVENTS = [  # years ago, title, subtitle, icon
    (230e6, "First dinosaurs", "Triassic period", "footprints"),
    (150e6, "First birds", "Feathered dinosaurs take flight", "bird"),
    (66e6, "Asteroid impact", "Three quarters of all species vanish", "flame"),
    (6e6, "First hominins", "Our lineage splits from the apes", "person-standing"),
    (300e3, "Homo sapiens", "Anatomically modern humans", "brain"),
    (12e3, "Farming begins", "Villages, then cities", "wheat"),
    (0, "Today", "Eight billion people", "earth"),
]


def ago(v):
    return f"{v / 1e6:,.0f} million" if v >= 1e6 else f"{round(v, -3):,.0f}" if v >= 1000 else "0"


class DeepTime(Scene):
    duration = 15
    palette = "meadow"

    def build(self):
        W = 5000
        tl = Timeline([dict(when=ago(y) + " years ago" if y else "Now", title=t, sub=s, icon=i)
                       for y, t, s, i in EVENTS], width=W, size=38, stem=100, text_width=440).move_to(0, 20)

        # read-out: years ago at the tip of the line (log-interpolated between events)
        years, fr = np.array([max(e[0], 1.0) for e in EVENTS]), np.array(tl.fracs)
        clock = Counter(230e6, ago, size=84, weight=650, anchor="right")
        hud = Group(clock, Caption("years ago", size=30, anchor="right").next_to(clock, DOWN, 26, align=RIGHT))
        hud.fixed = True
        hud.to_corner(UR, 100)

        def tick(c):
            tip = tl.progress.draw_end if tl.parent is not None else 0.0
            c.value = float(np.exp(np.interp(tip, fr, np.log(years)))) if tip < fr[-1] else 0.0
        clock.always(tick)

        self.camera.x, self.camera.zoom = -W / 2 + 300, 0.86
        self.play(hud.enter("fade"), tl.enter(dur=9.2), self.camera.to(x=W / 2 - 900, dur=9.2, ease="in_out_sine"))
        self.wait(0.4)
        self.play(tl.exit("fade"), hud.exit("fade"))
        self.camera.x, self.camera.zoom = 0, 1

        # the same span, squeezed into one day
        ring = Arc(270, 90, -270, stroke=GRID, stroke_width=10).move_to(-440, 40)
        day = Arc(270, 90, -270, stroke=sweep(*palette(), angle=90), stroke_width=10).move_to(ring)
        mid = Group(Text("24 h", size=104, weight=650), Caption("230 million years", size=30)).arrange(DOWN, 30).move_to(ring)
        a = np.radians(90 + 360 * 300e3 / 230e6)
        tip = Dot(13, fill=FG, glow=24).move_to(ring.center + 270 * np.array([np.cos(a), np.sin(a)]))
        big = Title("23:58", size=190, color=ACCENT2).move_to(120, 110, anchor=LEFT)
        line = Body("*Homo sapiens* arrives two minutes before midnight.\nAll of written history fits in the last two seconds.",
                    align="left", size=34).next_to(big, DOWN, 60, align=LEFT)
        self.play(ring.enter("fade"), day.enter("draw", dur=1.6), mid.enter("blur", lag=0.15))
        self.play(tip.enter("pop"), big.enter("blur", by="chars"), line.enter("lines").after(0.4))
        self.play(tip.pulse(1.6, dur=1.0))
