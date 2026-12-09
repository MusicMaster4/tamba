"""GPU fast path: tens of thousands of anti-aliased line segments / dots in one instanced draw call.

Skia tessellates thick strokes on the CPU, which is slow for dense meshes and particle clouds.
Here every segment is a capsule drawn by a tiny shader (analytic AA, per-segment colour and width)
into an off-screen texture that Skia then composites like any image.
"""
from __future__ import annotations

import numpy as np
import skia

_VS = """
#version 330
uniform mat3 M;
uniform vec2 size;
uniform float ws;
in vec2 corner;
in vec4 seg;
in vec4 col;
in float wid;
out vec2 q;
out float hl;
out float r;
out vec4 c;
out float bt;
void main() {
    vec2 a = (M * vec3(seg.xy, 1.0)).xy;
    vec2 b = (M * vec3(seg.zw, 1.0)).xy;
    vec2 d = b - a;
    float L = length(d);
    vec2 u = L > 1e-5 ? d / L : vec2(1.0, 0.0);
    vec2 n = vec2(-u.y, u.x);
    r = max(abs(wid) * ws * 0.5, 0.0);
    bt = wid < 0.0 ? 1.0 : 0.0;   // negative width = butt ends (seamless polylines)
    float e = r + 1.0;
    q = vec2(corner.x * (L * 0.5 + e), corner.y * e);
    hl = L * 0.5;
    vec2 p = (a + b) * 0.5 + u * q.x + n * q.y;
    gl_Position = vec4(p.x / size.x * 2.0 - 1.0, p.y / size.y * 2.0 - 1.0, 0.0, 1.0);
    c = col;
}
"""
_FS = """
#version 330
in vec2 q;
in float hl;
in float r;
in vec4 c;
in float bt;
out vec4 o;
void main() {
    float dx = max(abs(q.x) - hl, 0.0);
    float dist = bt > 0.5 ? abs(q.y) : length(vec2(dx, q.y));
    float a = clamp(r - dist + 0.5, 0.0, 1.0) * min(1.0, r * 2.0 + 0.25);
    if (bt > 0.5) a *= clamp(hl - abs(q.x) + 0.5, 0.0, 1.0);
    o = vec4(c.rgb * c.a, c.a) * a;
}
"""


class GL:
    """Owns the GL-side resources used next to Skia's own context."""

    def __init__(self, ctx, gr, w, h):
        import moderngl
        self.mgl = moderngl
        self.ctx, self.gr, self.w, self.h = ctx, gr, w, h
        self.prog = ctx.program(vertex_shader=_VS, fragment_shader=_FS)
        self.quad = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype="f4").tobytes())
        self.cap = 0
        self.inst = None
        self.vao = None
        self.pool = []
        self.k = 0

    def begin_frame(self):
        self.k = 0

    def _target(self):
        if self.k == len(self.pool):
            tex = self.ctx.texture((self.w, self.h), 4)
            tex.filter = (self.mgl.LINEAR, self.mgl.LINEAR)
            fbo = self.ctx.framebuffer([tex])
            bt = skia.GrBackendTexture(self.w, self.h, skia.GrMipmapped.kNo,
                                       skia.GrGLTextureInfo(0x0DE1, tex.glo, 0x8058))
            img = skia.Image.MakeFromTexture(self.gr, bt, skia.kTopLeft_GrSurfaceOrigin, skia.kRGBA_8888_ColorType,
                                             skia.kPremul_AlphaType, None)
            self.pool.append((tex, fbo, img))
        t = self.pool[self.k]
        self.k += 1
        return t

    def segments(self, canvas, data, add=False):
        """data: float32 (N, 9) rows of x0, y0, x1, y1, r, g, b, a, width in the canvas' local space.

        Returns a device-sized skia.Image holding the rendered segments (draw it with the matrix reset).
        """
        n = len(data)
        ctx, mgl = self.ctx, self.mgl
        if n > self.cap or self.inst is None:
            self.cap = max(4096, int(n * 1.5))
            self.inst = ctx.buffer(reserve=self.cap * 36, dynamic=True)
            self.vao = ctx.vertex_array(self.prog, [(self.quad, "2f", "corner"),
                                                    (self.inst, "4f 4f 1f/i", "seg", "col", "wid")])
        self.inst.orphan(self.cap * 36)
        self.inst.write(np.ascontiguousarray(data, dtype="f4").tobytes())
        m = canvas.getTotalMatrix()
        sx, kx, tx = m.getScaleX(), m.getSkewX(), m.getTranslateX()
        ky, sy, ty = m.getSkewY(), m.getScaleY(), m.getTranslateY()
        self.prog["M"].value = (sx, ky, 0.0, kx, sy, 0.0, tx, ty, 1.0)
        self.prog["size"].value = (float(self.w), float(self.h))
        self.prog["ws"].value = float(abs(sx * sy - kx * ky) ** 0.5)
        tex, fbo, img = self._target()
        fbo.use()
        fbo.clear(0.0, 0.0, 0.0, 0.0)
        ctx.disable(mgl.DEPTH_TEST | mgl.CULL_FACE)
        ctx.enable(mgl.BLEND)
        ctx.blend_equation = mgl.FUNC_ADD
        ctx.blend_func = (mgl.ONE, mgl.ONE) if add else (mgl.ONE, mgl.ONE_MINUS_SRC_ALPHA)
        self.vao.render(mgl.TRIANGLE_STRIP, vertices=4, instances=n)
        self.gr.resetContext()
        return img


def draw_segments(canvas, rc, data, alpha=1.0, glow=0.0, add=False, glow_strength=0.7):
    """Draw (N, 9) segment rows [x0 y0 x1 y1 r g b a width] with optional glow. GPU when available."""
    if len(data) == 0:
        return
    gl = getattr(rc, "gl", None)
    if gl is not None:
        img = gl.segments(canvas, data, add)
        canvas.save()
        canvas.resetMatrix()
        if glow > 0:
            g = glow * rc.scale
            p = skia.Paint(ImageFilter=skia.ImageFilters.Blur(g, g), BlendMode=skia.BlendMode.kPlus)
            p.setAlphaf(alpha * glow_strength)
            canvas.drawImage(img, 0, 0, skia.SamplingOptions(), p)
        p = skia.Paint()
        p.setAlphaf(alpha)
        if add:
            p.setBlendMode(skia.BlendMode.kPlus)
        canvas.drawImage(img, 0, 0, skia.SamplingOptions(), p)
        canvas.restore()
        return
    # CPU fallback: quantise colours / widths and let Skia stroke them
    bins = {}
    q = np.round(data[:, 4:9] * np.array([15, 15, 15, 7, 2])).astype(int)
    for row, key in zip(data.tolist(), map(tuple, q.tolist())):
        path = bins.get(key)
        if path is None:
            path = bins[key] = (skia.Path(), row[4:9])
        path[0].moveTo(row[0], row[1])
        path[0].lineTo(row[2] + (0.01 if row[0] == row[2] and row[1] == row[3] else 0.0), row[3])
    layer = glow > 0
    for pass_ in ((0, 1) if layer else (1,)):
        if pass_ == 0:
            canvas.saveLayer(None, skia.Paint(ImageFilter=skia.ImageFilters.Blur(glow, glow),
                                              BlendMode=skia.BlendMode.kPlus, Alphaf=glow_strength))
        for path, (r, g, b, a, w) in bins.values():
            p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=abs(w),
                           Color4f=skia.Color4f(r, g, b, a * alpha))
            p.setStrokeCap(skia.Paint.kRound_Cap if w >= 0 else skia.Paint.kButt_Cap)
            if add:
                p.setBlendMode(skia.BlendMode.kPlus)
            canvas.drawPath(path, p)
        if pass_ == 0:
            canvas.restore()
