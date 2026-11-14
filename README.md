# tamba

**A 2D motion-graphics framework built for AI agents.** One short Python file in, a 1080p60 video out — rendered on the GPU in a few seconds.

![Ten example scenes](docs/hero.png)

Charts, timelines, math, 3D wireframes, particle systems, kinetic type, diagrams. Kerned text, vector everything,
a flat `#151515` canvas, and presets for the things an agent would otherwise have to hand-tune.

```python
from tamba import *

class Energy(Scene):
    duration = 15
    palette = "ember"

    def build(self):
        pie = PieChart({"Coal": 35.4, "Gas": 22.5, "Hydro": 14.3, "Wind & solar": 13.3, "Nuclear": 9.1, "Other": 5.4},
                       radius=330, inner=0.8, fmt="{:.1f}%").move_to(0, 50)
        self.play(pie.enter(), self.caption("Where the world's electricity came from in 2023."))
        self.play(pie.highlight("Coal"), self.caption("[Coal](accent2) is still the largest source."))
        self.wait(2)
```

```bash
python -m tamba render energy.py        # -> out/energy.mp4
```

## Examples

Every clip below is ~40 lines of Python in [`examples/`](examples) and renders in 3–6 seconds on a mid-range GPU.
Full-quality 1080p60 files are attached to the [latest release](https://github.com/MusicMaster4/tamba/releases/latest).

| | |
|---|---|
| ![](docs/preview/03_abstract_function.webp)<br>**Abstract function** — a live 3D wireframe of `z = f(x, y, t)` morphing between two functions · [source](examples/03_abstract_function.py) | ![](docs/preview/09_attractor.webp)<br>**Lorenz attractor** — 14,000 GPU-instanced segments traced in 3D · [source](examples/09_attractor.py) |
| ![](docs/preview/01_deep_time.webp)<br>**Deep time** — a camera travels 230 million years of timeline · [source](examples/01_deep_time.py) | ![](docs/preview/02_pie_highlights.webp)<br>**Ring chart** — steps through its slices with narration · [source](examples/02_pie_highlights.py) |
| ![](docs/preview/04_bar_race.webp)<br>**Bar race** — bars re-rank as six decades of data play · [source](examples/04_bar_race.py) | ![](docs/preview/05_calculus.webp)<br>**Calculus** — a sliding tangent, then Riemann sums refining into area · [source](examples/05_calculus.py) |
| ![](docs/preview/06_neural_network.webp)<br>**Neural network** — one forward pass, pulse by pulse · [source](examples/06_neural_network.py) | ![](docs/preview/08_fourier.webp)<br>**Fourier series** — rotating circles add up to a square wave · [source](examples/08_fourier.py) |
| ![](docs/preview/07_kinetic_type.webp)<br>**Kinetic type** — per-glyph text presets, mixed typefaces · [source](examples/07_kinetic_type.py) | ![](docs/preview/10_solar_system.webp)<br>**Solar system** — true relative orbital periods, camera pull-back · [source](examples/10_solar_system.py) |

[`examples/gallery.py`](examples/gallery.py) exercises the remaining components (line chart, table, stats, code, diagrams, morphing).

## Install

```bash
git clone https://github.com/MusicMaster4/tamba && cd tamba
pip install -e .
```

Python 3.10+ and `ffmpeg` on the PATH (or `pip install imageio-ffmpeg`). An OpenGL 3.3 GPU is used when present
(any vendor); NVIDIA cards also encode with NVENC. Without a GPU everything still works on the CPU, just slower.
Fonts and 2,000+ icons are bundled — no LaTeX, no browser, no network needed.

## For AI agents

**Read [`AGENTS.md`](AGENTS.md) — one page, the whole API.** The framework is designed so an agent spends tokens on the
idea, not on plumbing:

| Instead of… | tamba gives you |
|---|---|
| reading source to find an API | `python -m tamba api PieChart` — signature, docstring, methods |
| rendering and viewing frames to find layout bugs | `python -m tamba check file.py` — a text report of off-frame / overlapping text and timing |
| viewing many frames | `python -m tamba sheet file.py -n 6` — one contact-sheet image of the whole video |
| writing boilerplate | `python -m tamba new name --template pie` — ten runnable starting points |
| hand-tuning motion | `node.enter("rise")`, `text.enter("mask")`, `chart.enter()`, `pie.highlight("A")` |
| inventing a colour scheme | `palette = "ember"` — every chart, gradient and accent follows |
| guessing names | errors list the valid options; `python -m tamba list presets\|palettes\|fonts\|icons <word>` |

Typical loop: `new` → edit → `check` → (`sheet` if unsure) → `render`.

## What is in the box

- **Shapes** — circle, rect, line, arrow, arc, sector, polygon, star, curve, SVG path, brace, 2,000+ line icons, images; fills, strokes, gradients, dashes, glow, draw-on.
- **Text** — HarfBuzz-shaped and kerned; every glyph is a vector shape, so text animates per character, word or line. Inline markup (`**bold**`, `[colour](accent)`), counters, math (`Math(r"\int_0^1 x^2\,dx")`, no LaTeX install), syntax-highlighted code.
- **Motion** — 30+ entrance / exit presets, tweens on any property, staggering, morphing between arbitrary shapes, per-frame updaters, a 2D camera.
- **Charts** — bars (with re-ranking), ring / pie with highlights, lines, timelines, tables, axes with plots, areas, tangents and Riemann sums.
- **Generative** — `Surface` (animated 3D wireframes) and `Points` (tens of thousands of dots or one long 3D curve per frame, drawn by an instanced shader).
- **Palettes** — six curated colour ramps; one line switches the whole video.
- **Fonts** — Inter by default; serif, mono and display faces bundled. `python -m tamba font add "Fraunces"` pulls any Google Font, and any `.ttf` in `./fonts` works by family name.

## Speed

Skia draws on the GPU into a framebuffer tamba owns; unchanged parts of the scene are replayed from cached
display lists; frames are converted to NV12 in a shader and read back asynchronously; ffmpeg only has to encode.

| 15 s @ 1080p60 (900 frames), RTX 3070 | render time |
|---|---|
| Kinetic type | 2.6 s |
| Ring chart | 3.4 s |
| Bar race | 3.7 s |
| Lorenz attractor (14k segments / frame) | 3.8 s |
| Abstract function (8.7k segments / frame) | 4.2 s |
| Neural network | 5.1 s |

`-q draft` (540p30) is several times faster again for iteration; `-q 4k` for delivery.

## CLI

```
python -m tamba render FILE [Scene]  -q draft|low|hd|2k|4k  --fps N  -o out.mp4  --cpu
python -m tamba frame  FILE -t 4.2          one PNG
python -m tamba sheet  FILE -n 8            contact sheet
python -m tamba check  FILE                 layout / timing lint (text)
python -m tamba new    NAME --template T    scaffold
python -m tamba list   presets|eases|colors|palettes|fonts|icons|templates
python -m tamba api    [Name]               reference
python -m tamba font   add "Family Name"    fetch a Google Font into ./fonts
```

## Credits

Rendering by [Skia](https://skia.org) (skia-python) and ModernGL, shaping by HarfBuzz, math layout by matplotlib's mathtext.
Bundled fonts: Inter, Newsreader, Instrument Serif, JetBrains Mono (SIL OFL). Icons: [Lucide](https://lucide.dev) (ISC).
Code: MIT.
