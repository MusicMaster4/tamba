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
| `BarStory` | `data={"A": 12,..}` or a race `{"1960": {...}, "1980": {...}}` | `[(bar or (bar, bar), caption)]` |
| `LineStory` | `series={"name": [..]}`, `x=[labels]` | `[(x label or index, caption)]` |
| `PlotStory` | `def f(self, x)`, `x=(min,max,step)`, `y=(..)`, `formula=r"tex"` | `[(x value, caption)]` |
| `TimelineStory` | `events=[(when, title, detail), ...]` (pans when long) | — |
| `NumberStory` | `value`, `fmt`, `label`, `start` | `[caption, ...]` |
| `QuoteStory` | `text`, `author`, `highlight="phrase"` | — |

All take `duration`, `palette`, `intro`, `outro`. Captions accept `**bold**` and `[text](accent2)`.
Render one file of several stories as one video: `python -m tamba render file.py --join`.
Example: `examples/stories.py` (a 68 s explainer in 60 lines).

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
python -m tamba render my_video.py -q draft     # fast 540p30 preview; prints layout problems after the render
python -m tamba check my_video.py --timeline    # TEXT only: problems + what happens when. No pixels, no tokens wasted.
python -m tamba sheet my_video.py -n 6          # ONE image, 6 frames across the video (--times 2,7.5 for exact moments)
python -m tamba render my_video.py              # final 1080p60 -> out/my_video.mp4
```

`render` already reports off-frame / overlapping text and timing overruns (lines starting with `!`), so a clean
render needs no separate check. Look at a `sheet` only when the look itself is in question.
`python -m tamba api <Name>` documents any class; `python -m tamba list presets|eases|colors|palettes|fonts|icons <word>`;
`python -m tamba doctor` reports the environment. Errors name the valid options.

## House style

- The graphic is the hero: big, centred, lots of empty space. No header block (small label + title + subtitle).
- Words are sparse: narrate with `self.caption("...")` (one line, bottom), or a short label next to the thing.
- One palette per video; colour marks with `ACCENT`, `ACCENT2`, `palette(n)`, `series(n)`; text stays `FG`/`SOFT`/`MUTED`.
- Flat `#151515` background, no vignette, no bloom; `glow=` only as a small accent (4-14) on a few marks.
- Thin marks, hairline grids, direct labels, one idea on screen at a time; keep something moving.

## Nodes

Layout (chainable, scene coordinates): `.move_to(x, y | node | point, anchor=LEFT)`, `.next_to(other, DOWN, gap, align=LEFT)`,
`.to_edge(UP)`, `.to_corner(UL, margin)`, `.shift(dx, dy)`, `.align_to(other, LEFT)`, `.fit(width=, height=)`, `.set(fill=, ...)`, `.copy()`.
Read: `.center .top .bottom .left .right .corner(UL) .width .height`. Directions `UP DOWN LEFT RIGHT UL UR DL DR`.
Props (set or tween): `x y scale rotation opacity blur z visible`; `fixed=True` ignores the camera.
`Group(a, b).arrange(RIGHT, gap)` / `.grid(cols, gap)`; `group[i]`, `group[1:3]`.

Shapes — kwargs `fill stroke stroke_width glow dash round shadow`:
`Circle(r) Dot(r) Ellipse(w,h) Rect(w,h,r) Line(a,b) Arrow(a,b,bend=0.3) Arc(r,start,end) Sector(r,start,end,inner) Ring(r,width)
Polygon(pts) RegularPolygon(n,r) Star(n,r) Curve(pts) Polyline(pts) Parametric(fn,t=(0,TAU)) Brace(a,b) Path("M0 0 L..",size=)
Icon("rocket",size) Image("f.png",width=)`; `Dynamic(lambda t: node)` rebuilds each frame; `Custom(lambda canvas, t: ...)` is raw Skia.

Text: `Text("plain **bold** *italic* `mono` [coloured](accent)", size=48, color=FG, weight=500, max_width=900, align="left")`.
Styles `Title Heading Subtitle Body Label Caption Quote Mono Display`. Pieces `.chars .words .lines .find("word")`.
`Counter(0, "{:,.0f}")` + `.to(value=1200)` (`fmt` may be `"compact"` or a function). `Math(r"\frac{a}{b}", size=64)`;
`Math("a^2", "+", "b^2")` gives `.part("b^2")`. `Code(src, lang="python")`.
Fonts: Inter by default; `font="serif"|"mono"|"display"|"Any Family"|"file.ttf"` per text or `font = ".."` on the Scene.
`python -m tamba font add "Fraunces"` fetches a Google Font into `./fonts`; any `.ttf` there works by family name.

## Motion

- `node.enter("rise")` / `node.exit("fade")` — options `dur ease delay lag by="chars"|"words"|"lines"|"children" order="center"|"edges"|"random"`.
  enter: `fade rise drop pop grow zoom blur spin draw wipe from_left from_right from_top from_bottom`;
  text: `chars words lines typewriter write mask scramble`; exit: `fade fall rise shrink zoom blur wipe undraw to_left ..`.
  Charts and components have their own `enter()` — call it with no arguments.
- `node.to(x=200, opacity=0.4, fill=RED, scale=1.2, dur=0.8, ease="out_cubic")` tweens any property (`dx= dy=` relative).
  `node.animate(0.8).next_to(other, DOWN)` tweens the result of layout calls.
- `morph(a, b)`: any node into any other; for Text / Math it keeps the glyphs they share and cross-fades the rest.
- Emphasis `.pulse() .wiggle() .shake() .flash(color)`. `Trail(node)` adds a fading tail to anything that moves.
  `Pen(shape, dur=)` puts a bright head on a line while it draws (charts do this themselves).
- `v = Var(0); self.play(v.to(1, dur=2))` drives custom logic; `node.always(lambda n, t: ...)` runs every frame.
- Camera: `self.camera.to(x=, y=, zoom=, dur=)`, `.focus(node, zoom=2)`, `.fit(node)`, `.reset()`.
  `self.clear()` exits everything; `self.dim(a, b)` / `self.undim(a, b)`.
- Eases: `smooth` (default) `out_cubic out_quart out_expo out_back in_out_sine linear spring out_bounce` ...

## Charts, data, generative

- `BarChart({...}, width, height, horizontal=False, sort=False, colors={"A": ACCENT2})`: `.highlight("A", color=)`, `.unhighlight()`, `.set_values({...}, dur=2)`.
- `PieChart({...}, radius, inner=0.8)`: `.highlight("A")`, `.reset()`. `LineChart({"name": [..]}, x=[..])`. `Timeline([(when, title, sub)], width)`. `Table(rows)`.
- `Axes(x=(min,max,step), y=(..), width, height)`: `ax.plot(fn)`, `.area(fn,a,b)`, `.riemann(fn,a,b,n)`, `.tangent(fn,x)`, `.tracker(fn,x)` (tween `u`),
  `.dot(x,y)`, `.vline(x)`, `.label(x,y,"t")`, `.c2p(x,y)`.
- `Surface(lambda x, y, t: z, x=(-9,9), y=(-9,9), size=1500)`: animated 3D wireframe; tween `yaw pitch zscale reveal_r`.
- `Points(array_or_fn, connect=True, size=2, unit=px_per_unit, glow=5)`: 10k+ dots or one long 3D curve (GPU); tween `yaw pitch draw_end`.
- `Stat(label, value, fmt, delta="+12%")`, `ProgressRing(0.7)`, `ProgressBar(0.4)`, `Legend([(name, colour)])`.
- Diagrams: `Box("API", icon="server", sub="detail")`, `connect(a, b, bend=0.2)`, `callout(node, "text", UR)`,
  `underline(n)`, `outline(n)`, `marker(n)`, `strike(n)` (enter with `"draw"` / `"wipe"`).

## Colour

Palettes: `aurora` (blue-cyan-yellow-pink) `ember` (red-orange-cream) `glacier` (blue-ice) `meadow` (green-lime-cream)
`dusk` (violet-pink-amber) `paper` (greys + one red), or a list of hex. `ACCENT`/`ACCENT2` follow it; `palette(n)`, `series(n)`.
Ink `FG SOFT MUTED DIM LINE GRID SURFACE BG`; hues `RED ORANGE YELLOW LIME GREEN TEAL CYAN BLUE INDIGO PURPLE PINK`.
`gradient(a, b, angle=90)`, `radial(a, b)`, `sweep(..)`, `alpha(c, 0.3)`, `mix(a, b, 0.5)`, `lighten(c)`, `darken(c)`.

## Gotchas

- `duration` is a hard cut; the render report warns when `build()` runs long or leaves a long static hold.
- `text.find("word")` and slices are selections: animate or style them, never `add` them.
- Move things every frame with `always`; change numbers with a `Counter` / `Var` tween, not by rebuilding text.
- Do not name a scene after a tamba class (`Curve`, `Line`, `Text` ...). Math is mathtext, not full LaTeX (no `\begin{}`).
- Icons: `python -m tamba list icons <word>`. Worked examples of every pattern: `examples/` (~40 lines each).
