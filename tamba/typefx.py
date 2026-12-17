"""Title-designer type animations: an odometer number, words swapped in place, text typed with a caret."""
from __future__ import annotations

import math
import random
import zlib
from difflib import SequenceMatcher

import skia

from . import color as C
from .anim import Anim, Par, Tween, From
from .node import Group, UP
from .text import Glyph, get_face, compact, ALIASES, DEFAULT


# ------------------------------------------------------------------ Roll
class _Col(Group):
    """One masked digit window; its bounds are the window, whatever rolls through it."""

    def _local_bounds(self):
        return skia.Rect.MakeLTRB(self.clip.left(), self._h0, self.clip.right(), -self._h0)


class Roll(Group):
    """Odometer number: n = Roll(0, "{:,.0f}", size=220); play(n.to(value=48200, dur=2.4)).

    Each digit turns in its own masked window: up while the value grows, down while it falls; new leading digits
    roll in from blank, commas / units stay put and the number glides so its `align` side stays put.
    Figures are tabular. Each column takes the short way to its new digit (one full turn when it must turn over
    but lands on the same digit), so 1999 -> 2000 rolls every column by one, like a real counter, and a big jump
    stays calm instead of spinning like a slot machine. Setting .value jumps; enter() rolls up from 0.
    fmt: a format string, "compact" or a function.  size color weight font italic align tracking as in Text.
    """

    _props = Group._props + ("value",)

    def __init__(self, value=0.0, fmt="{:,.0f}", size=160.0, color=None, weight=600, font=None, italic=False,
                 align="center", tracking=None, **kw):
        super().__init__()
        self.fmt, self.size, self.align = fmt, float(size), align
        self._color = color if color is not None else C.FG
        self._face = f = get_face(font, weight, italic, size)
        self._k = size / f.upem
        self._cap = f.cap * self._k
        inter = ALIASES.get((font or DEFAULT["font"]).lower(), font) == "Inter"
        auto = (-0.022 if size >= 60 else -0.012 if size >= 34 else 0.0) if inter else 0.0    # as Text does
        self._trk = (tracking if tracking is not None else auto) * size
        self._g, self._slots = {}, {}
        self._value = float(value)
        self._show(self._plan(self._format(value), self._format(value)), 1.0)
        if kw:
            self.set(**kw)

    # ------------------------------------------------------------ text -> slots
    def _format(self, v):
        if callable(self.fmt):
            return str(self.fmt(v))
        return compact(v) if self.fmt == "compact" else self.fmt.format(v)

    def _glyph(self, ch):
        g = self._g.get(ch)
        if g is None:
            f, k = self._face, self._k
            gid, _, adv, xo, yo = f.shape(ch, {"tnum": True})[0]
            fix = f.tnum() if ch.isdigit() else None
            if fix:
                xo, adv = xo + (fix - adv) / 2, fix
            g = self._g[ch] = (f.glyph(gid, self.size, adv * k, self._cap, xo * k, yo * k), adv * k)
        return g

    def _layout(self, s):
        """{key: (char, x of its centre from the right edge)}, width.  Digits are keyed by place (digits to
        their right), other marks by (char, digits to their right); marks before the first digit by position."""
        advs = [self._glyph(ch)[1] + self._trk for ch in s]
        w = sum(advs) - (self._trk if s else 0.0)
        out, x, right = {}, 0.0, sum(ch.isdigit() for ch in s)
        seen = False
        for i, (ch, a) in enumerate(zip(s, advs)):
            if ch.isdigit():
                right -= 1
                seen = True
                key = ("d", right)
            else:
                key = (ch, right) if seen else ("pre", ch, i)
            out[key] = (ch, x + (a - self._trk) / 2 - w)
            x += a
        return out, w

    def _plan(self, s0, s1):
        (S, ws), (E, we) = self._layout(s0), self._layout(s1)
        n0 = int("".join(c for c in s0 if c.isdigit()) or 0)
        n1 = int("".join(c for c in s1 if c.isdigit()) or 0)
        cols = {}
        for key in set(S) | set(E):
            if key[0] != "d":
                continue
            k = key[1]
            a = int(S[key][0]) if key in S else 0
            b = int(E[key][0]) if key in E else 0
            true = n1 // 10 ** k - n0 // 10 ** k
            r = (b - a) % 10 if true >= 0 else -((a - b) % 10)
            d = r or (10 if true > 0 else -10) * (abs(true) >= 10 or (key in S) != (key in E))
            cols[k] = (a, d, key not in S, key not in E)
        return S, E, ws, we, cols

    # ------------------------------------------------------------ drawing a moment
    def _slot(self, key, ch):
        n = self._slots.get(key)
        if n is None:
            if key[0] == "d":
                adv = self._glyph("0")[1]
                n = _Col()
                h = self._cap * 0.64
                n.clip, n._h0 = skia.Rect.MakeLTRB(-adv / 2 - 6, -h, adv / 2 + 6, h), -h
                p0 = self._glyph("0")[0]
                n.add(Glyph(p0, adv, self._cap, self._color), Glyph(p0, adv, self._cap, self._color))
            else:
                p, adv = self._glyph(ch)
                n = Glyph(p, adv, self._cap, self._color, ch)
            self._slots[key] = n
            self.add(n)
        return n

    def _show(self, plan, a):
        S, E, ws, we, cols = plan
        w = ws + (we - ws) * a
        off = {"left": w, "right": 0.0}.get(self.align, w / 2)
        P = self._cap * 1.2                              # one digit step: the old digit is fully out of the window
        live = set()
        for key in set(S) | set(E):
            n = self._slot(key, (S.get(key) or E[key])[0])
            live.add(id(n))
            x0, x1 = (S.get(key) or E[key])[1], (E.get(key) or S[key])[1]
            n.x, n.visible = x0 + (x1 - x0) * a + off, True
            if key[0] != "d":
                n.opacity = 1.0 if key in S and key in E else _smooth(a) if key in E else 1.0 - _smooth(a)
                continue
            s, d, new, gone = cols[key[1]]
            q = s + d * a
            i = math.floor(q + 1e-9)
            f = q - i
            for g, idx, y in ((n.children[0], i, f * P), (n.children[1], i + 1, (f - 1) * P)):
                blank = (new and idx == s) or (gone and idx == s + d) or (g is n.children[1] and f < 1e-6)
                g.visible = not blank
                if not blank:
                    p = self._glyph(str(idx % 10))[0]
                    if g.path is not p:
                        g.path = p
                    g.y = y
                    g.opacity = 1.0 - 0.35 * min(1.0, abs(y) / P)
        for n in self.children:
            if id(n) not in live:
                n.visible = False

    def _after_copy(self, src):
        self.children, self._slots = [], {}
        self.value = self._value

    # ------------------------------------------------------------ value
    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, v):
        self._value = float(v)
        s = self._format(v)
        self._show(self._plan(s, s), 1.0)

    @property
    def color(self):
        return self._color

    @color.setter
    def color(self, c):
        self._color = c
        for g in self.leaves():
            if isinstance(g, Glyph):
                g.fill = c

    def to(self, dur=None, ease=None, delay=0.0, **props):
        """Tween: .to(value=1200) rolls the digits (dur 1.6 s); any other property tweens as usual."""
        if "value" not in props:
            return super().to(dur=dur or 0.6, ease=ease, delay=delay, **props)
        dur = dur or 1.6
        a = _RollTo(self, props.pop("value"), dur=dur, ease=ease, delay=delay)
        return Par(a, Tween(self, props, dur=dur, ease=ease, delay=delay)) if props else a

    def _enter(self, dur=None, lag=None, ease=None):
        return Par(From(self, opacity=0, dur=0.35), _RollTo(self, self._value, dur=dur or 1.6, ease=ease, start=0.0))


def _smooth(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


class _RollTo(Anim):
    default_ease = "in_out_cubic"

    def __init__(self, roll, value, dur=1.6, ease=None, delay=0.0, start=None):
        super().__init__(dur, ease, delay)
        self.node, self.end, self.start = roll, float(value), start
        self._desc = f"Roll.to(value={value:g})"

    def nodes(self):
        return [self.node]

    def _prepare(self, scene):
        if self.start is not None:                  # enter(): show where it starts while it waits
            self.node.value = self.start

    def begin(self):
        r = self.node
        s0 = r._format(r._value if self.start is None else self.start)
        self.plan = r._plan(s0, r._format(self.end))

    def update(self, a):
        self.node._show(self.plan, a)

    def finish(self):
        self.node.value = self.end


# ------------------------------------------------------------------ swap
def swap(old, new, by="words", direction=UP, dur=0.9, lag=0.06, ease=None, delay=0.0):
    """Replace text in place: the old words slide out behind an invisible edge, the new ones slide in after them.

        self.play(swap(title, "Design for **clarity**"))   # a string: same style; `title` becomes the new text
        self.play(swap(a, b))                             # two Text nodes: a leaves, b (placed by you) arrives
    by="words": only the words that change go out / come in; the words that stay glide to their new place.
    by=None: the whole text swaps.  direction=UP: out through the top, in from below (DOWN, LEFT, RIGHT).
    A string is set where the old text's align (or anchor) side was, so left-aligned text keeps its left edge.
    """
    return _Swap(old, new, by, direction, dur, lag, ease, delay)


class _Swap(Anim):
    def __init__(self, old, new, by, direction, dur, lag, ease, delay):
        super().__init__(dur, None, delay)
        self.old, self.by, self.dir, self.lag, self.ez = old, by, (float(direction[0]), float(direction[1])), lag, ease
        self.inplace = isinstance(new, str)
        self.new = new
        self.par = None
        self._desc = f"swap({old!r} -> {new if self.inplace else new!r})"

    def nodes(self):
        return [self.old] if self.inplace else [self.new]

    def _prepare(self, scene):
        self.scene = scene
        if not self.inplace:
            self.new.visible = False

    def _build(self):
        old, D = self.old, self.dur
        if self.inplace:
            text = self.new
            new = self.new = old.copy()
            new.text = text
            new.__dict__["lint"] = False                      # a stand-in that lives for one swap only
            side = old.anchor if old.anchor != "center" else old.align
            d = {"left": (-1, 0), "right": (1, 0)}.get(side, (0, 0))
            new.move_to(old.bbox.anchor(d), anchor=d)
            (old.parent or self.scene.root).add(new)
        new = self.new
        new.visible = True
        if self.by is None:
            gone, come, keep = [old], [new], []
        else:
            a, b = old.plain.split(), new.plain.split()
            gone, come, keep = [], [], []
            for op, i0, i1, j0, j1 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
                if op == "equal":
                    keep += list(zip(old.words[i0:i1], new.words[j0:j1]))
                else:
                    gone += old.words[i0:i1]
                    come += new.words[j0:j1]
        lo = min(self.lag, 0.15 * D / max(1, len(gone) - 1, len(come) - 1))
        size = old.size
        an = [_Slide(w, self.dir, False, size, dur=0.5 * D, ease=self.ez or "in_cubic", delay=i * lo)
              for i, w in enumerate(gone)]
        d_in = 0.68 * D - lo * max(0, len(come) - 1)
        an += [_Slide(w, self.dir, True, size, dur=d_in, ease=self.ez or "out_cubic", delay=0.32 * D + j * lo)
               for j, w in enumerate(come)]
        self.keep = [(w, w.x, w.y) for w, _ in keep]
        for w, nw in keep:
            nw.visible = False
            inv = skia.Matrix()
            w.parent._world().invert(inv)
            o = nw._world().mapXY(0, 0)
            p = inv.mapXY(o.x(), o.y())
            if abs(p.x() - w.x) + abs(p.y() + w.y) > 0.01:
                an.append(Tween(w, {"x": p.x(), "y": -p.y()}, dur=0.8 * D, ease=self.ez or "in_out_cubic",
                                delay=0.1 * D))
        self.par = Par(*an)
        for x in self.par.anims:
            x._prepare(self.scene)

    def _tick(self, t):
        if self._done or t - self.delay < -1e-9:
            return
        if self.par is None:
            self._build()
        self.par._tick(t - self.delay)
        if t - self.delay >= self.dur - 1e-9:
            self.par._tick(1e9)
            self._done = True
            self._finish()

    def _finish(self):
        old, new = self.old, self.new
        if self.inplace:
            old.text = new.text
            old.x, old.y = new.x, new.y
            old.visible = True
            new.remove_self()
            return
        old.visible = False
        for w, x, y in self.keep:
            w.x, w.y = x, y
        for w in old.words if self.by is not None else []:
            w.visible = True
        for w in new.words:
            w.visible = True
        new.visible = True


class _Slide(Anim):
    """A word's glyphs slide through a window fixed on the word (tall enough for ascenders and descenders)."""

    def __init__(self, node, direction, inward, size, dur, ease, delay):
        super().__init__(dur, ease, delay)
        self.node, self.d, self.inward, self.size = node, direction, inward, size

    def _prepare(self, scene):
        n, s = self.node, self.size
        b = n._local_bounds()
        self.clip0 = n.clip
        n.clip = skia.Rect.MakeLTRB(b.left() - s * 0.2, b.top() - s * 0.14, b.right() + s * 0.2, b.bottom() + s * 0.27)
        self.kids = [(c, c.x, c.y) for c in n.children]
        self.travel = (n.clip.width() * self.d[0], n.clip.height() * self.d[1])
        n.visible = True
        if self.inward:
            self.update(0.0)

    def update(self, a):
        k = a - 1.0 if self.inward else a
        for c, x, y in self.kids:
            c.x, c.y = x + self.travel[0] * k, y + self.travel[1] * k

    def finish(self):
        n = self.node
        for c, x, y in self.kids:
            c.x, c.y = x, y
        n.clip = self.clip0
        if not self.inward:
            n.visible = False


# ------------------------------------------------------------------ typewrite
def typewrite(text, cps=14, caret=True, color=None, hold=0.5, linger=1.0, seed=0, delay=0.0):
    """Type a Text out with a caret, at about `cps` characters a second in a slightly irregular, human rhythm.

        self.play(typewrite(Text("Make it simple.", size=72, align="left")))
    The rhythm is seeded (seed=, plus the text itself): the same take in every render and every worker. Spaces
    and punctuation hold a little longer (a full stop longest). The caret blinks for `hold` s before the first
    key, stays solid while typing, blinks for `linger` s after the last and leaves on a blink. caret=False: no caret;
    color= the caret's colour (default: the text's).  For the instant reveal without rhythm: enter("typewriter").
    """
    return _Typewrite(text, cps, caret, color, hold, linger, seed, delay)


class _Typewrite(Anim):
    default_ease = "linear"
    BLINK = 1.06

    def __init__(self, text, cps, caret, color, hold, linger, seed, delay):
        self.text, self.caret_on, self.col, self.hold, self.linger = text, caret, color, float(hold), float(linger)
        gl = sorted(text.chars, key=lambda g: g.ci)
        rnd = random.Random(zlib.crc32(text.plain.encode()) ^ int(seed))
        base, t, times, prev = 1.0 / cps, self.hold, [], None
        for g in gl:
            if prev is not None:
                gap = base * min(2.2, max(0.45, math.exp(rnd.gauss(0.0, 0.32))))
                between = text.plain[prev.ci + 1:g.ci]
                if "\n" in between:
                    gap += base * 2.5
                elif between:
                    gap += base * 0.5 * rnd.random()
                if prev.char in ".!?…":
                    gap += base * (3.0 + rnd.random())
                elif prev.char in ",;:—–":
                    gap += base * (1.4 + rnd.random() * 0.6)
                t += gap
            times.append(t)
            prev = g
        self.gl, self.times = gl, times
        super().__init__(t + (self.linger if caret else 0.0), None, delay)
        self._desc = f"typewrite({text!r})"

    def nodes(self):
        return [self.text]

    def _prepare(self, scene):
        t = self.text
        t.visible = True
        self.op = [g.opacity for g in self.gl]
        for g in self.gl:
            g.opacity = 0.0
        self.caret = None
        if self.caret_on and self.gl:
            from .shapes import Rect
            col = self.col if self.col is not None else t.color if not isinstance(t.color, C.Gradient) else C.FG
            w = max(2.0, t.size * 0.055)
            self.caret = Rect(w, t._cap * 1.38, r=w / 2, fill=col, opacity=0.0)
            t.add(self.caret)
            self._place(-1)

    def _place(self, i):
        g = self.gl[max(i, 0)]
        w, ln = g.parent, g.parent.parent
        gap = self.text.size * 0.045
        x = ln.x + w.x + g.x + (g._box.right() + gap if i >= 0 else g._box.left() - gap)
        self.caret.x, self.caret.y = x, ln.y + w.y + g.y - self.text._cap * 0.06

    def update(self, a):
        t = a * self.dur
        n = sum(1 for x in self.times if x <= t + 1e-9)
        for g, o, x in zip(self.gl, self.op, self.times):
            v = o if x <= t + 1e-9 else 0.0
            if g.opacity != v:
                g.opacity = v
        c = self.caret
        if c is None:
            return
        self._place(n - 1)
        last = self.times[-1] if self.times else 0.0
        if t < self.hold:
            c.opacity = _blink(t)
        elif t <= last + 1e-9:
            c.opacity = 1.0
        else:
            k = t - last
            c.opacity = _blink(k) * (1.0 - _smooth((k - self.linger + 0.35) / 0.06))     # leaves on a blink

    def finish(self):
        for g, o in zip(self.gl, self.op):
            g.opacity = o
        if self.caret is not None:
            self.caret.remove_self()


def _blink(t, period=_Typewrite.BLINK):
    """Caret blink: on for a little over half the period, soft 60 ms edges."""
    u = (t % period) / period
    return 1.0 - _smooth((u - 0.55) / 0.06) + _smooth((u - 0.94) / 0.06)
