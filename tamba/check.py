"""Lint: runs a scene without drawing a pixel and reports what is wrong with it, as a few lines of text.

The checks themselves live in tamba/lint/ (one Probe class each, discovered automatically). This module is the
driver: run() executes the scene once, feeds every probe and returns a Report.
"""
from __future__ import annotations

import os

from .lint import Ctx, Issue, discover
from .node import frame


class Report:
    """Result of a lint run. issues: every finding (Issue), problems first; text(): the printable report."""

    def __init__(self, scene, name, frames, nodes, issues, src=None):
        self.scene, self.name, self.frames, self.nodes, self.issues, self.src = scene, name, frames, nodes, issues, src
        self.fps = scene.fps
        self.seconds = frames / scene.fps
        self.size = (int(frame.w), int(frame.h))

    problems = property(lambda s: [i for i in s.issues if i.sev == "!"])
    advice = property(lambda s: [i for i in s.issues if i.sev == "~"])
    ok = property(lambda s: not s.problems)

    def header(self):
        return (f"{self.name}: {self.seconds:.2f}s, {self.frames} frames @ {self.fps}fps, {self.size[0]}x"
                f"{self.size[1]}, {self.nodes} nodes")

    def text(self, timeline=False):
        lines = [self.header()] + [i.line() for i in self.issues if i.sev != "i"]
        if self.ok:
            lines.append("OK no problems found")
        if timeline:
            lines += [i.line() for i in self.issues if i.sev == "i"]
            for a, b, what in self.scene._log:
                lines.append(f"  {a:5.2f}-{b:5.2f}  {what if len(what) <= 96 else what[:93] + '...'}")
        return "\n".join(lines)

    def as_dict(self):
        return {"scene": self.name, "seconds": self.seconds, "frames": self.frames, "fps": self.fps,
                "size": list(self.size), "nodes": self.nodes, "ok": self.ok,
                "issues": [i.as_dict() for i in self.issues]}


def names():
    """Every check name accepted by only= / skip=: the probes, plus the built-in "timing" and "pixel-edge"."""
    return [P.name for P in discover()] + ["timing", "pixel-edge"]


def wanted(name, only=None, skip=None):
    """True when check `name` runs under only= / skip= (lists of names; an unknown name raises ValueError)."""
    bad = sorted(set(only or ()).union(skip or ()) - set(names()))
    if bad:
        raise ValueError(f"unknown check {', '.join(bad)}; valid: {', '.join(names())}")
    return (not only or name in only) and name not in (skip or ())


def run(scene_cls, step=0.25, min_dur=1.0, probes=None, only=None, skip=None) -> Report:
    """Execute the scene (nothing is drawn) and collect every probe's findings.

    step = seconds between layout samples; min_dur = how long a layout problem must last to be reported
    (shorter ones are entrances, exits and things passing each other). probes = Probe classes (default: all).
    only / skip = check names to keep / drop (see names()).
    """
    scene = scene_cls()
    every = max(1, int(round(step * scene.fps)))
    ctx = Ctx(scene, step, min_dur)
    off = set(getattr(scene, "lint_ignore", ()) or ())
    ps = [P() for P in (discover() if probes is None else probes) if P.name not in off and wanted(P.name, only, skip)]
    for p in ps:
        p.begin(ctx)
    fast = [p for p in ps if p.every_frame]
    count = [0]

    def sink(i, t, dirty):
        ctx.i, ctx.t, ctx.dirty = i, t, dirty
        if fast:
            ctx._reset()
            for p in fast:
                p.frame(ctx)
        if i % every:
            return
        ctx._reset()
        for p in ps:
            p.sample(ctx)
        count[0] = max(count[0], sum(1 for _ in scene.root.walk()) + sum(1 for _ in scene.hud.walk()))

    n = scene._run(sink)
    ctx.frames, ctx.seconds = n, n / scene.fps
    found = []
    if scene.duration is not None and scene.t > scene.duration + 1e-6:
        found.append(Issue("!", f"build() runs {scene.t:.2f}s but duration={scene.duration:g}s: the last "
                                f"{scene.t - scene.duration:.2f}s are cut off"))
    if scene.duration is not None and scene.t < scene.duration - 2.0:
        found.append(Issue("~", f"build() ends at {scene.t:.2f}s; the final {scene.duration - scene.t:.1f}s are a "
                                f"static hold"))
    if "timing" in off or not wanted("timing", only, skip):
        found = []
    for x in found:
        x.probe = "timing"
    for p in ps:
        for x in p.end(ctx) or ():
            x.probe = p.name
            found.append(x)
    rank = {"!": 0, "~": 1, "i": 2}
    found.sort(key=lambda x: rank.get(x.sev, 3))             # stable: probe order, then each probe's own order
    return Report(scene, scene_cls.__name__, n, count[0], found, getattr(scene_cls, "_src", None))


def check(scene_cls, step=0.25, min_dur=1.0, timeline=False) -> str:
    """Run the scene (no rendering) and report problems ("!") and advice ("~") as text."""
    return run(scene_cls, step, min_dur).text(timeline)


def issues(scene_cls, report=None) -> str:
    """What is printed after every render: the problems, timing notes, and how many suggestions `check` has.
    report = a run() of this scene already made (else it runs here)."""
    rep = report or run(scene_cls)
    lines = [i.line() for i in rep.issues if i.sev == "!" or i.probe == "timing"]
    more = sum(1 for i in rep.issues if i.sev == "~" and i.probe != "timing")
    if more:
        f = rep.src or "FILE"
        try:
            f = f if os.path.relpath(f).startswith("..") else os.path.relpath(f).replace(os.sep, "/")
        except ValueError:          # on another drive (Windows)
            pass
        f = f'"{f}"' if " " in f else f
        lines.append(f"~ {more} suggestion{'s' if more > 1 else ''}: python -m tamba check {f}")
    return "\n".join(lines)
