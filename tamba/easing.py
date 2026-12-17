"""Easing curves. Pass by name (ease="out_expo") or pass any f(t)->t callable."""
from __future__ import annotations

import math

PI = math.pi


def linear(t): return t
def in_quad(t): return t * t
def out_quad(t): return 1 - (1 - t) ** 2
def in_out_quad(t): return 2 * t * t if t < 0.5 else 1 - (-2 * t + 2) ** 2 / 2
def in_cubic(t): return t ** 3
def out_cubic(t): return 1 - (1 - t) ** 3
def in_out_cubic(t): return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2
def in_quart(t): return t ** 4
def out_quart(t): return 1 - (1 - t) ** 4
def in_out_quart(t): return 8 * t ** 4 if t < 0.5 else 1 - (-2 * t + 2) ** 4 / 2
def in_quint(t): return t ** 5
def out_quint(t): return 1 - (1 - t) ** 5
def in_out_quint(t): return 16 * t ** 5 if t < 0.5 else 1 - (-2 * t + 2) ** 5 / 2
def in_expo(t): return 0.0 if t <= 0 else 2 ** (10 * t - 10)
def out_expo(t): return 1.0 if t >= 1 else 1 - 2 ** (-10 * t)


def in_out_expo(t):
    if t <= 0: return 0.0
    if t >= 1: return 1.0
    return 2 ** (20 * t - 10) / 2 if t < 0.5 else (2 - 2 ** (-20 * t + 10)) / 2


def in_sine(t): return 1 - math.cos(t * PI / 2)
def out_sine(t): return math.sin(t * PI / 2)
def in_out_sine(t): return -(math.cos(PI * t) - 1) / 2
def in_circ(t): return 1 - math.sqrt(max(0.0, 1 - t * t))
def out_circ(t): return math.sqrt(max(0.0, 1 - (t - 1) ** 2))


def in_out_circ(t):
    return (1 - math.sqrt(max(0.0, 1 - (2 * t) ** 2))) / 2 if t < 0.5 else (math.sqrt(max(0.0, 1 - (-2 * t + 2) ** 2)) + 1) / 2


_C1, _C3 = 1.70158, 2.70158
_C2 = _C1 * 1.525


def in_back(t): return _C3 * t ** 3 - _C1 * t * t
def out_back(t): return 1 + _C3 * (t - 1) ** 3 + _C1 * (t - 1) ** 2


def in_out_back(t):
    if t < 0.5:
        return ((2 * t) ** 2 * ((_C2 + 1) * 2 * t - _C2)) / 2
    return ((2 * t - 2) ** 2 * ((_C2 + 1) * (t * 2 - 2) + _C2) + 2) / 2


def out_elastic(t):
    if t <= 0: return 0.0
    if t >= 1: return 1.0
    return 2 ** (-10 * t) * math.sin((t * 10 - 0.75) * (2 * PI / 3)) + 1


def in_elastic(t): return 1 - out_elastic(1 - t)


def out_bounce(t):
    n, d = 7.5625, 2.75
    if t < 1 / d: return n * t * t
    if t < 2 / d:
        t -= 1.5 / d
        return n * t * t + 0.75
    if t < 2.5 / d:
        t -= 2.25 / d
        return n * t * t + 0.9375
    t -= 2.625 / d
    return n * t * t + 0.984375


def in_bounce(t): return 1 - out_bounce(1 - t)


def bezier(x1, y1, x2, y2):
    """CSS-style cubic-bezier(x1, y1, x2, y2) easing: ease=easing.bezier(.2, 0, 0, 1) or ease="bezier(.2,0,0,1)"."""
    def coord(t, a, b):
        return ((1 - 3 * b + 3 * a) * t + (3 * b - 6 * a)) * t * t + 3 * a * t

    def slope(t, a, b):
        return 3 * (1 - 3 * b + 3 * a) * t * t + 2 * (3 * b - 6 * a) * t + 3 * a

    def f(x):
        if x <= 0: return 0.0
        if x >= 1: return 1.0
        t = x
        for _ in range(8):                       # Newton, then bisection if the slope is flat
            e = coord(t, x1, x2) - x
            if abs(e) < 1e-6:
                return coord(t, y1, y2)
            d = slope(t, x1, x2)
            if abs(d) < 1e-6:
                break
            t -= e / d
        lo, hi, t = 0.0, 1.0, x
        for _ in range(30):
            e = coord(t, x1, x2)
            if abs(e - x) < 1e-6:
                break
            lo, hi = (t, hi) if e < x else (lo, t)
            t = (lo + hi) / 2
        return coord(t, y1, y2)
    return f


def spring_curve(bounce=0.2):
    """A physical damped spring as an ease that has settled at t=1.

    bounce 0 = critically damped (fast, no overshoot); 0.2 ~ 3% overshoot; 0.4 ~ 12% (lively). ease="spring(0.3)".
    """
    z = max(0.1, min(1.0, 1.0 - float(bounce)))          # damping ratio
    w = 9.0 if z >= 0.999 else 7.2 / z                   # envelope decays to ~0.1% by t = 1
    if z >= 0.999:
        raw = lambda t: 1 - (1 + w * t) * math.exp(-w * t)
    else:
        wd = w * math.sqrt(1 - z * z)
        k = z * w / wd
        raw = lambda t: 1 - math.exp(-z * w * t) * (math.cos(wd * t) + k * math.sin(wd * t))
    end = raw(1.0)

    def f(t):
        if t <= 0: return 0.0
        if t >= 1: return 1.0
        return raw(t) / end
    return f


def steps(n=6, ease=None):
    """Held poses: progress jumps in n even steps (a hand-animated cadence). ease="steps(6)" or "steps(6,out_cubic)"
    (the poses are sampled from that curve). For a fixed rate in time use anim.stepped(12) instead."""
    n = max(1, int(n))
    base = get(ease) if ease is not None else linear

    def f(t):
        if t >= 1: return 1.0
        return base(math.floor(max(0.0, t) * n + 1e-9) / n)
    f.steps = n
    return f


spring = spring_curve(0.25)      # gentle settle, ~5% overshoot: the default "physical" ease
settle = spring_curve(0.0)         # critically damped: decisive, no overshoot
standard = bezier(0.4, 0.0, 0.2, 1.0)      # fast-out, slow-in: the motion-design workhorse for moves
emphasized = bezier(0.05, 0.7, 0.1, 1.0)   # strong decelerate: entrances that land with authority
accelerate = bezier(0.3, 0.0, 0.8, 0.15)   # exits: leave gently, then get out of the way
swift = bezier(0.45, 0.0, 0.1, 1.0)        # asymmetric in-out with a long settle: wipes, reveals, big moves
anticipate = bezier(0.36, -0.32, 0.2, 1.0)  # a small pull-back before the move


def there_and_back(t): return in_out_cubic(2 * t if t < 0.5 else 2 * (1 - t))
def wiggle(t): return math.sin(t * PI * 4) * (1 - t)


smooth = in_out_cubic
snappy = out_expo
soft = out_cubic

EASES = {k: v for k, v in list(globals().items())
         if callable(v) and not k.startswith("_") and k not in ("math", "bezier", "spring_curve", "get", "steps")}


_PARSED = {}


def get(e):
    """Resolve an ease: a name, a callable, "spring(0.3)" or "bezier(.2,0,0,1)"."""
    if e is None:
        return smooth
    if callable(e):
        return e
    f = EASES.get(e) or _PARSED.get(e)
    if f is not None:
        return f
    s = str(e).replace(" ", "")
    if s.startswith("steps(") and s.endswith(")"):
        n, _, inner = s[6:-1].partition(",")
        try:
            f = steps(int(float(n)), inner or None)
        except ValueError:
            raise ValueError(f"Bad ease {e!r}: use steps(6) or steps(6,out_cubic)") from None
        _PARSED[e] = f
        return f
    for name, fn in (("spring(", spring_curve), ("bezier(", bezier)):
        if s.startswith(name) and s.endswith(")"):
            try:
                f = fn(*[float(v) for v in s[len(name):-1].split(",")])
            except (TypeError, ValueError):
                break
            _PARSED[e] = f
            return f
    raise ValueError(f"Unknown ease {e!r}. Options: {', '.join(sorted(EASES))}, spring(bounce), "
                     f"bezier(x1,y1,x2,y2), steps(n)") from None
