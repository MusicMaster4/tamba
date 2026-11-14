"""Component gallery: three short scenes that exercise the building blocks the main examples do not."""
from tamba import *


class Charts(Scene):
    duration = 8
    palette = "glacier"

    def build(self):
        line = LineChart({"2023": [3, 4, 6, 5, 8, 11, 12, 15], "2024": [4, 6, 7, 9, 13, 14, 19, 23]},
                         x=["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug"], width=760, height=380)
        line.move_to(-470, 200)
        bars = BarChart({"Mon": 12, "Tue": 30, "Wed": 22, "Thu": 17, "Fri": 26}, width=640, height=360).move_to(480, 210)
        table = Table([["Planet", "Moons", "Day (h)"], ["Earth", 1, 24.0], ["Mars", 2, 24.6], ["Jupiter", 95, 9.9]],
                      size=28).move_to(-480, -270)
        ring = ProgressRing(0.72, r=105, width=14).move_to(180, -260)
        stat = Stat("Monthly readers", 48200, "{:,.0f}", delta="+12.4%", size=84).move_to(420, -250, anchor=LEFT)
        self.play(line.enter(), bars.enter(), table.enter(), ring.enter(), stat.enter(), lag=0.25)
        self.play(bars.highlight("Tue", color=ACCENT2), table.highlight_row(3), ring.to(value=0.9, dur=1.2))
        self.wait(1)


class Diagram(Scene):
    duration = 8
    palette = "meadow"

    def build(self):
        a = Box("Browser", icon="monitor", sub="client")
        b = Box("API", icon="server", sub="FastAPI")
        c = Box("Postgres", icon="database", sub="storage")
        d = Box("Cache", icon="zap", sub="Redis")
        row = Group(a, b, c).arrange(RIGHT, 210).move_to(0, 170)
        d.next_to(b, DOWN, 170)
        arrows = [connect(a, b), connect(b, c), connect(b, d, both=True)]
        code = Code("@app.get('/users/{id}')\ndef user(id: int):\n    return cache.get(id) or db.load(id)", size=26)
        code.next_to(d, RIGHT, 110)
        note = callout(c, "source of truth", UR, color=ACCENT2)
        brace = Brace(a.corner(DL) + DOWN * 20, a.corner(DR) + DOWN * 20, depth=-22)
        lab = Caption("your users").next_to(brace, DOWN, 14)
        self.play(row.enter("pop", lag=0.12), d.enter("pop", delay=0.4))
        self.play(*[x.enter("draw") for x in arrows], lag=0.15)
        self.play(code.enter(), note.enter("fade"), brace.enter("draw"), lab.enter("fade"))
        self.play(code.highlight_lines(3), outline(b, color=ACCENT2).enter("draw"))
        self.wait(1)


class Shapes(Scene):
    duration = 8
    palette = "dusk"

    def build(self):
        cols = palette(6)
        shapes = Group(Circle(70, fill=cols[0]), Rect(150, 130, 22, fill=gradient(cols[1], cols[2], angle=45)),
                       Star(5, 80, fill=cols[3]), RegularPolygon(6, 76, fill=None, stroke=cols[4], stroke_width=5),
                       Sector(82, 20, 300, inner=44, fill=cols[5]), Icon("rocket", 130, color=cols[2]),
                       Arrow((-80, -40), (80, 40), bend=0.35, stroke=cols[1], stroke_width=6))
        shapes.arrange(RIGHT, 70).move_to(0, 250)
        eq = Math("a^2", "+", "b^2", "=", "c^2", size=110).move_to(-420, -60)
        tri = Polygon([(0, 0), (260, 0), (260, 190)], fill=alpha(ACCENT, 0.15), stroke=ACCENT, stroke_width=4)
        tri.move_to(360, -60)
        legend = Legend([("fills", cols[0]), ("gradients", cols[2]), ("strokes", cols[4])], direction=RIGHT)
        legend.move_to(0, -330)
        self.play(shapes.enter("pop", lag=0.08), eq.enter("write"), tri.enter("draw"), legend.enter("fade"))
        self.play(eq.part("c^2").to(fill=ACCENT2), shapes[2].animate(0.8).rotate(144), shapes[0].pulse())
        self.play(morph(shapes[0], Star(6, 80, fill=cols[0]).move_to(shapes[0])), strike(legend[1]).enter("draw"))
        self.wait(1)
