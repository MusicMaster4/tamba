"""Point clouds and long glowing curves — tens of thousands of marks per frame on the GPU."""
from __future__ import annotations

import inspect
import math

import numpy as np
import skia

from . import color as C
from .gl import draw_segments
from .node import Node


def project(xyz, yaw=0.0, pitch=60.0):
    """Orthographic 3D -> 2D. yaw spins around the vertical (z) axis, pitch tilts the view (90 = top-down... 0 = side)."""
    p = np.asarray(xyz, dtype=float)
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    cp, sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    xr = p[..., 0] * cy - p[..., 1] * sy
    yr = p[..., 0] * sy + p[..., 1] * cy
    return np.stack([xr, yr * cp + p[..., 2] * sp], axis=-1)


class Points(Node):
    """Points(src, size=3, colors=None, glow=0, connect=False, unit=1)

    src: array (N, 2) or (N, 3), or fn(t) -> array (or (array, values)). 3-column data is 3D: it is projected
         with .yaw / .pitch (degrees), which you can tween or drive with always().
    unit: pixels per data unit.   size: dot diameter / line width in px (number or per-point array).
    colors: ramp (default: the scene palette) mapped over `values` (0..1 per point; default = position in the array).
            color="#hex" paints everything one colour.
    connect=True joins consecutive points into one curve (attractors, orbits, 3D graphs).
    draw_end: 0..1 fraction of the points shown (tween it to draw the curve on).
    tail: 0..1 — fade the older part of the array toward transparent (comet trails).
    add=True makes overlaps brighten (light-like); glow adds a halo.
    """

    _live = True
    _props = Node._props + ("yaw", "pitch", "draw_end", "tail", "size", "glow", "unit")

    def __init__(self, src, size=3.0, colors=None, color=None, values=None, glow=0.0, connect=False, unit=1.0,
                 yaw=0.0, pitch=60.0, add=True, draw_end=1.0, tail=0.0, bounds=None, **kw):
        self.src = src
        self._argc = len(inspect.signature(src).parameters) if callable(src) else 0
        self.size, self.glow, self.connect, self.unit, self.add = size, glow, connect, unit, add
        self.yaw, self.pitch, self.draw_end, self.tail = yaw, pitch, draw_end, tail
        self.values = values
        ramp = [color, color] if color is not None else (list(colors) if colors else C.palette())
        self._lut = np.array(C.ramp(ramp, 256), dtype=np.float32)
        self._b = bounds
        super().__init__(**kw)

    def _own_bounds(self):
        if self._b is None:
            return None
        w, h = self._b
        return skia.Rect.MakeLTRB(-w / 2, -h / 2, w / 2, h / 2)

    def points(self, t=0.0):
        """Current projected points in local px (y up) and their 0..1 colour values."""
        src = self.src
        out = (src(t) if self._argc else src()) if callable(src) else src
        vals = self.values
        if isinstance(out, tuple):
            out, vals = out
        p = np.asarray(out, dtype=float)
        if p.shape[-1] == 3:
            p = project(p, self.yaw, self.pitch)
        n = len(p)
        if vals is None:
            vals = np.linspace(0.0, 1.0, n) if n > 1 else np.zeros(n)
        return p * self.unit, np.asarray(vals, dtype=float)

    def _paint(self, canvas, a, rc):
        p, vals = self.points(rc.t)
        n = len(p)
        k = int(round(max(0.0, min(1.0, self.draw_end)) * n))
        if k < (2 if self.connect else 1):
            return
        p, vals = p[:k], vals[:k]
        cols = self._lut[np.clip(vals * 255, 0, 255).astype(int)].copy()
        if self.tail > 0:
            age = np.linspace(0.0, 1.0, k)
            cols[:, 3] *= np.clip((age - (1 - 1 / max(self.tail, 1e-3)) * (1 - age)) , 0, 1) ** 1.6 \
                if self.tail >= 1 else (1 - self.tail) + self.tail * age ** 1.6
        size = np.broadcast_to(np.asarray(self.size, dtype=float), (n,))[:k] if np.ndim(self.size) else self.size
        if self.connect:
            data = np.empty((k - 1, 9), dtype=np.float32)
            data[:, 0], data[:, 1] = p[:-1, 0], -p[:-1, 1]
            data[:, 2], data[:, 3] = p[1:, 0], -p[1:, 1]
            data[:, 4:8] = cols[1:]
            data[:, 8] = size[1:] if np.ndim(size) else size
        else:
            data = np.empty((k, 9), dtype=np.float32)
            data[:, 0], data[:, 1] = p[:, 0], -p[:, 1]
            data[:, 2], data[:, 3] = data[:, 0], data[:, 1]
            data[:, 4:8] = cols
            data[:, 8] = size
        draw_segments(canvas, rc, data, alpha=a, glow=self.glow, add=self.add)
