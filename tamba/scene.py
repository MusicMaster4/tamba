"""Scene: the timeline. Subclass it, write build(), call play()/wait().

    class Hello(Scene):
        def build(self):
            t = Title("Hello")
            self.play(t.enter())          # blocks: time advances by the animation's length
            self.start(t.pulse())         # non-blocking: runs while the following code plays
            self.wait(1)
"""
from __future__ import annotations

import random
import weakref

import numpy as np
import skia

from . import color as C
from .anim import Anim, Par, Tween, Out, _flat
from .node import Node, Group, frame, pt, EPOCH, UPDATERS, LEFT

_MISSING = object()


class _Stop(Exception):
    pass


def _describe(a):
    d = a.__dict__.get("_desc")
    if d:
        return d
    kids = a.__dict__.get("anims")
    if kids:
        seen = []
        for k in kids:
            s = _describe(k)
            if s not in seen:
                seen.append(s)
        return ", ".join(seen[:3]) + (" ..." if len(seen) > 3 else "")
    return type(a).__name__


def _alpha_cf(k):
    return skia.ColorFilters.Matrix([1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, k, 0])


def _reveal(n):
    """Show a node and anything inside it that was auto-hidden as a not-yet-entered sibling."""
    for d in n.walk():
        if d.__dict__.pop("_auto_hidden", False):
            d.visible = True
    p = n
    while p is not None:
        if p.__dict__.pop("_auto_hidden", False):
            p.visible = True
        p = p.parent


def _hide_others(top, entering):
    ent = {id(n) for n in entering}
    path = set()
    for n in entering:
        p = n.parent
        while p is not None:
            path.add(id(p))
            p = p.parent
    if id(top) in ent:
        return

    def rec(node):
        for c in node.children:
            if id(c) in ent:
                continue
            if id(c) in path:
                rec(c)
            elif c.visible:
                c.visible = False
                c._auto_hidden = True
    rec(top)


class RC:
    """Per-frame render context handed to every _paint."""
    __slots__ = ("t", "scale", "frame", "gl", "rec")

    def __init__(self):
        self.t = 0.0
        self.scale = 1.0
        self.frame = 0
        self.gl = None      # tamba.gl.GL when rendering on the GPU
        self.rec = False    # True while recording a cached picture


def _cam_ease():
    # a real camera move: eases in gently, travels, then settles for longer than it accelerated
    try:
        from .easing import bezier
        return bezier(0.45, 0.0, 0.15, 1.0)
    except Exception:
        from .easing import in_out_cubic
        return in_out_cubic


class _CamTween(Tween):
    default_ease = staticmethod(_cam_ease())


class _Now(Anim):
    """Zero-length animation: lets a setting (unfollow, drift) sit inside play() as well as stand alone."""

    def __init__(self, desc):
        super().__init__(0.0)
        self._desc = desc


def _wave(t, ph):
    """Smooth, non-repeating-looking wobble in [-1, 1] (three incommensurate sines)."""
    return (0.62 * np.sin(6.2832 * t + ph[0]) + 0.28 * np.sin(6.2832 * 2.31 * t + ph[1])
            + 0.10 * np.sin(6.2832 * 4.73 * t + ph[2]))


def _damp(cur, target, vel, lag, dt):
    """Critically damped spring step (stable for any dt): returns (new value, new velocity)."""
    w = 2.0 / max(lag, 1e-3)
    x = w * dt
    k = 1.0 / (1.0 + x + 0.48 * x * x + 0.235 * x * x * x)
    ch = cur - target
    tmp = (vel + w * ch) * dt
    return target + (ch + tmp) * k, (vel - w * tmp) * k


class _Follow(Anim):
    def __init__(self, cam, node, lag, offset, zoom, dur, ease, delay):
        super().__init__(dur, ease, delay)
        self.cam, self.node, self.lag, self.off, self.zoom_to = cam, node, lag, np.asarray(offset, float), zoom
        self.w = 0.0
        self._desc = "camera.follow"

    def target(self):
        return pt(self.node) + self.off

    def begin(self):
        c = self.cam
        c._f = self
        self.x0, self.y0, self.z0 = c.x, c.y, c.zoom
        p = self.target()
        self.s = [float(p[0]), float(p[1])]
        self.v = [0.0, 0.0]

    def update(self, a):
        self.w = a
        if self.zoom_to is not None:
            self.cam.zoom = self.z0 + (self.zoom_to - self.z0) * a

    def step(self, dt):
        p = self.target()
        for i in (0, 1):
            self.s[i], self.v[i] = _damp(self.s[i], float(p[i]), self.v[i], self.lag, dt)
        c = self.cam
        c.x = self.x0 + (self.s[0] - self.x0) * self.w
        c.y = self.y0 + (self.s[1] - self.y0) * self.w


class _Shake(Anim):
    default_ease = "linear"

    def __init__(self, cam, amount, dur, freq, rotate, delay, seed):
        super().__init__(dur, None, delay)
        self.cam, self.amt, self.freq, self.rot = cam, float(amount), float(freq), float(rotate)
        r = np.random.default_rng(seed)
        self.ph = r.uniform(0, 6.2832, (3, 3))
        self._desc = "camera.shake"

    def update(self, a):
        t = a * self.dur * self.freq
        env = (1.0 - a) ** 2 * min(1.0, a * 12.0)
        c = self.cam
        c._shake = (self.amt * env * _wave(t, self.ph[0]), self.amt * env * _wave(t, self.ph[1]),
                    self.rot * env * _wave(t, self.ph[2]))

    def finish(self):
        self.cam._shake = (0.0, 0.0, 0.0)


class Camera:
    """The virtual camera: scene.camera. x, y = scene point at the centre of the view; zoom; rotation (degrees).

    Moves (animations):  camera.to(x=, y=, zoom=, rotation=)  .focus(node, zoom=2)  .fit(node)  .reset()
    They default to a camera-like ease (gentle start, long settle) instead of the usual in-out.
    Life:  .follow(node, lag=0.35, zoom=)  keeps a moving node in view with a smooth spring;  .unfollow()
           .shake(14)  a short decaying jolt (impacts, beats);  .drift(1)  a slow hand-held float, off with drift(0)
    Nodes with fixed=True (captions, HUD) ignore the camera entirely.
    """

    def __init__(self):
        self.x = 0.0
        self.y = 0.0
        self.zoom = 1.0
        self.rotation = 0.0
        self._f = None                  # active follow
        self._shake = (0.0, 0.0, 0.0)   # transient view offsets (x, y, degrees)
        self._drift = None              # (amount, speed, rotate, zoom, phases, t_on)
        self._dv = (0.0, 0.0, 0.0, 0.0)  # current drift offsets (x, y, degrees, zoom factor)

    def to(self, dur=1.2, ease=None, delay=0.0, **props):
        """Animate the camera: camera.to(x=300, zoom=1.4, rotation=-4, dur=2)."""
        return _CamTween(self, props, dur=dur, ease=ease, delay=delay)

    def focus(self, target, zoom=None, dur=1.2, ease=None, delay=0.0):
        """Pan (and optionally zoom) to centre a node or point."""
        p = pt(target)
        props = {"x": float(p[0]), "y": float(p[1])}
        if zoom is not None:
            props["zoom"] = zoom
        return _CamTween(self, props, dur=dur, ease=ease, delay=delay)

    def fit(self, target, pad=120.0, dur=1.2, ease=None, delay=0.0):
        """Zoom so a node fills the frame (with padding)."""
        b = target.bbox
        z = min(frame.w / (b.width + 2 * pad), frame.h / (b.height + 2 * pad))
        return self.focus(b.center, zoom=z, dur=dur, ease=ease, delay=delay)

    def reset(self, dur=1.2, ease=None, delay=0.0):
        """Back to the home view (and stop following)."""
        self._f = None
        return _CamTween(self, {"x": 0.0, "y": 0.0, "zoom": 1.0, "rotation": 0.0}, dur=dur, ease=ease, delay=delay)

    def follow(self, node, lag=0.35, zoom=None, offset=(0, 0), dur=1.0, ease=None, delay=0.0):
        """Animation: glide onto a (moving) node over dur, then keep it framed until unfollow() / reset().

        lag = seconds the camera trails behind (spring smoothing; 0.1 tight .. 0.8 lazy). zoom = also zoom to this.
        self.play(self.camera.follow(ship, zoom=1.6))
        """
        return _Follow(self, node, lag, offset, zoom, dur, ease if ease is not None else _CamTween.default_ease, delay)

    def unfollow(self):
        """Stop following; the camera stays where it is. Works inside play() or on its own."""
        self._f = None
        return _Now("camera.unfollow")

    def shake(self, amount=14.0, dur=0.6, freq=9.0, rotate=0.6, delay=0.0):
        """Animation: a short, decaying hand-held jolt (amount in px, rotate in degrees). Use on impacts only."""
        return _Shake(self, amount, dur, freq, rotate, delay, seed=int(amount * 1000 + dur * 100) % 9973)

    def drift(self, amount=1.0, speed=1.0):
        """Slow, organic camera float (a few px and a fraction of a degree), eased in. drift(0) stops it.

        amount scales the size (1 = barely noticed, 2 = clearly hand-held); speed scales how fast it wanders.
        Works inside play() or on its own; fixed nodes (captions) are unaffected.
        """
        if not amount:
            self._drift = None
            self._dv = (0.0, 0.0, 0.0, 0.0)
        else:
            ph = np.random.default_rng(7).uniform(0, 6.2832, (4, 3))
            self._drift = (float(amount), float(speed), ph, None)
        return _Now("camera.drift")

    # ------------------------------------------------------------ internals
    def _active(self):
        return self._f is not None or self._drift is not None

    def _update(self, t, dt):
        f = self._f
        if f is not None:
            f.step(dt)
        d = self._drift
        if d is not None:
            amt, spd, ph, t0 = d
            if t0 is None:
                t0 = t
                self._drift = (amt, spd, ph, t0)
            e = min(1.0, (t - t0) / 1.5)
            e = e * e * (3 - 2 * e) * amt
            u = t * 0.07 * spd
            self._dv = (7.0 * e * _wave(u, ph[0]), 5.0 * e * _wave(u * 1.13, ph[1]),
                        0.22 * e * _wave(u * 0.87, ph[2]), 0.006 * e * _wave(u * 0.71, ph[3]))

    def _view(self):
        """Effective (x, y, zoom, rotation) including shake and drift."""
        sx, sy, sr = self._shake
        dx, dy, dr, dz = self._dv
        return (self.x + sx + dx, self.y + sy + dy, self.zoom * (1.0 + dz), self.rotation + sr + dr)

    def _state(self):
        return self._view()

    def _snap_home(self):
        self.x = self.y = self.rotation = 0.0
        self.zoom = 1.0
        self._f = None


# ------------------------------------------------------------------ beat transitions
_TX_DUR = {"push": 0.9, "wipe": 0.9, "zoom": 0.8, "fade": 0.8, "slide": 0.9}
_TX_EASE = {"push": "in_out_quart", "wipe": "in_out_quart", "zoom": "in_out_cubic", "fade": "in_out_sine",
            "slide": "in_out_quart"}


def _sm(x):
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return x * x * (3 - 2 * x)


class _Transition(Anim):
    def __init__(self, scene, kind, dur, ease, delay, direction, keep_camera, world, hud):
        super().__init__(dur, ease if ease is not None else _TX_EASE[kind], delay)
        self.scene, self.kind, self.keep = scene, kind, keep_camera
        d = np.asarray(direction, dtype=float)
        self.d = d / (np.hypot(*d) or 1.0)
        self.world, self.hud = world, hud
        self._desc = f"transition({kind})"

    def begin(self):
        s = self.scene
        if s._tx is not None:
            s._tx.finish()
        ow, oh = Group(), Group()
        ow.__dict__["_is_root"] = oh.__dict__["_is_root"] = True
        for n in self.world:
            if n.parent is s.root:
                ow.add(n)
        for n in self.hud:
            if n.parent is s.hud:
                oh.add(n)
        self.old = (ow, oh, s.camera._view())
        self.p = 0.0
        s._tx = self
        if not self.keep:
            s.camera._snap_home()
        s._touched = True

    def update(self, a):
        self.p = a

    def finish(self):
        s = self.scene
        if s._tx is self:
            s._tx = None
            for g in self.old[:2]:
                for n in list(g.children):
                    n.remove_self()
            s._touched = True

    def xf(self):
        """((dx, dy, scale, alpha), (dx, dy, scale, alpha), wipe edge or None) for the old and new layers."""
        p, k, d = self.p, self.kind, self.d
        span = abs(d[0]) * frame.w + abs(d[1]) * frame.h
        if k in ("push", "slide"):
            old = (d[0] * span * p, d[1] * span * p, 1.0, 1.0) if k == "push" else (
                d[0] * span * 0.3 * p, d[1] * span * 0.3 * p, 1.0 - 0.06 * p, 1.0 - 0.6 * p)
            return old, (-d[0] * span * (1 - p), -d[1] * span * (1 - p), 1.0, 1.0), None
        if k == "zoom":
            return ((0.0, 0.0, 1.0 + 0.35 * p, 1.0 - _sm(p / 0.6)),
                    (0.0, 0.0, 1.0 - 0.15 * (1.0 - p), _sm((p - 0.35) / 0.65)), None)
        if k == "wipe":
            return (0.0, 0.0, 1.0, 1.0), (0.0, 0.0, 1.0, 1.0), (-0.5 + 1.0 * p) * (span + 240)
        return (0.0, 0.0, 1.0, 1.0 - _sm(p / 0.6)), (0.0, 0.0, 1.0, _sm((p - 0.4) / 0.6)), None


def _trail_reach(tr):
    """Motion-blur sub-frame of a Trail: extend it to its node's current position for this sub-frame only."""
    h = getattr(tr, "hist", None)
    tg = getattr(tr, "target", None)
    if h is None or tg is None or not h or not tg.visible:
        return None
    first = h[0] if h.maxlen is not None and len(h) == h.maxlen else None
    h.append(tuple(tg.center))
    tr._mark()

    def undo():
        h.pop()
        if first is not None:
            h.appendleft(first)
        tr._mark()
    return undo


class Scene:
    """A video: subclass it, set duration / palette, write build() with play() / wait().

    Finish: motion_blur = 0.5 (shutter, fraction of a frame) is applied automatically to hd / 2k / 4k renders and
    only on frames where something moves; set motion_blur = 0 to turn it off or a value to force it.
    Beats: self.play(self.transition("push"), next_thing.enter()) swaps everything on screen for what comes next.
    """
    size = (1920, 1080)     # canvas units (use (1080, 1920) for vertical video)
    fps = 60
    bg = C.BG
    duration = None         # seconds; if set the video is padded / cut to exactly this length
    seed = 0
    _joined = False         # True when rendered as one chapter of a longer video (--join)
    palette = "aurora"      # colour world: aurora | ember | glacier | meadow | dusk | paper | [list of colours]
    font = "sans"           # default family: sans | serif | mono | display | any family in ./fonts | path.ttf
    motion_blur = None      # shutter (0.5 = 180 degrees); None = on for hd and up, off for drafts; 0 = never
    motion_samples = 6      # most sub-frames one blurred frame may use (more = longer clean streaks, slower)
    bloom = 0.0             # 0..1 optional light bleed around bright marks (off: flat, crisp)
    vignette = 0.0          # 0..1 optional darkened corners (off: perfectly flat background)
    grain = 0.0             # 0..1 film grain

    def __init__(self):
        from . import text as _T
        C.use_palette(self.palette)
        _T.set_font(self.font)
        try:   # a trail records one point per video frame; between frames it only reaches to where its node is
            from .motion import Trail
            Trail._sample._per_frame = True
            Trail._sample._sub = _trail_reach
        except Exception:
            pass
        self._cap = None
        self._cap_off = -1.0
        UPDATERS.clear()
        frame.w, frame.h = float(self.size[0]), float(self.size[1])
        self.root = Group()
        self.hud = Group()
        self.root.__dict__["_is_root"] = self.hud.__dict__["_is_root"] = True
        self._log = []          # (start, end, text): what each play / wait does, for `check --timeline`
        self.camera = Camera()
        self.t = 0.0
        self._fi = -1
        self._active = []
        self._sink = None
        self._limit = None
        self._touched = True
        self._tx = None         # running beat transition
        self._mb = None         # (shutter, px per unit, max samples) when rendering with motion blur
        self._pred = (1, 0.0)   # (sub-frames, shutter) planned for the next frame
        self._ta = 0.0          # last time animations were ticked
        self._tl = 0.0          # last time updaters ran
        self._spec = {}         # speculative (between-frame) results of 1-argument updaters, to undo
        self._mstore = {}       # last measured transform of every node (motion probe)
        self._rad = {}
        self._pcam = None
        self._ptx = None
        self._pe = EPOCH[0]
        self.rng = np.random.default_rng(self.seed)
        random.seed(self.seed)
        np.random.seed(self.seed)

    def build(self):
        raise NotImplementedError("Define build(self) in your Scene subclass")

    # ------------------------------------------------------------ content
    def add(self, *nodes):
        """Add nodes (visible immediately). Nodes with fixed=True ignore the camera."""
        from .node import _flat as nflat
        ns = nflat(nodes)
        for n in ns:
            (self.hud if n.fixed else self.root).add(n)
            _reveal(n)
        self._touched = True
        return ns[0] if len(ns) == 1 else ns

    def remove(self, *nodes):
        from .node import _flat as nflat
        for n in nflat(nodes):
            n.remove_self()
        self._touched = True

    def _in_scene(self, n):
        while n.parent is not None:
            n = n.parent
        return n is self.root or n is self.hud, n

    # ------------------------------------------------------------ time
    def play(self, *anims, dur=None, ease=None, lag=None):
        """Run animations and wait for them. lag staggers them; dur overrides each one's length."""
        t0 = self.t
        anims = self._sched(anims, dur, ease, lag, self.t)
        if anims:
            self._advance(self.t + max(a.total for a in anims))
            self._log.append((t0, self.t, " + ".join(_describe(a) for a in anims)))
        return self

    def start(self, *anims, dur=None, ease=None, lag=None, delay=0.0):
        """Start animations without waiting (they run during whatever plays next)."""
        self._sched(anims, dur, ease, lag, self.t + delay)
        return self

    def at(self, time, *anims, dur=None, ease=None, lag=None):
        """Schedule animations to begin at an absolute time (>= now), without waiting."""
        self._sched(anims, dur, ease, lag, max(time, self.t))
        return self

    def wait(self, seconds=1.0):
        self._log.append((self.t, self.t + seconds, "wait"))
        self._advance(self.t + seconds)
        return self

    def wait_until(self, time):
        if time > self.t:
            self._advance(time)
        return self

    def _sched(self, anims, dur, ease, lag, when):
        anims = _flat(anims)
        if lag:
            anims = [Par(*anims, lag=lag)]
        for a in anims:
            if not isinstance(a, Anim):
                raise TypeError(f"play() takes animations (e.g. node.enter(), node.to(...)), got {a!r}")
            if dur is not None:
                a.set_dur(dur)
            if ease is not None and not isinstance(a, Par):
                a.ease = ease
        entering = [n for a in anims for n in a.nodes()]
        for n in entering:
            ok, top = self._in_scene(n)
            if not ok:
                # only what is entering appears: siblings stay hidden until added / entered themselves
                _hide_others(top, entering)
                (self.hud if top.fixed else self.root).add(top)
        for n in entering:
            _reveal(n)
        for a in anims:
            a._prepare(self)
            self._active.append((when, a))
        self._touched = True
        return anims

    def _tick(self, t):
        act = self._active
        for st, a in act:
            if t >= st - 1e-9:
                a._tick(t - st)
        if any(a._done for _, a in act):
            self._active = [(st, a) for st, a in act if not a._done]

    def _live(self):
        if self.camera._active():
            return True
        for g in (self.root, self.hud):
            for n in g.walk():
                if n._updaters or n._live:
                    return True
        return False

    def _tops(self):
        tx = self._tx
        if tx is None or not hasattr(tx, "old"):
            return (self.root, self.hud)
        return (self.root, self.hud, tx.old[0], tx.old[1])

    def _run_updaters(self, t, dt, sub):
        """always() functions. While motion blur samples between two frames (sub=True), fn(node, t) and
        fn(node, t, dt) run at the sub-frame time; fn(node) runs too but its effect is undone before the real
        per-frame call, so counters / incrementers keep their per-frame meaning; trails sample per frame only."""
        tops = self._tops()
        blur = self._mb is not None
        spec = self._spec
        for n in tuple(UPDATERS.values()):
            top = n
            while top.parent is not None:
                top = top.parent
            if not any(top is g for g in tops):
                continue
            if not blur:
                n._update(t, dt)
                continue
            for i, (fn, k) in enumerate(tuple(n._updaters)):
                if k > 1:
                    fn(*((n, t, dt)[:k]))
                    continue
                key = (id(n), i)
                undo = spec.pop(key, None)
                if callable(undo):
                    undo()
                elif undo:
                    for a, old, new in undo:
                        if n.__dict__.get(a) is new and old is not _MISSING:
                            setattr(n, a, old)
                if getattr(fn, "_per_frame", False):
                    if not sub:
                        fn(n)
                    elif getattr(fn, "_sub", None) is not None:
                        spec[key] = fn._sub(n)
                    continue
                if not sub:
                    fn(n)
                    continue
                d = n.__dict__
                pre = {a: v for a, v in d.items() if a[0] != "_"}
                fn(n)
                undo = [(a, pre.get(a, _MISSING), v) for a, v in d.items()
                        if a[0] != "_" and pre.get(a, _MISSING) is not v]
                if undo:
                    spec[key] = undo
        if self.camera._active():
            self.camera._update(t, dt)

    def _step(self, t, live, sub):
        self._tick(t)
        self._ta = t
        if live or self.camera._active():
            self._run_updaters(t, t - self._tl, sub)
        self._tl = t

    def _advance(self, target):
        fps = self.fps
        live = self._live()
        mb = self._mb
        while True:
            nf = self._fi + 1
            tf = nf / fps
            if tf > target + 1e-9:
                break
            busy = bool(self._active)
            cam = self.camera._state()
            n, shutter = self._pred if (mb is not None and self._sink is not None) else (1, 0.0)
            if n > 1:
                # motion blur: simulate (and draw) the shutter interval ending at this frame, oldest first
                t0 = max(self._ta, tf - shutter / fps)
                for k in range(n - 1):
                    tau = t0 + (tf - t0) * k / (n - 1)
                    self._step(tau, live, True)
                    self._sink(nf, tau, True, k, n)
            self._step(tf, live, False)
            self._fi = nf
            dirty = n > 1 or busy or live or self._touched or cam != self.camera._state()
            self._touched = False
            if mb is not None:
                self._pred = self._samples(self._probe(), mb)
            if self._sink is not None:
                if n > 1:
                    self._sink(nf, tf, True, n - 1, n)
                else:
                    self._sink(nf, tf, dirty)
            if self._limit is not None and nf >= self._limit:
                raise _Stop
            if self._soft is not None and nf >= self._soft:
                # duration reached: stop emitting frames but let build() run on (cheaply, nothing is drawn),
                # so the report can say exactly how much was cut off
                self._sink, self._emitted, self._soft = None, nf + 1, None
            elif self._emitted is not None and tf > self.duration + 900:
                raise _Stop
        self._tick(target)
        self._ta = target
        self.t = target

    def _run(self, sink=None, limit=None):
        """Execute build(). sink(frame_index, t, dirty) is called once per frame. Returns frame count.

        With motion blur on (self._mb set by the renderer) a frame may instead arrive as n sub-frames:
        sink(i, t_k, True, k, n) for k = 0 .. n-1, the last one at the frame's own time."""
        self._sink = sink
        self._limit = limit
        self._soft = self._emitted = None
        if self.duration is not None:
            n = int(round(self.duration * self.fps)) - 1
            if limit is None or limit > n:
                self._soft = n
        try:
            self.build()
            end = self.t if self.duration is None else max(self.t, self.duration)
            self._advance(max(end, 1.0 / self.fps))
        except _Stop:
            pass
        return self._emitted if self._emitted is not None else self._fi + 1

    # ------------------------------------------------------------ motion probe (adaptive motion blur)
    def _samples(self, m, mb):
        """(sub-frames, shutter) for the next frame from the on-screen motion m (scene units per frame).

        A sub-frame every ~3 output px of travel. Very fast moves get a shorter shutter instead of more
        sub-frames than the cap allows: a shorter clean streak beats a long streak of visible copies."""
        shutter, ppu, cap = mb
        px = m * shutter * ppu
        if px < 1.5 or m > 0.35 * frame.w:       # (nearly) still, or a cut / teleport (never smear those)
            return 1, shutter
        n = 1 + int(np.ceil(px / 3.0))
        if n <= cap:
            return n, shutter
        return cap, shutter * (cap - 1) * 3.0 / px

    def _radius(self, n):
        r = self._rad.get(id(n))
        if r is None:
            b = n._local_bounds()
            r = 0.5 * float(np.hypot(b.width(), b.height())) if b is not None else 0.0
            self._rad[id(n)] = r
        return r

    def _probe(self):
        """Largest on-screen displacement (scene units at zoom 1) since the previous frame: camera, transitions,
        node transforms and 3D yaw / pitch. Only walks the parts of the tree that changed."""
        cam = self.camera._view()
        m = 0.0
        diag = 0.5 * float(np.hypot(frame.w, frame.h))
        if self._pcam is not None:
            x0, y0, z0, r0 = self._pcam
            m = (np.hypot(cam[0] - x0, cam[1] - y0) * cam[2] + abs(np.log(max(cam[2], 1e-6) / max(z0, 1e-6))) * diag
                 + abs(np.radians(cam[3] - r0)) * diag)
        self._pcam = cam
        tx = self._tx
        if tx is not None and hasattr(tx, "old"):
            cur = tx.xf()
            if self._ptx is not None:
                for (a, b) in zip(cur[:2], self._ptx[:2]):
                    m = max(m, np.hypot(a[0] - b[0], a[1] - b[1]) + abs(a[2] - b[2]) * diag)
                if cur[2] is not None and self._ptx[2] is not None:
                    m = max(m, abs(cur[2] - self._ptx[2]))
            self._ptx = cur
        else:
            self._ptx = None
        pe, store = self._pe, self._mstore
        z = cam[2]
        for top, s0 in zip(self._tops(), (z, 1.0, z, 1.0)):
            stack = [(c, s0, None, None) for c in top.children]
            while stack:
                n, s, key, owner = stack.pop()
                d = n.__dict__
                if key is None:
                    if d["_ch"] < pe and d["_ch"] != -2:
                        continue        # untouched since the last probe: neither it nor its subtree moved
                    key, owner = id(n), n
                if not d["visible"]:
                    store.pop(key, None)
                    continue
                cur = (d["x"], d["y"], d["sx"], d["sy"], d["rotation"], d.get("yaw", 0.0), d.get("pitch", 0.0))
                kids = d["children"]
                if not kids:
                    ob = n._own_bounds()
                    if ob is not None:
                        cur += (ob.centerX(), ob.centerY(), ob.width(), ob.height())
                old = store.get(key)
                store[key] = (weakref.ref(owner), cur)
                if old is not None and old[0]() is owner and old[1] != cur:
                    old = old[1]
                    mv = np.hypot(cur[0] - old[0], cur[1] - old[1])
                    turn = abs(cur[4] - old[4]) + abs(cur[5] - old[5]) + abs(cur[6] - old[6])
                    grow = max(abs(cur[2] - old[2]), abs(cur[3] - old[3]))
                    k = max(abs(cur[2]), abs(cur[3]))
                    if turn or grow:
                        mv += self._radius(n) * (np.radians(turn) * k + grow)
                    if len(cur) == len(old) == 11:       # the shape itself changed (points, size)
                        mv += k * (np.hypot(cur[7] - old[7], cur[8] - old[8])
                                   + 0.5 * max(abs(cur[9] - old[9]), abs(cur[10] - old[10])))
                    if mv * s > m:
                        m, self._mover = mv * s, n
                ss = s * max(abs(d["sx"]), abs(d["sy"]))
                if owner is not n or type(n).__name__ == "Dynamic":
                    # a Dynamic rebuilds its content every frame: match those nodes by their place in the tree
                    stack.extend((c, ss, (key, i), owner) for i, c in enumerate(kids))
                else:
                    stack.extend((c, ss, None, None) for c in kids)
        EPOCH[0] += 1
        self._pe = EPOCH[0]
        return float(m)

    # ------------------------------------------------------------ narration
    def caption(self, text=None, size=38, color=None, y=None, **kw):
        """Animation: put a line of narration at the bottom of the frame (replacing the previous one).

        self.play(self.caption("Coal is still the largest source."));  self.caption() clears it.
        Markup works: "**bold**", "[coloured](accent)".  See also say().
        """
        from .text import Text
        an = []
        old = self._cap
        if old is not None:
            an.append(Out(old, dur=0.32, ease="in_cubic", opacity=0.0, dy=7.0, blur=3.0))
        self._cap = None
        if text:
            new = Text(text, size=size, color=color or C.SOFT, weight=kw.pop("weight", 450),
                       max_width=frame.w * 0.74, line_height=1.3, **kw)
            new.fixed = True
            new.__dict__["_caption"] = True
            new.move_to(0, (frame.bottom + 118) if y is None else y)
            self._cap = new
            a = new.enter("blur", by="words", lag=0.045, dur=0.7)
            a.delay += 0.2 if (old is not None or abs(self._cap_off - self.t) < 1e-6) else 0.0
            an.append(a)
        par = Par(*an)
        par._desc = f'caption "{text[:44]}"' if text else "caption off"
        return par

    def say(self, text=None, hold=1.6, **kw):
        """Show a narration caption and wait: self.say("One line of story.", hold=2)."""
        self.play(self.caption(text, **kw))
        if hold:
            self.wait(hold)
        return self

    # ------------------------------------------------------------ beats
    def transition(self, kind="push", dur=None, direction=LEFT, ease=None, keep_camera=False, delay=0.0):
        """Animation: swap everything on screen for the next beat (push | slide | wipe | zoom | fade).

        What is on screen now leaves (and is removed); whatever you enter or add in the same play() arrives with it.

        kinds: push  (old slides out, new slides in: a camera whip, sharpest with motion blur)
               slide (new slides over the old, which falls back and dims)   wipe (soft edge sweeps across)
               zoom  (fly through the old into the new)                     fade (cross-dissolve)
        direction = where the old content goes (LEFT, RIGHT, UP, DOWN). The camera is reset for the new beat
        unless keep_camera=True. The caption fades out; captions never travel with the content.
            self.play(self.transition("push"), chart.enter())
        """
        if kind not in _TX_DUR:
            raise ValueError(f"transition kind {kind!r}: use {', '.join(_TX_DUR)}")
        world = [n for n in self.root.children if n.visible]
        hud = [n for n in self.hud.children if n.visible and n is not self._cap]
        an = [_Transition(self, kind, dur or _TX_DUR[kind], ease, delay, direction, keep_camera, world, hud)]
        if self._cap is not None:
            an.append(Out(self._cap, dur=0.3, ease="in_cubic", opacity=0.0, dy=7.0, blur=3.0, delay=delay))
            self._cap = None
            self._cap_off = self.t
        par = Par(*an)
        par._desc = f"transition({kind})"
        return par

    # ------------------------------------------------------------ helpers
    def clear(self, preset="fade", lag=0.0, **kw):
        """Animation that exits everything on screen: self.play(self.clear()). See also transition()."""
        nodes = [n for n in list(self.root.children) + list(self.hud.children) if n.visible]
        self._cap = None
        par = Par(*[n.exit(preset, **kw) for n in nodes], lag=lag)

        class _Rm(Anim):
            def finish(s):
                for n in nodes:
                    n.remove_self()
        par.anims.append(_Rm(par.dur))
        par.offsets.append(0.0)
        return par

    def dim(self, *nodes, opacity=0.22, dur=0.4):
        """Fade nodes back (to focus attention elsewhere). self.play(self.dim(a, b))."""
        from .node import _flat as nflat
        return Par(*[n.to(opacity=opacity, dur=dur) for n in nflat(nodes)])

    def undim(self, *nodes, dur=0.4):
        from .node import _flat as nflat
        return Par(*[n.to(opacity=1.0, dur=dur) for n in nflat(nodes)])

    # ------------------------------------------------------------ drawing
    def _layer(self, canvas, rc, root, hud, view, xf=None, edge=None, old=False):
        """Draw one world (+ its HUD) through a camera view, optionally moved / scaled / faded / wiped."""
        a = 1.0
        n0 = canvas.save()
        W, H = frame.w, frame.h
        if edge is not None:
            canvas.saveLayer(skia.Rect.MakeLTRB(-W / 2, -H / 2, W / 2, H / 2), None)
        lvl = canvas.save()
        if xf is not None:
            dx, dy, sc, a = xf
            if a <= 0.003:
                canvas.restoreToCount(n0)
                return
            canvas.translate(dx, -dy)
            if sc != 1.0:
                canvas.scale(sc, sc)
        canvas.save()
        x, y, zoom, rot = view
        if zoom != 1.0:
            canvas.scale(zoom, zoom)
        if rot:
            canvas.rotate(rot)
        canvas.translate(-x, y)
        root._render(canvas, a, rc)
        canvas.restore()
        kids = hud.children
        if any(c.z for c in kids):
            kids = sorted(kids, key=lambda c: c.z)
        for c in kids:
            if xf is None or not c.__dict__.get("_caption"):
                c._render(canvas, a, rc)
        if edge is not None:
            d = self._tx.d
            F = 120.0
            p0 = skia.Point(float(d[0] * (edge - F / 2)), float(-d[1] * (edge - F / 2)))
            p1 = skia.Point(float(d[0] * (edge + F / 2)), float(-d[1] * (edge + F / 2)))
            cols = [skia.ColorSetARGB(0, 0, 0, 0), skia.ColorBLACK] if old else [skia.ColorBLACK, skia.ColorSetARGB(0, 0, 0, 0)]
            m = skia.Paint(BlendMode=skia.BlendMode.kDstIn)
            m.setShader(skia.GradientShader.MakeLinear([p0, p1], cols))
            canvas.restoreToCount(lvl)      # back to the layer, without this layer's move / scale
            canvas.drawRect(skia.Rect.MakeLTRB(-W / 2, -H / 2, W / 2, H / 2), m)
        canvas.restoreToCount(n0)

    def _draw(self, canvas, rc: RC):
        W, H = frame.w, frame.h
        s = rc.scale
        EPOCH[0] += 1
        if rc.gl is not None:
            rc.gl.begin_frame()
        bg = self.bg
        if isinstance(bg, C.Gradient):
            canvas.clear(skia.Color4f(0, 0, 0, 1))
            p = skia.Paint()
            p.setShader(bg.shader(skia.Rect.MakeWH(W * s, H * s)))
            p.setDither(True)
            canvas.drawPaint(p)
        else:
            canvas.clear(C.sk(bg))
        n = canvas.save()
        target = canvas
        if self.bloom > 0:
            # record the frame once, then lay it down twice: as-is, and blurred + screened on top (light bleed)
            rec = skia.PictureRecorder()
            canvas = rec.beginRecording(skia.Rect.MakeWH(W * s, H * s))
        canvas.save()
        canvas.scale(s, s)
        canvas.translate(W / 2, H / 2)
        tx = self._tx
        if tx is None or not hasattr(tx, "old"):
            self._layer(canvas, rc, self.root, self.hud, self.camera._view())
        else:
            xo, xn, edge = tx.xf()
            ow, oh, ov = tx.old
            self._layer(canvas, rc, ow, oh, ov, xo, edge, old=True)
            self._layer(canvas, rc, self.root, self.hud, self.camera._view(), xn, edge)
            for c in self.hud.children:          # captions do not travel with the content
                if c.__dict__.get("_caption"):
                    c._render(canvas, 1.0, rc)
        canvas.restore()
        if self.bloom > 0:
            pic = rec.finishRecordingAsPicture()
            canvas = target
            canvas.drawPicture(pic)
            k = float(self.bloom)
            halo = skia.ImageFilters.Merge([
                skia.ImageFilters.ColorFilter(_alpha_cf(min(1.0, 0.55 * k)), skia.ImageFilters.Blur(5 * s, 5 * s)),
                skia.ImageFilters.ColorFilter(_alpha_cf(min(1.0, 0.85 * k)), skia.ImageFilters.Blur(26 * s, 26 * s))])
            canvas.saveLayer(None, skia.Paint(ImageFilter=halo, BlendMode=skia.BlendMode.kScreen))
            canvas.drawPicture(pic)
            canvas.restore()
        canvas.scale(s, s)
        canvas.translate(W / 2, H / 2)
        if self.vignette > 0:
            p = skia.Paint()
            r = float(np.hypot(W, H)) / 2
            p.setShader(skia.GradientShader.MakeRadial(
                skia.Point(0, 0), r,
                [skia.ColorSetARGB(0, 0, 0, 0), skia.ColorSetARGB(0, 0, 0, 0),
                 skia.ColorSetARGB(int(150 * min(1.0, self.vignette)), 0, 0, 0)], positions=[0.0, 0.55, 1.0]))
            p.setDither(True)
            canvas.drawRect(skia.Rect.MakeLTRB(-W / 2, -H / 2, W / 2, H / 2), p)
        canvas.restoreToCount(n)
        if self.grain > 0:
            p = skia.Paint()
            p.setShader(skia.PerlinNoiseShader.MakeFractalNoise(0.9, 0.9, 1, float(rc.frame % 997)))
            p.setBlendMode(skia.BlendMode.kOverlay)
            p.setAlphaf(min(1.0, self.grain) * 0.35)
            canvas.drawPaint(p)
