"""Review tools around the lint: see what a report talks about, and measure what geometry cannot.

Guides(report)          .draw(canvas, rc, scene) after scene._draw: title-safe lines + a numbered box per finding
                        active at rc.t (red "!", amber "~"); boxes are re-measured live at that frame
moments(report, n)      [(t, [finding numbers])]: at most n frames that show the findings, problems first
pixels(scene_cls)       [Issue]: ink touching the frame border for 1s+, measured on small rendered frames
checks()                one line per check: name, severities, what it catches (`tamba list checks`)
Finding numbers are 1-based positions in report.issues; images and printed legends use the same numbers.
"""
from __future__ import annotations

import re

import numpy as np
import skia

from .lint import Ctx, Issue, Track, discover
from .node import frame

_COL = {"!": skia.Color(255, 70, 70), "~": skia.Color(255, 180, 40)}
_SAFE = skia.Color(90, 200, 255, 120)
PIXEL = "pixel-edge"


def _norm(msg):
    return re.sub(r"\d+(?:\.\d+)?", "#", msg)


class Guides:
    """Debug overlay for a lint Report (see module doc). step = the report's sample spacing (seconds)."""

    def __init__(self, report, step=0.25):
        self.step = step
        self.items = [(k, i) for k, i in enumerate(report.issues, 1) if i.sev in _COL and i.rects]
        self.last = None
        self._font = None

    def active(self, t):
        """[(number, Issue)] whose time span covers t (findings without a time are always active)."""
        p = self.step * 0.5 + 1e-6
        return [(k, i) for k, i in self.items
                if i.t0 is None or i.t0 - p <= t <= (i.t1 if i.t1 is not None else i.t0) + p]

    def changed(self, t):
        """True when the set of active findings differs from the one last drawn (the frame must be redrawn)."""
        return self.items and tuple(k for k, _ in self.active(t)) != self.last

    def legend(self, t):
        return [f"  #{k} {i.line()}" for k, i in self.active(t)]

    def _live(self, scene, rc, act):
        """Re-run the probes behind the active findings on this very frame (min_dur 0): their boxes, now."""
        want = {i.probe for _, i in act}
        out = {}
        ctx = Ctx(scene, self.step, 0.0)
        ctx.i, ctx.t, ctx.dirty = rc.frame, rc.t, True
        ctx.frames, ctx.seconds = rc.frame + 1, rc.t
        for P in discover():
            if P.name not in want:
                continue
            try:
                p = P()
                p.begin(ctx)
                ctx._reset()
                if p.every_frame:
                    p.frame(ctx)
                p.sample(ctx)
                for x in p.end(ctx) or ():
                    if x.rects:
                        out.setdefault((P.name, _norm(x.msg)), []).extend(x.rects)
            except Exception:
                pass
        return out

    def draw(self, canvas, rc, scene):
        act = self.active(rc.t)
        self.last = tuple(k for k, _ in act)
        W, H, s = frame.w / 2, frame.h / 2, rc.scale
        px = max(1.0, 2.0 * min(frame.w, frame.h) * s / 1080) / s          # ~2px at 1080p, 1px on small frames
        canvas.save()
        canvas.resetMatrix()
        canvas.scale(s, s)
        canvas.translate(W, H)
        line = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=px * 0.6, Color=_SAFE)
        canvas.drawRect(skia.Rect.MakeLTRB(-W * 0.9, -H * 0.9, W * 0.9, H * 0.9), line)
        if act:
            live = self._live(scene, rc, act)
            small = min(frame.w, frame.h) * s < 400                         # a contact-sheet cell: number only
            fs = max(10.0, 0.017 * min(frame.w, frame.h) * s) / s
            if self._font is None or abs(self._font.getSize() - fs) > 1e-3:
                self._font = skia.Font(skia.Typeface.MakeFromName("Arial", skia.FontStyle.Bold()), fs)
            font = self._font
            box = skia.Rect.MakeLTRB(-W + px, -H + px, W - px, H - px)
            for k, i in act:
                rs = live.get((i.probe, _norm(i.msg)))
                p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=px, Color=_COL[i.sev])
                if rs is None:          # not measurable live: the box where the report saw it, dashed
                    rs = i.rects
                    p.setPathEffect(skia.DashPathEffect.Make([6 * px, 4 * px], 0))
                first = None
                for r in rs:
                    r = skia.Rect.MakeLTRB(*r)
                    if not r.intersect(box):
                        continue
                    canvas.drawRect(r, p)
                    first = r if first is None else first
                if first is None:
                    continue
                lab = str(k) if small else f"{k} {i.probe or ''}".strip()
                tw, th = font.measureText(lab) + fs * 0.6, fs * 1.35
                x = min(max(first.left(), -W), W - tw)
                y = first.top() - th if first.top() - th >= -H else min(first.bottom(), H - th)
                canvas.drawRect(skia.Rect.MakeXYWH(x, y, tw, th), skia.Paint(Color=skia.Color(0, 0, 0, 200)))
                canvas.drawString(lab, x + fs * 0.3, y + fs * 1.02, font, skia.Paint(AntiAlias=True, Color=_COL[i.sev]))
        canvas.restore()


def moments(report, n=8):
    """[(t, [numbers])]: the middle of each finding's span, problems first; a finding whose span already contains a
    picked moment joins it instead of adding a frame. At most n moments, in time order."""
    picks, end = [], max(0.0, report.seconds - 1.0 / report.fps)
    for k, i in enumerate(report.issues, 1):
        if i.sev not in _COL or i.t0 is None:
            continue
        t1 = i.t1 if i.t1 is not None else i.t0
        for p in picks:
            if i.t0 - 1e-6 <= p[0] <= t1 + 1e-6:
                p[1].append(k)
                break
        else:
            if len(picks) < n:
                picks.append((min(end, (i.t0 + t1) / 2), [k]))
    return sorted(picks, key=lambda p: p[0])


# ------------------------------------------------------------------ pixel pass
def _blank(scene, canvas, rc):
    """Draw the scene's empty frame (background, vignette ...) to compare real frames with."""
    root, hud, tx = scene.root, scene.hud, scene._tx
    scene.root, scene.hud, scene._tx = type(root)(), type(hud)(), None
    try:
        scene._draw(canvas, rc)
    finally:
        scene.root, scene.hud, scene._tx = root, hud, tx


def pixels(scene_cls, gpu=True, width=480, every=0.5, min_dur=1.0, bleed=0.6):
    """Ground truth that bounds cannot give (stroke width, glow, GPU-drawn nodes): renders small frames (`width` px
    on the long side, one per `every` s) and reports ink touching the frame border for min_dur s or more, as "~".
    Full-bleed on purpose is skipped: an edge more than `bleed` covered by anything off the background colour
    (a backdrop), or content on 3-4 edges at once (a field filling the frame). So are 1-2 px specks."""
    from .renderer import Target
    from .scene import RC
    scene = scene_cls()
    sw, sh = scene.size
    s = width / max(sw, sh)
    w, h = int(round(sw * s)), int(round(sh * s))
    tgt = Target(w, h, gpu)
    rc = RC()
    rc.scale, rc.gl = s, tgt.gl
    every_f = max(1, int(round(every * scene.fps)))
    tr, ref = Track(), []

    def strips(a):
        return {"top": a[0], "bottom": a[-1], "left": a[:, 0], "right": a[:, -1]}

    def sink(i, t, dirty, k=0, n=1):
        if i % every_f or k != n - 1:
            return
        rc.t, rc.frame = t, i
        if not ref:
            _blank(scene, tgt.canvas, rc)
            ref.append(strips(tgt.snapshot().toarray()[..., :3].astype(np.int16)))
        scene._draw(tgt.canvas, rc)
        a = strips(tgt.snapshot().toarray()[..., :3].astype(np.int16))
        diff = {side: np.abs(e - ref[0][side]).max(axis=1) for side, e in a.items()}
        touched = {side: float((d > 3).mean()) for side, d in diff.items()}
        if sum(c > 0.1 for c in touched.values()) >= 3:
            return              # content on 3-4 sides at once: a field / backdrop filling the frame, on purpose
        for side, d in diff.items():
            ink = d > 24
            if ink.sum() < 3 or touched[side] > bleed:
                continue
            if np.count_nonzero(np.diff((d > 3).astype(np.int8)) == 1) > 6:
                continue        # many separate crossings: a texture / field (lines, particles), not an object
            at = np.flatnonzero(ink)
            tr.hit(side, t, float(ink.mean()), (at[0], at[-1] + 1))

    scene._run(sink)
    W, H, out = sw / 2, sh / 2, []
    for side, t0, t1, cov, (lo, hi) in tr.spans(every, min_dur):
        a, b = lo / s, hi / s
        r = {"top": (a - W, -H, b - W, -H + 14), "bottom": (a - W, H - 14, b - W, H),
             "left": (-W, a - H, -W + 14, b - H), "right": (W - 14, a - H, W, b - H)}[side]
        x = Issue("~", f"ink touches the {side} edge ({cov:.0%} of it)", t0, t1, [r])
        x.probe = PIXEL
        out.append(x)
    return out


# ------------------------------------------------------------------ listing
_BUILTIN = [("timing", "!~", "build() runs past `duration` (!), or ends 2s+ before it: a static hold (~)."),
            (PIXEL, "~", "Ink touching the frame border for 1s+, on rendered frames (only with check --pixels).")]


def checks():
    """`tamba list checks`: every probe's name, the severities it can raise and the first line of its docstring."""
    import inspect
    rows = []
    for P in discover():
        sev = getattr(P, "sevs", None)
        if not sev:
            try:
                found = set(re.findall(r"""Issue\(\s*["']([!~i])["']""", inspect.getsource(P)))
            except Exception:
                found = set()
            sev = "".join(c for c in "!~i" if c in found) or "?"
        rows.append((P.name, sev, (inspect.getdoc(P) or "").split("\n")[0]))
    rows += _BUILTIN
    n = max(len(r[0]) for r in rows)
    return "\n".join(f"{a:{n}s}  {b:3s} {c}" for a, b, c in rows)
