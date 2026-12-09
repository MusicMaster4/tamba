"""Colors, palette and gradients.

Colors are accepted everywhere as: hex strings ("#4C9BFF", "#fff", "#rrggbbaa"),
palette names ("blue", "accent", "muted"), or (r, g, b[, a]) float tuples in 0..1.
Interpolation happens in OKLab so tweens never pass through muddy greys.
"""
from __future__ import annotations

import math

import skia

# ----------------------------------------------------------------- ink & surfaces (warm neutrals)
BG = "#151515"
SURFACE = "#1D1C1B"      # panels
SURFACE2 = "#282725"     # tracks, raised panels
GRID = "#2A2927"         # hairline gridlines
LINE = "#3D3B38"         # axes, dividers
DIM = "#5F5B54"          # very quiet
MUTED = "#8E897F"        # axis labels, captions
SOFT = "#CBC5B9"         # secondary text
FG = "#F1EDE4"           # primary text (warm white)
WHITE = "#FFFFFF"
BLACK = "#000000"

# Named hues: pigment-like, tuned to sit together on the dark surface.
RED = "#E5533D"
ORANGE = "#F0883A"
YELLOW = "#F4C14F"
LIME = "#BACB5C"
GREEN = "#6CC07A"
TEAL = "#38BDA5"
CYAN = "#54C8DE"
BLUE = "#4A93EA"
INDIGO = "#6C7BEA"
PURPLE = "#9C80E3"
PINK = "#EC7AA6"

# Status colours (only for good / warning / bad meaning).
GOOD = "#57B86A"
WARNING = "#F4C14F"
CRITICAL = "#E5533D"

# Palettes are RAMPS (low -> high). A scene picks one: `palette = "ember"`. Charts, surfaces, particle
# clouds and the symbolic colours ACCENT / ACCENT2 all draw from it, so a video stays in one colour world.
PALETTES = {
    #          ramp (low -> high)                                                     accent      accent2
    "aurora": (["#6C7BEA", "#4C9BFF", "#3BD3E8", "#2DD4A7", "#FFC53D", "#FF6FA9"], "#3BD3E8", "#FFC53D"),
    "ember": (["#A8362F", "#E5533D", "#F0883A", "#F6C461", "#FCEFC8"], "#F0883A", "#FCEFC8"),
    "glacier": (["#3F5EDB", "#3F90E8", "#58C2EC", "#A6E4EC", "#F1FAF6"], "#58C2EC", "#F6C461"),
    "meadow": (["#2E9070", "#58B46A", "#A9CF60", "#E4DD7C", "#F8F4D2"], "#A9CF60", "#F8F4D2"),
    "dusk": (["#5A5CD8", "#9A5FE3", "#E0589B", "#FF8B5C", "#FFD37C"], "#E0589B", "#FFD37C"),
    "paper": (["#6F6B63", "#A49F94", "#D6D0C3", "#F4F0E6"], "#F4F0E6", "#E5533D"),
    "tide": (["#1E6C8C", "#2A9C9B", "#4FC6B6", "#9DE2CD", "#EAF7EE"], "#4FC6B6", "#FF8A6B"),
    "orchid": (["#4A4FC4", "#7653D3", "#AE5BC9", "#E08ABD", "#F8D9E4"], "#AE5BC9", "#F8D9E4"),
    "slate": (["#525C69", "#7E8998", "#B3BCC7", "#E7EBEF"], "#E7EBEF", "#4A93EA"),
}
ACCENT = "accent"        # symbolic: resolved against the active palette when drawn
ACCENT2 = "accent2"

NAMES = {
    "bg": BG, "surface": SURFACE, "surface2": SURFACE2, "grid": GRID, "line": LINE, "dim": DIM,
    "muted": MUTED, "soft": SOFT, "fg": FG, "white": WHITE, "black": BLACK,
    "blue": BLUE, "cyan": CYAN, "teal": TEAL, "green": GREEN, "lime": LIME, "yellow": YELLOW,
    "orange": ORANGE, "red": RED, "pink": PINK, "purple": PURPLE, "indigo": INDIGO,
    "good": GOOD, "warning": WARNING, "critical": CRITICAL,
    "transparent": "#00000000", "none": "#00000000",
}
_active = {"name": None, "ramp": []}


def use_palette(name="aurora"):
    """Activate a palette by name, or pass a list of colours (low -> high) for a custom ramp."""
    if isinstance(name, str):
        if name not in PALETTES:
            raise ValueError(f"Unknown palette {name!r}. Options: {', '.join(PALETTES)} (or pass a list of colours)")
        rmp, acc, acc2 = PALETTES[name]
    else:
        rmp = [to_hex(c) for c in name]
        acc, acc2 = rmp[len(rmp) // 2], rmp[-1]
    _cache.clear()
    _active["name"], _active["ramp"] = name, list(rmp)
    NAMES["accent"], NAMES["accent2"] = acc, acc2


def palette(n=None):
    """The active ramp (list of colours low -> high). palette(n) resamples it to n colours."""
    return list(_active["ramp"]) if n is None else ramp(_active["ramp"], n)


def series(n):
    """n distinct colours for chart series, spread along the active palette."""
    r = _active["ramp"]
    if n <= 1:
        return [rgba("accent")]
    if n <= len(r):
        idx = [round(i * (len(r) - 1) / (n - 1)) for i in range(n)]
        return [rgba(r[i]) for i in idx]
    return ramp(r, n)


_cache: dict = {}


def rgba(c) -> tuple:
    """Any colour spec -> (r, g, b, a) floats in 0..1."""
    if isinstance(c, tuple):
        return c if len(c) == 4 else (c[0], c[1], c[2], 1.0)
    hit = _cache.get(c)
    if hit is not None:
        return hit
    if isinstance(c, str):
        s = c.strip()
        if not s.startswith("#"):
            key = s.lower()
            if key not in NAMES:
                raise ValueError(f"Unknown colour {c!r}. Use a hex string or one of: {', '.join(sorted(NAMES))}")
            s = NAMES[key]
        h = s[1:]
        if len(h) in (3, 4):
            h = "".join(ch * 2 for ch in h)
        if len(h) == 6:
            h += "ff"
        if len(h) != 8:
            raise ValueError(f"Bad hex colour {c!r}")
        out = tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4, 6))
        _cache[c] = out
        return out
    if isinstance(c, (list,)) or hasattr(c, "__len__"):
        t = tuple(float(v) for v in c)
        return t if len(t) == 4 else (t[0], t[1], t[2], 1.0)
    raise TypeError(f"Cannot interpret {c!r} as a colour")


def to_hex(c) -> str:
    r, g, b, a = rgba(c)
    s = "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))
    return s if a >= 0.999 else s + "%02X" % round(a * 255)


def sk(c, alpha: float = 1.0) -> skia.Color4f:
    r, g, b, a = rgba(c)
    return skia.Color4f(r, g, b, max(0.0, min(1.0, a * alpha)))


def alpha(c, a: float) -> tuple:
    """Same colour with its alpha multiplied by a."""
    r, g, b, a0 = rgba(c)
    return (r, g, b, a0 * a)


# ----------------------------------------------------------------- OKLab
def _lin(u):
    return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4


def _gam(u):
    u = max(0.0, min(1.0, u))
    return 12.92 * u if u <= 0.0031308 else 1.055 * u ** (1 / 2.4) - 0.055


def _to_lab(c):
    r, g, b = _lin(c[0]), _lin(c[1]), _lin(c[2])
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def _from_lab(L, A, B):
    l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3
    m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3
    s = (L - 0.0894841775 * A - 1.2914855480 * B) ** 3
    return (_gam(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
            _gam(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
            _gam(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s))


def mix(a, b, t: float = 0.5) -> tuple:
    """Perceptual (OKLab) interpolation between two colours."""
    ca, cb = rgba(a), rgba(b)
    if t <= 0:
        return ca
    if t >= 1:
        return cb
    # A fully transparent endpoint borrows the other side's hue so fades stay clean.
    if ca[3] == 0:
        ca = (cb[0], cb[1], cb[2], 0.0)
    if cb[3] == 0:
        cb = (ca[0], ca[1], ca[2], 0.0)
    la, lb = _to_lab(ca), _to_lab(cb)
    L = la[0] + (lb[0] - la[0]) * t
    ch_a, ch_b = math.hypot(la[1], la[2]), math.hypot(lb[1], lb[2])
    if ch_a > 0.04 and ch_b > 0.04:
        # both chromatic: travel around the hue wheel so the midpoint stays vivid instead of grey
        ha, hb = math.atan2(la[2], la[1]), math.atan2(lb[2], lb[1])
        dh = (hb - ha + math.pi) % (2 * math.pi) - math.pi
        h = ha + dh * t
        c = ch_a + (ch_b - ch_a) * t
        A, B = c * math.cos(h), c * math.sin(h)
    else:
        A, B = la[1] + (lb[1] - la[1]) * t, la[2] + (lb[2] - la[2]) * t
    r, g, bl = _from_lab(L, A, B)
    return (r, g, bl, ca[3] + (cb[3] - ca[3]) * t)


def lighten(c, amt: float = 0.2) -> tuple:
    return mix(c, WHITE, amt)


def darken(c, amt: float = 0.2) -> tuple:
    return mix(c, BLACK, amt)


def ramp(colors, n: int) -> list:
    """n colours sampled evenly along a multi-stop OKLab ramp."""
    colors = list(colors)
    if n == 1:
        return [rgba(colors[0])]
    out = []
    for i in range(n):
        u = i / (n - 1) * (len(colors) - 1)
        k = min(int(u), len(colors) - 2)
        out.append(mix(colors[k], colors[k + 1], u - k))
    return out


def sample(colors, t: float) -> tuple:
    """Colour at position t (0..1) along a multi-stop ramp."""
    colors = list(colors)
    u = max(0.0, min(1.0, t)) * (len(colors) - 1)
    k = min(int(u), len(colors) - 2)
    return mix(colors[k], colors[k + 1], u - k)


# ----------------------------------------------------------------- gradients
class Gradient:
    """A paint that spans the bounding box of whatever it is applied to.

    gradient("#f0f", "#0ff", angle=90)   linear, angle in degrees (0 = left->right, 90 = bottom->top)
    radial("#fff", "#0000")              centre -> edge
    sweep("#f00", "#00f", "#f00")        around the centre
    """

    def __init__(self, kind, colors, angle=0.0, stops=None):
        self.kind = kind
        self.colors = [rgba(c) for c in colors]
        self.angle = angle
        self.stops = stops

    def oklab_stops(self, a: float = 1.0, sub: int = 6):
        """(colours, positions) with extra stops between each pair, so Skia's sRGB lerp follows the OKLab path."""
        src = self.colors
        pos = list(self.stops) if self.stops and len(self.stops) == len(src) else \
            [i / max(len(src) - 1, 1) for i in range(len(src))]
        if len(src) == 1:
            src, pos = src * 2, [0.0, 1.0]
        key = (tuple(src), tuple(pos), sub)
        hit = _stops_cache.get(key)
        if hit is None:
            cols, ps = [src[0]], [pos[0]]
            for i in range(len(src) - 1):
                c0, c1, p0, p1 = src[i], src[i + 1], pos[i], pos[i + 1]
                close = sum(abs(u - v) for u, v in zip(c0, c1)) < 0.02 or p1 - p0 < 1e-4
                for k in range(1, 1 if close else sub):
                    cols.append(mix(c0, c1, k / sub))
                    ps.append(p0 + (p1 - p0) * k / sub)
                cols.append(c1)
                ps.append(p1)
            if len(_stops_cache) > 512:
                _stops_cache.clear()
            hit = _stops_cache[key] = (cols, ps)
        cols, ps = hit
        return [skia.Color4f(c[0], c[1], c[2], max(0.0, min(1.0, c[3] * a))).toColor() for c in cols], ps

    def shader(self, rect: skia.Rect, a: float = 1.0):
        cols, ps = self.oklab_stops(a)
        cx, cy = rect.centerX(), rect.centerY()
        w, h = max(rect.width(), 1e-3), max(rect.height(), 1e-3)
        kw = {"positions": ps}
        if self.kind in ("linear", "along"):
            th = math.radians(self.angle)
            dx, dy = math.cos(th), -math.sin(th)
            half = (abs(dx) * w + abs(dy) * h) / 2
            p0 = skia.Point(cx - dx * half, cy - dy * half)
            p1 = skia.Point(cx + dx * half, cy + dy * half)
            return skia.GradientShader.MakeLinear([p0, p1], cols, **kw)
        if self.kind == "radial":
            return skia.GradientShader.MakeRadial(skia.Point(cx, cy), max(w, h) / 2, cols, **kw)
        m = skia.Matrix.RotateDeg(-self.angle, skia.Point(cx, cy))
        return skia.GradientShader.MakeSweep(cx, cy, cols, localMatrix=m, **kw)

    def lerp(self, other, t):
        if not isinstance(other, Gradient):
            other = Gradient(self.kind, [other] * len(self.colors), self.angle, self.stops)
        if len(other.colors) != len(self.colors):
            return self if t < 0.5 else other
        return Gradient(other.kind if t >= 0.5 else self.kind,
                        [mix(a, b, t) for a, b in zip(self.colors, other.colors)],
                        self.angle + (other.angle - self.angle) * t,
                        other.stops if t >= 0.5 else self.stops)


_stops_cache: dict = {}


def gradient(*colors, angle=0.0, stops=None) -> Gradient:
    return Gradient("linear", colors, angle, stops)


def along(*colors, stops=None) -> Gradient:
    """Stroke colour that changes ALONG the line, start -> end: Curve(pts, stroke=along(ACCENT, ACCENT2)).

    Works with draw_end (the visible part keeps its final colours) and taper. A fill falls back to left -> right.
    Alpha stops fade the line: along(alpha(ACCENT, 0), ACCENT) is a comet tail.
    """
    return Gradient("along", colors, 0.0, stops)


def radial(*colors, stops=None) -> Gradient:
    return Gradient("radial", colors, 0.0, stops)


def sweep(*colors, angle=0.0, stops=None) -> Gradient:
    return Gradient("sweep", colors, angle, stops)


def lerp_paint(a, b, t):
    """Interpolate two fills/strokes (colour, Gradient or None)."""
    if a is None and b is None:
        return None
    if isinstance(a, Gradient) or isinstance(b, Gradient):
        if a is None:
            a = alpha(b.colors[0], 0) if isinstance(b, Gradient) else alpha(b, 0)
        if b is None:
            b = alpha(a.colors[0], 0) if isinstance(a, Gradient) else alpha(a, 0)
        if isinstance(a, Gradient):
            return a.lerp(b, t)
        return Gradient(b.kind, [a] * len(b.colors), b.angle, b.stops).lerp(b, t)
    if a is None:
        a = alpha(b, 0)
    if b is None:
        b = alpha(a, 0)
    return mix(a, b, t)


use_palette("aurora")
