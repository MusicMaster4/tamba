"""Command line: python -m tamba <command>

  render FILE [Scene]   -> mp4            -q draft|low|hd|2k|4k   --fps N   -o out.mp4   --cpu   --join [--xfade S]
                           --motion-blur S   (shutter; default 0.5 for hd and up, 0 for draft / low)
  frame  FILE [Scene]   -> png at -t SEC  (--scale 0.5 for a small preview)
  sheet  FILE [Scene]   -> ONE png with -n frames across the video (cheapest way to review)
  check  FILE [Scene]   -> text report: off-screen / overlapping text, duration   (--timeline: what happens when)
  doctor                -> environment report (GPU, ffmpeg, encoder, fonts)
  new    NAME           -> scaffold a scene file      (--template to pick one; `list templates`)
  font   add "Family Name"   -> download a Google Font into ./fonts (then use font="Family Name")
  list   presets|eases|colors|palettes|fonts|templates|icons [query]
  api    [Name]         -> compact reference for a class / function
"""
from __future__ import annotations

import argparse
import importlib.util
import inspect
import os
import sys


def load_scenes(path, name=None):
    from .scene import Scene
    path = os.path.abspath(path)
    if not os.path.exists(path):
        sys.exit(f"File not found: {path}")
    sys.path.insert(0, os.path.dirname(path))
    spec = importlib.util.spec_from_file_location("_tamba_scene_" + os.path.basename(path)[:-3], path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    scenes = [v for v in vars(mod).values()
              if inspect.isclass(v) and issubclass(v, Scene) and v is not Scene and v.__module__ == mod.__name__]
    def line(c):
        try:
            return inspect.getsourcelines(c)[1]
        except Exception:
            return 0
    scenes.sort(key=line)            # file order (a scene may reuse a name that `import *` brought in)
    if name:
        scenes = [s for s in scenes if s.__name__ == name]
    for sc in scenes:
        sc._src = path
    if not scenes:
        sys.exit(f"No Scene subclass{' named ' + name if name else ''} found in {path}")
    return scenes


def _out(args, scene, ext, many, suffix=""):
    if args.out and not many:
        return args.out
    stem = os.path.splitext(os.path.basename(args.file))[0]
    base = stem if not many else f"{stem}_{scene.__name__}"
    return os.path.join(args.out if (args.out and many) else "out", base + suffix + ext)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tamba", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("file")
        p.add_argument("scene", nargs="?")
        p.add_argument("-o", "--out")
        p.add_argument("--cpu", action="store_true", help="force CPU rasteriser")

    p = sub.add_parser("render")
    common(p)
    p.add_argument("-q", "--quality", default="hd", choices=["draft", "low", "hd", "2k", "4k"])
    p.add_argument("--fps", type=int)
    p.add_argument("--encoder", default="auto", choices=["auto", "nvenc", "x264"])
    p.add_argument("--crf", type=int)
    p.add_argument("--workers", type=int, help="render processes (default: auto, up to 4)")
    p.add_argument("--range", help=argparse.SUPPRESS)
    p.add_argument("--joined", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--join", action="store_true", help="render every scene in the file and join them into one video")
    p.add_argument("--xfade", type=float, default=0.0, help="with --join: cross-fade seconds between scenes (0 = cut)")
    p.add_argument("--motion-blur", type=float, default=None, dest="motion_blur",
                   help="shutter as a fraction of a frame (0.5 = 180 deg); default: 0.5 for hd and up, 0 for draft/low")
    p.add_argument("--no-lint", action="store_true", help="skip the layout check printed after the render")
    p = sub.add_parser("frame")
    common(p)
    p.add_argument("-t", "--time", type=float, default=0.0)
    p.add_argument("--scale", type=float, default=1.0)
    p = sub.add_parser("sheet")
    common(p)
    p.add_argument("-n", type=int, default=8)
    p.add_argument("--cols", type=int, default=4)
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--times", help="comma separated seconds, e.g. 1,2.5,7")
    p = sub.add_parser("check")
    common(p)
    p.add_argument("--timeline", action="store_true", help="also list what happens when")
    sub.add_parser("doctor")
    p = sub.add_parser("new")
    p.add_argument("name")
    p.add_argument("--template", default="blank")
    p = sub.add_parser("list")
    p.add_argument("what", nargs="?", default="presets")
    p.add_argument("query", nargs="?")
    p = sub.add_parser("api")
    p.add_argument("name", nargs="?")
    p = sub.add_parser("font")
    p.add_argument("action", choices=["add", "list"])
    p.add_argument("name", nargs="?")

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = ap.parse_args(argv)
    if args.cmd is None:
        ap.print_help()
        return 0

    if args.cmd == "doctor":
        from .info import doctor
        print(doctor())
        return 0
    if args.cmd in ("render", "frame", "sheet", "check"):
        from . import renderer as R
        scenes = load_scenes(args.file, args.scene)
        many = len(scenes) > 1
        join = args.cmd == "render" and args.join and many
        parts, secs = [], []
        for k, sc in enumerate(scenes):
            if args.cmd == "render":
                rng = tuple(int(v) for v in args.range.split(":")) if args.range else None
                if args.joined:
                    sc._joined = True
                lint = []
                idle = None
                if not (args.range or args.no_lint):
                    from .check import issues
                    idle = lambda sc=sc: lint.append(issues(sc))
                if join:
                    sc._joined = True
                    target = os.path.join("out", f".part{k}_{sc.__name__}.mp4")
                    parts.append(target)
                else:
                    target = _out(args, sc, ".mp4", many)
                info = R.render(sc, target, quality=args.quality, fps=args.fps, gpu=not args.cpu, encoder=args.encoder,
                                crf=args.crf, workers=args.workers, frames=rng, idle=idle, quiet=join,
                                motion_blur=args.motion_blur)
                secs.append(info["seconds"])
                if join:
                    print(f"   {sc.__name__}")
                if lint and lint[0]:
                    print(lint[0])
            elif args.cmd == "frame":
                o = R.still(sc, args.time, _out(args, sc, ".png", many, f"_{args.time:g}s"), args.scale, not args.cpu)
                print(f"OK {o}")
            elif args.cmd == "sheet":
                times = [float(x) for x in args.times.split(",")] if args.times else None
                o = R.sheet(sc, args.n, args.cols, _out(args, sc, ".png", many, "_sheet"), args.width, times, not args.cpu)
                print(f"OK {o}")
            else:
                from .check import check
                print(check(sc, timeline=args.timeline))
        if join:
            stem = os.path.splitext(os.path.basename(args.file))[0]
            out = args.out or os.path.join("out", stem + ".mp4")
            ok = R.concat(parts, out, xfade=args.xfade, seconds=secs, encoder=args.encoder, crf=args.crf)
            for x in parts:
                if os.path.exists(x):
                    os.remove(x)
            print(f"OK {out}  ({len(parts)} scenes joined)" if ok else "ffmpeg could not join the scenes")
        return 0
    if args.cmd == "new":
        from .templates import scaffold
        print(scaffold(args.name, args.template))
        return 0
    if args.cmd == "list":
        from .info import listing
        print(listing(args.what, args.query))
        return 0
    if args.cmd == "font":
        from .info import font_add, listing
        print(font_add(args.name) if args.action == "add" and args.name else listing("fonts"))
        return 0
    if args.cmd == "api":
        from .info import api
        print(api(args.name))
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
