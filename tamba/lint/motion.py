"""Motion and pacing: dead air, things that pop or jump, robotic or rushed moves, monotony, and the rhythm.

All probes share one Tape (ctx._tape): it hooks Scene._sched to see every animation as it is scheduled, and once
per frame reads the top-level nodes (visible, opacity, x, y) to catch appearances, disappearances and jumps.
Only those rare events pay for a subtree walk.
"""
from __future__ import annotations

import math

from . import Issue, Probe, label
from .. import easing as E
from ..anim import Par, Tween, MethodAnim
from ..motion import _idle_tick
from ..node import Node

STILL = 2.5        # s of total stillness (mid-video) that reads as dead air
JUMP = 200.0       # screen px a visible node may not cover between two frames without an animation
GLITCH = 0.15      # s: a move or entrance shorter than this reads as a glitch
BLINK = 0.5        # s: entered content on screen for less than this in total
BARS = "▁▂▃▄▅▆▇█"


def _tape(ctx):
    tp = ctx.__dict__.get("_tape")
    if tp is None:
        tp = ctx._tape = _Tape(ctx)
    return tp


def _top(n):
    """The top-level node (child of the root, the HUD or a transition layer) holding n, or None."""
    p = n.__dict__.get("parent")
    while p is not None:
        if p.__dict__.get("_is_root"):
            return n
        n, p = p, p.__dict__.get("parent")
    return None


def _refs(a):
    """Nodes an animation holds (its subject, temporary marks, layers ...): read from its attributes."""
    out = []
    for v in a.__dict__.values():
        if isinstance(v, Node):
            out.append(v)
        elif isinstance(v, (list, tuple)) and v:
            for x in v[:300]:
                if isinstance(x, Node):
                    out.append(x)
                elif isinstance(x, tuple) and x and isinstance(x[0], Node):
                    out.append(x[0])
    more = []
    for n in out:
        if type(n).__name__ == "Selection":
            more.extend(n.children)
    return out + more


def _ink(n, top_op, budget):
    """Most opaque ink in a subtree (0 when nothing is drawn yet: hidden, transparent, drawn 0%, empty ...)."""
    budget[0] -= 1
    if budget[0] < 0:
        return 1.0
    d = n.__dict__
    if top_op is None and not d["visible"] or d.get("lint") is False or d.get("_nolint"):
        return 0.0
    a = d["opacity"] if top_op is None else top_op
    if a < 0.05:
        return 0.0
    rv = d.get("reveal")
    if rv is not None and (rv[2] - rv[0] < 0.02 or rv[3] - rv[1] < 0.02):
        return 0.0
    de = d.get("draw_end")
    if de is not None and de <= (d.get("draw_start") or 0.0) + 0.002:
        return 0.0
    if d.get("reveal_r", 1.0) == 0:
        return 0.0
    h = d.get("hist")
    if h is not None and len(h) < 2:
        return 0.0
    kids = d["children"]
    if type(n).__name__ in ("Dynamic", "Custom"):
        return 0.0
    best = 0.0
    b = True if h is not None else n._own_bounds()
    if b is True or b is not None and max(b.width(), b.height()) >= 2 and min(abs(d["sx"]), abs(d["sy"])) > 0.02:
        best = 1.0
    for c in kids:
        if best >= 1.0:
            break
        best = max(best, _ink(c, None, budget))
    return a * best


class _Tape:
    """Shared recorder: the schedule (every animation with its real start / end) and the top-level events."""

    def __init__(self, ctx):
        s = ctx.scene
        self.fps = s.fps
        self.sched, self.flat, self.nflat = [], [], 0
        self.dirty = bytearray()
        self.prev, self.mv = None, {}
        self.i = -1
        self.pops, self.drops, self.jumps = [], [], []
        self.on, self.life = {}, {}
        self._own = (None, None)
        orig = s._sched

        def hook(anims, dur, ease, lag, when):
            out = orig(anims, dur, ease, lag, when)
            for a in out:
                self.sched.append((when, a))
            return out
        s._sched = hook

    # ---------------------------------------------------------------- schedule
    def flatten(self):
        """[(anim, begin, end, scheduled at, is_leaf)] for everything scheduled so far (composites too)."""
        while self.nflat < len(self.sched):
            when, a = self.sched[self.nflat]
            self.nflat += 1
            st = [(a, when, 1.0)]
            while st:
                x, t0, k = st.pop()
                b = t0 + x.delay * k
                kids = x.__dict__.get("anims")
                if kids is not None and isinstance(x, Par):
                    self.flat.append((x, b, b + x.dur * k, when, False))
                    kk = k / (x.rate or 1.0)
                    st.extend((c, b + o * kk, kk) for o, c in zip(x.offsets, kids))
                else:
                    self.flat.append((x, b, b + x.dur * k, when, True))
        return self.flat

    def owned(self, t):
        """ids of the top-level nodes an animation starts, ends or is scheduled on within 3 frames of t."""
        if self._own[0] == t:
            return self._own[1]
        eps = 3.0 / self.fps
        tops, tx = set(), False
        for a, b, e, w, _ in self.flatten():
            if w > t + eps or e < t - 1.0:
                continue
            if abs(b - t) <= eps or abs(e - t) <= eps or abs(w - t) <= eps or (b <= t <= e and _holder(a)):
                if type(a).__name__ == "_Transition":
                    tx = True
                for n in _refs(a):
                    tp = _top(n)
                    if tp is not None:
                        tops.add(id(tp))
                    tops.add(id(n))
        res = (tops, tx)
        self._own = (t, res)
        return res

    # ---------------------------------------------------------------- frames
    def frame(self, ctx):
        if self.i == ctx.i:
            return
        self.i = ctx.i
        self.dirty.append(ctx.dirty)
        if not ctx.dirty and self.prev is not None:
            self.mv = {}
            return
        s = ctx.scene
        cur = {}
        for hud, g in ((False, s.root), (True, s.hud)):
            for n in g.children:
                d = n.__dict__
                if d["visible"]:
                    cur[id(n)] = (n, hud, d["opacity"], d["x"], d["y"])
        prev, self.prev = self.prev, cur
        if prev is None:
            for k, v in cur.items():
                self.on[k] = (ctx.t, v[0])
            return
        t = ctx.t
        busy = s._tx is not None
        ev, last, self.mv = [], self.mv, {}
        for k, v in cur.items():
            p = prev.get(k)
            if p is None:
                self.on[k] = (t, v[0])
                if v[2] >= 0.6:
                    ev.append(("in", v, None))
            elif p[2] < 0.15 <= 0.85 <= v[2]:
                ev.append(("in", v, None))
            elif v[2] < 0.15 <= 0.85 <= p[2]:
                ev.append(("out", v, p[2]))
            elif v[3] != p[3] or v[4] != p[4]:
                dd = self.mv[k] = math.hypot(v[3] - p[3], v[4] - p[4]) * (1.0 if v[1] else s.camera.zoom)
                # a cut: a big step out of (near) rest; fast continuous motion builds up over several frames
                if dd >= JUMP and last.get(k, 0.0) < 0.25 * dd and min(v[2], p[2]) >= 0.6:
                    ev.append(("jump", v, (dd, v[3] - p[3], v[4] - p[4])))
        for k in prev.keys() - cur.keys():
            p = prev[k]
            st = self.on.pop(k, None)
            if st is not None:
                old = self.life.get(k)      # (seconds shown, node: keeps it and its id alive, first shown)
                self.life[k] = (t - st[0] + (old[0] if old else 0.0), st[1], old[2] if old else st[0])
            if p[2] >= 0.6:
                ev.append(("out", p, p[2]))
        if ev and not busy:
            self.events(ctx, ev)

    def events(self, ctx, ev):
        t = ctx.t
        tops, tx = self.owned(t)
        if tx:
            return
        for kind, v, extra in ev:
            n, hud = v[0], v[1]
            if id(n) in tops or n.__dict__.get("lint") is False or type(n).__name__ in ("Dynamic", "Custom"):
                continue
            if kind == "jump" and (self._moved(n, t) or any(f is not _idle_tick for f, _ in n._updaters)):
                continue            # moved by an animation (a fast move, not a cut) or by its own always() code
            if _ink(n, extra if kind == "out" else v[2], [3000]) < 0.6:
                continue
            r = ctx.rect(n, hud)
            if r is None or ctx.outside(r):
                continue
            if kind == "jump":
                k = 1.0 if hud else ctx.scene.camera.zoom
                r0 = r.makeOffset(-extra[1] * k, extra[2] * k)
                if ctx.outside(r0):
                    continue
                self.jumps.append((t, n, extra[0], r0, r))
            else:
                (self.pops if kind == "in" else self.drops).append((t, n, r))

    def _moved(self, n, t):
        """True when an animation of at least 2 frames moves n around t (then it is a fast move, not a cut)."""
        for a, b, e, w, leaf in self.flat:
            if leaf and b - 1e-6 <= t <= e + 2.0 / self.fps and e - b >= 1.5 / self.fps:
                if any(x is n or _top(x) is n for x in _refs(a)):
                    return True
        return False


def _holder(a):
    """Animations that swap what is on screen for their whole length (morphs, rewrites, transitions)."""
    return type(a).__name__ in ("Morph", "Rewrite", "_Transition", "Pen", "Send")


def _moves(a):
    """(travel px, uniform scale change, rotation deg, label) of a begun Tween / MethodAnim, or None."""
    items = a.__dict__.get("items")
    if not items or not a._begun or not isinstance(a, (Tween, MethodAnim)):
        return None
    by = {}
    for it in items:
        if len(it) < 4:
            continue
        o, k, s, e = it[0], it[1], it[2], it[3]
        if k in ("x", "y", "sx", "sy", "rotation", "zoom") and isinstance(s, (int, float)) and isinstance(e, (int, float)):
            by.setdefault(id(o), [o, {}])[1][k] = e - s
    if not by:
        return None
    best = None
    for o, d in by.values():
        cam = type(o).__name__ == "Camera"
        mv = math.hypot(d.get("x", 0.0), d.get("y", 0.0))
        sc = min(abs(d.get("sx", 0.0)), abs(d.get("sy", 0.0))) if not cam else abs(d.get("zoom", 0.0))
        rot = abs(d.get("rotation", 0.0))
        if best is None or (mv, sc, rot) > best[:3]:
            best = (mv, sc, rot, "camera" if cam else label(o))
    return best


def _preset(a):
    """Entrance name from an animation's description ('X'.enter(rise) -> rise), or None when not an entrance."""
    d = a.__dict__.get("_desc") or ""
    i = d.rfind(".enter(")
    if i < 0 or not d.endswith(")"):
        return None
    p = d[i + 7:-1]
    if not p:
        ns = a.nodes()
        n = ns[0] if ns else None
        custom = n is not None and getattr(n, "_enter", None) is not None
        p = type(n).__name__ + ".enter()" if custom else "rise"
    return p


def _entries(tape):
    """Entrances as [(anim, begin, end, preset, subject)]; nested entrances (inside another one) and captions skipped."""
    out, inside = [], []
    for a, b, e, w, leaf in tape.flatten():
        p = _preset(a)
        if p is None:
            continue
        ns = a.nodes()
        n = ns[0] if ns else None
        if n is None or n.__dict__.get("_caption") or any(b >= x[1] - 1e-6 and e <= x[2] + 1e-6 and _within(n, x[4])
                                                          for x in inside):
            continue
        x = (a, b, e, p, n)
        inside.append(x)
        out.append(x)
    return out


def _within(n, m):
    while n is not None:
        if n is m:
            return True
        n = n.__dict__.get("parent")
    return False


class DeadAir(Probe):
    """A stretch in the middle of the video where nothing at all moves."""
    name = "dead-air"
    order = 60
    every_frame = True

    def begin(self, ctx):
        self.tp = _tape(ctx)

    def frame(self, ctx):
        self.tp.frame(ctx)

    def end(self, ctx):
        out, fps, run = [], self.tp.fps, None
        dirty = self.tp.dirty
        for i, d in enumerate(dirty):
            if not d:
                if run is None:
                    run = i
            elif run is not None:
                # still from frame run - 1 (its picture is held) up to frame i - 1
                t0, t1 = max(0, run - 1) / fps, (i - 1) / fps
                if t1 - t0 >= STILL:
                    out.append(Issue("~", f"nothing moves for {t1 - t0:.1f}s: shorten the wait or keep something "
                                          f"alive (.float(), .breathe(), camera.drift())", t0, t1))
                run = None
        return out


class PopIn(Probe):
    """Something with ink appears at (nearly) full opacity from one frame to the next, with no entrance."""
    name = "pop-in"
    order = 61
    every_frame = True
    what, fix = "pops in at full opacity", "give it an entrance (.enter(\"fade\")) instead of add()"

    def begin(self, ctx):
        self.tp = _tape(ctx)

    def frame(self, ctx):
        self.tp.frame(ctx)

    def events(self):
        return self.tp.pops

    def end(self, ctx):
        out, by = [], {}
        for t, n, r in self.events():
            by.setdefault(round(t * self.tp.fps), []).append((t, n, r))
        for k in sorted(by)[:4]:
            ev = by[k]
            names = ", ".join(label(n) for _, n, _ in ev[:2]) + (f" and {len(ev) - 2} more" if len(ev) > 2 else "")
            out.append(Issue("~", f"{names} {self.what}: {self.fix}", ev[0][0], None, [r for _, _, r in ev[:6]]))
        if len(by) > 4:
            out.append(Issue("~", f"... and {len(by) - 4} more times something {self.what}"))
        return out


class PopOut(PopIn):
    """Something with ink vanishes from one frame to the next (visible = False, remove()), with no exit."""
    name = "pop-out"
    sevs = "~"
    order = 62
    what, fix = "vanishes in one frame", "play .exit(\"fade\") instead of hiding / removing it"

    def events(self):
        return self.tp.drops


class Teleport(Probe):
    """A visible top-level node jumps a long way between two frames (a cut inside a continuous shot)."""
    name = "teleport"
    order = 63
    every_frame = True

    def begin(self, ctx):
        self.tp = _tape(ctx)

    def frame(self, ctx):
        self.tp.frame(ctx)

    def end(self, ctx):
        js = self.tp.jumps
        out = [Issue("~", f"{label(n)} jumps {d:.0f}px between two frames: tween it (.to(x=.., dur=0.6)) or hide "
                          f"it first", t, None, [r0, r1]) for t, n, d, r0, r1 in js[:4]]
        if len(js) > 4:
            out.append(Issue("~", f"... {len(js) - 4} more jumps"))
        return out


class LinearMove(Probe):
    """A move, zoom or turn of real length with ease="linear": robotic (linear is for drift, spins, progress)."""
    name = "linear-move"
    order = 64

    def begin(self, ctx):
        self.tp = _tape(ctx)

    def end(self, ctx):
        hits = {}
        for a, b, e, w, leaf in self.tp.flatten():
            if not leaf or not isinstance(a, (Tween, MethodAnim)) or a.__dict__.get("_ef") is not E.linear:
                continue
            d = e - b
            m = _moves(a)
            if m is None or not 0.25 <= d <= 4.0:
                continue
            mv, sc, rot, lab = m
            if mv >= 40 and mv / d >= 80 or sc >= 0.15 or 5 <= rot < 180:
                hits.setdefault(lab, []).append((b, e))
        if len(hits) > 3:
            t0 = min(s[0][0] for s in hits.values())
            return [Issue("~", f"{len(hits)} things move with ease=\"linear\" ({', '.join(list(hits)[:3])} ...): "
                               f"robotic; drop the ease (smooth) or use \"swift\" / \"out_cubic\"", t0)]
        return [Issue("~", f"{lab} moves with ease=\"linear\"{f' ({len(sp)}x)' if len(sp) > 1 else ''}: robotic; drop "
                           f"the ease (smooth) or use \"swift\" / \"out_cubic\"", sp[0][0], sp[0][1])
                for lab, sp in hits.items()]


class TooFast(Probe):
    """A move or entrance so short it reads as a glitch, or entered content on screen for well under 0.5s."""
    name = "too-fast"
    order = 65
    every_frame = True

    def begin(self, ctx):
        self.tp = _tape(ctx)

    def frame(self, ctx):
        self.tp.frame(ctx)

    def end(self, ctx):
        tp, out = self.tp, []
        lo = 1.5 / tp.fps
        for a, b, e, w, leaf in tp.flatten():
            if not leaf or not isinstance(a, (Tween, MethodAnim)) or not lo <= e - b < GLITCH:
                continue
            m = _moves(a)
            if m is None:
                continue
            mv, sc, rot, lab = m
            what = f"moves {mv:.0f}px" if mv >= 120 else f"scales by {sc:.1f}" if sc >= 0.5 else \
                f"turns {rot:.0f} deg" if rot >= 60 else None
            if what:
                out.append(Issue("~", f"{lab} {what} in {e - b:.2f}s: reads as a glitch; give it 0.3s or more", b, e))
        ents = _entries(tp)
        for a, b, e, p, n in ents:
            if p not in ("show", "typewriter") and 0.01 < e - b < GLITCH:
                out.append(Issue("~", f"{label(n)} enters ({p}) in {e - b:.2f}s: too quick to read; 0.4-0.8s", b, e))
        entered = {}
        for a, b, e, p, n in ents:
            tp_ = _top(n)
            if tp_ is not None:
                entered[id(tp_)] = tp_
        for k, (life, _, t0) in tp.life.items():
            if k in entered and k not in tp.on and life < BLINK - 1e-6 and not entered[k].__dict__.get("_caption"):
                out.append(Issue("~", f"{label(entered[k])} is on screen for only {life:.2f}s: hold it longer or cut "
                                      f"it", t0, t0 + life))
        return out[:6]


class SameMotion(Probe):
    """Monotony: many entrances, (nearly) all the same preset and duration."""
    name = "same-motion"
    order = 66

    def begin(self, ctx):
        self.tp = _tape(ctx)

    def end(self, ctx):
        ents = _entries(self.tp)
        if len(ents) < 6:
            return []
        sig = {}
        for a, b, e, p, n in ents:
            sig.setdefault((p, round(e - b, 1)), []).append(b)
        (p, d), ts = max(sig.items(), key=lambda kv: len(kv[1]))
        if len(ts) < 0.8 * len(ents) or p.endswith(".enter()"):
            return []
        return [Issue("~", f"{len(ts)} of {len(ents)} entrances are the same {p} ({d:g}s): vary them (order= for a "
                           f"spatial wave, lag, \"draw\" for lines, \"mask\" for type)", min(ts), max(ts))]


class Pace(Probe):
    """The rhythm as one line: how much animates each second, the beats, the busiest and the quietest stretch."""
    name = "pace"
    order = 69
    every_frame = True                  # (the shared tape does the per-frame work once, whichever probe asks)

    def begin(self, ctx):
        self.tp = _tape(ctx)

    def frame(self, ctx):
        self.tp.frame(ctx)

    def end(self, ctx):
        tp = self.tp
        T = ctx.seconds
        if T <= 0:
            return []
        step = max(1.0, math.ceil(T / 90.0))
        nb = max(1, int(math.ceil(T / step - 1e-6)))
        load = [0.0] * nb
        for w, a in tp.sched:
            b, e = w + a.delay, min(w + a.total, T)
            if e - b < 1e-6:
                continue
            for k in range(int(b // step), min(nb, int(e // step) + 1)):
                load[k] += max(0.0, min(e, (k + 1) * step) - max(b, k * step)) / step
        fps, dirty = tp.fps, tp.dirty
        live = [0] * nb
        for i, d in enumerate(dirty):
            if d:
                live[min(nb - 1, int(i / fps // step))] += 1
        top = max(load) or 1.0
        per = fps * step
        bars = "".join("." if live[k] < 0.25 * per else BARS[max(0, min(7, int(round(8 * load[k] / top)) - 1))] for k in range(nb))
        busy = max(range(nb), key=lambda k: load[k])
        # quietest = longest stretch with no animation running (idle loops may still move)
        cov = sorted((w + a.delay, w + a.total) for w, a in tp.sched if a.dur > 1e-6)
        gap, end = (0.0, 0.0, 0.0), 0.0
        for b, e in cov:
            if b > end and b - end > gap[0] and end < T:
                gap = (min(b, T) - end, end, min(b, T))
            end = max(end, e)
        beats = sum(1 for a, b, what in ctx.scene._log if what != "wait")
        q = f", quietest {gap[1]:.1f}-{gap[2]:.1f}s" if gap[0] >= 0.5 else ""
        q += f", nothing new in the last {T - end:.1f}s" if T - end >= 0.5 else ""
        unit = ("" if step == 1 else f", {step:g}s per mark") + (", . = still" if "." in bars else "")
        return [Issue("i", f"pace  {bars}  {beats} beat{'s' * (beats != 1)}, busiest {busy * step:.0f}-"
                           f"{min(T, (busy + 1) * step):.0f}s{q}{unit}")]
