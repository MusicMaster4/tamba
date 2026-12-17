"""Sankey diagram: quantities flowing from sources through stages to uses, as ribbons between slim bars."""
from __future__ import annotations

import math

import skia

from .. import color as C
from ..anim import Anim, Par, From
from ..node import Group, DOWN, LEFT, RIGHT
from ..shapes import Rect, Shape
from ..text import Text
from .line import _fmt_fn


class _Grow(Anim):
    """Uncover the ribbons from the sources towards the sinks: a soft front sweeping left to right."""

    default_ease = "in_out_sine"

    def __init__(self, chart, dur, delay, feather=160.0):
        super().__init__(dur, None, delay)
        self.chart, self.f = chart, feather

    def _prepare(self, scene):
        c = self.chart
        self.L = (c._x1 - c._x0) + 2 * self.f
        k = 1.0 - self.f / self.L
        white = C.alpha(C.WHITE, 1.0)
        self.m = Rect(self.L, c.h * 4, fill=C.gradient(white, white, C.alpha(C.WHITE, 0.0), angle=0, stops=[0, k, 1]))
        c.links.mask = self.m       # in scene coordinates: no parent
        self.update(0.0)

    def update(self, a):
        c = self.chart
        x0, y = c.links.to_world((c._x0, 0.0))
        x1 = c.links.to_world((c._x1, 0.0))[0]
        front = x0 + (x1 + self.f - x0) * a
        self.m.x, self.m.y = front - self.L / 2, y

    def finish(self):
        self.chart.links.mask = None


def _spread(ys, hs, gap, lo, hi):
    """Label centres near ys (y up) with no two boxes of heights hs closer than gap; kept inside lo..hi if possible."""
    order = sorted(range(len(ys)), key=lambda i: ys[i])
    out = [float(v) for v in ys]
    for _ in range(80):
        moved = False
        for a, b in zip(order, order[1:]):
            need = (hs[a] + hs[b]) / 2 + gap - (out[b] - out[a])
            if need > 1e-6:
                out[a] -= need / 2
                out[b] += need / 2
                moved = True
        out[order[0]] = max(out[order[0]], lo + hs[order[0]] / 2 - gap)
        out[order[-1]] = min(out[order[-1]], hi - hs[order[-1]] / 2 + gap)
        if not moved:
            break
    return out


def _label(name, value, size, side, cap, halo):
    """Name + value beside a bar (side = LEFT / RIGHT of it): one line, or name over value when wider than cap,
    shrinking a little if one word is still too long."""
    al = "right" if side is LEFT else "left"
    one = Text("", size=size, anchor=al, tabular=True,
               spans=[(name, {"color": C.to_hex(C.SOFT)}), ("  ", {}), (value, {"bold": True, "color": C.to_hex(C.FG)})])
    s = size
    if one.width > cap:
        while True:
            nm = Text(name, size=s, color=C.SOFT, max_width=max(cap, 40.0), align=al, markup=False)
            if nm.width <= cap or s < size * 0.75:
                break
            s *= 0.92

    def build(ink, val):
        if one.width <= cap:
            return [Text("", size=size, anchor=al, tabular=True, spans=[(name, {"color": C.to_hex(ink)}), ("  ", {}),
                                                                        (value, {"bold": True, "color": C.to_hex(val)})])]
        a = Text(name, size=s, color=ink, max_width=max(cap, 40.0), align=al, markup=False)
        b = Text(value, size=s, color=val, weight=700, tabular=True).next_to(a, DOWN, s * 0.32, align=side * -1)
        return [a, b]
    core = Group(*build(C.SOFT, C.FG))
    if not halo:
        return core
    h = Group(*build(C.BG, C.BG))      # a soft background-coloured shadow keeps inner labels legible over ribbons
    h.set(stroke=C.BG, stroke_width=10.0, blur=5.0, opacity=0.85)
    h._nolint = True
    return Group(h, core)


class Sankey(Group):
    """Sankey([("Coal", "Electricity", 35), ("Electricity", "Homes", 12), ...], width=1400, height=640)

    Each flow: (source, target, value). Nodes are slim bars sized by the flow through them; links are ribbons whose
    colour runs from source to target. Columns follow the longest path (sinks sit in the last column); the order in
    each column is chosen to keep ribbons from crossing. width / height: the whole diagram, labels included.
    Names and values are direct labels beside the bars (outer columns outward): no legend.
    colors: {node: colour} overrides (default: the palette, sources to sinks).  fmt: value format.  labels=False hides them.
    bar: bar width.  gap: vertical space between nodes (default: from height).  opacity: ribbon opacity at rest.
    .names .bars .links (Group) .labels .flows   bar(name) / link(a, b) return the shapes.
    highlight("Coal") keeps everything upstream and downstream of Coal in colour and greys the rest;
    highlight(("Coal", "Electricity")) one link;  reset().  pulse("Coal", "Homes") sends a light along the widest
    route (route(a, b) names it);  pulse("Coal") along every flow leaving Coal (for a sink: every flow arriving).
    Default enter(): sources rise, ribbons travel along the flow, each column rises as they reach it.
    """

    def __init__(self, flows, width=1400.0, height=640.0, colors=None, fmt=None, size=26.0, bar=14.0, gap=None,
                 opacity=0.36, labels=True, **kw):
        super().__init__()
        agg = {}
        for a, b, v in flows:
            if float(v) > 0:
                agg[(str(a), str(b))] = agg.get((str(a), str(b)), 0.0) + float(v)
        flows = [(a, b, v) for (a, b), v in agg.items()]
        if not flows:
            raise ValueError("Sankey needs at least one (source, target, value) flow with a value > 0")
        names = []
        for a, b, _ in flows:
            for n in (a, b):
                if n not in names:
                    names.append(n)
        self.names, self.flows = names, flows
        W, H = float(width), float(height)
        self.w, self.h, self.size, self.ribbon = W, H, size, opacity
        out = {n: [] for n in names}
        inn = {n: [] for n in names}
        for i, (a, b, v) in enumerate(flows):
            out[a].append(i)
            inn[b].append(i)
        self._out, self._in = out, inn
        # columns: longest path from the sources (Kahn order), sinks pushed to the last column
        indeg = {n: len(inn[n]) for n in names}
        todo = [n for n in names if indeg[n] == 0]
        col = {n: 0 for n in names}
        seen = 0
        while todo:
            n = todo.pop(0)
            seen += 1
            for i in out[n]:
                m = flows[i][1]
                col[m] = max(col[m], col[n] + 1)
                indeg[m] -= 1
                if indeg[m] == 0:
                    todo.append(m)
        if seen < len(names):
            raise ValueError("Sankey flows must not form a cycle")
        nc = max(col.values()) + 1
        for n in names:
            if not out[n]:
                col[n] = nc - 1
        self.col = col
        val = {n: max(sum(flows[i][2] for i in inn[n]), sum(flows[i][2] for i in out[n])) for n in names}
        self.values = val
        cols = [[n for n in names if col[n] == c] for c in range(nc)]
        g = gap if gap is not None else max(size * 0.9, min(H * 0.06, 44.0))
        ky = min((H - (len(cc) - 1) * g) / sum(val[n] for n in cc) for cc in cols)
        hgt = {n: max(2.0, val[n] * ky) for n in names}
        y = {}          # top of each node, measured downward from the top of the diagram

        def stack():
            for cc in cols:
                tot = sum(hgt[n] for n in cc) + g * (len(cc) - 1)
                t = (H - tot) / 2
                for n in cc:
                    y[n] = t
                    t += hgt[n] + g

        def mid(n):
            return y[n] + hgt[n] / 2

        def bary(n, links, end):
            ws = [(flows[i][2], mid(flows[i][end])) for i in links]
            s = sum(w for w, _ in ws)
            return sum(w * m for w, m in ws) / s if s else mid(n)

        stack()
        for _ in range(4):          # barycentre sweeps: order each column by where its neighbours sit
            for c in range(1, nc):
                cols[c].sort(key=lambda n: bary(n, inn[n], 0))
                stack()
            for c in range(nc - 2, -1, -1):
                cols[c].sort(key=lambda n: bary(n, out[n], 1))
                stack()

        def settle(cc):
            for k, n in enumerate(cc):
                lo = 0.0 if k == 0 else y[cc[k - 1]] + hgt[cc[k - 1]] + g
                y[n] = max(y[n], lo)
            for k in range(len(cc) - 1, -1, -1):
                n = cc[k]
                hi = H - hgt[n] if k == len(cc) - 1 else y[cc[k + 1]] - g - hgt[n]
                y[n] = min(y[n], hi)
            for k, n in enumerate(cc):
                lo = 0.0 if k == 0 else y[cc[k - 1]] + hgt[cc[k - 1]] + g
                y[n] = max(y[n], lo)

        for it in range(6):         # relax: slide nodes towards their neighbours so ribbons run flatter
            k = 0.5 * (0.8 ** it)
            for rng, links, end in ((range(1, nc), inn, 0), (range(nc - 2, -1, -1), out, 1)):
                for c in rng:
                    for n in cols[c]:
                        if links[n]:
                            y[n] += (bary(n, links[n], end) - mid(n)) * k
                    settle(cols[c])
        self.columns = cols
        # colours along the palette, sources to sinks
        order = [n for cc in cols for n in cc]
        base = C.series(len(order))
        self.colors = {n: base[order.index(n)] for n in names}
        if isinstance(colors, dict):
            self.colors.update({str(k): v for k, v in colors.items()})
        elif colors:
            self.colors.update({n: colors[order.index(n) % len(colors)] for n in names})
        # labels first: the outer ones decide where the outer columns sit, the column gap bounds the inner ones
        f = _fmt_fn(fmt)
        self.fmt = f
        pad = 16.0
        lab_nodes = {}
        outer = W * (0.2 if nc > 2 else 0.3)
        if labels:
            for n in (cols[0] if nc > 1 else []):
                lab_nodes[n] = _label(n, f(val[n]), size, LEFT, outer, False)
            for n in cols[-1]:
                lab_nodes[n] = _label(n, f(val[n]), size, RIGHT, outer, False)
        lw = max((lab_nodes[n].width for n in cols[0]), default=0.0) + pad if labels and nc > 1 else 0.0
        rw = max((lab_nodes[n].width for n in cols[-1]), default=0.0) + pad if labels else 0.0
        x0, x1 = -W / 2 + lw, W / 2 - rw - bar
        if labels and nc > 2:
            cap = (x1 - x0) / (nc - 1) - bar - 2 * pad
            for cc in cols[1:-1]:
                for n in cc:
                    lab_nodes[n] = _label(n, f(val[n]), size, RIGHT, cap, True)
        self.bw = bar
        bx = {n: (x0 + (x1 - x0) * (col[n] / (nc - 1)) if nc > 1 else (x0 + x1) / 2) for n in names}
        self._bx = bx
        top = -H / 2         # skia y of the diagram top (skia y runs downward)
        # link slots: outgoing ordered by target position, incoming by source position
        sy, ty = {}, {}
        for n in names:
            t = y[n]
            for i in sorted(out[n], key=lambda i: mid(flows[i][1])):
                sy[i] = t
                t += flows[i][2] * ky
            t = y[n]
            for i in sorted(inn[n], key=lambda i: mid(flows[i][0])):
                ty[i] = t
                t += flows[i][2] * ky
        self._slots = (sy, ty, ky, top)
        self.links = Group()
        self._link = {}
        self._fills = {}
        for i, (a, b, v) in enumerate(flows):
            th = v * ky
            xa, xb = bx[a] + bar, bx[b]
            ya, yb = top + sy[i], top + ty[i]
            xm = (xa + xb) / 2
            p = skia.Path()
            p.moveTo(xa, ya)
            p.cubicTo(xm, ya, xm, yb, xb, yb)
            p.lineTo(xb, yb + th)
            p.cubicTo(xm, yb + th, xm, ya + th, xa, ya + th)
            p.close()
            fill = C.gradient(self.colors[a], self.colors[b], angle=0)
            sh = Shape(p, fill=fill, fill_opacity=opacity)
            self._fills[i] = fill
            self._link[(a, b)] = sh
            self.links.add(sh)
        self.bars = Group()
        self._bar = {}
        for n in names:
            r = Rect(bar, hgt[n], min(2.0, bar / 4), fill=self.colors[n])
            r.x, r.y = bx[n] + bar / 2, -(top + y[n] + hgt[n] / 2)
            self._bar[n] = r
            self.bars.add(r)
        self.labels = Group()
        self._lab = {}
        if labels:
            for cc in cols:
                left = col[cc[0]] == 0 and nc > 1
                ys = _spread([-(top + mid(n)) for n in cc], [lab_nodes[n].height for n in cc], size * 0.3, -H / 2, H / 2)
                for n, yy in zip(cc, ys):
                    grp = lab_nodes[n]
                    grp.move_to(bx[n] - pad if left else bx[n] + bar + pad, yy, anchor=RIGHT if left else LEFT)
                    self._lab[n] = grp
                    self.labels.add(grp)
        self.routes = Group()
        self.add(self.links, self.routes, self.bars, self.labels)
        self._x0, self._x1 = x0 + bar, x1
        if kw:
            self.set(**kw)

    # ---------------------------------------------------------------- lookup
    def bar(self, name):
        return self._bar[str(name)]

    def link(self, a, b):
        return self._link[(str(a), str(b))]

    def _keyset(self, key):
        """Nodes and links in focus for a node name (all its upstream + downstream) or an (a, b) link."""
        if isinstance(key, (tuple, list)):
            a, b = str(key[0]), str(key[1])
            if (a, b) not in self._link:
                raise KeyError(f"no flow {a} -> {b}; flows: {[(f[0], f[1]) for f in self.flows]}")
            return {a, b}, {(a, b)}
        n = str(key)
        if n not in self._bar:
            raise KeyError(f"unknown node {n!r}; nodes: {self.names}")
        nodes, links = {n}, set()
        for idx, other in ((self._in, 0), (self._out, 1)):      # upstream, then downstream
            todo, seen = [n], {n}
            while todo:
                for i in idx[todo.pop()]:
                    f = self.flows[i]
                    links.add((f[0], f[1]))
                    if f[other] not in seen:
                        seen.add(f[other])
                        todo.append(f[other])
            nodes |= seen
        return nodes, links

    # ---------------------------------------------------------------- focus
    def highlight(self, *keys, dim=0.1, dur=0.7):
        """Keep a node and everything flowing into / out of it in colour, grey the rest.
        highlight("Coal"), highlight("Coal", "Gas"), highlight(("Coal", "Electricity")) for one link."""
        nodes, links = set(), set()
        for k in keys:
            a, b = self._keyset(k)
            nodes |= a
            links |= b
        grey = C.gradient(C.LINE, C.LINE, angle=0)
        lit = min(0.62, self.ribbon * (1.3 if len(links) > 2 else 1.7))   # one lit ribbon may glow more than many
        an = []
        for i, f in enumerate(self.flows):
            sh = self._link[(f[0], f[1])]
            on = (f[0], f[1]) in links
            an.append(sh.to(fill=self._fills[i] if on else grey, fill_opacity=lit if on else dim, dur=dur,
                            ease="in_out_cubic"))
        for n in self.names:
            on = n in nodes
            an.append(self._bar[n].to(fill=self.colors[n] if on else C.LINE, dur=dur))
            if n in self._lab:
                an.append(self._lab[n].to(opacity=1.0 if on else 0.3, dur=dur))
        p = Par(*an)
        p._desc = "sankey.highlight(" + ", ".join(str(k) for k in keys) + ")"
        return p

    def reset(self, dur=0.7):
        """Every node and ribbon back in colour."""
        an = [self._link[(f[0], f[1])].to(fill=self._fills[i], fill_opacity=self.ribbon, dur=dur)
              for i, f in enumerate(self.flows)]
        an += [self._bar[n].to(fill=self.colors[n], dur=dur) for n in self.names]
        an += [g.to(opacity=1.0, dur=dur) for g in self._lab.values()]
        p = Par(*an)
        p._desc = "sankey.reset()"
        return p

    unhighlight = reset

    # ---------------------------------------------------------------- pulse
    def route(self, a, b):
        """Node names from a to b along the flows, preferring the widest path."""
        a, b = str(a), str(b)
        best = [None, -1.0]

        def walk(n, path, w):
            if n == b:
                if w > best[1]:
                    best[0], best[1] = list(path), w
                return
            for i in self._out[n]:
                m = self.flows[i][1]
                walk(m, path + [m], min(w, self.flows[i][2]))
        walk(a, [a], float("inf"))
        if best[0] is None:
            raise ValueError(f"no route from {a!r} to {b!r} along the flows")
        return best[0]

    def pulse(self, a, b=None, color=None, dur=None, width=5.0, glow=6.0):
        """A light runs along the flow from a to b (b omitted: along every flow leaving a)."""
        from ..diagram import Send
        if b is None:
            a = str(a)
            if not self._out[a]:        # a sink: light arrives along every flow into it
                return Par(*[self.pulse(self.flows[i][0], a, color, dur, width, glow) for i in self._in[a]])
            return Par(*[self.pulse(a, self.flows[i][1], color, dur, width, glow) for i in self._out[a]])
        keys = self.route(a, b)
        sy, ty, ky, top = self._slots
        p = skia.Path()
        for k, (u, v) in enumerate(zip(keys, keys[1:])):
            i = next(i for i in self._out[u] if self.flows[i][1] == v)
            th = self.flows[i][2] * ky
            xa, xb = self._bx[u] + self.bw, self._bx[v]
            ya, yb = top + sy[i] + th / 2, top + ty[i] + th / 2
            xm = (xa + xb) / 2
            if k == 0:
                p.moveTo(xa, ya)
            else:
                p.cubicTo(last[0] + self.bw * 0.6, last[1], xa - self.bw * 0.6, ya, xa, ya)
            p.cubicTo(xm, ya, xm, yb, xb, yb)
            last = (xb, yb)
        track = Shape(p, stroke=C.FG, stroke_opacity=0.0, stroke_width=1.0)
        self.routes.add(track)
        L = track.length()
        s = Send(track, color or C.mix(C.FG, self.colors[str(b)], 0.25), dur=dur or max(0.8, min(2.6, 0.4 + L / 700)),
                 width=width, glow=glow, tail=max(80.0, min(260.0, L * 0.3)))
        s._desc = f"sankey.pulse({a} -> {b})"
        return s

    # ---------------------------------------------------------------- enter
    def _enter(self, dur=None, lag=None, ease=None):
        d = dur or 2.4
        nc = len(self.columns)
        an = []
        span = max(self._x1 - self._x0, 1.0)
        for n in self.names:
            u = max(0.0, min(1.0, (self._bx[n] - self._x0) / span))
            t = 0.0 if self.col[n] == 0 else 0.3 + d * math.acos(1 - 2 * u) / math.pi - 0.15
            an.append(From(self._bar[n], reveal=(0, 0.5, 1, 0.5), dur=0.55, delay=t, ease="out_cubic"))
            if n in self._lab:
                sx = -1 if self.col[n] == 0 and nc > 1 else 1
                an.append(From(self._lab[n], opacity=0, dx=-12 * sx, dur=0.5, delay=t + 0.2))
        an.append(_Grow(self, d, 0.3))
        p = Par(*an)
        p._adds = (self,)
        return p
