"""Layout lint: finds text that leaves the frame or overlaps other text — without rendering a pixel.

Lets an agent verify a scene from a few lines of text instead of looking at images.
"""
from __future__ import annotations

import skia

from .node import frame
from .scene import Scene


def _label(n):
    s = getattr(n, "plain", None) or getattr(n, "icon", None) or " ".join(getattr(n, "tex", []) or []) or type(n).__name__
    s = s.replace("\n", " ")
    return repr(s if len(s) <= 34 else s[:31] + "...")


def _targets(scene):
    """(node, effective_opacity, in_hud) for every visible text-like node."""
    from .mathtex import Math
    from .icons import Icon
    out = []

    def rec(n, a, hud):
        if not n.visible:
            return
        a *= n.opacity
        if a < 0.35:
            return
        if n.__dict__.get("_nolint"):
            return
        if n.is_text or isinstance(n, (Math, Icon)):
            out.append((n, hud))
            return
        for c in n.children:
            rec(c, a, hud)
    rec(scene.root, 1.0, False)
    rec(scene.hud, 1.0, True)
    return out


def _screen_rect(scene, n, hud):
    b = n._local_bounds()
    if b is None or b.width() < 1:
        return None
    m = n._world()
    if not hud:
        cam = scene.camera
        cm = skia.Matrix()
        cm.preScale(cam.zoom, cam.zoom)
        cm.preRotate(cam.rotation)
        cm.preTranslate(-cam.x, cam.y)
        m = skia.Matrix.Concat(cm, m)
    if n.clip is not None or (n.parent is not None and n.parent.clip is not None):
        return None
    return m.mapRect(b)


def _spans(times, step):
    """Merge sample times into (start, end) runs."""
    runs = []
    for t in sorted(times):
        if runs and t - runs[-1][1] <= step * 1.5:
            runs[-1][1] = t
        else:
            runs.append([t, t])
    return runs


def check(scene_cls, step=0.25, min_dur=1.0, timeline=False) -> str:
    """Run the scene (no rendering) and report layout problems that persist for at least min_dur seconds."""
    scene = scene_cls()
    every = max(1, int(round(step * scene.fps)))
    W, H = frame.w / 2, frame.h / 2
    off, over, tight = {}, {}, {}
    count = {"nodes": 0}

    def sink(i, t, dirty):
        if i % every:
            return
        items = []
        for n, hud in _targets(scene):
            r = _screen_rect(scene, n, hud)
            if r is None:
                continue
            items.append((n, r))
            l, tp, rt, bt = r.left(), r.top(), r.right(), r.bottom()
            if rt < -W or l > W or bt < -H or tp > H:
                continue  # fully outside: probably waiting off-screen on purpose
            ex = max(-W - l, rt - W, -H - tp, bt - H)
            if ex > 3:
                side = "left" if -W - l == ex else "right" if rt - W == ex else "top" if -H - tp == ex else "bottom"
                off.setdefault((id(n), _label(n), side), []).append((t, ex))
            elif ex > -22:
                tight.setdefault((id(n), _label(n)), []).append(t)
        for a in range(len(items)):
            na, ra = items[a]
            for b in range(a + 1, len(items)):
                nb, rb = items[b]
                ix = min(ra.right(), rb.right()) - max(ra.left(), rb.left())
                iy = min(ra.bottom(), rb.bottom()) - max(ra.top(), rb.top())
                if ix > 4 and iy > 4:
                    small = min(ra.width() * ra.height(), rb.width() * rb.height())
                    if ix * iy > 0.04 * small:
                        over.setdefault((id(na), id(nb), _label(na), _label(nb)), []).append(t)
        count["nodes"] = max(count["nodes"], sum(1 for _ in scene.root.walk()) + sum(1 for _ in scene.hud.walk()))

    n = scene._run(sink)
    dur = n / scene.fps
    lines = [f"{scene_cls.__name__}: {dur:.2f}s, {n} frames @ {scene.fps}fps, {int(frame.w)}x{int(frame.h)}, "
             f"{count['nodes']} nodes"]
    if scene.duration is not None and scene.t > scene.duration + 1e-6:
        lines.append(f"! build() runs {scene.t:.2f}s but duration={scene.duration:g}s: the last "
                     f"{scene.t - scene.duration:.2f}s are cut off")
    if scene.duration is not None and scene.t < scene.duration - 2.0:
        lines.append(f"~ build() ends at {scene.t:.2f}s; the final {scene.duration - scene.t:.1f}s are a static hold")
    issues = 0
    for (_, lab, side), hits in off.items():
        for s, e in _spans([t for t, _ in hits], step):
            if e - s >= min_dur:
                px = max(x for t, x in hits if s <= t <= e)
                lines.append(f"! {lab} runs off the {side} edge by {px:.0f}px  ({s:.1f}s-{e:.1f}s)")
                issues += 1
    for (_, _, la, lb), hits in over.items():
        for s, e in _spans(hits, step):
            if e - s >= min_dur:
                lines.append(f"! {la} overlaps {lb}  ({s:.1f}s-{e:.1f}s)")
                issues += 1
    for (_, lab), hits in tight.items():
        for s, e in _spans(hits, step):
            if e - s >= max(min_dur, 1.5):
                lines.append(f"~ {lab} sits within 22px of the frame edge  ({s:.1f}s-{e:.1f}s)")
    if not issues:
        lines.append("OK no off-frame or overlapping text")
    if timeline:
        for a, b, what in scene._log:
            lines.append(f"  {a:5.2f}-{b:5.2f}  {what if len(what) <= 96 else what[:93] + '...'}")
    return "\n".join(lines)


def issues(scene_cls) -> str:
    """Only the problems (lines starting with '!' and timing notes) — printed after every render."""
    rep = check(scene_cls).split("\n")[1:]
    return "\n".join(l for l in rep if l.startswith("!") or l.startswith("~ build"))
