"""A forward pass through a small neural network: light travels the edges, neurons fire, a decision lands."""
from tamba import *


class NeuralNetwork(Scene):
    duration = 15
    palette = "aurora"

    def build(self):
        rng = self.rng
        sizes, xs = [5, 7, 7, 3], [-560, -190, 180, 550]
        cols = palette(4)
        layers = []
        for n, x in zip(sizes, xs):
            col = Group(*[Circle(24, fill=BG, stroke=DIM, stroke_width=2) for _ in range(n)])
            layers.append(col.arrange(DOWN, 46).move_to(x - 120, 60))
        edges = [{(i, j): Line(a.center, b.center, stroke=LINE, stroke_width=1.2, opacity=0.6)
                  for i, a in enumerate(la) for j, b in enumerate(lb)} for la, lb in zip(layers, layers[1:])]
        wires = Group(*[ln for e in edges for ln in e.values()])
        wires.z = -1

        self.play(*[l.enter("pop", lag=0.05, order="center") for l in layers], lag=0.12)
        self.play(wires.enter("draw", dur=0.6, lag=0.004),
                  self.caption("A network turns numbers into a decision, one layer at a time."))

        acts = [rng.uniform(0.3, 1.0, n) for n in sizes]
        acts[3] = np.array([0.92, 0.06, 0.02])

        def fire(l):
            return [n.to(fill=mix(BG, cols[l], 0.15 + 0.85 * a), stroke=cols[l], glow=12 * a, dur=0.45)
                    for n, a in zip(layers[l], acts[l])]

        self.play(*fire(0), lag=0.06)
        for l in range(3):
            anims = []
            for (i, j), ln in edges[l].items():
                if acts[l][i] * acts[l + 1][j] < 0.3:
                    continue
                d = float(rng.uniform(0, 0.35))
                p = Dot(4, fill=FG, glow=12)
                anims += [Seq(From(p, opacity=0, dur=0.05), MoveAlong(p, ln, dur=0.75, ease="in_out_sine"),
                              Out(p, dur=0.12)).after(d),
                          Seq(ln.to(stroke=cols[l + 1], opacity=1.0, stroke_width=2.0, dur=0.3),
                              ln.to(stroke=LINE, opacity=0.6, stroke_width=1.2, dur=0.7)).after(d)]
            self.play(*anims, Par(*fire(l + 1), lag=0.05).after(0.75))

        # read-out: class probabilities beside the output neurons
        out = Group()
        for node, name, p in zip(layers[3], ("cat", "dog", "fox"), acts[3]):
            pct = Counter(0, "{:.0f}%", size=42, weight=600, anchor="left")
            row = Group(pct, Caption(name, size=34, anchor="left").next_to(pct, RIGHT, 110, align=DOWN))
            row.move_to(node.right + RIGHT * 50, anchor=LEFT)
            row.p = float(p)
            out.add(row)
        self.play(out.enter("from_left", lag=0.1), *[r[0].to(value=r.p * 100, dur=1.4, ease="out_cubic") for r in out])
        ring = Circle(38, fill=None, stroke=FG, stroke_width=2.5).move_to(layers[3][0])
        self.play(ring.enter("draw", dur=0.6), self.dim(out[1], out[2], layers[3][1], layers[3][2]),
                  self.caption("Here, it is [92% sure](accent2) the picture shows a cat."))
        self.play(ring.pulse(1.3, dur=0.9))
