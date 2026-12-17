"""Rendering: Skia on the GPU (OpenGL) with CPU fallback, piped to ffmpeg (NVENC when available)."""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import numpy as np
import skia

from .scene import RC, Scene

QUALITY = {  # name -> (output height, fps or None=scene fps, default motion-blur shutter)
    "draft": (540, 30, 0.0), "low": (720, 30, 0.0), "hd": (1080, None, 0.5), "2k": (1440, None, 0.5),
    "4k": (2160, None, 0.5),
}
_gl = {"ctx": None, "gr": None, "tried": False, "name": "cpu"}


# ------------------------------------------------------------------ surfaces
def _gpu():
    if not _gl["tried"]:
        _gl["tried"] = True
        if os.environ.get("TAMBA_CPU"):
            return None
        try:
            import moderngl
            try:
                ctx = moderngl.create_standalone_context()
            except Exception:
                ctx = moderngl.create_standalone_context(backend="egl")
            gr = skia.GrDirectContext.MakeGL()
            if gr is None:
                raise RuntimeError("Skia could not attach to the GL context")
            _gl.update(ctx=ctx, gr=gr, name=str(ctx.info.get("GL_RENDERER", "gpu")))
        except Exception as e:  # no GL available -> CPU raster
            _gl["err"] = str(e)
    return _gl["gr"]


class Target:
    """A drawing surface of w x h pixels (GPU framebuffer when possible, CPU raster otherwise).

    On the GPU, Skia draws into a half-float (RGBA16F) framebuffer, so soft glows and gradients keep more than
    8 bits until the very end; the RGB -> NV12 shader then dithers once (a static, encoder-friendly pattern)
    instead of letting every soft edge band. Motion blur sums sub-frames into a float accumulator (accumulate()).
    """

    def __init__(self, w, h, gpu=True):
        self.w, self.h = int(w), int(h)
        self.info = skia.ImageInfo.Make(self.w, self.h, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
        self.gpu = False
        self.gl = None
        self.surface = None
        self.acc = None
        self.nacc = 0
        gr = _gpu() if gpu else None
        if gr is not None:
            try:
                ctx = _gl["ctx"]
                self.surface = None
                for dtype, glfmt, ct in (("f2", 0x881A, skia.kRGBA_F16_ColorType), ("f1", 0x8058, skia.kRGBA_8888_ColorType)):
                    self.tex = ctx.texture((self.w, self.h), 4, dtype=dtype)
                    self.fbo = ctx.framebuffer([self.tex])
                    brt = skia.GrBackendRenderTarget(self.w, self.h, 0, 0, skia.GrGLFramebufferInfo(self.fbo.glo, glfmt))
                    gr.resetContext()
                    self.surface = skia.Surface.MakeFromBackendRenderTarget(gr, brt, skia.kTopLeft_GrSurfaceOrigin, ct, None)
                    if self.surface is not None:
                        self.dtype = dtype
                        break
                if self.surface is None:
                    raise RuntimeError("could not wrap framebuffer")
                # RGB -> NV12 (BT.709, video range) happens in a shader, so only 1.5 bytes / pixel leave the GPU
                # and ffmpeg has no colour conversion left to do.
                self.yuv = ctx.framebuffer([ctx.texture((self.w, self.h * 3 // 2), 1)])
                self.conv = ctx.program(vertex_shader=_NV12_VS, fragment_shader=_NV12_FS)
                self.conv["H"].value = self.h
                vbo = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype="f4").tobytes())
                self.quad = ctx.vertex_array(self.conv, [(vbo, "2f", "p")])
                self.add = ctx.program(vertex_shader=_NV12_VS, fragment_shader=_ACC_FS)
                self.addq = ctx.vertex_array(self.add, [(vbo, "2f", "p")])
                # two pixel-pack buffers: read-back of frame N overlaps the CPU work of frame N+1
                self.pbo = [ctx.buffer(reserve=self.w * self.h * 3 // 2) for _ in range(2)]
                self.pi = 0
                self.gr = gr
                self.ctx = ctx
                self.pix = "nv12"
                from .gl import GL
                self.gl = GL(ctx, gr, self.w, self.h)
                self.gpu = True
            except Exception as e:
                _gl["err"] = str(e)
                self.surface = None
        if self.surface is None:
            self.surface = skia.Surface.MakeRaster(self.info)
            self.pix = "rgba"
        self.canvas = self.surface.getCanvas()

    def accumulate(self, first):
        """Add the frame just drawn to the motion-blur accumulator (first=True starts a new exposure)."""
        if first:
            self.nacc = 0
        self.nacc += 1
        if self.gpu:
            import moderngl
            if self.acc is None:
                self.acc = self.ctx.framebuffer([self.ctx.texture((self.w, self.h), 4, dtype="f4")])
            self.surface.flushAndSubmit()
            self.acc.use()
            if first:
                self.acc.clear(0.0, 0.0, 0.0, 0.0)
            self.ctx.disable(moderngl.DEPTH_TEST | moderngl.CULL_FACE)
            self.ctx.enable(moderngl.BLEND)
            self.ctx.blend_equation = moderngl.FUNC_ADD
            self.ctx.blend_func = (moderngl.ONE, moderngl.ONE)
            self.tex.use(0)
            self.addq.render(moderngl.TRIANGLE_STRIP)
            self.ctx.disable(moderngl.BLEND)
            self.gr.resetContext()
        else:
            buf = np.empty((self.h, self.w, 4), dtype=np.uint8)
            self.surface.readPixels(skia.Pixmap(self.info, buf, self.w * 4))
            if first or self.acc is None:
                self.acc = buf.astype(np.float32)
            else:
                self.acc += buf

    def submit(self, blurred=False):
        """Finish the frame just drawn (or the accumulated exposure) and start its (asynchronous) read-back."""
        if self.gpu:
            import moderngl
            self.surface.flushAndSubmit()
            self.yuv.use()
            self.ctx.disable(moderngl.BLEND | moderngl.DEPTH_TEST | moderngl.CULL_FACE)
            (self.acc.color_attachments[0] if blurred else self.tex).use(0)
            self.conv["gain"].value = 1.0 / self.nacc if blurred else 1.0
            self.quad.render(moderngl.TRIANGLE_STRIP)
            self.pi ^= 1
            self.yuv.read_into(self.pbo[self.pi], components=1, alignment=1)
            self.gr.resetContext()
        else:
            self.blurred = blurred

    def fetch(self):
        """The last submitted frame as bytes, in the layout named by .pix (nv12 on GPU, rgba on CPU)."""
        if self.gpu:
            return self.pbo[self.pi].read()
        if getattr(self, "blurred", False):
            v = self.acc * (1.0 / self.nacc) + _dither_cpu(self.h, self.w)
            return np.clip(v, 0, 255).astype(np.uint8).tobytes()
        buf = np.empty((self.h, self.w, 4), dtype=np.uint8)
        self.surface.readPixels(skia.Pixmap(self.info, buf, self.w * 4))
        return buf.tobytes()

    def snapshot(self):
        """The current contents as a CPU-backed skia.Image."""
        if self.gpu:
            self.surface.flushAndSubmit()
            if self.dtype == "f2":
                px = np.frombuffer(self.fbo.read(components=4, alignment=1, dtype="f2"), dtype=np.float16)
                data = (np.clip(px.astype(np.float32), 0, 1) * 255 + 0.5).astype(np.uint8).tobytes()
            else:
                data = self.fbo.read(components=4, alignment=1)
            self.gr.resetContext()
            return skia.Image.frombytes(data, (self.w, self.h), skia.kRGBA_8888_ColorType)
        return self.surface.makeImageSnapshot()


_DCPU = {}


def _dither_cpu(h, w):
    d = _DCPU.get((h, w))
    if d is None:
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        n = np.modf(52.9829189 * np.modf(0.06711056 * x + 0.00583715 * y)[0])[0]
        d = _DCPU[(h, w)] = np.repeat((n * 0.85 + 0.075)[:, :, None], 4, axis=2).astype(np.float32)
        d[:, :, 3] = 0.5
    return d


_NV12_VS = """
#version 330
in vec2 p;
void main() { gl_Position = vec4(p, 0.0, 1.0); }
"""
_ACC_FS = """
#version 330
uniform sampler2D src;
out vec4 o;
void main() { o = texelFetch(src, ivec2(gl_FragCoord.xy), 0); }
"""
# Interleaved-gradient-noise dither (static, so the encoder sees no extra motion), amplitude 0.85 LSB: it melts
# 8-bit bands in glows and gradients but leaves values that sit on a code (a flat #151515) untouched.
_NV12_FS = """
#version 330
uniform sampler2D src;
uniform int H;
uniform float gain;
out float o;
const vec3 KY = vec3(0.2126, 0.7152, 0.0722);
float ign(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715)))); }
float q(float v, vec2 p) { return (v + (ign(p) - 0.5) * 0.85) / 255.0; }
void main() {
    ivec2 c = ivec2(gl_FragCoord.xy);
    if (c.y < H) {
        vec3 v = clamp(texelFetch(src, c, 0).rgb * gain, 0.0, 1.0);
        o = q(16.0 + 219.0 * dot(v, KY), vec2(c));
    } else {
        ivec2 b = ivec2(c.x & ~1, (c.y - H) * 2);
        vec3 v = clamp((texelFetch(src, b, 0).rgb + texelFetch(src, b + ivec2(1, 0), 0).rgb
                  + texelFetch(src, b + ivec2(0, 1), 0).rgb + texelFetch(src, b + ivec2(1, 1), 0).rgb) * 0.25 * gain,
                  0.0, 1.0);
        float y = dot(v, KY);
        o = (c.x & 1) == 0 ? q(128.0 + 224.0 * (v.b - y) / 1.8556, vec2(c) + vec2(13.0, 7.0))
                           : q(128.0 + 224.0 * (v.r - y) / 1.5748, vec2(c) + vec2(29.0, 41.0));
    }
}
"""


# ------------------------------------------------------------------ ffmpeg
def ffmpeg_exe():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise RuntimeError("ffmpeg not found. Install it or `pip install imageio-ffmpeg`.") from None


def _nvenc_ok(exe):
    cache = os.path.join(tempfile.gettempdir(), "tamba_encoder.json")
    key = f"{exe}:{os.path.getmtime(exe) if os.path.exists(exe) else 0}"
    try:
        with open(cache, encoding="utf-8") as f:
            d = json.load(f)
        if d.get("key") == key:
            return d["nvenc"]
    except Exception:
        pass
    try:
        r = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                            "color=black:s=256x256:r=30:d=0.2", "-c:v", "h264_nvenc", "-f", "null", "-"],
                           capture_output=True, timeout=20)
        ok = r.returncode == 0
    except Exception:
        ok = False
    try:
        with open(cache, "w", encoding="utf-8") as f:
            json.dump({"key": key, "nvenc": ok}, f)
    except Exception:
        pass
    return ok


def _enc_args(encoder, w, h, fps, crf=None):
    """H.264 settings tuned for flat dark backgrounds with soft glows: adaptive quantisation that protects dark,
    smooth areas (where banding shows first), BT.709 tags so players do not shift the colours, 4:2:0 for reach."""
    if encoder == "nvenc":
        # constant quality, with a ceiling so very busy scenes (dense moving line work) stay shareable
        cap = max(8, round(28 * (w * h) / (1920 * 1080) * (fps / 60) ** 0.5))
        args = ["-c:v", "h264_nvenc", "-preset", "p2", "-tune", "hq", "-rc", "vbr", "-cq", str(crf or 18),
                "-b:v", "0", "-maxrate", f"{cap}M", "-bufsize", f"{cap * 2}M", "-profile:v", "high",
                "-spatial-aq", "1", "-temporal-aq", "1", "-aq-strength", "10", "-bf", "2", "-rc-lookahead", "16"]
    else:
        args = ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf or 15), "-profile:v", "high",
                "-tune", "animation", "-x264-params", "aq-mode=3:aq-strength=0.8"]
    return args + ["-pix_fmt", "yuv420p", "-g", str(int(fps) * 2), "-colorspace", "bt709", "-color_primaries",
                   "bt709", "-color_trc", "bt709", "-color_range", "tv", "-movflags", "+faststart"]


class Writer:
    """Pipes raw frames to ffmpeg on a background thread."""

    def __init__(self, path, w, h, fps, encoder="auto", crf=None, pix="rgba"):
        exe = ffmpeg_exe()
        if encoder == "auto":
            encoder = "nvenc" if _nvenc_ok(exe) else "x264"
        self.encoder = encoder
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        cmd = [exe, "-y", "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", pix,
               "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-an"]
        if pix == "rgba":
            cmd += ["-vf", "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p"]
        cmd += _enc_args(encoder, w, h, fps, crf) + [path]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        self.q = queue.Queue(maxsize=6)
        self.err = None
        self.th = threading.Thread(target=self._pump, daemon=True)
        self.th.start()

    def _pump(self):
        try:
            while True:
                b = self.q.get()
                if b is None:
                    break
                self.proc.stdin.write(b)
        except Exception as e:
            self.err = e
            while self.q.get() is not None:
                pass

    def write(self, data):
        if self.err is not None:
            raise RuntimeError(f"ffmpeg failed: {self.proc.stderr.read().decode(errors='replace')}")
        self.q.put(data)

    def close(self):
        self.q.put(None)
        self.th.join()
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        err = self.proc.stderr.read().decode(errors="replace")
        if self.proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed: {err}")


# ------------------------------------------------------------------ entry points
def _dims(scene_cls, quality="hd", fps=None, scale=None):
    sw, sh = scene_cls.size
    if scale is None:
        qh, qfps = QUALITY[quality][:2]
        # quality heights are for the short side
        scale = qh / min(sw, sh)
        fps = fps or qfps
    w, h = int(round(sw * scale / 2)) * 2, int(round(sh * scale / 2)) * 2
    return w, h, scale, fps


def shutter_for(scene_cls, quality="hd", motion_blur=None):
    """Motion-blur shutter actually used: the CLI flag, else Scene.motion_blur, else the quality's default."""
    if motion_blur is None:
        motion_blur = getattr(scene_cls, "motion_blur", None)
    if motion_blur is None:
        motion_blur = QUALITY[quality][2]
    return max(0.0, min(1.0, float(motion_blur)))


def _auto_workers(frames):
    # Longer renders are split over a few processes (each simulates the scene up to its slice and draws only
    # that slice). Short ones are not worth the extra start-up. Override with --workers N or TAMBA_WORKERS.
    if os.environ.get("TAMBA_WORKERS"):
        return max(1, int(os.environ["TAMBA_WORKERS"]))
    if frames < 600 or (os.cpu_count() or 1) < 8:
        return 1
    return 3


def concat(parts, out, xfade=0.0, seconds=None, encoder="auto", crf=None):
    """Join mp4 files. xfade=0: hard cuts, no re-encode. xfade>0 (seconds): cross-fade each join (re-encodes);
    seconds = the length of every part (needed for the fades)."""
    tmp = tempfile.mkdtemp(prefix="tamba_")
    exe = ffmpeg_exe()
    try:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        if xfade > 0 and len(parts) > 1 and seconds:
            x = min(float(xfade), 0.45 * min(seconds))
            cmd = [exe, "-y", "-hide_banner", "-loglevel", "error"]
            for p in parts:
                cmd += ["-i", p]
            chain, prev, off = [], "[0:v]", 0.0
            for k in range(1, len(parts)):
                off += seconds[k - 1] - x
                lab = f"[x{k}]" if k < len(parts) - 1 else "[v]"
                chain.append(f"{prev}[{k}:v]xfade=transition=fade:duration={x:.4f}:offset={off:.4f}{lab}")
                prev = lab
            probe = _probe(parts[0])
            if encoder == "auto":
                encoder = "nvenc" if _nvenc_ok(exe) else "x264"
            cmd += ["-filter_complex", ";".join(chain), "-map", "[v]", "-an"]
            cmd += _enc_args(encoder, probe[0], probe[1], probe[2], crf) + [out]
            r = subprocess.run(cmd, capture_output=True)
            return r.returncode == 0
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.writelines("file '" + os.path.abspath(x).replace(os.sep, "/") + "'" + chr(10) for x in parts)
        r = subprocess.run([exe, "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
                            "-i", lst, "-c", "copy", "-movflags", "+faststart", out], capture_output=True)
        return r.returncode == 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _probe(path):
    """(width, height, fps) of an mp4 we wrote, read from ffmpeg's banner (no ffprobe needed)."""
    import re
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", path], capture_output=True, text=True, errors="replace")
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5}).*?([\d.]+) fps", r.stderr)
    return (int(m.group(1)), int(m.group(2)), float(m.group(3))) if m else (1920, 1080, 60.0)


def _render_parallel(scene_cls, out, quality, fps, gpu, encoder, crf, workers, n, quiet, idle=None, shutter=0.0,
                     guides=False):
    """Split the frame range over worker processes (each simulates up to its slice, draws only that), then join."""
    import inspect
    try:
        src = getattr(scene_cls, "_src", None) or inspect.getsourcefile(scene_cls)
    except TypeError:
        src = None
    if not src or not os.path.exists(src):
        return None
    t0 = time.perf_counter()
    tmp = tempfile.mkdtemp(prefix="tamba_")
    edges = [round(n * k / workers) for k in range(workers + 1)]
    env = dict(os.environ)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    procs, parts = [], []
    for k in range(workers):
        part = os.path.join(tmp, f"part{k}.mp4")
        parts.append(part)
        cmd = [sys.executable, "-m", "tamba", "render", src, scene_cls.__name__, "-q", quality, "-o", part,
               "--range", f"{edges[k]}:{edges[k + 1]}", "--encoder", encoder, "--no-lint",
               "--motion-blur", f"{shutter:g}"]
        if getattr(scene_cls, "_joined", False):
            cmd += ["--joined"]
        if fps:
            cmd += ["--fps", str(fps)]
        if crf:
            cmd += ["--crf", str(crf)]
        if not gpu:
            cmd += ["--cpu"]
        if guides:
            cmd += ["--guides"]     # each worker lints the scene once for its own overlay
        procs.append(subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE))
    ok = True
    if idle is not None:
        idle()              # the parent has nothing to do while the workers draw: lint the scene meanwhile
    for pr in procs:
        o, e = pr.communicate()
        ok = ok and pr.returncode == 0
    try:
        if not ok or not all(os.path.exists(x) for x in parts):
            return None
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.writelines(f"file '{x.replace(os.sep, '/')}'\n" for x in parts)
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        r = subprocess.run([ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
                            "-i", lst, "-c", "copy", "-movflags", "+faststart", out], capture_output=True)
        if r.returncode != 0:
            return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return time.perf_counter() - t0


def render(scene_cls, out=None, quality="hd", fps=None, gpu=True, encoder="auto", crf=None, quiet=False,
           workers=None, frames=None, idle=None, motion_blur=None, guides=None):
    """Render a Scene subclass to an mp4. Returns a dict of stats.

    workers: processes to split the work over (default: automatic, up to 4).  frames=(a, b) renders a slice.
    motion_blur: shutter as a fraction of a frame (0.5 = 180 degrees); None = Scene.motion_blur, else on (0.5) for
    hd / 2k / 4k and off for draft / low. Sub-frames are only spent where something moves on screen.
    guides: a review.Guides (or True: lint the scene for one) drawn over every frame; None = a clean render.
    """
    if guides is True:
        from .check import run
        from .review import Guides
        guides = Guides(run(scene_cls))
    w, h, scale, fps_o = _dims(scene_cls, quality, fps)
    shutter = shutter_for(scene_cls, quality, motion_blur)
    base_cls = scene_cls
    if fps_o:
        scene_cls = type(scene_cls.__name__, (scene_cls,), {"fps": fps_o})
    out = out or os.path.join("out", f"{scene_cls.__name__}.mp4")
    if frames is None:
        n_all = int(round(scene_cls.duration * scene_cls.fps)) if scene_cls.duration else None
        if workers is None:
            workers = _auto_workers(n_all or 0)
        if workers > 1:
            if n_all is None:
                n_all = int(round(duration_of(scene_cls) * scene_cls.fps))
            dt = _render_parallel(base_cls, out, quality, fps, gpu, encoder, crf, workers, n_all, quiet, idle, shutter,
                                  guides is not None)
            idle = None if dt is not None else idle
            if dt is not None:
                if not quiet:
                    print(f"OK {out}  {n_all / scene_cls.fps:.2f}s  {w}x{h}@{scene_cls.fps}  {n_all} frames in "
                          f"{dt:.1f}s ({n_all / max(dt, 1e-9):.0f} fps, {workers} workers"
                          f"{f', blur {shutter:g}' if shutter else ''})")
                return {"out": out, "frames": n_all, "seconds": n_all / scene_cls.fps, "size": (w, h),
                        "fps": scene_cls.fps, "elapsed": dt, "workers": workers}
    lo, hi = frames if frames is not None else (0, None)
    scene = scene_cls()
    tgt = Target(w, h, gpu)
    wr = Writer(out, w, h, scene.fps, encoder, crf, tgt.pix)
    rc = RC()
    rc.scale = scale
    rc.gl = tgt.gl
    if shutter > 0:
        scene._mb = (shutter, scale, max(2, int(getattr(scene, "motion_samples", 6))))
    t0 = time.perf_counter()
    st = {"drawn": 0, "last": None, "pending": False, "subs": 0}

    def flush_pending():
        st["last"] = tgt.fetch()
        st["pending"] = False
        wr.write(st["last"])

    def sink(i, t, dirty, k=0, n=1):
        if i < lo:
            return
        if n > 1:                    # one sub-frame of a motion-blurred exposure
            if k == 0 and st["pending"]:
                flush_pending()
            rc.t, rc.frame = t, i
            scene._draw(tgt.canvas, rc)
            if guides is not None:
                guides.draw(tgt.canvas, rc, scene)
            tgt.accumulate(k == 0)
            st["subs"] += 1
            if k == n - 1:
                tgt.submit(blurred=True)
                st["pending"] = True
                st["drawn"] += 1
            return
        if dirty or (st["last"] is None and not st["pending"]) or (guides is not None and guides.changed(t)):
            if st["pending"]:
                flush_pending()
            rc.t, rc.frame = t, i
            scene._draw(tgt.canvas, rc)
            if guides is not None:
                guides.draw(tgt.canvas, rc, scene)
            tgt.submit()
            st["pending"] = True
            st["drawn"] += 1
            st["subs"] += 1
        else:
            if st["pending"]:
                flush_pending()
            wr.write(st["last"])    # unchanged frame: repeat the previous image

    try:
        n = scene._run(sink, None if hi is None else hi - 1) - lo
        if st["pending"]:
            flush_pending()
    finally:
        wr.close()
    stats = st
    dt = time.perf_counter() - t0
    if idle is not None:
        idle()
    info = {"out": out, "frames": n, "seconds": n / scene.fps, "size": (w, h), "fps": scene.fps, "elapsed": dt,
            "drawn": stats["drawn"], "gpu": tgt.gpu, "encoder": wr.encoder, "built": scene.t,
            "subframes": stats["subs"]}
    if not quiet:
        over = ""
        if scene.duration is not None and scene.t > scene.duration + 1e-6:
            over = f"  (build ran {scene.t:.2f}s, cut to {scene.duration:g}s)"
        blur = f", blur {shutter:g} x{stats['subs'] / max(1, stats['drawn']):.1f}" if shutter else ""
        print(f"OK {out}  {n / scene.fps:.2f}s  {w}x{h}@{scene.fps}  {n} frames in {dt:.1f}s "
              f"({n / max(dt, 1e-9):.0f} fps, {'gpu' if tgt.gpu else 'cpu'}+{wr.encoder}{blur}){over}")
    return info


def _frames_at(scene_cls, times, scale, gpu=True, guides=None):
    """Render stills at the given times (guides: a review.Guides drawn over them). Returns (skia.Images, scene)."""
    scene = scene_cls()
    w, h = int(round(scene.size[0] * scale)), int(round(scene.size[1] * scale))
    tgt = Target(w, h, gpu)
    rc = RC()
    rc.scale = scale
    rc.gl = tgt.gl
    want = {}
    for k, t in enumerate(times):
        want.setdefault(max(0, int(round(t * scene.fps))), []).append(k)
    out = [None] * len(times)

    def sink(i, t, dirty):
        if i in want:
            rc.t, rc.frame = t, i
            scene._draw(tgt.canvas, rc)
            if guides is not None:
                guides.draw(tgt.canvas, rc, scene)
            img = tgt.snapshot()
            for k in want[i]:
                out[k] = img

    scene._run(sink, limit=max(want))
    return out, scene


def duration_of(scene_cls):
    s = scene_cls()
    n = s._run(None)
    return n / s.fps


def still(scene_cls, t=0.0, out=None, scale=1.0, gpu=True, guides=None):
    """Render one frame at time t (seconds) to a PNG. guides: a review.Guides to draw over it."""
    imgs, scene = _frames_at(scene_cls, [t], scale, gpu, guides)
    if imgs[0] is None:
        raise ValueError(f"t={t}s is past the end of the scene")
    out = out or os.path.join("out", f"{scene_cls.__name__}_{t:g}s.png")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    imgs[0].save(out, skia.kPNG)
    return out


def sheet(scene_cls, n=8, cols=4, out=None, width=1920, times=None, gpu=True, guides=None, tags=None):
    """Contact sheet: n frames spread over the whole video in ONE image (cheap way to review a video).
    guides: a review.Guides drawn over every frame; tags: one extra label per frame, after its time."""
    if times is None:
        dur = duration_of(scene_cls)
        times = [dur * (i + 0.5) / n for i in range(n)]
    cols = min(cols, len(times))
    rows = -(-len(times) // cols)
    sw, sh = scene_cls.size
    gap = 8
    cw = (width - gap * (cols + 1)) // cols
    scale = cw / sw
    ch = int(round(sh * scale))
    imgs, scene = _frames_at(scene_cls, times, scale, gpu, guides)
    H = rows * ch + gap * (rows + 1)
    surf = skia.Surface(width, H)
    c = surf.getCanvas()
    c.clear(skia.Color(40, 40, 40))
    font = skia.Font(skia.Typeface.MakeFromName("Arial", skia.FontStyle.Bold()), max(13, cw // 26))
    for k, (img, t) in enumerate(zip(imgs, times)):
        x = gap + (k % cols) * (cw + gap)
        y = gap + (k // cols) * (ch + gap)
        if img is not None:
            c.drawImage(img, x, y)
        label = f"{t:.1f}s" + (f"  {tags[k]}" if tags and tags[k] else "")
        tw = font.measureText(label)
        c.drawRect(skia.Rect.MakeXYWH(x, y, tw + 12, font.getSize() + 8), skia.Paint(Color=skia.Color(0, 0, 0, 190)))
        c.drawString(label, x + 6, y + font.getSize() + 1, font, skia.Paint(Color=skia.ColorWHITE, AntiAlias=True))
    out = out or os.path.join("out", f"{scene_cls.__name__}_sheet.png")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    surf.makeImageSnapshot().save(out, skia.kPNG)
    return out
