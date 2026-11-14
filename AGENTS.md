# tamba — guide for AI agents

You make a video by writing ONE Python file with a `Scene` subclass and rendering it.
This page is everything you need. Do not read the `tamba/` source; ask the CLI instead.

## Loop (cheapest first)

```bash
python -m tamba new my_video --template bars     # scaffold (templates: python -m tamba list templates)
python -m tamba check my_video.py                # TEXT report: duration, off-frame / overlapping text. No pixels.
python -m tamba sheet my_video.py -n 6           # ONE png with 6 frames across the video -> out/my_video_sheet.png
python -m tamba render my_video.py               # -> out/my_video.mp4 (1080p60, GPU).  -q draft = fast 540p30
```

Run `check` after every edit — it costs a few tokens. Open a `sheet` only when layout or look is in doubt
(`--times 2,7.5,13` picks exact moments; `frame -t 4.2` gives one full-size still).
Look things up instead of guessing: `python -m tamba api PieChart`, `python -m tamba list presets|eases|colors|palettes|fonts|icons <word>`.
Errors name the valid options.

## Skeleton

```python
from tamba import *

class MyVideo(Scene):
    duration = 15            # seconds; the video is cut / held to exactly this
    palette = "ember"        # one colour world per video (see Palettes)

    def build(self):
        ring = PieChart({"A": 40, "B": 35, "C": 25}, radius=320, inner=0.8).move_to(0, 50)
        self.play(ring.enter(), self.caption("What the viewer is looking at."))   # runs together, then continues
        self.wait(1)
        self.play(ring.highlight("B"), self.caption("[B](accent2) is the one that matters."))
```

- Canvas 1920x1080 units, origin at the CENTRE, +y is UP. `frame.left/right/top/bottom`, margin 90.
- Background is flat `#151515` (`bg = "#..."` to change). `size = (1080, 1920)` for vertical.
- `self.play(a, b, c)` runs animations together and waits. `lag=0.1` staggers them, `dur=` overrides length.
  `self.start(a)` does not wait. `self.wait(s)`. `Seq(a, b)` chains, `Par(a, b)` groups, `anim.after(0.3)` delays.
- A node appears the first time it is entered or `self.add()`-ed. Nothing else is needed.

## House style (keep videos from looking generic)

- The graphic is the hero: big, centred, lots of empty space. No header block (small label + big title + subtitle).
- Words are sparse. Narrate with `self.caption("...")` (one line, bottom) or put a short label next to the thing.
- One palette per video. Colour marks from it (`ACCENT`, `ACCENT2`, `palette()`, `series(n)`); text stays `FG`/`SOFT`/`MUTED`.
- Flat background, no vignette, no bloom. `glow=` only as a small accent on a few marks (4-14).
- Thin marks, hairline grids, direct labels. One idea on screen at a time; exit what is no longer needed.
- Keep something moving: stagger entrances, let values count, drift a camera or a `yaw`.

## Nodes

Layout (all chainable, scene coordinates): `.move_to(x, y)` / `.move_to(node)` / `.move_to(p, anchor=LEFT)`,
`.next_to(other, DOWN, gap, align=LEFT)`, `.to_edge(UP)`, `.to_corner(UL, margin)`, `.shift(dx, dy)`,
`.align_to(other, LEFT)`, `.fit(width=, height=)`, `.set(fill=, opacity=, ...)`, `.copy()`.
Read: `.center .top .bottom .left .right .corner(UL) .width .height .bbox`. Directions: `UP DOWN LEFT RIGHT UL UR DL DR`.
Props (set or tween): `x y scale rotation opacity blur z visible`; `fixed=True` ignores the camera.
`Group(a, b, c).arrange(RIGHT, gap)` / `.grid(cols, gap)`; `group[i]`, `group[1:3]`.

Shapes — style kwargs `fill stroke stroke_width glow dash round shadow` (colour, gradient or None):
`Circle(r) Dot(r) Ellipse(w,h) Rect(w,h,r) Square(s) Line(a,b) Arrow(a,b,bend=0.3) Arc(r,start,end)
Sector(r,start,end,inner) Ring(r,width) Polygon(pts) RegularPolygon(n,r) Star(n,r) Curve(pts) Polyline(pts)
Parametric(fn,t=(0,TAU)) Brace(a,b) Path("M0 0 L...",size=) Icon("rocket",size) Image("f.png",width=)`
`Dynamic(lambda t: node)` rebuilds every frame; `Custom(lambda canvas, t: ...)` is raw Skia.

Text: `Text("plain **bold** *italic* `mono` [coloured](accent)", size=48, color=FG, weight=500, max_width=900, align="left")`
Styles: `Title Heading Subtitle Body Label Caption Quote Mono Display`. Pieces: `.chars .words .lines .find("word")`.
`Counter(0, "{:,.0f}")` then `.to(value=1200)`; `fmt` may be `"compact"` or a function.
`Math(r"\frac{a}{b}", size=64)`; `Math("a^2", "+", "b^2")` gives `.part("b^2")`. `Code(src, lang="python")`.
Fonts: default Inter. `font="serif" | "mono" | "display" | "Any Family" | "file.ttf"`, or `font = "..."` on the Scene.
`python -m tamba font add "Fraunces"` downloads a Google Font into `./fonts`; any `.ttf` dropped there works by name.

## Animation

- `node.enter("rise")`, `node.exit("fade")`. Options: `dur ease delay lag by="chars"|"words"|"lines"|"children"`.
  enter: `fade rise drop pop grow zoom blur spin draw wipe from_left from_right from_top from_bottom`
  text: `chars words lines typewriter write mask scramble`.  exit: `fade fall rise shrink zoom blur wipe undraw to_left ...`
  Charts and components have their own default `enter()` — call it with no arguments.
- `node.to(x=200, opacity=0.4, fill=RED, scale=1.2, dur=0.8, ease="out_cubic")` tweens any property (`dx= dy=` are relative).
- `node.animate(0.8).next_to(other, DOWN).set(fill=RED)` tweens the result of layout calls.
- Emphasis: `.pulse() .wiggle() .shake() .flash(color)`. `morph(a, b)` turns any node into another.
- `v = Var(0); self.play(v.to(1, dur=2))` drives custom logic; `node.always(lambda n, t: ...)` runs every frame.
- `MoveAlong(node, path_shape, dur=2)`. Camera: `self.camera.to(x=, y=, zoom=, dur=)`, `.focus(node, zoom=2)`, `.fit(node)`, `.reset()`.
- `self.clear()` exits everything; `self.dim(a, b)` / `self.undim(a, b)` push nodes back.
- Eases: `smooth` (default) `out_cubic out_quart out_expo out_back in_out_sine linear spring out_bounce` ...

## Charts and data

- `BarChart({"A": 12, ...}, width, height, horizontal=False, sort=False, colors={"A": ACCENT2})` — `.highlight("A", color=)`, `.unhighlight()`, `.set_values({...}, dur=2)` (with `sort=True` bars re-rank: bar race).
- `PieChart({...}, radius, inner=0.8)` — `.highlight("A")` pulls a slice and shows its share in the centre, `.reset()`.
- `LineChart({"name": [..]}, x=[labels], width, height)`; `Timeline([(when, title, sub), ...], width)`; `Table(rows)`.
- `Axes(x=(min,max,step), y=(...), width, height)` — `ax.plot(fn)`, `.area(fn,a,b)`, `.riemann(fn,a,b,n)`, `.tangent(fn,x)`,
  `.tracker(fn,x)` (tween `u`), `.dot(x,y)`, `.vline(x)`, `.label(x,y,"text")`, `.c2p(x,y)` -> scene point.
- `Surface(lambda x, y, t: z, x=(-9,9), y=(-9,9), size=1500)` animated 3D wireframe; tween `yaw pitch zscale reveal_r`.
- `Points(array_or_fn, connect=True, size=2, unit=px_per_unit, glow=5)` — 10k+ dots or one long 3D curve on the GPU
  (attractors, orbits, particle fields). 3-column data is 3D: tween `yaw pitch draw_end`.
- `Stat(label, value, fmt, delta="+12%")`, `ProgressRing(0.7)`, `ProgressBar(0.4)`, `Legend([(name, colour)])`.
- Diagrams: `Box("API", icon="server", sub="detail")`, `connect(a, b, bend=0.2)`, `callout(node, "text", UR)`,
  `underline(n)`, `outline(n)`, `marker(n)`, `strike(n)` (enter them with `"draw"` / `"wipe"`).

## Colour

Palettes (`palette = "name"` on the Scene): `aurora` (blue-cyan-yellow-pink), `ember` (red-orange-cream),
`glacier` (blue-ice), `meadow` (green-lime-cream), `dusk` (violet-pink-amber), `paper` (greys + one red). Or a list of hex.
`ACCENT`, `ACCENT2` follow the palette; `palette(n)` / `series(n)` give n colours from it.
Ink: `FG SOFT MUTED DIM LINE GRID SURFACE BG`. Hues: `RED ORANGE YELLOW LIME GREEN TEAL CYAN BLUE INDIGO PURPLE PINK`.
`gradient(a, b, angle=90)`, `radial(a, b)`, `sweep(...)`, `alpha(c, 0.3)`, `mix(a, b, 0.5)`, `lighten(c)`, `darken(c)`.

## Gotchas

- `duration` is a hard cut: `check` warns if `build()` runs longer or leaves a long static hold.
- `Text.find("word")` and slices are selections: animate or style them, do not `add` them.
- To move something every frame use `always`; to change a number over time tween a `Counter`/`Var`, do not rebuild text.
- Icon names: `python -m tamba list icons <word>` (2,000+ Lucide icons). Math is mathtext, not full LaTeX (no `\begin{...}`).
- Worked examples of every pattern above are in `examples/` (one file each, ~40 lines).
