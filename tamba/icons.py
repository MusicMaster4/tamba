"""2,000+ line icons (Lucide, ISC licence) as vector shapes: Icon("rocket", size=120, color=BLUE).

Find names with:  python -m tamba list icons <query>     (searches names and tags)
"""
from __future__ import annotations

import difflib
import json
import os

import skia

from . import color as C
from .shapes import Shape, svg_path

_data = None


def _load():
    global _data
    if _data is None:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "icons.json")
        with open(p, encoding="utf-8") as f:
            _data = json.load(f)
    return _data


def find_icons(query="", limit=40):
    """Icon names matching a word (in the name or its tags)."""
    d = _load()
    q = query.lower().strip()
    if not q:
        return sorted(d)[:limit]
    name_hits = [k for k in d if q in k]
    tag_hits = [k for k, v in d.items() if k not in name_hits and any(q in t for t in v["t"])]
    return (sorted(name_hits, key=len) + sorted(tag_hits))[:limit]


def icon_path(name) -> skia.Path:
    d = _load()
    if name not in d:
        close = difflib.get_close_matches(name, d.keys(), 6, 0.5) or find_icons(name.split("-")[0], 6)
        raise ValueError(f"No icon {name!r}. Close: {', '.join(close) or 'none'}. "
                         f"Search: python -m tamba list icons <word>")
    p = skia.Path()
    f = float
    for tag, a in d[name]["n"]:
        if tag == "path":
            p.addPath(svg_path(a["d"]))
        elif tag == "circle":
            p.addCircle(f(a["cx"]), f(a["cy"]), f(a["r"]))
        elif tag == "ellipse":
            cx, cy, rx, ry = f(a["cx"]), f(a["cy"]), f(a["rx"]), f(a["ry"])
            p.addOval(skia.Rect.MakeLTRB(cx - rx, cy - ry, cx + rx, cy + ry))
        elif tag == "rect":
            x, y, w, h = f(a.get("x", 0)), f(a.get("y", 0)), f(a["width"]), f(a["height"])
            rx = f(a.get("rx", a.get("ry", 0)))
            ry = f(a.get("ry", rx))
            r = skia.Rect.MakeXYWH(x, y, w, h)
            if rx or ry:
                p.addRoundRect(r, rx, ry)
            else:
                p.addRect(r)
        elif tag == "line":
            p.moveTo(f(a["x1"]), f(a["y1"]))
            p.lineTo(f(a["x2"]), f(a["y2"]))
        elif tag in ("polyline", "polygon"):
            nums = [f(v) for v in a["points"].replace(",", " ").split()]
            p.moveTo(nums[0], nums[1])
            for i in range(2, len(nums), 2):
                p.lineTo(nums[i], nums[i + 1])
            if tag == "polygon":
                p.close()
    return p


class Icon(Shape):
    """Line icon. size = box edge in px; weight = stroke thickness on the 24-unit grid (default 2)."""

    _color_target = "stroke"

    def __init__(self, name, size=96.0, color=None, weight=2.0, **kw):
        k = size / 24.0
        m = skia.Matrix.Translate(-12, -12)
        m.postScale(k, k)
        q = skia.Path()
        icon_path(name).transform(m, q)
        self.icon = name
        self._isize = size
        kw.setdefault("stroke", color if color is not None else C.FG)
        kw.setdefault("stroke_width", weight * k)
        super().__init__(q, **kw)

    def _own_bounds(self):
        s = self._isize / 2
        return skia.Rect.MakeLTRB(-s, -s, s, s)
