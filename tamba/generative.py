"""Generative graphics: vectorised noise, flow fields, organic blobs, ribbons, ridges, meshes and classic curves.

Everything here is a hero graphic in one line, deterministic (seeded) and seekable: frame t looks the same whether
the video is rendered from the start, in parallel chunks, or sampled by `tamba sheet --times`.
"""
from __future__ import annotations

import math

import numpy as np
import skia

from . import color as C
from .gl import draw_segments
from .node import Node, frame
from .shapes import Shape, Parametric, _smooth, TAU

# ------------------------------------------------------------------ noise
_F3, _G3 = 1.0 / 3.0, 1.0 / 6.0
_GRAD = np.array([[1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0], [1, 0, 1], [-1, 0, 1], [1, 0, -1], [-1, 0, -1],
                  [0, 1, 1], [0, -1, 1], [0, 1, -1], [0, -1, -1]], dtype=np.float64)
_PERM = {}


def _perm(seed):
    p = _PERM.get(seed)
    if p is None:
        base = np.random.default_rng(seed).permutation(256)
        p = _PERM[seed] = np.concatenate([base, base]).astype(np.int64)
    return p


def _simplex3(x, y, z, seed=0, grad=False):
    """3D simplex noise in about -1..1 (Gustavson), vectorised. grad=True also returns d/dx, d/dy."""
    perm = _perm(seed)
    s = (x + y + z) * _F3
    i, j, k = np.floor(x + s), np.floor(y + s), np.floor(z + s)
    t = (i + j + k) * _G3
    x0, y0, z0 = x - (i - t), y - (j - t), z - (k - t)
    xy, yz, xz = x0 >= y0, y0 >= z0, x0 >= z0
    i1 = xy & xz
    j1 = ~xy & yz
    k1 = ~(i1 | j1)
    i2 = xy | xz
    j2 = ~xy | yz
    k2 = ~(yz & xz)
    offs = ((0.0, 0.0, 0.0, 0, 0, 0),
            (i1 - _G3, j1 - _G3, k1 - _G3, i1, j1, k1),
            (i2 - 2 * _G3, j2 - 2 * _G3, k2 - 2 * _G3, i2, j2, k2),
            (1 - 3 * _G3, 1 - 3 * _G3, 1 - 3 * _G3, 1, 1, 1))
    ii, jj, kk = i.astype(np.int64) & 255, j.astype(np.int64) & 255, k.astype(np.int64) & 255
    n = np.zeros_like(x0)
    dx = np.zeros_like(x0) if grad else None
    dy = np.zeros_like(x0) if grad else None
    for ox, oy, oz, ai, aj, ak in offs:
        xs, ys, zs = x0 - ox, y0 - oy, z0 - oz
        g = _GRAD[perm[ii + np.asarray(ai, np.int64) + perm[jj + np.asarray(aj, np.int64) + perm[kk + np.asarray(ak, np.int64)]]] % 12]
        t0 = np.maximum(0.5 - xs * xs - ys * ys - zs * zs, 0.0)   # 0.5: no seams (0.6 leaks)
        t2 = t0 * t0
        t4 = t2 * t2
        gd = g[..., 0] * xs + g[..., 1] * ys + g[..., 2] * zs
        n += t4 * gd
        if grad:
            c = -8.0 * t2 * t0 * gd
            dx += c * xs + t4 * g[..., 0]
            dy += c * ys + t4 * g[..., 1]
    if grad:
        return 76.0 * n, 76.0 * dx, 76.0 * dy
    return 76.0 * n


def noise(x, y=0.0, t=0.0, octaves=1, seed=0):
    """Smooth simplex noise in about -1..1. x, y, t may be numbers or numpy arrays (broadcast together).

    noise(x / 300, y / 300, t * 0.2) gives features ~300 px wide that drift slowly. octaves=3 adds finer detail (fbm).
    """
    x, y, t = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float), np.asarray(t, float))
    out = np.zeros(x.shape)
    amp, f, norm = 1.0, 1.0, 0.0
    for o in range(max(1, int(octaves))):
        out = out + amp * _simplex3(x * f, y * f, t * f + o * 17.31, seed)
        norm += amp
        amp *= 0.5
        f *= 2.03
    out = out / norm
    return float(out) if out.ndim == 0 else out


def curl(x, y, t=0.0, scale=300.0, octaves=1, seed=0):
    """Divergence-free 2D flow from noise: returns (vx, vy, potential), |v| about 0..1. Particles that follow it
    swirl in smooth eddies without clumping; the potential is constant along each streamline (good for colour)."""
    x, y = np.asarray(x, float) / scale, np.asarray(y, float) / scale
    t = np.full_like(x, t) if np.ndim(t) == 0 else np.asarray(t, float)
    psi = np.zeros_like(x)
    gx = np.zeros_like(x)
    gy = np.zeros_like(x)
    amp, f, norm = 1.0, 1.0, 0.0
    for o in range(max(1, int(octaves))):
        n, dx, dy = _simplex3(x * f, y * f, t + o * 17.31, seed, grad=True)
        psi += amp * n
        gx += amp * f * dx
        gy += amp * f * dy
        norm += amp
        amp *= 0.5
        f *= 2.03
    k = 0.25 / norm
    return gy * k, -gx * k, psi / norm


def _lut(colors, color=None, n=256):
    ramp = [color, color] if color is not None else (list(colors) if colors else C.palette())
    return np.array(C.ramp(ramp, n), dtype=np.float32)


def _smoothstep(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


# ------------------------------------------------------------------ flow field
SIM_DT = 1.0 / 60.0
_STRIDE = 3          # trails keep one point every 3 simulation steps (20 per second)


class FlowField(Node):
    """Thousands of thin particles drifting through a smooth noise flow, each leaving a fading trail (GPU).

    FlowField(n=5000, radius=480)                      a round field; or size=(w, h) (default: the whole frame)
    eddy: px size of the swirls in the flow.  speed: px/s.  trail: seconds of tail.  line_width: px.
    evolve: how fast the flow itself changes.  octaves: 1 = calm, 2-3 = finer turbulence.
    swirl: adds rotation around the centre (1 = as fast as `speed`, negative = clockwise).
    pull: drift toward the centre (negative pushes out).  drift=(1, 0): a steady current (units of speed).
    Tween any of these for phases: ff.to(swirl=1.2, dur=3).
    by: colour along the palette by "flow" (each streamline keeps one colour) | "speed" | "angle" | "x" | "y" |
        "radius" | "random" | fn(x, y) -> 0..1.   colors=[..] or color="#hex" override the palette.
    field: fn(x, y, t) -> (vx, vy) arrays (about -1..1, scaled by speed) replaces the noise.
    density: 0..1 share of particles shown (tween 0 -> 1 to build up).  strength: per-line alpha.
    edge: soft fade near the border (fraction of the region).  add=True: overlaps brighten like light.
    window: radius (px) of a soft round opening; tween it 0 -> 500 to reveal the field from the centre,
    then -> 1300 to open it to the whole frame (use this rather than `mask`, which suits non-additive content).
    """

    _live = True
    _props = Node._props + ("speed", "eddy", "swirl", "pull", "evolve", "line_width", "density", "strength", "glow", "window", "drift")

    def __init__(self, n=5000, size=None, radius=None, eddy=340.0, speed=120.0, trail=1.0, line_width=1.3, colors=None,
                 color=None, by="flow", field=None, swirl=0.0, pull=0.0, evolve=0.06, octaves=2, life=(2.0, 6.0),
                 strength=0.7, glow=0.0, add=True, density=1.0, edge=0.18, window=None, drift=(0.0, 0.0), seed=0, **kw):
        self.n, self.radius, self.field, self.by, self.octaves, self.seed = int(n), radius, field, by, octaves, seed
        self.size = tuple(size) if size is not None else (frame.w + 160.0, frame.h + 160.0)
        self.eddy, self.speed, self.swirl, self.pull, self.evolve = eddy, speed, swirl, pull, evolve
        self.line_width, self.strength, self.glow, self.add, self.density, self.edge = line_width, strength, glow, add, density, edge
        self.window, self.drift = window, drift
        self.life = (float(life), float(life)) if np.ndim(life) == 0 else (float(life[0]), float(life[1]))
        self._lut = _lut(colors, color)
        self._K = max(2, int(round(trail / (SIM_DT * _STRIDE))) + 1)
        super().__init__(**kw)
        self._reset()
        self.always(lambda s, t: s._sim_to(t, True))

    def _own_bounds(self):
        w, h = (2 * self.radius, 2 * self.radius) if self.radius else self.size
        return skia.Rect.MakeLTRB(-w / 2, -h / 2, w / 2, h / 2)

    # ------------------------------------------------------------ simulation
    def _spawn(self, k):
        rng = self._rng
        if self.radius:
            r = self.radius * np.sqrt(rng.uniform(0.0, 1.0, k))
            a = rng.uniform(0.0, TAU, k)
            return np.c_[r * np.cos(a), r * np.sin(a)]
        w, h = self.size
        return np.c_[rng.uniform(-w / 2, w / 2, k), rng.uniform(-h / 2, h / 2, k)]

    def _reset(self):
        d = self.__dict__
        n, K = self.n, self._K
        d["_rng"] = np.random.default_rng(self.seed)
        pos = self._spawn(n)
        lo, hi = self.life
        d["_life"] = self._rng.uniform(lo, hi, n)
        d["_age"] = self._rng.uniform(0.0, 1.0, n) * d["_life"]
        d["_rank"] = self._rng.permutation(n) / max(n, 1)
        d["_pos"] = pos
        d["_hist"] = np.repeat(pos[None], K, axis=0).astype(np.float32)
        d["_head"] = K - 1
        d["_alive"] = np.full(n, K, dtype=np.int64)
        d["_val"] = np.zeros(n)
        d["_step"] = -int(K * _STRIDE + 30)          # warm up: trails are already full at t = 0
        while d["_step"] < 0:
            self._advance()

    def velocity(self, x, y, t):
        """Flow velocity (px/s) and colour value at points x, y (local px) and time t."""
        if self.field is not None:
            vx, vy = self.field(x, y, t)
            vx = np.broadcast_to(np.asarray(vx, float), x.shape) * self.speed
            vy = np.broadcast_to(np.asarray(vy, float), x.shape) * self.speed
            psi = None
        else:
            vx, vy, psi = curl(x, y, t * self.evolve, self.eddy, self.octaves, self.seed)
            vx, vy = vx * self.speed, vy * self.speed
        dx, dy = self.drift
        if dx or dy:
            vx = vx + dx * self.speed
            vy = vy + dy * self.speed
        if self.swirl or self.pull:
            r = np.hypot(x, y) + 1e-6
            f = r / (r + 60.0) * self.speed
            if self.swirl:
                vx = vx - y / r * self.swirl * f
                vy = vy + x / r * self.swirl * f
            if self.pull:
                vx = vx - x / r * self.pull * f
                vy = vy - y / r * self.pull * f
        return vx, vy, psi

    def _value(self, x, y, vx, vy, psi):
        by = self.by
        if callable(by):
            return np.clip(np.asarray(by(x, y), float), 0.0, 1.0)
        if by == "flow" and psi is not None:
            return np.clip(0.5 + psi * 0.9, 0.0, 1.0)
        if by == "speed":
            return np.clip(np.hypot(vx, vy) / (max(self.speed, 1e-6) * 1.2), 0.0, 1.0)
        if by == "angle":
            return 0.5 + 0.5 * np.sin(np.arctan2(vy, vx))
        w, h = (2 * self.radius, 2 * self.radius) if self.radius else self.size
        if by == "x":
            return np.clip(x / w + 0.5, 0.0, 1.0)
        if by == "y" or by == "flow":
            return np.clip(y / h + 0.5, 0.0, 1.0)
        if by == "radius":
            return np.clip(np.hypot(x, y) / (0.5 * max(w, h)), 0.0, 1.0)
        return self._rank

    def _advance(self):
        d = self.__dict__
        t = d["_step"] * SIM_DT
        p = d["_pos"]
        x, y = p[:, 0], p[:, 1]
        vx, vy, psi = self.velocity(x, y, t)
        d["_val"] = self._value(x, y, vx, vy, psi)
        p[:, 0] += vx * SIM_DT
        p[:, 1] += vy * SIM_DT
        d["_age"] += SIM_DT
        dead = d["_age"] > d["_life"]
        if self.radius:
            r = np.hypot(p[:, 0], p[:, 1])
            dead |= r > self.radius * 1.02
            if self.pull > 0:
                dead |= r < 4.0
        else:
            w, h = self.size
            dead |= (np.abs(p[:, 0]) > w / 2 + 2) | (np.abs(p[:, 1]) > h / 2 + 2)
        K = self._K
        rec = d["_step"] % _STRIDE == 0
        if rec:
            d["_head"] = (d["_head"] + 1) % K
            d["_alive"] += 1
        head = d["_head"]
        k = int(dead.sum())
        if k:
            new = self._spawn(k)
            p[dead] = new
            d["_age"][dead] = 0.0
            d["_life"][dead] = self._rng.uniform(self.life[0], self.life[1], k)
            d["_alive"][dead] = 0
            d["_hist"][:, dead] = new[None]
        d["_hist"][head] = p
        d["_step"] += 1

    def _sim_to(self, t, scene=False):
        target = int(round(t / SIM_DT))
        if scene:
            self.__dict__["_driven"] = True
        if target < self._step - 1:
            if not scene:        # a motion-blur sub-frame just before the current frame: keep the state
                return
            self._reset()
        steps = target - self._step
        for _ in range(max(0, min(steps, 100000))):
            self._advance()

    # ------------------------------------------------------------ drawing
    def _paint(self, canvas, a, rc):
        d = self.__dict__
        if not d.get("_driven"):        # not stepped by the scene (e.g. a still): catch up here
            self._sim_to(rc.t)
        K = self._K
        age, life = d["_age"], d["_life"]
        base = self.strength * _smoothstep(age / 0.6) * _smoothstep((life - age) / 0.9)
        p = d["_pos"]
        if self.radius:
            e = (self.radius - np.hypot(p[:, 0], p[:, 1])) / max(self.edge * self.radius, 1e-6)
        else:
            w, h = self.size
            m = max(self.edge * min(w, h), 1e-6)
            e = np.minimum(w / 2 - np.abs(p[:, 0]), h / 2 - np.abs(p[:, 1])) / m
        if self.window is not None:      # soft circular window (tween it to reveal / open up the field)
            wr = max(float(self.window), 1e-6)
            e = np.minimum(e, (wr - np.hypot(p[:, 0], p[:, 1])) / (self.edge * max(wr, 200.0)))
        base = base * _smoothstep(e) * np.clip((self.density - d["_rank"]) * 25.0, 0.0, 1.0)
        idx = np.nonzero(base > 0.004)[0]                       # cull invisible particles before the big arrays
        m = len(idx)
        if m == 0:
            return
        order = (d["_head"] + 1 + np.arange(K)) % K
        H = d["_hist"][:, idx][order]                           # (K, m, 2) oldest -> newest
        j = np.arange(K - 1, dtype=np.float32)[:, None]
        tail = ((j + 1.0) / (K - 1.0)) ** 1.4
        tail[-1] *= 0.6                                         # soften the leading tip
        al = (base[idx].astype(np.float32)[None, :] * tail) * (j >= (K - 1) - d["_alive"][idx][None, :])
        cols = self._lut[np.clip(d["_val"][idx] * 255, 0, 255).astype(np.int64)]
        data = np.empty((K - 1, m, 9), dtype=np.float32)
        data[..., 0], data[..., 1] = H[:-1, :, 0], H[:-1, :, 1]
        data[..., 2], data[..., 3] = H[1:, :, 0], H[1:, :, 1]
        data[..., 1] *= -1.0
        data[..., 3] *= -1.0
        data[..., 4:8] = cols[None]
        data[..., 7] *= al
        data[..., 8] = -self.line_width      # butt ends: consecutive pieces join without bright beads
        data = data.reshape(-1, 9)
        draw_segments(canvas, rc, data, alpha=a, glow=self.glow, add=self.add)


# ------------------------------------------------------------------ organic shapes
class Blob(Shape):
    """A living, noise-deformed closed curve: Blob(260, stroke=ACCENT, stroke_width=2).

    wobble: 0..1 how far the outline strays from a circle.  detail: how many lobes (1 = soft, 3 = busy).
    speed: how fast it morphs.  rings=12 draws nested contours (topographic look) coloured along `colors`
    (default: the palette); `spread` is the share of the radius the rings fill.  Tween r / wobble / speed.
    """

    _live = True
    _props = Shape._props + ("r", "wobble", "detail", "speed", "spread")
    _color_target = "stroke"

    def __init__(self, r=240.0, wobble=0.2, detail=0.7, speed=0.25, rings=1, spread=0.85, colors=None, n=200,
                 seed=0, **kw):
        self.__dict__.update(r=r, wobble=wobble, detail=detail, speed=speed, rings=int(rings), spread=spread,
                             colors=colors, n=int(n), seed=seed)
        if "stroke" not in kw and "fill" not in kw and "color" not in kw:
            kw["stroke"] = C.ACCENT
        kw.setdefault("stroke_width", 2.0)
        super().__init__(**kw)
        self._shape(0.0)

    def outline(self, t=0.0, k=0):
        """(n, 2) points of ring k at time t (local px)."""
        th = np.linspace(0.0, TAU, self.n, endpoint=False)
        rr = self.r * (1.0 - self.spread * k / max(self.rings, 1))
        z = t * self.speed + self.seed * 7.13 + k * 0.11
        d = self.detail
        nz = noise(np.cos(th) * d, np.sin(th) * d, z, seed=self.seed)
        rad = rr * (1.0 + self.wobble * nz)
        return np.c_[np.cos(th) * rad, np.sin(th) * rad]

    def _shape(self, t):
        self.path = _smooth(self.outline(t), closed=True)

    def _paint(self, canvas, a, rc):
        self._shape(rc.t)
        if self.rings <= 1:
            return super()._paint(canvas, a, rc)
        cols = C.ramp(self.colors or C.palette(), self.rings)
        sw = self.stroke_width
        for k in range(self.rings):
            p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=sw)
            p.setColor4f(C.sk(cols[self.rings - 1 - k], a * self.stroke_opacity))
            canvas.drawPath(_smooth(self.outline(rc.t, k), closed=True), p)


class _Lines(Node):
    """Base for generators that draw many smooth open lines each frame (with Skia: exact AA, no overlap beads)."""

    _live = True

    def _lines(self, t):
        raise NotImplementedError

    def _draw_lines(self, canvas, a, lines, cols, widths, fills=None):
        for i, pts in enumerate(lines):
            path = _smooth(pts) if len(pts) < 400 else _poly_y(pts)
            if fills is not None and fills[i] is not None:
                f = skia.Path(path)
                f.lineTo(float(pts[-1][0]), 1e5)
                f.lineTo(float(pts[0][0]), 1e5)
                f.close()
                canvas.drawPath(f, skia.Paint(AntiAlias=True, Color4f=C.sk(fills[i], 1.0)))
            p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=float(widths[i]))
            p.setStrokeCap(skia.Paint.kRound_Cap)
            p.setStrokeJoin(skia.Paint.kRound_Join)
            p.setColor4f(C.sk(cols[i], a))
            canvas.drawPath(path, p)


def _poly_y(pts):
    p = skia.Path()
    p.addPoly([skia.Point(float(x), float(-y)) for x, y in pts], False)
    return p


class Ribbon(_Lines):
    """A silk ribbon of many fine lines that flows and twists: Ribbon(width=1500, lines=48).

    amp: px the ribbon wanders up and down.  thickness: px between its edges (it twists through zero).
    speed: how fast it moves.  wave: px length of its bends.  colors: ramp across the ribbon (default palette).
    line_width / strength (alpha) of each line.  draw_end 0..1 reveals it left -> right.
    """

    _props = Node._props + ("amp", "thickness", "speed", "wave", "draw_end", "strength", "line_width")

    def __init__(self, width=1500.0, lines=40, amp=170.0, thickness=380.0, wave=520.0, speed=0.18, colors=None,
                 line_width=1.3, strength=0.75, draw_end=1.0, samples=160, seed=0, **kw):
        self.__dict__.update(w=float(width), lines=int(lines), amp=amp, thickness=thickness, wave=wave, speed=speed,
                             colors=colors, line_width=line_width, strength=strength, draw_end=draw_end,
                             samples=int(samples), seed=seed)
        super().__init__(**kw)

    def _own_bounds(self):
        h = self.amp * 2 + self.thickness
        return skia.Rect.MakeLTRB(-self.w / 2, -h / 2, self.w / 2, h / 2)

    def _lines(self, t):
        m = max(2, int(self.samples * max(0.0, min(1.0, self.draw_end))))
        x = np.linspace(-self.w / 2, -self.w / 2 + self.w * max(0.0, min(1.0, self.draw_end)), m)
        u = x / self.wave
        z = t * self.speed
        env = np.sin(np.clip((x / self.w + 0.5), 0, 1) * math.pi) ** 0.6
        centre = self.amp * noise(u, 0.0, z, octaves=2, seed=self.seed) * env
        half = 0.5 * self.thickness * noise(u * 0.7, 4.0, z * 0.8, seed=self.seed + 1) * (0.35 + 0.65 * env)
        k = np.linspace(-1.0, 1.0, self.lines)[:, None]
        y = centre[None, :] + half[None, :] * k
        return np.stack([np.broadcast_to(x, y.shape), y], axis=-1)

    def _paint(self, canvas, a, rc):
        if self.draw_end <= 0:
            return
        L = self._lines(rc.t)
        n = len(L)
        cols = [C.alpha(c, self.strength) for c in C.ramp(self.colors or C.palette(), n)]
        self._draw_lines(canvas, a, L, cols, [self.line_width] * n)


class Ridges(_Lines):
    """Stacked hills of noise, front lines hiding the ones behind (a 'pulsar' / terrain plot): Ridges(lines=40).

    width / height: px of the block.  amp: px peak height.  focus: 0..1 how much the peaks gather in the middle.
    speed: how fast the terrain flows.  colors: ramp back -> front, or color= one colour.
    """

    _props = Node._props + ("amp", "speed", "focus", "line_width")

    def __init__(self, width=1100.0, height=640.0, lines=40, amp=150.0, focus=0.75, speed=0.25, colors=None,
                 color=None, line_width=1.6, samples=180, seed=0, **kw):
        self.__dict__.update(w=float(width), h=float(height), lines=int(lines), amp=amp, focus=focus, speed=speed,
                             colors=colors, color=color, line_width=line_width, samples=int(samples), seed=seed)
        super().__init__(**kw)

    def _own_bounds(self):
        return skia.Rect.MakeLTRB(-self.w / 2, -self.h / 2 - self.amp, self.w / 2, self.h / 2)

    def _lines(self, t):
        x = np.linspace(-self.w / 2, self.w / 2, self.samples)
        rows = np.linspace(self.h / 2, -self.h / 2, self.lines)            # back (top) -> front (bottom)
        X, R = np.meshgrid(x, np.arange(self.lines))
        bump = np.exp(-(X / (self.w * 0.22)) ** 2)
        env = (1.0 - self.focus) * 0.35 + self.focus * bump
        n = noise(X / 170.0, R * 0.45, t * self.speed, octaves=2, seed=self.seed)
        y = rows[:, None] + self.amp * env * np.maximum(n + 0.25, 0.0) ** 1.4
        return np.stack([X, y], axis=-1)

    def _paint(self, canvas, a, rc):
        L = self._lines(rc.t)
        n = len(L)
        cols = [self.color] * n if self.color is not None else C.ramp(self.colors or C.palette(), n)
        canvas.save()
        b = self._own_bounds()
        canvas.clipRect(skia.Rect.MakeLTRB(b.left() - 20, b.top() - 20, b.right() + 20, b.bottom() + 20))
        self._draw_lines(canvas, a, L, cols, [self.line_width] * n, fills=[C.BG] * n)
        canvas.restore()


# ------------------------------------------------------------------ classic curves
class Lissajous(Parametric):
    """Lissajous figure x = sin(a t + phase), y = sin(b t): Lissajous(3, 2, size=600). Tween `phase` to spin it."""

    def __init__(self, a=3, b=2, phase=math.pi / 2, size=600.0, **kw):
        self.a_, self.b_, self.size_ = a, b, size
        self.__dict__["_phase_v"] = phase
        kw.setdefault("n", 900)
        kw.setdefault("stroke_width", 2.0)
        super().__init__(lambda t: (np.sin(self.a_ * t + self._phase_v) * self.size_ / 2,
                                    np.sin(self.b_ * t) * self.size_ / 2), t=(0.0, TAU), **kw)

    @property
    def phase(self):
        return self.__dict__["_phase_v"]

    @phase.setter
    def phase(self, v):
        self.__dict__["_phase_v"] = v
        self.points = self._sample()


class Rose(Parametric):
    """Rose curve r = cos(k t): Rose(5/3, size=600) — k = p/q gives p petals (closed after q turns)."""

    def __init__(self, k=5 / 3, size=600.0, **kw):
        from fractions import Fraction
        q = Fraction(k).limit_denominator(24).denominator
        turns = q * (1 if (Fraction(k).limit_denominator(24).numerator * q) % 2 else 2)
        kw.setdefault("n", 300 * turns)
        kw.setdefault("stroke_width", 2.0)
        super().__init__(lambda t: (np.cos(k * t) * np.cos(t) * size / 2, np.cos(k * t) * np.sin(t) * size / 2),
                         t=(0.0, math.pi * turns), **kw)


class Spiro(Parametric):
    """Spirograph (hypotrochoid): a wheel of radius r rolling inside one of radius R, pen at distance d.
    Spiro(R=5, r=3, d=5, size=600) — integer R, r give a closed figure."""

    def __init__(self, R=5, r=3, d=5, size=600.0, **kw):
        g = math.gcd(int(R), int(r)) if float(R).is_integer() and float(r).is_integer() else 1
        turns = int(r // g) if g else 1
        ext = (R - r) + d
        k = size / 2 / max(ext, 1e-6)
        kw.setdefault("n", 400 * max(1, turns))
        kw.setdefault("stroke_width", 2.0)
        super().__init__(lambda t: (((R - r) * np.cos(t) + d * np.cos((R - r) / r * t)) * k,
                                    ((R - r) * np.sin(t) - d * np.sin((R - r) / r * t)) * k),
                         t=(0.0, TAU * max(1, turns)), **kw)
