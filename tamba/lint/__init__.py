"""tamba.lint — pluggable checks behind `tamba check` (and the report after every render). No pixels are drawn.

A check is a Probe subclass living in ANY module of this package: modules are discovered automatically (names
starting with "_" are skipped), so adding a file adds its checks. The driver (tamba.check.run) executes the
scene once and feeds every probe:

    begin(ctx)     once, before build() runs
    frame(ctx)     EVERY frame, only when `every_frame = True`   -> attribute reads only, never a bounds walk
    sample(ctx)    every ctx.step seconds (0.25 by default)      -> layout work belongs here
    end(ctx)       once, after the scene finished                -> a list of Issue

Severity: "!" a problem (a finished video has none)   "~" advice (taste, pacing)   "i" info, shown with --timeline.
Screen space, used by every rect here: canvas units, origin at the CENTRE of the frame, +y DOWN (Skia), camera
applied. The frame is x in [-ctx.W, ctx.W], y in [-ctx.H, ctx.H].

Silence: `node.lint = False` hides a node (and everything inside it) from every check;
`lint_ignore = ("probe-name", ...)` on the Scene switches whole checks off.
"""
from __future__ import annotations

import skia

__all__ = ["Issue", "Probe", "Ctx", "Item", "Track", "label", "discover"]


def label(n) -> str:
    """Short quoted name of a node for messages: its text, icon, formula or class."""
    s = getattr(n, "plain", None) or getattr(n, "icon", None) or " ".join(getattr(n, "tex", []) or []) \
        or getattr(n, "name", None) or type(n).__name__
    s = str(s).replace("\n", " ")
    return repr(s if len(s) <= 34 else s[:31] + "...")


class Issue:
    """One finding. rects = screen-space (left, top, right, bottom) boxes to outline when the finding is drawn."""
    __slots__ = ("sev", "msg", "t0", "t1", "rects", "probe")

    def __init__(self, sev, msg, t0=None, t1=None, rects=()):
        self.sev, self.msg, self.t0, self.t1, self.probe = sev, msg, t0, t1, None
        self.rects = [tuple(float(v) for v in ((r.left(), r.top(), r.right(), r.bottom()) if isinstance(r, skia.Rect)
                                               else r)) for r in rects if r is not None]

    def line(self):
        when = "" if self.t0 is None else f"  ({self.t0:.1f}s-{self.t1:.1f}s)" if self.t1 is not None \
            and self.t1 - self.t0 > 1e-6 else f"  ({self.t0:.1f}s)"
        return f"{'  ' if self.sev == 'i' else self.sev + ' '}{self.msg}{when}"

    def as_dict(self):
        return {"severity": self.sev, "message": self.msg, "start": self.t0, "end": self.t1, "check": self.probe,
                "rects": [list(r) for r in self.rects]}

    __repr__ = line


class Probe:
    """Base class of a check. Subclass it in a module of tamba.lint; set `name` (kebab-case, used by
    Scene.lint_ignore and `tamba list checks`) and write a one-line docstring saying what it catches."""
    name = ""
    order = 50             # report order (lower first); "!" findings are always listed before "~"
    every_frame = False    # True -> frame(ctx) is called on every frame (keep it to a few attribute reads)
    enabled = True

    def begin(self, ctx):
        pass

    def frame(self, ctx):
        pass

    def sample(self, ctx):
        pass

    def end(self, ctx):
        return []


class Item:
    """A drawn unit at the current sample: a text-like node (Text / Math / Icon, never its glyphs) or a leaf.

    node, alpha (effective opacity, ancestors included), hud (True = fixed, ignores the camera),
    clipped (inside a clip / mask / reveal: its box says nothing about what is visible), text (text-like),
    order (paint order: a higher one is drawn on top), top (its top-level ancestor), rect (screen box or None).
    """
    __slots__ = ("node", "alpha", "hud", "clipped", "text", "order", "top", "_ctx", "_rect")

    def __init__(self, ctx, node, alpha, hud, clipped, text, order, top):
        self.node, self.alpha, self.hud, self.clipped, self.text = node, alpha, hud, clipped, text
        self.order, self.top, self._ctx, self._rect = order, top, ctx, False

    @property
    def rect(self):
        if self._rect is False:
            self._rect = self._ctx.rect(self.node, self.hud)
        return self._rect


class Ctx:
    """What a probe sees. Per-sample data is computed lazily and shared, so ten probes cost one tree walk."""

    def __init__(self, scene, step, min_dur):
        from ..node import frame
        self.scene, self.step, self.min_dur = scene, step, min_dur
        self.W, self.H = frame.w / 2, frame.h / 2
        self.i, self.t, self.dirty = 0, 0.0, True
        self._reset()

    def _reset(self):
        self._items = self._texts = self._view = self._deep = None

    # ---------------------------------------------------------------- camera
    def view(self):
        """Matrix scene -> screen for nodes that follow the camera (fixed nodes use the identity)."""
        if self._view is None:
            x, y, zoom, rot = self.scene.camera._view()
            m = skia.Matrix()
            m.preScale(zoom, zoom)
            m.preRotate(rot)
            m.preTranslate(-x, y)
            self._view = m
        return self._view

    def home(self):
        """True while the camera sits at its home view (so anything off-frame is off-frame by layout)."""
        x, y, zoom, rot = self.scene.camera._view()
        return abs(x) < 0.5 and abs(y) < 0.5 and abs(zoom - 1.0) < 1e-3 and abs(rot) < 1e-3

    def matrix(self, node, hud=False):
        """Matrix node-local -> screen (parallax `depth` of the node's top-level ancestor included)."""
        m = node._world()
        if hud:
            return m
        if self._deep is None:
            self._deep = any("depth" in c.__dict__ for c in self.scene.root.children)
        if self._deep:
            from ..scene import _cam_matrix, _depth_of
            d = _depth_of(node)
            if d is not None and d != 1:
                return skia.Matrix.Concat(_cam_matrix(self.scene.camera._view_for(d)), m)
        return skia.Matrix.Concat(self.view(), m)

    def rect(self, node, hud=False):
        """Screen box of a node (its whole subtree), or None when it has no extent."""
        b = node._local_bounds()
        if b is None or b.width() < 1:
            return None
        return self.matrix(node, hud).mapRect(b)

    def inside(self, r, pad=0.0):
        """How far a screen rect pokes out of the frame (px, <= 0 when fully inside by `pad`) and on which side."""
        W, H = self.W - pad, self.H - pad
        ex = max(-W - r.left(), r.right() - W, -H - r.top(), r.bottom() - H)
        side = "left" if -W - r.left() == ex else "right" if r.right() - W == ex else "top" if -H - r.top() == ex \
            else "bottom"
        return ex, side

    def outside(self, r):
        """True when a screen rect is entirely outside the frame (parked off-screen, usually on purpose)."""
        return r.right() < -self.W or r.left() > self.W or r.bottom() < -self.H or r.top() > self.H

    # ---------------------------------------------------------------- content
    def tops(self):
        """[(node, hud)] for the visible top-level nodes (what the scene added or entered)."""
        s = self.scene
        return [(n, False) for n in s.root.children if n.visible] + [(n, True) for n in s.hud.children if n.visible]

    def items(self):
        """Every drawn unit (see Item) in paint order. Hidden nodes, nodes fainter than 2% and anything with
        `lint = False` are left out."""
        if self._items is None:
            from ..icons import Icon
            from ..mathtex import Math
            out = []

            def rec(n, a, hud, clipped, top):
                d = n.__dict__
                if not d["visible"] or d.get("_nolint") or d.get("lint") is False:
                    return
                a *= d["opacity"]
                if a < 0.02:
                    return
                clipped = clipped or d["clip"] is not None or d["mask"] is not None or d["reveal"] is not None
                kids = d["children"]
                if n.is_text or isinstance(n, (Math, Icon)):
                    out.append(Item(self, n, a, hud, clipped, True, len(out), top))
                    return
                if not kids:
                    out.append(Item(self, n, a, hud, clipped, False, len(out), top))
                    return
                if n._own_bounds() is not None:              # a node that paints itself AND has children
                    out.append(Item(self, n, a, hud, clipped, False, len(out), top))
                if any(c.z for c in kids):
                    kids = sorted(kids, key=lambda c: c.z)
                for c in kids:
                    rec(c, a, hud, clipped, top)
            for root, hud in ((self.scene.root, False), (self.scene.hud, True)):
                kids = root.children
                if any(c.z for c in kids):
                    kids = sorted(kids, key=lambda c: c.z)
                for c in kids:
                    rec(c, 1.0, hud, False, c)
            self._items = out
        return self._items

    def texts(self, min_alpha=0.35):
        """The readable text-like Items: opaque enough, not clipped, with a real screen box."""
        if self._texts is None:
            self._texts = [it for it in self.items() if it.text and not it.clipped and it.rect is not None]
        return [it for it in self._texts if it.alpha >= min_alpha]


class Track:
    """Collects per-sample hits and merges them into time spans:

        self.tr = Track()                       # in begin()
        self.tr.hit(key, ctx.t, value, rect)    # in sample(); key identifies the finding (use id(node) in it)
        for key, t0, t1, value, rect in self.tr.spans(ctx.step, ctx.min_dur): ...     # in end()

    value / rect of a span are those of its worst hit (largest value)."""

    def __init__(self):
        self.h = {}

    def hit(self, key, t, value=0.0, rect=None):
        self.h.setdefault(key, []).append((t, value, rect))

    def spans(self, step, min_dur=0.0):
        for key, hits in self.h.items():
            run = None
            for h in sorted(hits, key=lambda h: h[0]):
                if run is not None and h[0] - run[1] <= step * 1.5:
                    run[1] = h[0]
                    if h[1] > run[2][1]:
                        run[2] = h
                else:
                    if run is not None and run[1] - run[0] >= min_dur:
                        yield key, run[0], run[1], run[2][1], run[2][2]
                    run = [h[0], h[0], h]
            if run is not None and run[1] - run[0] >= min_dur:
                yield key, run[0], run[1], run[2][1], run[2][2]


_PROBES = None


def discover():
    """Every enabled Probe subclass defined in a module of this package, in report order."""
    global _PROBES
    if _PROBES is None:
        import importlib
        import pkgutil
        out = []
        for m in pkgutil.iter_modules(__path__):
            if m.name.startswith("_"):
                continue
            mod = importlib.import_module(f"{__name__}.{m.name}")
            for v in vars(mod).values():
                if isinstance(v, type) and issubclass(v, Probe) and v is not Probe and v.__module__ == mod.__name__ \
                        and v.enabled:
                    out.append(v)
        out.sort(key=lambda p: (p.order, p.__name__))
        _PROBES = out
    return _PROBES
