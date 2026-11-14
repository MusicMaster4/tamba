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

import numpy as np
import skia

from . import color as C
from .anim import Anim, Par, Tween, Out, _flat
from .node import Node, Group, frame, pt, EPOCH, UPDATERS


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


class Camera:
    """scene.camera — x, y (scene point at the centre of the view), zoom, rotation."""

    def __init__(self):
        self.x = 0.0
        self.y = 0.0
        self.zoom = 1.0
        self.rotation = 0.0

    def to(self, dur=1.2, ease=None, delay=0.0, **props):
        return Tween(self, props, dur=dur, ease=ease, delay=delay)

    def focus(self, target, zoom=None, dur=1.2, ease=None, delay=0.0):
        """Pan (and optionally zoom) to centre a node or point."""
        p = pt(target)
        props = {"x": float(p[0]), "y": float(p[1])}
        if zoom is not None:
            props["zoom"] = zoom
        return Tween(self, props, dur=dur, ease=ease, delay=delay)

    def fit(self, target, pad=120.0, dur=1.2, ease=None, delay=0.0):
        """Zoom so a node fills the frame (with padding)."""
        b = target.bbox
        z = min(frame.w / (b.width + 2 * pad), frame.h / (b.height + 2 * pad))
        return self.focus(b.center, zoom=z, dur=dur, ease=ease, delay=delay)

    def reset(self, dur=1.2, ease=None, delay=0.0):
        return Tween(self, {"x": 0.0, "y": 0.0, "zoom": 1.0, "rotation": 0.0}, dur=dur, ease=ease, delay=delay)

    def _state(self):
        return (self.x, self.y, self.zoom, self.rotation)


class Scene:
    size = (1920, 1080)     # canvas units (use (1080, 1920) for vertical video)
    fps = 60
    bg = C.BG
    duration = None         # seconds; if set the video is padded / cut to exactly this length
    seed = 0
    _joined = False         # True when rendered as one chapter of a longer video (--join)
    palette = "aurora"      # colour world: aurora | ember | glacier | meadow | dusk | paper | [list of colours]
    font = "sans"           # default family: sans | serif | mono | display | any family in ./fonts | path.ttf
    bloom = 0.0             # 0..1 optional light bleed around bright marks (off: flat, crisp)
    vignette = 0.0          # 0..1 optional darkened corners (off: perfectly flat background)
    grain = 0.0             # 0..1 film grain

    def __init__(self):
        from . import text as _T
        C.use_palette(self.palette)
        _T.set_font(self.font)
        self._cap = None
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
        for g in (self.root, self.hud):
            for n in g.walk():
                if n._updaters or n._live:
                    return True
        return False

    def _advance(self, target):
        fps = self.fps
        live = self._live()
        last = self.t
        while True:
            nf = self._fi + 1
            tf = nf / fps
            if tf > target + 1e-9:
                break
            busy = bool(self._active)
            cam = self.camera._state()
            self._tick(tf)
            if live:
                dt = tf - last
                root, hud = self.root, self.hud
                for n in tuple(UPDATERS.values()):
                    top = n
                    while top.parent is not None:
                        top = top.parent
                    if top is root or top is hud:
                        n._update(tf, dt)
            last = tf
            self._fi = nf
            dirty = busy or live or self._touched or cam != self.camera._state()
            self._touched = False
            if self._sink is not None:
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
        self.t = target

    def _run(self, sink=None, limit=None):
        """Execute build(). sink(frame_index, t, dirty) is called once per frame. Returns frame count."""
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
            an.append(old.exit("fade", dur=0.35))
        self._cap = None
        if text:
            new = Text(text, size=size, color=color or C.SOFT, weight=kw.pop("weight", 450),
                       max_width=frame.w * 0.74, line_height=1.3, **kw)
            new.fixed = True
            new.move_to(0, (frame.bottom + 118) if y is None else y)
            self._cap = new
            a = new.enter("blur", by="words", lag=0.045, dur=0.7)
            a.delay += 0.2 if old is not None else 0.0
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

    # ------------------------------------------------------------ helpers
    def clear(self, preset="fade", lag=0.0, **kw):
        """Animation that exits everything on screen: self.play(self.clear())."""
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
        cam = self.camera
        canvas.save()
        if cam.zoom != 1.0:
            canvas.scale(cam.zoom, cam.zoom)
        if cam.rotation:
            canvas.rotate(cam.rotation)
        canvas.translate(-cam.x, cam.y)
        self.root._render(canvas, 1.0, rc)
        canvas.restore()
        self.hud._render(canvas, 1.0, rc)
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
