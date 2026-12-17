"""Self-describing reference for the CLI: `tamba list ...`, `tamba api [Name]`, `tamba font add`.

Generated from the live objects, so it can never drift from the code.
"""
from __future__ import annotations

import inspect
import os
import textwrap


def listing(what="presets", query=None) -> str:
    what = (what or "presets").lower()
    if what == "presets":
        from .presets import ENTER, EXIT, TEXT_ALIASES, ORDERS
        return "\n".join([
            "enter (any node):  " + " ".join(list(ENTER) + ["draw", "land"]),
            "enter (text only): " + " ".join(list(TEXT_ALIASES) + ["mask", "scramble"]),
            "exit:              " + " ".join(list(EXIT) + ["undraw"]),
            "emphasis:          pulse() wiggle() shake() flash(color) ripple() trace() spotlight()"
            "   (spotlight() with no nodes restores)",
            "weight / accents:  squash(0.18) burst(n=8, spread=360)   enter(\"land\") falls, squashes, settles",
            "craft (on .to()):  arc=0.25 (bowed path)  lean=8 (tilts into the move)  smear=0.3 (stretches along it)",
            "holds:             ease=\"steps(6)\"  anim.stepped(12) (any animation on twos; stays crisp under motion blur)",
            "idle loops:        float(amp, period) breathe(amount) sway(deg) spin(period) orbit(center)"
            "   (return the node; .still() stops)",
            "choreography:      stagger(*anims, lag=, order=)  follow(group, dx=.., lag=)  Seq(..)  Par(..)",
            'type:              typewrite(text, cps=14)  swap(text, "new words")  Roll(0).to(value=..)  text.to(tracking=0.3)',
            "hand-drawn:        sketch(node, boil=6)  Hatch(shape)  scribble(n) squiggle(n) hand_arrow(a, b) cross_out(n) tick(at)",
            "beats:             self.transition(\"push\"|\"slide\"|\"wipe\"|\"zoom\"|\"fade\"|\"iris\"|\"clock\"|\"panels\"|\"split\", keep=[..])",
            'options:           dur, ease, delay, lag, by="chars"|"words"|"lines"|"children"|"leaves", reverse,',
            "                   order=" + " ".join(ORDERS),
        ])
    if what == "eases":
        from .easing import EASES
        return (" ".join(sorted(EASES)) + '\nalso:  "spring(0.3)" (bounce 0..0.6)  "bezier(x1,y1,x2,y2)" (CSS curve)  "steps(6)" / "steps(6,out_cubic)" (held poses)'
                "\npicks: smooth = moves (default)  emphasized = entrances  accelerate = exits  "
                "swift = wipes / big moves  spring = scale-ins  anticipate = pull back first")
    if what == "colors":
        from . import color as C
        skip = ("accent", "accent2", "none", "transparent")
        names = "  ".join(f"{k.upper()} {v}" for k, v in C.NAMES.items() if k not in skip)
        return (names + "\nACCENT / ACCENT2 follow the scene palette. Any \"#hex\" works. Helpers: alpha(c, 0.5) "
                "mix(a, b, t) lighten(c) darken(c) gradient(a, b, angle=90) radial(...) sweep(...)")
    if what == "palettes":
        from . import color as C
        rows = [f"{k:9s}{' '.join(r)}   accent {a}  accent2 {a2}" for k, (r, a, a2) in C.PALETTES.items()]
        return "\n".join(rows) + ('\nUse: class S(Scene): palette = "ember"   (or a list of colours). '
                                  "palette(n) / series(n) sample it.")
    if what == "fonts":
        from . import text as T
        return "\n".join([
            "families: " + ", ".join(T.fonts()),
            "aliases:  " + ", ".join(f"{k} = {v}" for k, v in T.ALIASES.items()),
            'use:      Text("hi", font="serif")   or   class S(Scene): font = "Family Name"',
            'add:      python -m tamba font add "Playfair Display"     (Google Fonts -> ./fonts)',
            '          or drop any .ttf / .otf into ./fonts, or pass font="path/to/file.ttf"',
            "styles:   Display Title Heading Subtitle Body Label Caption Quote Mono",
        ])
    if what == "icons":
        from .icons import find_icons, _load
        names = find_icons(query or "", 60)
        head = f"{len(_load())} icons. " + (f"matches for {query!r}:" if query else "first 60 (pass a search word):")
        return head + "\n" + " ".join(names)
    if what == "templates":
        from .templates import TEMPLATES
        return "\n".join(f"{k:12s}{v[0]}" for k, v in TEMPLATES.items())
    return "list what? presets | eases | colors | palettes | fonts | icons [query] | templates | checks"


def _sig(obj):
    try:
        s = str(inspect.signature(obj))
    except (TypeError, ValueError):
        return "(...)"
    s = s.replace("(self, ", "(").replace("(self)", "()")
    for a, b in (("array([1., 0.])", "RIGHT"), ("array([-1.,  0.])", "LEFT"), ("array([0., 1.])", "UP"),
                 ("array([ 0., -1.])", "DOWN"), ("array([0., 0.])", "CENTER"), ("array([1., 1.])", "UR"),
                 ("array([-1.,  1.])", "UL")):
        s = s.replace(a, b)
    return s if len(s) < 170 else s[:167] + "...)"


def api(name=None) -> str:
    import tamba
    if not name:
        groups = {}
        for k, v in vars(tamba).items():
            if k.startswith("_") or inspect.ismodule(v) or not (inspect.isclass(v) or inspect.isfunction(v)):
                continue
            mod = getattr(v, "__module__", "") or ""
            if not mod.startswith("tamba"):
                continue
            groups.setdefault(mod.replace("tamba.", ""), []).append(k)
        out = ["tamba API index — `python -m tamba api <Name>` for details"]
        for g, names in groups.items():
            out.append(f"{g}: " + " ".join(sorted(names)))
        return "\n".join(out)
    obj = getattr(tamba, name, None)
    if obj is None:
        import difflib
        close = difflib.get_close_matches(name, [k for k in vars(tamba) if not k.startswith("_")], 5, 0.4)
        return f"No {name!r} in tamba. Close: {', '.join(close) or 'none'}"
    out = [f"{name}{_sig(obj.__init__ if inspect.isclass(obj) else obj)}"]
    doc = inspect.getdoc(obj)
    if doc:
        out.append(textwrap.indent(doc, "  "))
    if inspect.isclass(obj):
        seen = set()
        for klass in obj.__mro__:
            if klass is object or not klass.__module__.startswith("tamba"):
                continue
            if klass is not obj and klass.__name__ in ("Node", "Group", "Shape", "Text"):
                out.append(f"[inherits {klass.__name__}: python -m tamba api {klass.__name__}]")
                continue
            rows = []
            for k, v in vars(klass).items():
                if k.startswith("_") or k in seen:
                    continue
                seen.add(k)
                if inspect.isfunction(v):
                    d = (inspect.getdoc(v) or "").split("\n")[0]
                    rows.append(f"  .{k}{_sig(v)}" + (f"  # {d}" if d else ""))
            if rows:
                out.append(f"[{klass.__name__}]")
                out.extend(rows)
    return "\n".join(out)


def font_add(name, dest="fonts"):
    """Download a family from Google Fonts (github.com/google/fonts) into ./fonts."""
    import json
    import re
    import urllib.error
    import urllib.request
    slug = re.sub(r"[^a-z0-9]", "", name.lower())
    hdr = {"User-Agent": "tamba-font-fetcher"}
    for lic in ("ofl", "apache", "ufl"):
        url = f"https://api.github.com/repos/google/fonts/contents/{lic}/{slug}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=30) as r:
                items = json.load(r)
        except urllib.error.HTTPError:
            continue
        except Exception as e:
            return f"Could not reach GitHub: {e}"
        fonts = [i for i in items if i["name"].lower().endswith((".ttf", ".otf"))]
        if not fonts:
            continue
        os.makedirs(dest, exist_ok=True)
        for i in fonts + [i for i in items if i["name"] in ("OFL.txt", "LICENSE.txt")]:
            is_font = i["name"].lower().endswith((".ttf", ".otf"))
            fn = i["name"] if is_font else f"{slug}-{i['name']}"
            with urllib.request.urlopen(urllib.request.Request(i["download_url"], headers=hdr), timeout=60) as r:
                data = r.read()
            with open(os.path.join(dest, fn), "wb") as f:
                f.write(data)
        from . import text as T
        T._registry = None
        fam = T._describe(os.path.join(dest, fonts[0]["name"]))["family"]
        return (f"OK {len(fonts)} file(s) -> ./{dest}   use: font=\"{fam}\"  or  class S(Scene): font = \"{fam}\"")
    return f"No Google Font named {name!r}. Download any .ttf yourself and drop it into ./{dest}."


def doctor() -> str:
    """One-screen environment report, so nobody has to debug the toolchain by trial and error."""
    import sys
    out = [f"python   {sys.version.split()[0]}"]
    try:
        import skia
        out.append(f"skia     {getattr(skia, '__version__', '?')}")
    except Exception as e:
        out.append(f"skia     MISSING ({e})")
    try:
        from . import renderer as R
        t = R.Target(64, 64)
        out.append(f"gpu      {R._gl['name'] if t.gpu else 'none - CPU rendering (' + str(R._gl.get('err', 'no OpenGL')) + ')'}")
        exe = R.ffmpeg_exe()
        out.append(f"ffmpeg   {exe}")
        out.append(f"encoder  {'h264_nvenc (GPU)' if R._nvenc_ok(exe) else 'libx264 (CPU)'}")
    except Exception as e:
        out.append(f"render   PROBLEM: {e}")
    from . import text as T
    out.append(f"fonts    {', '.join(T.fonts())}")
    out.append("ok       ready: python -m tamba new demo --template pie && python -m tamba render demo.py -q draft")
    return "\n".join(out)
