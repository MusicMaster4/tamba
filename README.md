# tamba

**A 2D motion-graphics framework built for AI agents.** One short Python file in, a 1080p60 video out — rendered on the GPU in a few seconds.

![Ten example scenes](docs/hero.png)

Charts, timelines, math, 3D wireframes, particle systems, kinetic type, diagrams. Kerned text, vector everything,
a flat `#151515` canvas, and presets for the things an agent would otherwise have to hand-tune.

## The shortest path: stories

A *story* is a finished, paced mini-video. You supply data and narration; layout, motion, colour and timing are done.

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

```bash
python -m tamba render mix.py            # -> out/mix.mp4
python -m tamba render file.py --join    # several stories in one file -> one video
```

`PieStory` · `BarStory` (incl. bar races) · `LineStory` · `AreaStory` · `ScatterStory` · `SlopeStory` · `WaffleStory` ·
`HistogramStory` · `SankeyStory` · `BumpStory` · `PlotStory` · `TimelineStory` · `NumberStory` · `QuoteStory`.
[`examples/stories.py`](examples/stories.py) is a 68-second, six-chapter explainer in 60 lines:

![](docs/preview/stories.webp)

## Full control: scenes

```python
class Energy(Scene):
    duration = 15
    palette = "ember"

    def build(self):
        pie = PieChart({"Coal": 35.4, "Gas": 22.5, "Hydro": 14.3, "Other": 27.8}, radius=330, inner=0.8).move_to(0, 50)
        self.play(pie.enter(), self.caption("Where the world's electricity came from in 2023."))
        self.play(pie.highlight("Coal"), self.caption("[Coal](accent2) is still the largest source."))
        self.wait(2)
```

Every clip below is ~40 lines in [`examples/`](examples). Full-quality 1080p60 files are attached to the
[latest release](https://github.com/MusicMaster4/tamba/releases/latest).

| | |
|---|---|
| ![](docs/preview/03_abstract_function.webp)<br>**Abstract function** — a live 3D wireframe of `z = f(x, y, t)` morphing between two functions · [source](examples/03_abstract_function.py) | ![](docs/preview/09_attractor.webp)<br>**Lorenz attractor** — 14,000 GPU-instanced segments traced in 3D · [source](examples/09_attractor.py) |
| ![](docs/preview/01_deep_time.webp)<br>**Deep time** — a camera travels 230 million years of timeline · [source](examples/01_deep_time.py) | ![](docs/preview/02_pie_highlights.webp)<br>**Ring chart** — steps through its slices with narration · [source](examples/02_pie_highlights.py) |
| ![](docs/preview/04_bar_race.webp)<br>**Bar race** — bars re-rank as six decades of data play · [source](examples/04_bar_race.py) | ![](docs/preview/05_calculus.webp)<br>**Calculus** — a sliding tangent, then Riemann sums refining into area · [source](examples/05_calculus.py) |
| ![](docs/preview/06_neural_network.webp)<br>**Neural network** — one forward pass, pulse by pulse · [source](examples/06_neural_network.py) | ![](docs/preview/08_fourier.webp)<br>**Fourier series** — rotating circles add up to a square wave · [source](examples/08_fourier.py) |
| ![](docs/preview/07_kinetic_type.webp)<br>**Kinetic type** — per-glyph text presets, mixed typefaces · [source](examples/07_kinetic_type.py) | ![](docs/preview/10_solar_system.webp)<br>**Solar system** — true relative orbital periods, camera pull-back · [source](examples/10_solar_system.py) |

### New in 0.3: craft, and a critic

| | |
|---|---|
| ![](docs/preview/16_sketch.webp)<br>**Hand-drawn** — `sketch(node)` gives any diagram the line of a confident pen: bowed strokes, line boil, pen hatching, hand-drawn circles, arrows and underlines · [source](examples/16_sketch.py) | ![](docs/preview/17_motion_craft.webp)<br>**Motion craft** — arcs, lean, landings with weight and squash, pop accents, passages "on twos" · [source](examples/17_motion_craft.py) |
| ![](docs/preview/18_transitions.webp)<br>**Transitions and depth** — iris, clock, colour panels and split; a shared element carried across a cut; parallax layers · [source](examples/18_transitions.py) | ![](docs/preview/19_type_craft.webp)<br>**Type craft** — a typed line, tracking that opens like a film title, words swapped in place, an odometer, real quotes · [source](examples/19_type_craft.py) |
| ![](docs/preview/20_flows.webp)<br>**Flows and ranks** — `Sankey` and `BumpChart` lay themselves out and come with ready-made stories · [source](examples/20_flows.py) | ![](docs/preview/lint_demo.webp)<br>**The critic** — the same 9 seconds twice: every mistake the lint finds drawn on the frame (`--guides`), then the fixed version · [source](examples/lint_demo.py) |

[`examples/gallery.py`](examples/gallery.py) exercises the remaining components (line chart, table, stats, code, diagrams, morphing).

## Install

```bash
git clone https://github.com/MusicMaster4/tamba && cd tamba
pip install -e .
python -m tamba doctor        # reports GPU, ffmpeg, encoder, fonts
```

Python 3.10+ and `ffmpeg` on the PATH (or `pip install imageio-ffmpeg`). An OpenGL 3.3 GPU is used when present
(any vendor); NVIDIA cards also encode with NVENC. Without a GPU everything still renders on the CPU.
Fonts and 2,000+ icons are bundled — no LaTeX, no browser, no network needed.

## For AI agents

**Read [`AGENTS.md`](AGENTS.md) — one page, the whole API.** The framework is designed so an agent spends tokens on the
idea, not on plumbing:

| Instead of… | tamba gives you |
|---|---|
| writing layout and timing code | stories: data + narration lines, 5–10 lines per chapter |
| rendering and viewing frames to find layout bugs | every `render` ends with a text report: text or graphics cut by the frame, overlaps, a line through a label, unreadable contrast, text gone before it can be read |
| wondering whether it *looks* amateur | `check` also gives advice a critic would: dead air, things that pop in, linear moves, every entrance the same, header blocks, heavy glow, too many words |
| guessing what happens when | `python -m tamba check file.py --timeline` — the whole video, and its rhythm, as a few lines of text |
| hunting for the frame with the problem | `python -m tamba sheet file.py --issues` — one image of exactly the moments with findings, each boxed and numbered |
| viewing many frames | `python -m tamba sheet file.py -n 6` — one contact-sheet image |
| reading source to find an API | `python -m tamba api PieChart` — signature, docstring, methods |
| writing boilerplate | `python -m tamba new name --template story` — fifteen runnable starting points |
| hand-tuning motion | `node.enter("rise")`, `text.enter("mask")`, `chart.enter()`, `pie.highlight("A")`, `morph(a, b)`, `node.to(x=.., arc=0.25)`, `enter("land")` |
| inventing a colour scheme | `palette = "ember"` — every chart, gradient and accent follows |
| debugging the environment | `python -m tamba doctor`; errors list the valid options |

## What is in the box

- **Shapes** — circle, rect, line, arrow, arc, sector, polygon, star, curve, SVG path, brace, 2,000+ line icons, images; fills, strokes, gradients, dashes, glow, draw-on.
- **Text** — HarfBuzz-shaped and kerned; every glyph is a vector shape, so text animates per character, word or line. Inline markup, counters, math (`Math(r"\int_0^1 x^2\,dx")`, no LaTeX install), syntax-highlighted code.
- **Text craft** — curly quotes and real dashes set automatically, tabular figures that never jitter, tweenable tracking, `Roll` odometers, in-place word `swap`s and a human-rhythm `typewrite`.
- **Motion** — 30+ entrance / exit presets, tweens on any property, staggering (in order, from the centre, random), morphing between arbitrary shapes, glyph-matching rewrites between formulas, pen heads on lines being drawn, fading trails, per-frame updaters, a 2D camera with parallax depth.
- **Motion craft** — the animation principles, one keyword each: moves along arcs, lean, weighted landings with squash, hand-drawn pop accents, stepped "on twos" timing.
- **Transitions** — push, slide, wipe, zoom, fade, iris, clock sweep, colour panels, split; `keep=` carries a shared element across the cut.
- **Hand-drawn** — `sketch(node)` redraws any diagram or chart as if by a confident pen (with line boil), plus pen hatching and hand-made circles, arrows, underlines and ticks.
- **Charts** — bars (with re-ranking), ring / pie with highlights, lines, areas, scatter, slope, waffle, histogram, Sankey flows, bump (rank) charts, timelines, tables, axes with plots, tangents and Riemann sums.
- **A critic** — 20+ checks that read a scene without drawing a pixel: layout, legibility, motion and pacing, house style. `--strict` for CI, `--guides` to see the findings on the frame.
- **Generative** — `Surface` (animated 3D wireframes) and `Points` (tens of thousands of dots or one long 3D curve per frame, drawn by an instanced shader).
- **Palettes** — six curated colour ramps; one line switches the whole video.
- **Fonts** — Inter by default; serif, mono and display faces bundled. `python -m tamba font add "Fraunces"` pulls any Google Font, and any `.ttf` in `./fonts` works by family name.

## Speed

- Skia draws on the GPU into a framebuffer tamba owns; unchanged parts of a scene replay from cached display lists.
- Dense line work and particles go through one instanced draw call instead of CPU tessellation.
- Frames are converted to NV12 in a shader and read back asynchronously, so ffmpeg only encodes.
- Renders of 10 s or more are split across three worker processes; math outlines and font metadata are cached on disk.

A 15-second 1080p60 scene (900 frames) renders in roughly 2–5 seconds on an RTX 3070; `-q draft` (540p30) takes
about a second. On a machine with no GPU the same draft takes around 5 seconds.

## CLI

```
python -m tamba render FILE [Scene]  -q draft|low|hd|2k|4k  --fps N  -o out.mp4  --join  --cpu  --workers N
python -m tamba check  FILE [--timeline] [--strict] [--json] [--only/--skip NAME,..] [--pixels]
                                            the critic, as text; --strict exits 1 on any "!" problem
python -m tamba sheet  FILE -n 8            contact sheet (one image);  --issues: the frames with findings, boxed
python -m tamba render|frame|sheet FILE --guides    overlay: title-safe lines + a box on every finding
python -m tamba frame  FILE -t 4.2          one PNG
python -m tamba new    NAME --template T    scaffold
python -m tamba api    [Name]               reference
python -m tamba list   presets|eases|colors|palettes|fonts|icons|templates|checks
python -m tamba font   add "Family Name"    fetch a Google Font into ./fonts
python -m tamba doctor                      environment report
```

## Credits

Rendering by [Skia](https://skia.org) (skia-python) and ModernGL, shaping by HarfBuzz, math layout by matplotlib's mathtext.
Bundled fonts: Inter, Newsreader, Instrument Serif, JetBrains Mono (SIL OFL). Icons: [Lucide](https://lucide.dev) (ISC).
Code: MIT.
