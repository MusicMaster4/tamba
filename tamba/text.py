"""Text: HarfBuzz-shaped, kerned, laid out as lines > words > glyph shapes.

Every glyph is its own vector Shape, so any text can be animated per char / word / line,
drawn on stroke by stroke, recoloured in part, or morphed.
"""
from __future__ import annotations

import os
import re

import skia
import uharfbuzz as hb

from . import color as C
from .node import Group, Selection
from .shapes import Shape

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "fonts")
WEIGHTS = {"thin": 100, "extralight": 200, "light": 300, "regular": 400, "normal": 400, "medium": 500,
           "semibold": 600, "bold": 700, "extrabold": 800, "black": 900}

# Short names for the bundled families. Any other family is looked up in the font folders by its real name.
ALIASES = {"serif": "Newsreader", "sans": "Inter", "mono": "JetBrains Mono", "display": "Instrument Serif"}
DEFAULT = {"font": "sans"}
_registry = None
_blobs: dict = {}
_faces: dict = {}
_fallbacks = None


def font_dirs():
    """Folders scanned for .ttf / .otf files: bundled, ./fonts next to where you run, and $TAMBA_FONTS."""
    dirs = [FONT_DIR, os.path.join(os.getcwd(), "fonts")]
    dirs += [d for d in os.environ.get("TAMBA_FONTS", "").split(os.pathsep) if d]
    return [d for d in dirs if os.path.isdir(d)]


def _describe(path):
    from fontTools.ttLib import TTFont
    tt = TTFont(path, lazy=True, fontNumber=0)
    nm = tt["name"]
    fam = nm.getDebugName(16) or nm.getDebugName(1) or os.path.splitext(os.path.basename(path))[0]
    os2 = tt["OS/2"] if "OS/2" in tt else None
    sub = (nm.getDebugName(17) or nm.getDebugName(2) or "").lower()
    axes = {a.axisTag: (a.minValue, a.defaultValue, a.maxValue) for a in tt["fvar"].axes} if "fvar" in tt else {}
    info = dict(path=path, family=fam, weight=os2.usWeightClass if os2 else 400,
                italic=bool(os2 and os2.fsSelection & 1) or "italic" in sub or "oblique" in sub, axes=axes)
    tt.close()
    return info


def _fonts():
    global _registry
    if _registry is None:
        import json
        import tempfile
        cache_file = os.path.join(tempfile.gettempdir(), "tamba_fonts.json")
        try:
            with open(cache_file, encoding="utf-8") as fh:
                cache = json.load(fh)
        except Exception:
            cache = {}
        _registry, fresh, dirty = {}, {}, False
        for d in font_dirs():
            for f in sorted(os.listdir(d)):
                if f.lower().endswith((".ttf", ".otf")):
                    path = os.path.join(d, f)
                    st = os.stat(path)
                    key = f"{path}|{st.st_mtime_ns}|{st.st_size}"
                    info = cache.get(key)
                    if info is None:
                        try:
                            info = _describe(path)
                        except Exception:
                            continue
                        dirty = True
                    else:
                        info["axes"] = {k: tuple(v) for k, v in info["axes"].items()}
                    fresh[key] = info
                    _registry.setdefault(info["family"].lower(), []).append(info)
        if dirty or len(fresh) != len(cache):
            try:
                with open(cache_file, "w", encoding="utf-8") as fh:
                    json.dump(fresh, fh)
            except Exception:
                pass
    return _registry


def fonts():
    """Family names available by name (bundled + ./fonts + $TAMBA_FONTS)."""
    return sorted({v[0]["family"] for v in _fonts().values()})


def register_font(path, name=None):
    """Make a font file usable by name: register_font("dl/MyFont.ttf") -> Text("hi", font="My Font")."""
    info = _describe(path)
    if name:
        info["family"] = name
    _fonts().setdefault(info["family"].lower(), []).append(info)
    return info["family"]


def set_font(name):
    """Default family for all text created afterwards (Scene.font does this for you)."""
    DEFAULT["font"] = name


class _Pen:
    def __init__(self):
        self.p = skia.Path()
        self.cur = (0.0, 0.0)

    def moveTo(self, a):
        self.p.moveTo(a[0], a[1])
        self.cur = a

    def lineTo(self, a):
        self.p.lineTo(a[0], a[1])
        self.cur = a

    def qCurveTo(self, *pts):
        pts = list(pts)
        while len(pts) > 2:  # implied on-curve points between consecutive controls
            c, n = pts[0], pts[1]
            mid = ((c[0] + n[0]) / 2, (c[1] + n[1]) / 2)
            self.p.quadTo(c[0], c[1], mid[0], mid[1])
            pts.pop(0)
        self.p.quadTo(pts[0][0], pts[0][1], pts[1][0], pts[1][1])
        self.cur = pts[1]

    def curveTo(self, *pts):
        self.p.cubicTo(pts[0][0], pts[0][1], pts[1][0], pts[1][1], pts[2][0], pts[2][1])
        self.cur = pts[2]

    def closePath(self):
        self.p.close()

    def endPath(self):
        pass


class Face:
    """One font file at one variation setting."""

    def __init__(self, path, var=()):
        blob = _blobs.get(path)
        if blob is None:
            blob = _blobs[path] = hb.Blob.from_file_path(path)
        self.face = hb.Face(blob)
        self.font = hb.Font(self.face)
        if var:
            self.font.set_variations(dict(var))
        self.upem = self.face.upem
        self.cap = self._top("H") or self.upem * 0.7
        self.xh = self._top("x") or self.upem * 0.5
        ext = self.font.get_font_extents("ltr")
        self.ascender, self.descender = ext.ascender, ext.descender
        self._raw: dict = {}
        self._sized: dict = {}
        sp = self.font.get_nominal_glyph(32)
        self.space = self.font.get_glyph_h_advance(sp) if sp else self.upem * 0.28

    def _top(self, ch):
        g = self.font.get_nominal_glyph(ord(ch))
        if not g:
            return None
        e = self.font.get_glyph_extents(g)
        return e.y_bearing if e else None

    def has(self, ch) -> bool:
        return bool(self.font.get_nominal_glyph(ord(ch)))

    def raw(self, gid) -> skia.Path:
        p = self._raw.get(gid)
        if p is None:
            pen = _Pen()
            self.font.draw_glyph_with_pen(gid, pen)
            p = self._raw[gid] = pen.p
        return p

    def glyph(self, gid, size, adv, cap, dx=0.0, dy=0.0) -> skia.Path:
        """Outline at `size` px, y down, origin at the centre of the glyph's cap box."""
        key = (gid, size, adv, cap, dx, dy)
        p = self._sized.get(key)
        if p is None:
            s = size / self.upem
            m = skia.Matrix.Scale(s, -s)
            m.postTranslate(-adv / 2 + dx, cap / 2 - dy)
            p = skia.Path()
            self.raw(gid).transform(m, p)
            if len(self._sized) > 6000:
                self._sized.clear()
            self._sized[key] = p
        return p

    def shape(self, text, features=None):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf, features or {})
        return [(i.codepoint, i.cluster, p.x_advance, p.x_offset, p.y_offset)
                for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

    def tnum(self):
        """None when the font's own tabular figures work, else the fixed digit advance (font units) to fake them."""
        t = self.__dict__.get("_tn", 0)
        if t == 0:
            adv = [a for _, _, a, _, _ in self.shape("0123456789", {"tnum": True})]
            t = self._tn = None if len(set(adv)) <= 1 else max(adv)
        return t


def _weight(w):
    if isinstance(w, str):
        return WEIGHTS[w.lower().replace("-", "").replace(" ", "")]
    return int(w)


def _system_font(family, weight, italic):
    from matplotlib import font_manager as fm
    prop = fm.FontProperties(family=family, weight=weight, style="italic" if italic else "normal")
    try:
        return fm.findfont(prop, fallback_to_default=False)
    except Exception:
        raise ValueError(f"Font {family!r} not found. Available: {', '.join(fonts())} (aliases: serif, sans, mono, "
                         f"display). Add one with `python -m tamba font add \"{family}\"`, drop a .ttf into "
                         f"./fonts, or pass a file path.") from None


def get_face(family=None, weight=400, italic=False, size=48.0) -> Face:
    weight = _weight(weight)
    family = family or DEFAULT["font"]
    family = ALIASES.get(family.lower(), family)
    if family.lower().endswith((".ttf", ".otf", ".ttc")):
        if not os.path.exists(family):
            raise ValueError(f"Font file not found: {family}")
        cands = [_describe(family)]
    else:
        cands = _fonts().get(family.lower())
    if not cands:
        key = (_system_font(family, weight, italic), ())
    else:
        pool = [c for c in cands if c["italic"] == italic] or cands
        best = min(pool, key=lambda c: (0 if "wght" in c["axes"] else 1, abs(c["weight"] - weight)))
        var = []
        for tag, (lo, df, hi) in best["axes"].items():
            if tag == "wght":
                var.append((tag, float(max(lo, min(hi, weight)))))
            elif tag == "opsz":
                var.append((tag, float(max(lo, min(hi, size * 0.6)))))
            elif tag == "ital" and italic and not best["italic"]:
                var.append((tag, float(hi)))
            elif tag == "slnt" and italic and not best["italic"]:
                var.append((tag, float(lo)))
        key = (best["path"], tuple(var))
    f = _faces.get(key)
    if f is None:
        f = _faces[key] = Face(*key)
    return f


def _fallback_faces():
    global _fallbacks
    if _fallbacks is None:
        _fallbacks = []
        cands = []
        try:
            import matplotlib
            cands.append(os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans.ttf"))
        except Exception:
            pass
        cands += [r"C:\Windows\Fonts\seguisym.ttf", "/System/Library/Fonts/Apple Symbols.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
        for c in cands:
            if os.path.exists(c):
                try:
                    _fallbacks.append(Face(c))
                except Exception:
                    pass
    return _fallbacks


# ------------------------------------------------------------------ markup
_MK = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|\*(?=\S)(.+?)(?<=\S)\*|`(.+?)`|\[([^\]\n]+)\]\((#?\w+)\)", re.S)


def _is_color(s):
    try:
        C.rgba(s)
        return True
    except Exception:
        return False


def parse_markup(s, st=None):
    """'**bold** *italic* `mono` [text](colour)' -> [(text, style_dict)]"""
    st = st or {}
    out, pos = [], 0
    for m in _MK.finditer(s):
        if m.group(4) is not None and not _is_color(m.group(5)):
            continue
        if m.start() > pos:
            out.append((s[pos:m.start()], st))
        if m.group(1) is not None:
            out += parse_markup(m.group(1), {**st, "bold": True})
        elif m.group(2) is not None:
            out += parse_markup(m.group(2), {**st, "italic": True})
        elif m.group(3) is not None:
            out.append((m.group(3), {**st, "font": "mono"}))
        else:
            out += parse_markup(m.group(4), {**st, "color": m.group(5)})
        pos = m.end()
    if pos < len(s):
        out.append((s[pos:], st))
    return out


# ------------------------------------------------------------------ smart punctuation
_SMART = re.compile(r"""['"]|(?<!\.)\.\.\.(?!\.)|(?<![<!-])---?(?![->])|(?<= )-(?= )|(?<=\b[1-9])x(?=\d)"""
                    r"""|(?<=[1-9]\d)x(?=\d)|(?<=\d )x(?= \d)""")
_OPENS = frozenset(" \t\n([{<“‘—–-/")
_ELIDE = re.compile(r"(?:em|tis|twas|til|cause|round|n)\b", re.I)


def smarten(s, keep=None):
    """Typesetter's punctuation: "quotes" -> “quotes”, it's -> it’s, '90s -> ’90s, ... -> …, -- -> —,
    ' - ' -> ' – ', 3 x 4 / 1920x1080 -> ×.  Feet and inches after a digit (5' 11") stay straight; 0x1F stays.
    keep: raw indices left alone (code).  Returns (text, map raw index -> new index, or None when 1:1)."""
    out, reps, pos, p, dq, sq, n = [], [], 0, " ", False, False, len(s)
    for mt in _SMART.finditer(s):
        a, b = mt.span()
        if keep and a in keep:
            continue
        if a > pos:
            out.append(s[pos:a])
            p = s[a - 1]
        c, nx = s[a], s[b] if b < n else " "
        if c == '"':
            if p in _OPENS:
                r, dq = "“", True
            elif p.isdigit() and not dq:
                r = '"'
            else:
                r, dq = "”", False
        elif c == "'":
            if p.isalnum() and nx.isalnum():
                r = "'" if p.isdigit() and nx.isdigit() else "’"
            elif p.isdigit() and not sq:
                r = "'"
            elif p in _OPENS:
                r = "’" if nx.isdigit() or _ELIDE.match(s, b) else "‘"
                sq = r == "‘"
            else:
                r, sq = "’", False
        elif c == ".":
            r = "…"
        elif c == "-":
            r = "—" if b - a > 1 else "–"
        else:
            r = "×"
        out.append(r)
        if b - a > 1:
            reps.append((a, b))
        p, pos = r, b
    if not out:
        return s, None
    out.append(s[pos:])
    m = None
    if reps:
        m, pos, j = [], 0, 0
        for a, b in reps:
            m.extend(range(j, j + a - pos))
            j += a - pos
            m.extend([j] * (b - a))
            j, pos = j + 1, b
        m.extend(range(j, j + n - pos))
    return "".join(out), m


def _monospaced(font):
    f = ALIASES.get(str(font).lower(), str(font)).lower()
    return "mono" in f or "code" in f


class Glyph(Shape):
    """One shaped glyph. Bounds are the cap-height box, so layout ignores descenders."""

    def __init__(self, path, adv, cap, fill, char="", ci=0):
        Shape.__init__(self, path, fill=fill, stroke_width=2.0)
        self._box = skia.Rect.MakeLTRB(-adv / 2, -cap / 2, adv / 2, cap / 2)
        self._grad_rect = None
        self.char = char
        self.ci = ci

    def _own_bounds(self):
        return self._box

    def _set_paint(self, paint, spec, a):
        if isinstance(spec, C.Gradient):
            paint.setShader(spec.shader(self._grad_rect or self._box, a))
            paint.setDither(True)
        else:
            paint.setColor4f(C.sk(spec, a))


class Text(Group):
    """Text("Hello **world**", size=64, color=FG, weight=500, font="sans"|"serif"|"mono"|"display"|"Any Family"|"file.ttf")

    Markup: **bold**  *italic*  `mono`  [text](colour).   "\\n" breaks lines; max_width wraps.
    wrap: "balance" (even lines; default for centred text) | "pretty" (no one-word last line; default otherwise)
          | "greedy".   tracking: letter-spacing in em (auto: tighter for big Inter, looser for ALL CAPS);
          tweenable without rebuilding the glyphs: title.to(tracking=0.2, dur=1.2) (the side given by align stays put).
    align: "left" | "center" | "right" (multi-line).  anchor: which side stays put when the text changes.
    upper=True sets caps with case-sensitive punctuation.  tabular=True: equal-width digits (Counter does this).
    smart=True (not in monospaced fonts / `code`): "curly" quotes, it’s, … and dashes; .find() takes straight ones.
    path=shape or [(x, y), ...]: set the text along a curve (baseline on the curve; path_at=0..1 slides it).
    .chars / .words / .lines give the pieces; .find("word") selects a substring.
    """

    is_text = True

    def __init__(self, text="", size=48.0, color=None, font=None, weight=500, italic=False, align="center",
                 max_width=None, line_height=1.3, tracking=None, anchor="center", tabular=False,
                 markup=True, upper=False, features=None, spans=None, wrap=None, path=None, path_at=None, smart=True,
                 **kw):
        Group.__init__(self)
        self._text = str(text)
        self._size = float(size)
        self._color = color if color is not None else C.FG
        self.font, self.weight, self.italic = font or DEFAULT["font"], _weight(weight), italic
        self.align, self.max_width, self.line_height = align, max_width, line_height
        self._trk_user, self.anchor, self.markup, self.upper, self.smart = tracking, anchor, markup, upper, smart
        self.spans = spans      # [(text, {color, bold, italic, font})] bypasses markup
        self.wrap = wrap        # None (auto) | "balance" | "pretty" | "greedy"
        self.text_path, self.path_at = path, path_at
        self.features = dict(features or {})
        if tabular:
            self.features["tnum"] = True
        if upper:
            self.features.setdefault("case", True)   # punctuation / dashes sit at cap height
        self.plain = ""
        self.lines, self.words, self.chars = [], [], []
        self._layout()
        if kw:
            self.set(**kw)

    # ---------------------------------------------------------------- props
    @property
    def text(self):
        return self._text

    @text.setter
    def text(self, s):
        s = str(s)
        if s != self._text:
            self._text = s
            self._layout()

    def set_text(self, s):
        self.text = s
        return self

    @property
    def size(self):
        return self._size

    @size.setter
    def size(self, v):
        if v != self._size:
            self._size = float(v)
            self._layout()

    @property
    def tracking(self):
        """Letter-spacing in em as laid out (the automatic value until one is set)."""
        return self._trk

    @tracking.setter
    def tracking(self, v):
        self._trk_user = v
        if v is None or self.text_path is not None:
            self._layout()
        elif v != self._trk:
            self._retrack(float(v))

    @property
    def color(self):
        return self._color

    @color.setter
    def color(self, c):
        self._color = c
        for g in self.chars:
            g.fill = c

    def _after_copy(self, src):
        self.lines = list(self.children)
        self.words = [w for ln in self.lines for w in ln.children]
        self.chars = [g for w in self.words for g in w.children]
        self.features = dict(src.features)

    # ---------------------------------------------------------------- layout
    def _style_face(self, st):
        w = self.weight
        if st.get("bold"):
            w = min(900, max(700, w + 250))
        return get_face(st.get("font", self.font), w, self.italic or st.get("italic", False), self._size)

    def _layout(self):
        for c in self.children:
            c.parent = None
        self.children = []
        size = self._size
        text = self._text.upper() if self.upper else self._text
        spans = self.spans if self.spans is not None else parse_markup(text) if self.markup else [(text, {})]
        base = self._style_face({})
        cap = base.cap * size / base.upem
        trk = self._trk_user
        if trk is None:
            letters = [ch for sp_, _ in spans for ch in sp_ if ch.isalpha()]
            if len(letters) >= 2 and all(ch.isupper() for ch in letters) and self.font != "mono":
                # all caps need air between the letters (more when small)
                trk = 0.07 if size < 30 else 0.05 if size < 48 else 0.03 if size < 90 else 0.01
            elif ALIASES.get(self.font, self.font) == "Inter":
                trk = -0.022 if size >= 60 else -0.012 if size >= 34 else 0.0
            else:
                trk = -0.012 if size >= 60 and self.font != "mono" else 0.0
        self._trk = trk
        trk_px = trk * size
        space = base.space * size / base.upem + trk_px

        # chars with style -> paragraphs -> words
        chars = []
        for s, st in spans:
            for ch in s:
                chars.append((ch, st))
        plain = "".join(ch for ch, _ in chars)
        self._smap = None
        if self.smart and _SMART.search(plain) and not _monospaced(self.font):
            keep = {i for i, (_, st) in enumerate(chars) if st.get("font") and _monospaced(st["font"])} \
                if any(st for _, st in spans) else None
            out, m = smarten(plain, keep)
            if out != plain:
                self._smap = (plain, m)
                if m is None:
                    chars = [(c, st) for c, (_, st) in zip(out, chars)]
                else:
                    new = []
                    for k, (_, st) in enumerate(chars):
                        if m[k] == len(new):
                            new.append((out[m[k]], st))
                    chars = new
                plain = out
        self.plain = plain
        paras, cur, word = [], [], []
        for ci, (ch, st) in enumerate(chars):
            if ch == "\n":
                if word:
                    cur.append(word)
                paras.append(cur)
                cur, word = [], []
            elif ch in " \t":
                if word:
                    cur.append(word)
                    word = []
                else:
                    cur.append([])  # extra space
            else:
                word.append((ci, ch, st))
        if word:
            cur.append(word)
        paras.append(cur)

        fb = None
        tab = self.features.get("tnum")
        lines = []  # each: list of (glyph_records, width)
        mode = self.wrap or ("balance" if self.align == "center" else "pretty")
        maxw = None if self.text_path is not None else self.max_width
        for para in paras:
            items = []
            for w in para:
                recs, pen = [], 0.0
                i = 0
                while i < len(w):
                    st = w[i][2]
                    face = self._style_face(st)
                    j = i
                    use = face
                    if not face.has(w[i][1]):
                        if fb is None:
                            fb = _fallback_faces()
                        use = next((f for f in fb if f.has(w[i][1])), face)
                    while j < len(w) and w[j][2] is st and \
                            ((use is face and (face.has(w[j][1]) or not any(f.has(w[j][1]) for f in (fb or []))))
                             or (use is not face and not face.has(w[j][1]) and use.has(w[j][1]))):
                        j += 1
                    if j == i:
                        j = i + 1
                    run = "".join(c[1] for c in w[i:j])
                    k = size / use.upem
                    col = st.get("color", None)
                    fix = use.tnum() if tab else None
                    for gid, cl, adv, xo, yo in use.shape(run, self.features):
                        if fix and run[cl].isdigit():       # no tnum in this font: centre each digit in a fixed cell
                            xo, adv = xo + (fix - adv) / 2, fix
                        a = adv * k + trk_px
                        recs.append((use, gid, a, xo * k, yo * k, col, w[i + cl][0], run[cl], pen))
                        pen += a
                    i = j
                ww = pen - (trk_px if recs else 0.0)
                items.append((recs, ww))
            for idx in _wrap([ww for _, ww in items], space, maxw, mode):
                line, lw = [], 0.0
                for i in idx:
                    recs, ww = items[i]
                    if line:
                        lw += space
                    line.append((recs, ww, lw))
                    lw += ww
                lines.append((line, lw))

        n = len(lines)
        LH = size * self.line_height
        bw = max((lw for _, lw in lines), default=0.0)
        ax = {"center": 0.0, "left": bw / 2, "right": -bw / 2}[self.anchor]
        top = (n - 1) * LH / 2 + cap / 2
        block = (ax - bw / 2, -top, ax + bw / 2, top)  # l, t, r, b in internal coords
        self.lines, self.words, self.chars = [], [], []
        for li, (line, lw) in enumerate(lines):
            lx = {"center": -lw / 2, "left": -bw / 2, "right": bw / 2 - lw}[self.align] + ax
            ly = (n - 1) * LH / 2 - li * LH
            lg = Group()
            lg.x, lg.y = lx + lw / 2, ly
            lg.parent = self
            self.children.append(lg)
            self.lines.append(lg)
            for recs, ww, wx in line:
                if not recs:
                    continue
                wg = Group()
                wg.x = wx + ww / 2 - lw / 2
                wg.parent = lg
                lg.children.append(wg)
                self.words.append(wg)
                for face, gid, adv, xo, yo, col, ci, ch, pen in recs:
                    g = Glyph(face.glyph(gid, size, adv, cap, xo, yo), adv, cap,
                              col if col is not None else self._color, ch, ci)
                    g.x = pen + adv / 2 - ww / 2
                    g.parent = wg
                    wg.children.append(g)
                    gx, gy = lg.x + wg.x + g.x, -ly
                    g._grad_rect = skia.Rect.MakeLTRB(block[0] - gx, block[1] - gy, block[2] - gx, block[3] - gy)
                    self.chars.append(g)
        self._cap, self._lh = cap, LH
        self._spec, self._tpos = (lines, trk_px, space - trk_px, bw, ax), None
        if self.text_path is not None:
            self._on_path()

    def _track_pos(self, T):
        """Layout x of every line / word / glyph (in tree order) and the glyph boxes, at tracking T px."""
        lines, t0, sp0, bw0, ax0 = self._spec
        space, L = sp0 + T, []
        for line, _ in lines:
            ws, lw = [], 0.0
            for i, (recs, _, _) in enumerate(line):
                if i:
                    lw += space
                if recs:
                    pens, pen = [], 0.0
                    for r in recs:
                        pens.append(pen)
                        pen += r[2] - t0 + T
                    ws.append((lw, pen - T, pens, recs))
                    lw += pen - T
            L.append((lw, ws))
        bw = max((lw for lw, _ in L), default=0.0)
        side = self.anchor if self.anchor != "center" else self.align
        ax = ax0 + {"left": (bw - bw0) / 2, "right": (bw0 - bw) / 2}.get(side, 0.0)
        xs, boxes, n, h = [], [], len(L), self._cap / 2
        top = (n - 1) * self._lh / 2 + h
        for li, (lw, ws) in enumerate(L):
            lx = {"center": -lw / 2, "left": -bw / 2, "right": bw / 2 - lw}[self.align] + ax + lw / 2
            gy = li * self._lh - (n - 1) * self._lh / 2
            xs.append(lx)
            for wx, ww, pens, recs in ws:
                wc = wx + ww / 2 - lw / 2
                xs.append(wc)
                for pen, r in zip(pens, recs):
                    xs.append(pen + r[2] / 2 - ww / 2)
                    l, gx = -r[2] / 2, lx + wc + xs[-1]
                    boxes.append((skia.Rect.MakeLTRB(l, -h, l + r[2] - t0 + T, h),
                                  skia.Rect.MakeLTRB(ax - bw / 2 - gx, -top - gy, ax + bw / 2 - gx, top - gy)))
        return xs, boxes

    def _retrack(self, em):
        """New letter-spacing without rebuilding the glyphs: each node moves by the change of its layout x, so
        per-glyph animation offsets (and .chars identity) survive."""
        old = self._tpos or self._track_pos(self._spec[1])[0]
        xs, boxes = self._track_pos(em * self._size)
        self._trk, self._tpos = em, xs
        nodes = [n for ln in self.lines for n in (ln, *[m for w in ln.children for m in (w, *w.children)])]
        for n, a, b in zip(nodes, old, xs):
            if a != b:
                n.x += b - a
        for g, (box, grad) in zip(self.chars, boxes):
            g._box, g._grad_rect = box, grad

    def _on_path(self):
        """Re-seat every glyph on the curve: baseline on the path, upright along its tangent."""
        import math
        src = self.text_path
        if isinstance(src, Shape):
            sp = skia.Path()
            src.path.transform(src._world(), sp)
        else:
            from .shapes import _smooth
            sp = _smooth(src)
        m = skia.PathMeasure(sp, False)
        L = m.getLength()
        gl = [(g, ln.x + wd.x + g.x) for ln in self.lines for wd in ln.children for g in wd.children]
        if not gl or L <= 0:
            return
        x0 = min(x - g._box.width() / 2 for g, x in gl)
        x1 = max(x + g._box.width() / 2 for g, x in gl)
        W = x1 - x0
        at = self.path_at
        if at is None:
            at = {"left": 0.0, "right": 1.0}.get(self.align, 0.5)
        s0 = (L - W) * at
        for ln in self.lines:
            ln.x = ln.y = 0.0
            for wd in ln.children:
                wd.x = wd.y = 0.0
        h = self._cap / 2
        for g, x in gl:
            r = m.getPosTan(max(0.0, min(L, s0 + (x - x0))))
            if r is None:
                continue
            pos, tan = r
            th = math.atan2(-tan.y(), tan.x())
            g.x = pos.x() - math.sin(th) * h
            g.y = -pos.y() + math.cos(th) * h
            g.rotation = math.degrees(th)
            g._grad_rect = None

    def _own_bounds(self):
        if self.chars:
            return None
        return skia.Rect.MakeLTRB(0, -self._cap / 2, 0, self._cap / 2)

    # ---------------------------------------------------------------- queries
    def find(self, sub, nth=0):
        """Glyphs of the nth occurrence of a substring (text without markup; straight quotes find curly ones)."""
        sub = sub.upper() if self.upper else sub
        for hay, m in ((self.plain, None),) + ((self._smap,) if self._smap else ()):
            i = -1
            for _ in range(nth + 1):
                i = hay.find(sub, i + 1)
                if i < 0:
                    break
            if i >= 0 and sub:
                lo, hi = (i, i + len(sub)) if m is None else (m[i], m[i + len(sub) - 1] + 1)
                return Selection([g for g in self.chars if lo <= g.ci < hi])
        raise ValueError(f"{sub!r} not found in {self.plain!r}")

    def __repr__(self):
        return f"<Text {self.plain[:28]!r}>"


def _greedy(ws, space, W):
    out, cur, lw = [], [], 0.0
    for i, w in enumerate(ws):
        add = (space if cur else 0.0) + w
        if cur and lw + add > W + 1e-6:
            out.append(cur)
            cur, lw = [], 0.0
            add = w
        cur.append(i)
        lw += add
    out.append(cur)
    return out


def _wrap(ws, space, maxw, mode="balance"):
    """Line breaks (lists of word indices) for words of widths ws.

    greedy: fill each line.  balance: same number of lines, but as even as possible (no long line over a stub).
    pretty: greedy, except a lone last word pulls a partner down with it (no orphans).
    """
    if not maxw or len(ws) < 2:
        return [list(range(len(ws)))]
    lines = _greedy(ws, space, maxw)
    if len(lines) < 2 or mode == "greedy":
        return lines
    if mode == "balance":
        n = len(lines)
        lo, hi = max(ws), float(maxw)
        if lo >= hi:
            return lines
        for _ in range(22):
            mid = (lo + hi) / 2
            if len(_greedy(ws, space, mid)) <= n:
                hi = mid
            else:
                lo = mid
        return _greedy(ws, space, hi)
    if len(lines[-1]) == 1 and len(lines[-2]) >= 3:
        moved = lines[-2][-1]
        if ws[moved] + space + ws[lines[-1][0]] <= maxw:
            lines[-2] = lines[-2][:-1]
            lines[-1] = [moved] + lines[-1]
    return lines


def compact(v, digits=1):
    """1284 -> 1,284   12900 -> 12.9K   4200000 -> 4.2M"""
    a = abs(v)
    for lim, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e4, "K")):
        if a >= lim:
            s = f"{v / (lim if suf != 'K' else 1e3):.{digits}f}"
            return (s.rstrip("0").rstrip(".") if "." in s else s) + suf
    return f"{v:,.0f}"


class Counter(Text):
    """Animated number: c = Counter(0, "{:,.0f}"); play(c.to(value=1200)).  fmt may be "compact" or a callable."""

    _props = Text._props + ("value",)

    def __init__(self, value=0.0, fmt="{:,.0f}", **kw):
        self._value = float(value)
        self.fmt = fmt
        kw.setdefault("tabular", True)
        kw.setdefault("markup", False)
        super().__init__(self._format(value), **kw)

    def _format(self, v):
        if callable(self.fmt):
            return str(self.fmt(v))
        if self.fmt == "compact":
            return compact(v)
        return self.fmt.format(v)

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, v):
        self._value = float(v)
        self.text = self._format(self._value)


# ------------------------------------------------------------------ type scale (ready-made styles)
def _style(**base):
    def make(text, **kw):
        return Text(text, **{**base, **kw})
    return make


Display = _style(size=170, weight=400, font="display", line_height=1.0)
Title = _style(size=112, weight=650, line_height=1.08)
Heading = _style(size=64, weight=600, line_height=1.15)
Subtitle = _style(size=40, weight=400, color=C.SOFT)
Body = _style(size=36, weight=400, color=C.SOFT, line_height=1.45)
Label = _style(size=28, weight=500, color=C.SOFT)
Caption = _style(size=26, weight=400, color=C.MUTED)
Quote = _style(size=80, weight=400, font="serif", italic=True, line_height=1.2)
Mono = _style(size=30, weight=400, font="mono")
