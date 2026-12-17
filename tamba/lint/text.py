"""Text that leaves the frame, hugs its edge, or sits on top of other text."""
from __future__ import annotations

from . import Issue, Probe, Track, label


class TextOffFrame(Probe):
    """Text cut by the frame edge ("!"), or sitting within 22px of it ("~")."""
    name = "text-off-frame"
    order = 10

    def begin(self, ctx):
        self.off, self.tight = Track(), Track()

    def sample(self, ctx):
        for it in ctx.texts():
            r = it.rect
            if ctx.outside(r):
                continue                # fully outside: probably waiting off-screen on purpose
            ex, side = ctx.inside(r)
            if ex > 3:
                self.off.hit((id(it.node), label(it.node), side), ctx.t, ex, r)
            elif ex > -22:
                self.tight.hit((id(it.node), label(it.node)), ctx.t, ex, r)

    def end(self, ctx):
        out = [Issue("!", f"{lab} runs off the {side} edge by {px:.0f}px", s, e, [r])
               for (_, lab, side), s, e, px, r in self.off.spans(ctx.step, ctx.min_dur)]
        out += [Issue("~", f"{lab} sits within 22px of the frame edge", s, e, [r])
                for (_, lab), s, e, _, r in self.tight.spans(ctx.step, max(ctx.min_dur, 1.5))]
        return out


class TextOverlap(Probe):
    """Two pieces of text drawn on top of each other."""
    name = "text-overlap"
    order = 11

    def begin(self, ctx):
        self.tr = Track()

    def sample(self, ctx):
        items = ctx.texts()
        for a in range(len(items)):
            ra = items[a].rect
            for b in range(a + 1, len(items)):
                rb = items[b].rect
                ix = min(ra.right(), rb.right()) - max(ra.left(), rb.left())
                iy = min(ra.bottom(), rb.bottom()) - max(ra.top(), rb.top())
                if ix > 4 and iy > 4 and ix * iy > 0.04 * min(ra.width() * ra.height(), rb.width() * rb.height()):
                    na, nb = items[a].node, items[b].node
                    self.tr.hit((id(na), id(nb), label(na), label(nb)), ctx.t, ix * iy,
                                (max(ra.left(), rb.left()), max(ra.top(), rb.top()),
                                 min(ra.right(), rb.right()), min(ra.bottom(), rb.bottom())))

    def end(self, ctx):
        return [Issue("!", f"{la} overlaps {lb}", s, e, [r])
                for (_, _, la, lb), s, e, _, r in self.tr.spans(ctx.step, ctx.min_dur)]
