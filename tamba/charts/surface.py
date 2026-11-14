"""Wireframe 3D surface plot of z = f(x, y[, t]) — height-coloured, animatable, rotatable."""
from __future__ import annotations

import inspect
import math

import numpy as np
import skia

from .. import color as C
from ..gl import draw_segments
from ..node import Node


class Surface(Node):
    """Surface(lambda x, y, t: np.sin(np.hypot(x, y) - t), x=(-8, 8), y=(-8, 8), size=1000)

    fn gets numpy grids (and the scene time if it takes a 3rd argument) and returns z.
    yaw / pitch (degrees) orient it — tween or `always` them to orbit.  zscale exaggerates height.
    colors: ramp mapped low -> high.   lines: grid lines per direction.   reveal: 0..1 ripples it in from the centre.
    glow: additive halo radius.   zrange=(lo, hi) fixes the colour scale (default: -1..1).
    """

    _live = True
    _props = Node._props + ("yaw", "pitch", "zscale", "reveal_r", "line_width", "glow")

    def __init__(self, fn, x=(-6, 6), y=(-6, 6), size=1000.0, lines=40, samples=96, yaw=35.0, pitch=58.0,
                 zscale=1.0, colors=None, line_width=2.0, glow=0.0, zrange=(-1.0, 1.0), bins=12, **kw):
        self.fn = fn
        self._argc = len(inspect.signature(fn).parameters)
        self.xr, self.yr = x, y
        self.size, self.lines, self.samples = float(size), int(lines), int(samples)
        self.yaw, self.pitch, self.zscale = yaw, pitch, zscale
        self.colors = list(colors) if colors else C.palette()
        self.line_width, self.glow, self.zrange, self.bins = line_width, glow, zrange, int(bins)
        self.reveal_r = 1.0
        super().__init__(**kw)
        u = np.linspace(0, 1, self.lines)
        v = np.linspace(0, 1, self.samples)
        # family A: lines of constant x, family B: lines of constant y  -> arrays (2*lines, samples)
        ax, ay = np.meshgrid(u, v, indexing="ij")
        bx, by = np.meshgrid(v, u, indexing="xy")
        self._gx = np.vstack([ax, bx]) * (x[1] - x[0]) + x[0]
        self._gy = np.vstack([ay, by]) * (y[1] - y[0]) + y[0]
        self._nx = np.vstack([ax, bx]) * 2 - 1
        self._ny = np.vstack([ay, by]) * 2 - 1
        self._rad = np.hypot(self._nx, self._ny) / math.sqrt(2)
        self._lut = np.array(C.ramp(self.colors, 256), dtype=np.float32)

    def _own_bounds(self):
        s = self.size / 2
        return skia.Rect.MakeLTRB(-s, -s * 0.62, s, s * 0.62)

    def _paint(self, canvas, a, rc):
        z = self.fn(self._gx, self._gy, rc.t) if self._argc >= 3 else self.fn(self._gx, self._gy)
        z = np.broadcast_to(np.asarray(z, dtype=float), self._gx.shape)
        half = self.size / 2 / math.sqrt(2)
        cy, sy = math.cos(math.radians(self.yaw)), math.sin(math.radians(self.yaw))
        cp, sp = math.cos(math.radians(self.pitch)), math.sin(math.radians(self.pitch))
        xr = self._nx * cy - self._ny * sy
        yr = self._nx * sy + self._ny * cy
        zs = z * self.zscale * 2 / (self.xr[1] - self.xr[0])
        px = xr * half
        py = -(yr * cp + zs * sp) * half
        lo, hi = self.zrange
        zm = (z[:, 1:] + z[:, :-1]) / 2
        u = np.clip((zm - lo) / max(hi - lo, 1e-9), 0.0, 1.0) * (len(self._lut) - 1)
        cols = self._lut[u.astype(int)]
        keep = np.ones(zm.shape, dtype=bool)
        if self.reveal_r < 1.0:
            keep = (self._rad[:, 1:] + self._rad[:, :-1]) / 2 <= self.reveal_r * 1.02
        n = int(keep.sum())
        data = np.empty((n, 9), dtype=np.float32)
        data[:, 0] = px[:, :-1][keep]
        data[:, 1] = py[:, :-1][keep]
        data[:, 2] = px[:, 1:][keep]
        data[:, 3] = py[:, 1:][keep]
        data[:, 4:8] = cols[keep]
        data[:, 8] = self.line_width
        draw_segments(canvas, rc, data, alpha=a, glow=self.glow)
