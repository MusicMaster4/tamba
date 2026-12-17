# tamba — guide for AI agents

A video is ONE Python file. Pick the cheapest level that fits; do not read `tamba/` — ask the CLI.

## Level 1 — stories (5-10 lines, no layout, no timing)

If a chapter is "a chart / number / curve / quote plus a few lines of narration", subclass a story.
Pacing, layout, motion and colour are done for you; several stories in one file make a longer video.

```python
from tamba import *

class Mix(PieStory):
    duration = 14
    palette = "ember"
    intro = "Where the world's electricity came from in 2023."
    data = {"Coal": 35.4, "Gas": 22.5, "Hydro": 14.3, "Wind & solar": 13.3, "Nuclear": 9.1, "Other": 5.4}
    beats = [("Coal", "[Coal](accent2) is still the largest source."),
             ("Wind & solar", "[Wind and solar](accent2) are the fastest-growing slice.")]
```

| Story | You give | `beats` |
|---|---|---|
| `PieStory` | `data={"A": 40,..}`, `inner`, `fmt` | `[(slice, caption)]` |
| `BarStory` | `data={"A": 12,..}` or a race `{1960: {...}, 1980: {...}}` | `[(bar or (bar, bar), caption[, note])]` |
| `LineStory` | `series={"name": [..]}`, `x=[years or labels]` | `[(x, caption[, note])]` |
| `AreaStory` | `series={"A": [..]}` (first = bottom), `x=[years]`, `mode="stack"\|"share"\|"stream"` | `[(layer or (layer, layer), caption[, note])]` |
| `ScatterStory` | `data={"A": (x, y, size, group)}` or states `{1990: {..}, 2020: {..}}`, `log_x`, `x_label`, `y_label` | `[(point, caption[, note])]` |
| `SlopeStory` | `data={"A": (before, after)}`, `left`, `right` | `[(item or (a, b), caption)]` |
| `WaffleStory` | `data={"A": 30.3,..}` (of 100), `unit="1 square = 1% of .."`, `colors` | `[(category or (a, b), caption)]` |
| `HistogramStory` | `values=[..]`, `labels`, `step`, `range`, `unit="1 dot = 1 country"`, `mark=(v, "label")` | `[((lo, hi) or name, caption[, note])]` |
| `PlotStory` | `def f(self, x)`, `x=(min,max,step)`, `y=(..)`, `formula=r"tex"` | `[(x value, caption)]` |
| `SankeyStory` | `flows=[("Coal", "Electricity", 35), ...]`, `fmt`, `colors={"Coal": ..}` | `[(node or (a, b), caption)]` |
| `BumpStory` | `data={"A": [ranks..]}` (or values + `rank=True`), `x=[years]`, `left="names"\|"ranks"` | `[(item or (a, b), caption[, note])]` |
| `TimelineStory` | `events=[(when, title, detail), ...]` (pans when long) | — |
| `NumberStory` | `value`, `fmt`, `label`, `start` | `[caption, ...]` |
| `QuoteStory` | `text`, `author`, `highlight="phrase"` | — |

All take `duration`, `palette`, `intro`, `outro`. Captions accept `**bold**` and `[text](accent2)`.
A beat's optional 3rd item is a short note drawn on the chart with a leader line.
Render one file of several stories as one video: `python -m tamba render file.py --join`.
Examples: `examples/stories.py` (a 68 s explainer in 60 lines), `examples/14_data_story.py`.

## Level 2 — your own Scene

```python
class MyVideo(Scene):
    duration = 15            # the video is cut / held to exactly this
    palette = "ember"

    def build(self):
        ring = PieChart({"A": 40, "B": 35, "C": 25}, radius=320, inner=0.8).move_to(0, 50)
        self.play(ring.enter(), self.caption("What the viewer is looking at."))   # together, then continue
        self.wait(1)
        self.play(ring.highlight("B"), self.caption("[B](accent2) is the one that matters."))
```

- Canvas 1920x1080 units, origin at the CENTRE, +y UP. `frame.left/right/top/bottom`. `size = (1080, 1920)` for vertical.
- `self.play(a, b)` runs together and waits; `lag=0.1` staggers; `self.start(a)` does not wait; `self.wait(s)`; `self.wait_until(t)`.
  `Seq(a, b)`, `Par(a, b)`, `anim.after(0.3)`. A node appears when first entered or `self.add()`-ed.

## Loop

```bash
python -m tamba new my_video --template bars    # scaffold (python -m tamba list templates)
python -m tamba render my_video.py -q draft     # fast 540p30 preview; prints the problems after the render
python -m tamba check my_video.py --timeline    # TEXT only: problems, advice, pace, what happens when. No pixels.
python -m tamba sheet my_video.py --issues      # ONE image: the moments with findings, each boxed and numbered
python -m tamba sheet my_video.py -n 6          # ONE image, 6 frames across the video (--times 2,7.5 for exact moments)
python -m tamba render my_video.py              # final 1080p60 -> out/my_video.mp4
python -m tamba render file.py --join --xfade 0.6   # several scenes -> one video, cross-faded
```

`render` already prints every problem (lines starting with `!`), so a clean render needs no separate check.
Look at a `sheet` only when the look itself is in question.
`check` reads the video like a critic: `!` = a problem (a finished video has none), `~` = advice. It knows
- layout: text or graphics cut by the frame, text over text, a line through a label, text half on / half off a shape,
  text hidden under one, two components on top of each other (decoration, notes and backdrops are exempt);
- legibility: type under 20px, weak contrast against what is behind it, text gone before it can be read (~0.3 s a word),
  more than 30 words at once, typesetting nits;
- motion: dead air, things that pop in or out with no entrance, teleports, `ease="linear"` on a real move, glitch-fast
  moves, every entrance the same; `--timeline` adds `pace`, a per-second bar of how much is animating;
- house style: a header block, bloom / vignette / gradient background, heavy glow, shadowed cards, a rainbow of hues.
`--strict` exits 1 on any `!`; `--json`; `--only / --skip NAME` (`python -m tamba list checks`); `--pixels` also draws small
frames and reports ink (glow, thick strokes, GPU fields) touching the frame border. `--guides` on `render` / `frame` / `sheet`
draws the findings on the picture. Deliberate? `node.lint = False`, or `lint_ignore = ("dead-air",)` on the Scene.
hd and up add a light motion blur only where things move (`--motion-blur 0` or `motion_blur = 0` turns it off).
`python -m tamba api <Name>` documents any class; `python -m tamba list presets|eases|colors|palettes|fonts|icons <word>`;
`python -m tamba doctor` reports the environment. Errors name the valid options.

## House style

- The graphic is the hero: big, centred, lots of empty space. No header block (small label + title + subtitle).
- Words are sparse: narrate with `self.caption("...")` (one line, bottom), or a short label next to the thing.
- One palette per video; colour marks with `ACCENT`, `ACCENT2`, `palette(n)`, `series(n)`; text stays `FG`/`SOFT`/`MUTED`.
- Flat `#151515` background, no vignette, no bloom; `glow=` only as a small accent (4-14) on a few marks.
- Thin marks, hairline grids, direct labels, one idea on screen at a time; keep something moving.
- Motion has weight and variety: things travel on arcs (`arc=`), land (`enter("land")`), lean into moves; nothing real
  moves with `ease="linear"`; lines are drawn, type is masked or typed, not everything fades in for half a second.
- Diagrams stay grey until something happens: colour marks activity (a pulse, a lit path). 1-2 word tags; let pulses show the flow instead of captions.

## Nodes

Layout (chainable, scene coordinates): `.move_to(x, y | node | point, anchor=LEFT)`, `.next_to(other, DOWN, gap, align=LEFT)`,
`.to_edge(UP)`, `.to_corner(UL, margin)`, `.shift(dx, dy)`, `.align_to(other, LEFT)`, `.fit(width=, height=)`, `.set(fill=, ...)`, `.copy()`.
Read: `.center .top .bottom .left .right .corner(UL) .width .height`. Directions `UP DOWN LEFT RIGHT UL UR DL DR`.
Props (set or tween): `x y scale rotation opacity blur z visible`; `fixed=True` ignores the camera.
`Group(a, b).arrange(RIGHT, gap)` / `.grid(cols, gap)`; `group[i]`, `group[1:3]`.

Shapes — kwargs `fill stroke stroke_width glow dash round shadow taper flow`:
`Circle(r) Dot(r) Ellipse(w,h) Rect(w,h,r) Line(a,b) Arrow(a,b,bend=0.3) Arc(r,start,end) Sector(r,start,end,inner) Ring(r,width)
Polygon(pts) RegularPolygon(n,r) Star(n,r) Curve(pts) Polyline(pts) Parametric(fn,t=(0,TAU)) Brace(a,b) Path("M0 0 L..",size=)
Icon("rocket",size) Image("f.png",width=)`; `Dynamic(lambda t: node)` rebuilds each frame; `Custom(lambda canvas, t: ...)` is raw Skia.
Stroke craft: `stroke=along(ACCENT, ACCENT2)` colours along the line; `taper=0.3` (thin ends) / `(0, 1)` (comet);
`dash=(12, 8), flow=60` makes dashes travel (or tween `dash_offset`). `node.clip = Circle(300)` /
`node.mask = Circle(300, fill=radial(WHITE, alpha(WHITE, 0)))` reveal through a shape (scene coords; tween the shape).

Text: `Text("plain **bold** *italic* `mono` [coloured](accent)", size=48, color=FG, weight=500, max_width=900, align="left")`.
`max_width` wraps into balanced lines (`wrap="balance"|"pretty"|"greedy"`); ALL CAPS get letter-spacing; `Text(.., path=curve)` sets type on a curve.
Styles `Title Heading Subtitle Body Label Caption Quote Mono Display`. Pieces `.chars .words .lines .find("word")`.
`Counter(0, "{:,.0f}")` + `.to(value=1200)` (`fmt` may be `"compact"` or a function). `Math(r"\frac{a}{b}", size=64)`;
`Math("a^2", "+", "b^2")` gives `.part("b^2")`, `eq.highlight("b^2", color=ACCENT2)`, `eq.reset()`.
`Code(src, lang="python")`: `.reveal_lines((1, 3))`, `.highlight((2, 3))` (dims the rest), `.reset()`, `.diff(new_src)`.
Typeset for you: quotes, apostrophes, `...` and `--` become “ ” ’ … — (not in mono / `code`; `smart=False` turns it off).
`tracking=0.08` (em) is tweenable: `title.to(tracking=0.3, dur=2.5)`, the slow drift of film titles.
`Roll(0, "{:,.0f}", size=220)` + `.to(value=86400)`: an odometer, digits roll in masked windows (counters never jitter).
`swap(title, "Design for [clarity](accent2)")`: changed words slide out / in behind an edge, the rest glide over.
`typewrite(text, cps=14)`: typed with a caret in a human rhythm (`enter("typewriter")` is the plain instant one).
Fonts: Inter by default; `font="serif"|"mono"|"display"|"Any Family"|"file.ttf"` per text or `font = ".."` on the Scene.
`python -m tamba font add "Fraunces"` fetches a Google Font into `./fonts`; any `.ttf` there works by family name.

## Motion

- `node.enter("rise")` / `node.exit("fade")` — options `dur ease delay lag by="chars"|"words"|"lines"|"children" order="center"|"edges"|"random"`.
  enter: `fade rise drop pop grow zoom blur spin draw wipe land from_left from_right from_top from_bottom`,
  `slide slide_up slide_down slide_left slide_right` (masked: out from behind its own edge; also exits);
  text: `chars words lines typewriter write mask scramble`; exit: `fade fall rise shrink zoom blur wipe undraw to_left ..`.
  Charts and components have their own `enter()` — call it with no arguments.
  `order=` also takes `"left" "right" "top" "bottom" "out" "in"`, a point or a node: a spatial wave (`grid.enter("pop", order="out")`).
  `stagger(*[t.to(rotation=90, ease="spring") for t in tiles], lag=0.02, order=tiles[0])` waves any animations.
- `node.to(x=200, opacity=0.4, fill=RED, scale=1.2, dur=0.8, ease="out_cubic")` tweens any property (`dx= dy=` relative).
  `node.animate(0.8).next_to(other, DOWN)` tweens the result of layout calls.
- `morph(a, b)`: any node into any other; for Text / Math it keeps the glyphs they share and cross-fades the rest.
- Emphasis `.pulse() .wiggle() .shake() .flash(color) .ripple() .trace() .squash() .burst()`; `spotlight(a, b)` dims everything else, `spotlight()` restores.
  Idle loops (return the node, run until `.still()`): `.float(amp, period) .breathe(0.04) .sway(deg) .spin(period) .orbit(center)`.
  `node.to(x=.., smear=0.3)` stretches along fast moves; `follow(group, dx=400)` moves with follow-through;
  `MoveAlong(node, shape_or_points, rotate=True, end=2)` follows a path. `Trail(node)` adds a fading tail to anything that moves.
  `Pen(shape, dur=)` puts a bright head on a line while it draws (charts do this themselves).
- Craft: `node.to(x=.., y=.., arc=0.25)` carries a move along an arc (also `node.animate(0.8, arc=0.3).move_to(..)`);
  `lean=8` tilts it into a sideways move and back upright as it stops. Weight: `enter("land")` falls, squashes, settles;
  `node.squash(0.18)` a jelly settle in place; `node.burst(6, spread=150)` pops thin ticks around it (a landing, a change).
  Holds: `ease="steps(6)"`, or `anim.stepped(12)` runs any animation (Par / Seq too) on twos; crisp under motion blur.
- `v = Var(0); self.play(v.to(1, dur=2))` drives custom logic; `node.always(lambda n, t: ...)` runs every frame.
- Camera: `self.camera.to(x=, y=, zoom=, rotation=, dur=)`, `.focus(node, zoom=2)`, `.fit(node)`, `.reset()`;
  `.follow(node, zoom=1.6, lag=0.3)` / `.unfollow()` tracks a moving node; `.shake(14)` on impacts; `.drift()` a slow hand-held float.
  Parallax: `layer.depth = 0.4` on a top-level node (pans move it 0.4x, zoom ** 0.4; 0 = glued to the screen, >1 = foreground).
- Beats: `self.play(self.transition("push"), next.enter())` swaps the screen (`push slide wipe zoom fade iris clock panels split`;
  `direction=LEFT`, `origin=point | node` for iris / clock / split, `colors=[..]` for panels); `keep=[node]` carries a shared
  element across the cut untouched.
  `self.clear()` exits everything; `self.dim(a, b)` / `self.undim(a, b)`.
- Eases: `smooth` (default) `emphasized` (entrances) `accelerate` (exits) `swift` (wipes, big moves) `spring settle anticipate`
  `out_cubic out_quart out_expo out_back in_out_sine linear` ..., `"spring(0.3)"`, `"bezier(.2,0,0,1)"`.

## Charts, data, generative

- `BarChart({...}, width, height, horizontal=False, sort=False, colors={"A": ACCENT2})`: `.highlight("A", color=)`, `.unhighlight()`,
  `.set_values({...}, dur=2)` (`sort=True` re-ranks as bars pass), `.annotate("A", "note")`, `.ref(value, "average")`.
- `PieChart({...}, radius, inner=0.8)`: `.highlight("A")`, `.reset()`. `Timeline([(when, title, sub)], width)`. `Table(rows)`.
- `LineChart({"name": [..]}, x=[years])` / `AreaChart({"A": [..]}, x=[years], mode="stack"|"share"|"stream")`: series labelled at their
  ends (no legend); `.highlight("A")`, `.annotate(x, "note", series=)`, `.band(x0, x1, "label")`, `.ref(y, "label")`.
- `ScatterChart({"A": (x, y, size, group)}, log_x=True, x_label=, y_label=)`: `.set_data({...}, dur=2)` glides, `.highlight("A")`.
  `SlopeChart({"A": (before, after)}, left=, right=, change=True)`, `Waffle({"A": 30,..}, unit="1 square = 1%")`,
  `Histogram(values, step=, unit="1 dot = 1 country")` (dots drop into bins; `.highlight(lo, hi)`).
- `Sankey([(src, dst, value), ...], width, height, colors={"Coal": ..})`: flows laid out for you, direct labels;
  `.highlight("Coal")` (everything up / downstream) or `.highlight(("Coal", "Power"))` one link, `.reset()`, `.pulse(a, b)`.
  `BumpChart({"A": [1, 2, 1], ..}, x=[years], rank=False)`: ranking over time, S-curves, names at both ends;
  `.highlight("A", "B")`, `.reset()`, `.annotate(x, "note", series=)`.
- Annotations appear when played: `self.play(chart.annotate("B", "3x the average"))`; `ax.band(a, b, "label")`, `ax.ref(y=, label=)`.
- `Axes(x=(min,max,step), y=(..), width, height)`: `ax.plot(fn)`, `.area(fn,a,b)`, `.riemann(fn,a,b,n)`, `.tangent(fn,x)`, `.tracker(fn,x)` (tween `u`),
  `.dot(x,y)`, `.vline(x)`, `.label(x,y,"t")`, `.c2p(x,y)`.
- `Surface(lambda x, y, t: z, x=(-9,9), y=(-9,9), size=1500)`: animated 3D wireframe; tween `yaw pitch zscale reveal_r`.
- `Points(array_or_fn, connect=True, size=2, unit=px_per_unit, glow=5)`: 10k+ dots or one long 3D curve (GPU); tween `yaw pitch draw_end`.
- `Stat(label, value, fmt, delta="+12%")`, `ProgressRing(0.7)`, `ProgressBar(0.4)`, `Legend([(name, colour)])`.
- `FlowField(8000, radius=480)`: thin luminous trails on a noise current (GPU); tween `swirl pull drift window density eddy` for phases.
  `Blob(240, rings=12)`, `Ribbon(1500)`, `Ridges(1100, 640)`, `Lissajous(3, 2)`, `Rose(5/3)`, `Spiro(5, 3, 5)`; `noise(x, y, t)`, `curl(x, y, t)` (numpy).
- Diagrams lay themselves out: `g = Graph({"You": "monitor", "API": "server", "DB": "database"}, [("You", "API"), ("API", "DB")])`
  (key = tag, value = icon; `layout="layered"|"tree"|"force"|"circle"|"grid"`, `direction=RIGHT|DOWN`). `g["API"]`, `g.edge(a, b)`.
  `g.enter()` grows it; `g.pulse(a, b, color)` sends light along the route (nodes ping); `g.send(a, b)`; `g.path(a, b)` traces and keeps it lit;
  `g.highlight(*keys)` / `g.reset()`; `g.stream(3, route=(a, b))` keeps traffic flowing.
  `Flow("monitor", ("server", "API"), ["cpu", "cpu"], "database")` (lists fan out); `Tree({"root": {"a": ["a1", "a2"], "b": None}})`;
  `Stack([("app-window", "App"), ("cpu", "Runtime")])` + `.focus(i)`. Parts: `Tile("database", "Postgres")`, `Edge(a, b, route="curved"|"ortho")` + `.send()`.
- Label with icons, not sentences: `tag(node, "Earth", icon="globe")`. Also `Box("API", icon="server")`, `connect(a, b)`, `callout(node, "text", UR, icon=)`,
  `underline(n)`, `outline(n)`, `marker(n)`, `strike(n)` (enter with `"draw"` / `"wipe"`).

## Hand-drawn

`sketch(node, rough=1, boil=0)` redraws every shape inside as if by a confident pen (bowed lines, loose corners, outlines that
overshoot); `boil=6` re-draws the wobble 6x a second (line boil); text stays crisp unless `text=True`. Returns the node.
`Hatch(shape, angle=45, gap=14, cross=False)` pen-hatches any shape. Hand marks, enter them with `"draw"`: `scribble(n)` a loop
around it, `squiggle(n)` a wavy underline, `hand_arrow(a, b, bend=0.2)`, `cross_out(n)`, `tick(at)`. See `examples/16_sketch.py`.

## Colour

Palettes: `aurora` (blue-cyan-yellow-pink) `ember` (red-orange-cream) `glacier` (blue-ice) `meadow` (green-lime-cream)
`dusk` (violet-pink-amber) `tide` (teal-seafoam, coral accent) `orchid` (indigo-blush) `slate` (cool greys + blue) `paper` (greys + one red), or a list of hex. `ACCENT`/`ACCENT2` follow it; `palette(n)`, `series(n)`.
Ink `FG SOFT MUTED DIM LINE GRID SURFACE BG`; hues `RED ORANGE YELLOW LIME GREEN TEAL CYAN BLUE INDIGO PURPLE PINK`.
`gradient(a, b, angle=90)`, `radial(a, b)`, `sweep(..)`, `along(a, b)` (strokes), `alpha(c, 0.3)`, `mix(a, b, 0.5)`, `lighten(c)`, `darken(c)`.

## Gotchas

- `duration` is a hard cut; the render report warns when `build()` runs long or leaves a long static hold.
- `text.find("word")` and slices are selections: animate or style them, never `add` them.
- Move things every frame with `always`; change numbers with a `Counter` / `Var` tween, not by rebuilding text.
- `always(lambda n, t: ...)` runs at every motion-blur sub-frame; to follow a fast node use the `(n, t)` form.
- `Group(a, b)` takes `a` and `b` out of wherever they were: to exit loose nodes together, `self.play(*[n.exit() for n in (a, b)])`.
- Do not name a scene after a tamba class (`Curve`, `Line`, `Text` ...). Math is mathtext, not full LaTeX (no `\begin{}`).
- Icons: `python -m tamba list icons <word>`. Worked examples of every pattern: `examples/` (~40 lines each).
