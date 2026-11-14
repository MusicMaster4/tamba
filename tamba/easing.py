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


def spring(t, damping=0.55, freq=2.2):
    """Damped spring that settles on 1 (slight overshoot)."""
    if t <= 0: return 0.0
    if t >= 1: return 1.0
    return 1 - math.exp(-t * 6.9 * (0.5 + damping)) * math.cos(t * freq * 2 * PI * (1 - damping * 0.5))


def there_and_back(t): return in_out_cubic(2 * t if t < 0.5 else 2 * (1 - t))
def wiggle(t): return math.sin(t * PI * 4) * (1 - t)


smooth = in_out_cubic
snappy = out_expo
soft = out_cubic

EASES = {k: v for k, v in list(globals().items()) if callable(v) and not k.startswith("_") and k not in ("math",)}


def get(e):
    if e is None:
        return smooth
    if callable(e):
        return e
    try:
        return EASES[e]
    except KeyError:
        raise ValueError(f"Unknown ease {e!r}. Options: {', '.join(sorted(EASES))}") from None
