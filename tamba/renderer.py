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

QUALITY = {  # name -> (output height, fps or None=scene fps)
    "draft": (540, 30), "low": (720, 30), "hd": (1080, None), "2k": (1440, None), "4k": (2160, None),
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
    """A drawing surface of w x h pixels (GPU framebuffer when possible, CPU raster otherwise)."""

    def __init__(self, w, h, gpu=True):
        self.w, self.h = int(w), int(h)
        self.info = skia.ImageInfo.Make(self.w, self.h, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
        self.gpu = False
        self.gl = None
        self.surface = None
        gr = _gpu() if gpu else None
        if gr is not None:
            try:
                ctx = _gl["ctx"]
                self.tex = ctx.texture((self.w, self.h), 4)
                self.fbo = ctx.framebuffer([self.tex])
                brt = skia.GrBackendRenderTarget(self.w, self.h, 0, 0, skia.GrGLFramebufferInfo(self.fbo.glo, 0x8058))
                gr.resetContext()
                self.surface = skia.Surface.MakeFromBackendRenderTarget(
                    gr, brt, skia.kTopLeft_GrSurfaceOrigin, skia.kRGBA_8888_ColorType, None)
                if self.surface is None:
                    raise RuntimeError("could not wrap framebuffer")
                # RGB -> NV12 (BT.709, video range) happens in a shader, so only 1.5 bytes / pixel leave the GPU
                # and ffmpeg has no colour conversion left to do.
                self.yuv = ctx.framebuffer([ctx.texture((self.w, self.h * 3 // 2), 1)])
                self.conv = ctx.program(vertex_shader=_NV12_VS, fragment_shader=_NV12_FS)
                self.conv["H"].value = self.h
                self.quad = ctx.vertex_array(
                    self.conv, [(ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype="f4").tobytes()), "2f", "p")])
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

    def submit(self):
        """Finish the frame just drawn and start its (asynchronous) read-back."""
        if self.gpu:
            import moderngl
            self.surface.flushAndSubmit()
            self.yuv.use()
            self.ctx.disable(moderngl.BLEND | moderngl.DEPTH_TEST | moderngl.CULL_FACE)
            self.tex.use(0)
            self.quad.render(moderngl.TRIANGLE_STRIP)
            self.pi ^= 1
            self.yuv.read_into(self.pbo[self.pi], components=1, alignment=1)
            self.gr.resetContext()

    def fetch(self):
        """The last submitted frame as bytes, in the layout named by .pix (nv12 on GPU, rgba on CPU)."""
        if self.gpu:
            return self.pbo[self.pi].read()
        buf = np.empty((self.h, self.w, 4), dtype=np.uint8)
        self.surface.readPixels(skia.Pixmap(self.info, buf, self.w * 4))
        return buf.tobytes()

    def snapshot(self):
        """The current contents as a CPU-backed skia.Image."""
        if self.gpu:
            self.surface.flushAndSubmit()
            data = self.fbo.read(components=4, alignment=1)
            self.gr.resetContext()
            return skia.Image.frombytes(data, (self.w, self.h), skia.kRGBA_8888_ColorType)
        return self.surface.makeImageSnapshot()


_NV12_VS = """
#version 330
in vec2 p;
void main() { gl_Position = vec4(p, 0.0, 1.0); }
"""
_NV12_FS = """
#version 330
uniform sampler2D src;
uniform int H;
out float o;
const vec3 KY = vec3(0.2126, 0.7152, 0.0722);
void main() {
    ivec2 c = ivec2(gl_FragCoord.xy);
    if (c.y < H) {
        o = (16.0 + 219.0 * dot(texelFetch(src, c, 0).rgb, KY)) / 255.0;
    } else {
        ivec2 b = ivec2(c.x & ~1, (c.y - H) * 2);
        vec3 v = (texelFetch(src, b, 0).rgb + texelFetch(src, b + ivec2(1, 0), 0).rgb
                  + texelFetch(src, b + ivec2(0, 1), 0).rgb + texelFetch(src, b + ivec2(1, 1), 0).rgb) * 0.25;
        float y = dot(v, KY);
        o = (c.x & 1) == 0 ? (128.0 + 224.0 * (v.b - y) / 1.8556) / 255.0
                           : (128.0 + 224.0 * (v.r - y) / 1.5748) / 255.0;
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
        if encoder == "nvenc":
            # constant quality, with a ceiling so very busy scenes (dense moving line work) stay shareable
            cap = max(8, round(26 * (w * h) / (1920 * 1080) * (fps / 60) ** 0.5))
            cmd += ["-c:v", "h264_nvenc", "-preset", "p2", "-tune", "hq", "-rc", "vbr", "-cq", str(crf or 18),
                    "-b:v", "0", "-maxrate", f"{cap}M", "-bufsize", f"{cap * 2}M", "-profile:v", "high",
                    "-spatial-aq", "1", "-aq-strength", "8", "-bf", "2"]
        else:
            cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf or 15), "-profile:v", "high",
                    "-tune", "animation"]
        cmd += ["-pix_fmt", "yuv420p", "-g", str(int(fps) * 2), "-colorspace", "bt709", "-color_primaries", "bt709",
                "-color_trc", "bt709", "-color_range", "tv", "-movflags", "+faststart", path]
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
        qh, qfps = QUALITY[quality]
        # quality heights are for the short side
        scale = qh / min(sw, sh)
        fps = fps or qfps
    w, h = int(round(sw * scale / 2)) * 2, int(round(sh * scale / 2)) * 2
    return w, h, scale, fps


def _auto_workers(frames):
    # Longer renders are split over a few processes (each simulates the scene up to its slice and draws only
    # that slice). Short ones are not worth the extra start-up. Override with --workers N or TAMBA_WORKERS.
    if os.environ.get("TAMBA_WORKERS"):
        return max(1, int(os.environ["TAMBA_WORKERS"]))
    if frames < 600 or (os.cpu_count() or 1) < 8:
        return 1
    return 3


def concat(parts, out):
    """Join mp4 files that share codec settings without re-encoding."""
    tmp = tempfile.mkdtemp(prefix="tamba_")
    try:
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w", encoding="utf-8") as f:
            f.writelines("file '" + os.path.abspath(x).replace(os.sep, "/") + "'" + chr(10) for x in parts)
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        r = subprocess.run([ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
                            "-i", lst, "-c", "copy", "-movflags", "+faststart", out], capture_output=True)
        return r.returncode == 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _render_parallel(scene_cls, out, quality, fps, gpu, encoder, crf, workers, n, quiet, idle=None):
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
               "--range", f"{edges[k]}:{edges[k + 1]}", "--encoder", encoder, "--no-lint"]
        if getattr(scene_cls, "_joined", False):
            cmd += ["--joined"]
        if fps:
            cmd += ["--fps", str(fps)]
        if crf:
            cmd += ["--crf", str(crf)]
        if not gpu:
            cmd += ["--cpu"]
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
           workers=None, frames=None, idle=None):
    """Render a Scene subclass to an mp4. Returns a dict of stats.

    workers: processes to split the work over (default: automatic, up to 4).  frames=(a, b) renders a slice.
    """
    w, h, scale, fps_o = _dims(scene_cls, quality, fps)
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
            dt = _render_parallel(base_cls, out, quality, fps, gpu, encoder, crf, workers, n_all, quiet, idle)
            idle = None if dt is not None else idle
            if dt is not None:
                if not quiet:
                    print(f"OK {out}  {n_all / scene_cls.fps:.2f}s  {w}x{h}@{scene_cls.fps}  {n_all} frames in "
                          f"{dt:.1f}s ({n_all / max(dt, 1e-9):.0f} fps, {workers} workers)")
                return {"out": out, "frames": n_all, "seconds": n_all / scene_cls.fps, "size": (w, h),
                        "fps": scene_cls.fps, "elapsed": dt, "workers": workers}
    lo, hi = frames if frames is not None else (0, None)
    scene = scene_cls()
    tgt = Target(w, h, gpu)
    wr = Writer(out, w, h, scene.fps, encoder, crf, tgt.pix)
    rc = RC()
    rc.scale = scale
    rc.gl = tgt.gl
    t0 = time.perf_counter()
    st = {"drawn": 0, "last": None, "pending": False}

    def flush_pending():
        st["last"] = tgt.fetch()
        st["pending"] = False
        wr.write(st["last"])

    def sink(i, t, dirty):
        if i < lo:
            return
        if dirty or (st["last"] is None and not st["pending"]):
            if st["pending"]:
                flush_pending()
            rc.t, rc.frame = t, i
            scene._draw(tgt.canvas, rc)
            tgt.submit()
            st["pending"] = True
            st["drawn"] += 1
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
            "drawn": stats["drawn"], "gpu": tgt.gpu, "encoder": wr.encoder, "built": scene.t}
    if not quiet:
        over = ""
        if scene.duration is not None and scene.t > scene.duration + 1e-6:
            over = f"  (build ran {scene.t:.2f}s, cut to {scene.duration:g}s)"
        print(f"OK {out}  {n / scene.fps:.2f}s  {w}x{h}@{scene.fps}  {n} frames in {dt:.1f}s "
              f"({n / max(dt, 1e-9):.0f} fps, {'gpu' if tgt.gpu else 'cpu'}+{wr.encoder}){over}")
    return info


def _frames_at(scene_cls, times, scale, gpu=True):
    """Render stills at the given times. Returns (list of skia.Image, total_duration or None)."""
    scene = scene_cls()
    w, h = int(round(scene.size[0] * scale)), int(round(scene.size[1] * scale))
    tgt = Target(w, h, gpu)
    rc = RC()
    rc.scale = scale
    rc.gl = tgt.gl
    want = {max(0, int(round(t * scene.fps))): k for k, t in enumerate(times)}
    out = [None] * len(times)

    def sink(i, t, dirty):
        if i in want:
            rc.t, rc.frame = t, i
            scene._draw(tgt.canvas, rc)
            out[want[i]] = tgt.snapshot()

    scene._run(sink, limit=max(want))
    return out, scene


def duration_of(scene_cls):
    s = scene_cls()
    n = s._run(None)
    return n / s.fps


def still(scene_cls, t=0.0, out=None, scale=1.0, gpu=True):
    """Render one frame at time t (seconds) to a PNG."""
    imgs, scene = _frames_at(scene_cls, [t], scale, gpu)
    if imgs[0] is None:
        raise ValueError(f"t={t}s is past the end of the scene")
    out = out or os.path.join("out", f"{scene_cls.__name__}_{t:g}s.png")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    imgs[0].save(out, skia.kPNG)
    return out


def sheet(scene_cls, n=8, cols=4, out=None, width=1920, times=None, gpu=True):
    """Contact sheet: n frames spread over the whole video in ONE image (cheap way to review a video)."""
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
    imgs, scene = _frames_at(scene_cls, times, scale, gpu)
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
        label = f"{t:.1f}s"
        tw = font.measureText(label)
        c.drawRect(skia.Rect.MakeXYWH(x, y, tw + 12, font.getSize() + 8), skia.Paint(Color=skia.Color(0, 0, 0, 190)))
        c.drawString(label, x + 6, y + font.getSize() + 1, font, skia.Paint(Color=skia.ColorWHITE, AntiAlias=True))
    out = out or os.path.join("out", f"{scene_cls.__name__}_sheet.png")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    surf.makeImageSnapshot().save(out, skia.kPNG)
    return out
