"""Scene scaffolds for `python -m tamba new NAME --template T`."""
from __future__ import annotations

import os
import re

_HEAD = "from tamba import *\n\n\n"

TEMPLATES = {
    "story": ("three stories joined into one video (least code): render with --join", '''class Opening(NumberStory):
    duration = 7
    palette = "ember"
    value, fmt, label = 1234, "{{:,.0f}}", "what this number is"
    intro = "One line that sets up the video."


class Breakdown(PieStory):
    duration = 12
    palette = "ember"
    intro = "What the whole is made of."
    data = {{"A": 40, "B": 30, "C": 20, "D": 10}}
    beats = [("A", "[A](accent2) is the largest part."), ("D", "[D](accent2) is the smallest.")]


class {cls}(QuoteStory):
    duration = 8
    palette = "paper"
    text = "A closing thought worth remembering."
    highlight = "worth remembering"
'''),
    "blank": ("empty 15s scene with one narration line", '''class {cls}(Scene):
    duration = 15
    palette = "aurora"

    def build(self):
        dot = Circle(120, fill=ACCENT)
        self.play(dot.enter("pop"), self.caption("One line of narration."))
        self.wait(1)
'''),
    "bars": ("bar chart with one bar singled out", '''class {cls}(Scene):
    duration = 15
    palette = "glacier"

    def build(self):
        chart = BarChart({{"A": 12, "B": 30, "C": 22, "D": 17}}, width=1200, height=560).move_to(0, 60)
        self.play(chart.enter(), self.caption("What the chart shows."))
        self.wait(1)
        self.play(chart.highlight("B", color=ACCENT2), self.caption("[B](accent2) is the one to notice."))
        self.wait(2)
'''),
    "pie": ("ring chart stepping through its slices", '''class {cls}(Scene):
    duration = 15
    palette = "ember"

    def build(self):
        pie = PieChart({{"A": 40, "B": 30, "C": 20, "D": 10}}, radius=320, inner=0.8).move_to(0, 50)
        self.play(pie.enter(), self.caption("The whole picture."))
        for name in pie.names[:3]:
            self.play(pie.highlight(name), self.caption(f"About [{{name}}](accent2)."))
            self.wait(1.4)
        self.play(pie.reset(), self.caption())
'''),
    "line": ("line chart over time", '''class {cls}(Scene):
    duration = 15
    palette = "meadow"

    def build(self):
        chart = LineChart({{"Series": [3, 5, 4, 8, 12, 11, 16, 21]}},
                          x=["Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8"], width=1300, height=560)
        chart.move_to(-40, 60)
        self.play(chart.enter(), self.caption("What the line shows."))
        self.wait(2)
'''),
    "timeline": ("timeline of events", '''class {cls}(Scene):
    duration = 15
    palette = "meadow"

    def build(self):
        tl = Timeline([("1969", "First event", "detail"), ("1984", "Second"), ("2007", "Third", "detail"),
                       ("2024", "Fourth")], width=1500).move_to(0, 40)
        self.play(tl.enter(dur=5))
        self.wait(2)
'''),
    "math": ("function plot with a formula and a moving point", '''class {cls}(Scene):
    duration = 15
    palette = "dusk"

    def build(self):
        f = lambda x: np.sin(x)
        ax = Axes(x=(-6, 6, 2), y=(-2, 2, 1), width=1150, height=600).move_to(-250, 50)
        curve = ax.plot(f, stroke=gradient(*palette()))
        eq = Math(r"f(x) = \\sin x", size=64).to_corner(UR, 110)
        self.play(ax.enter(), eq.enter("write"))
        dot = ax.tracker(f, -5, fill=ACCENT2, glow=10)
        self.play(dot.enter("pop"))
        self.play(dot.to(u=5, dur=4))
'''),
    "surface": ("animated 3D wireframe of z = f(x, y, t)", '''class {cls}(Scene):
    duration = 15
    palette = "aurora"

    def build(self):
        f = lambda x, y, t: np.sin(np.hypot(x, y) - t * 2) * np.exp(-np.hypot(x, y) * 0.12)
        surf = Surface(f, x=(-9, 9), y=(-9, 9), size=1500, zscale=2.4, glow=10).move_to(0, -120)
        surf.always(lambda s, t: setattr(s, "yaw", 30 + t * 8))
        surf.reveal_r = 0.0
        self.add(surf)
        self.play(surf.to(reveal_r=1.0, dur=3))
        self.wait(4)
'''),
    "points": ("glowing 3D curve / particle cloud (GPU)", '''class {cls}(Scene):
    duration = 15
    palette = "ember"

    def build(self):
        u = np.linspace(0, 40 * np.pi, 9000)
        knot = np.c_[np.cos(u) * (3 + np.cos(1.5 * u)), np.sin(u) * (3 + np.cos(1.5 * u)), np.sin(1.5 * u) * 2]
        curve = Points(knot, connect=True, size=2, unit=110, glow=5, add=False, draw_end=0.0)
        curve.always(lambda c, t: setattr(c, "yaw", t * 15))
        self.add(curve)
        self.play(curve.to(draw_end=1.0, dur=8, ease="in_out_sine"))
        self.wait(2)
'''),
    "diagram": ("boxes connected by arrows", '''class {cls}(Scene):
    duration = 15

    def build(self):
        boxes = Group(Box("Client", icon="monitor"), Box("API", icon="server"), Box("Database", icon="database"))
        boxes.arrange(RIGHT, 190).move_to(0, 60)
        arrows = [connect(a, b) for a, b in zip(boxes, boxes[1:])]
        self.play(boxes.enter("pop", lag=0.15), self.caption("How a request travels."))
        self.play(*[a.enter("draw") for a in arrows], lag=0.2)
        self.wait(2)
'''),
    "motion": ("wordless shapes: spatial waves, springs, idle loops, emphasis", '''class {cls}(Scene):
    duration = 8
    palette = "dusk"

    def build(self):
        dots = Group(*[Circle(30, fill=c) for c in palette(25)]).grid(5, 60)
        self.play(dots.enter("pop", order="out", lag=0.04))                      # a wave from the middle
        self.play(stagger(*[d.to(dy=40, dur=0.5, ease="spring") for d in dots], lag=0.03, order="left"))
        for d in dots:
            d.float(6, 3)                                                        # always something moving
        self.wait(0.8)
        self.play(dots[12].ripple(), spotlight(dots[12]))
        self.wait(1.2)
        self.play(spotlight(), dots.exit("shrink", order="in", lag=0.02))
'''),
    "sankey": ("flows between stages, narrated (SankeyStory)", '''class {cls}(SankeyStory):
    duration = 14
    palette = "ember"
    intro = "Where it comes from and where it goes."
    flows = [("A", "Mid", 30), ("B", "Mid", 20), ("C", "Out 1", 12), ("Mid", "Out 1", 28), ("Mid", "Out 2", 22)]
    beats = [("Mid", "Most of it passes through [Mid](accent2)."), (("Mid", "Out 2"), "This link is the one to watch.")]
'''),
    "bump": ("a ranking over time, narrated (BumpStory)", '''class {cls}(BumpStory):
    duration = 14
    palette = "dusk"
    intro = "How the ranking changed."
    x = [2019, 2020, 2021, 2022, 2023]
    data = {{"A": [1, 1, 2, 3, 3], "B": [2, 3, 3, 2, 1], "C": [3, 2, 1, 1, 2], "D": [4, 4, 4, 4, 4]}}
    beats = [("B", "[B](accent2) fell, then came back to the top."), (("A", "C"), "A and C traded places.")]
'''),
    "sketch": ("a hand-drawn diagram: sketch(), hatching, hand annotations", '''class {cls}(Scene):
    duration = 10
    palette = "paper"

    def build(self):
        box = Rect(360, 220, fill=None, stroke=SOFT, stroke_width=2.5)
        ring = Circle(110, fill=None, stroke=SOFT, stroke_width=2.5).move_to(520, 0)
        sketch(Group(box, ring).move_to(0, 40), boil=6)                 # drawn by hand, gently boiling
        self.play(box.enter("draw", dur=0.9), ring.enter("draw", dur=0.9, delay=0.3))
        hatch = sketch(Hatch(ring, angle=50, gap=14, color=ACCENT2), boil=6)
        arrow = sketch(hand_arrow(box, ring, bend=0.25, color=ACCENT2), boil=6)
        self.play(arrow.enter("draw", dur=0.7), hatch.enter("draw", dur=1.2))
        loop = sketch(scribble(ring, color=ACCENT2), boil=6)
        self.play(loop.enter("draw", dur=0.8), self.caption("One line of narration."))
        self.wait(2)
'''),
    "type": ("kinetic typography", '''class {cls}(Scene):
    duration = 15
    palette = "paper"

    def build(self):
        a = Title("First big idea.", size=170)
        self.play(a.enter("mask"))
        self.wait(1.2)
        b = Quote("Then a quieter line in serif italic.", max_width=1300)
        self.play(a.exit("chars"), b.enter("blur", by="words"))
        self.wait(2)
'''),
}


def scaffold(name, template="blank"):
    if template not in TEMPLATES:
        return f"Unknown template {template!r}. Options: {', '.join(TEMPLATES)}"
    path = name if name.endswith(".py") else name + ".py"
    if os.path.exists(path):
        return f"{path} already exists — not overwritten"
    stem = os.path.splitext(os.path.basename(path))[0]
    cls = "".join(p.capitalize() for p in re.split(r"[^A-Za-z0-9]+", stem) if p) or "MyScene"
    if cls[0].isdigit():
        cls = "Scene" + cls
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(_HEAD + TEMPLATES[template][1].format(cls=cls))
    return f"OK {path}  (class {cls})  ->  python -m tamba render {path}"
