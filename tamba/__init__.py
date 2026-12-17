"""tamba — a 2D motion-graphics framework built for AI agents.

    from tamba import *

    class Hello(Scene):
        duration = 5
        def build(self):
            title = Title("Hello, tamba")
            self.play(title.enter())
            self.play(title.to(color=BLUE, dur=0.8))

    # python -m tamba render hello.py
"""
from .color import *  # noqa: F401,F403
from .color import gradient, radial, sweep, mix, alpha, lighten, darken, ramp, sample, rgba, to_hex, Gradient, palette, series, use_palette, PALETTES
from . import easing
from .node import Node, Group, Selection, BBox, frame, pt, UP, DOWN, LEFT, RIGHT, CENTER, ORIGIN, UL, UR, DL, DR
from .shapes import (Shape, Path, Circle, Dot, Ellipse, Rect, Square, Bar, Line, Arrow, Polygon, RegularPolygon,
                     Triangle, Star, Arc, Sector, Ring, Curve, Polyline, Bezier, Parametric, Brace, Custom, Image,
                     Dynamic, svg_path, TAU)
from .text import (Text, Counter, Glyph, compact, Display, Title, Heading, Subtitle, Body, Label, Caption, Quote,
                   Mono, fonts, register_font, set_font)
from .anim import Anim, Par, Seq, stagger, Wait, Call, Tween, From, Out, Draw, Wave, MoveAlong, Var
from .scene import Scene, Camera
from .mathtex import Math
from .icons import Icon, find_icons
from .morph import morph, Morph
from .code import Code
from .particles import Points, project
from .color import along
from .generative import noise, curl, FlowField, Blob, Ribbon, Ridges, Lissajous, Rose, Spiro
from .motion import Rewrite, rewrite, Pen, Trail
from .presets import Ripple, ripple, Trace, trace, Spotlight, spotlight, follow
from .stories import (Story, PieStory, BarStory, LineStory, PlotStory, TimelineStory, NumberStory, QuoteStory)
from .stories import AreaStory, ScatterStory, WaffleStory, SlopeStory, HistogramStory
from .ui import (Footer, Box, Pill, connect, Legend, Stat, CountUp, ProgressRing, ProgressBar, underline,
                 strike, outline, marker, callout, DotGrid, GridLines, Glow)
from .diagram import Tile, Edge, Send, Graph, Flow, Tree, Stack
from .ui import tag
from .charts import Axes, BarChart, PieChart, LineChart, Timeline, Table, Surface, nice_range
from .charts import ScatterChart, AreaChart, Waffle, SlopeChart, Histogram, Note, Band, Ref
from .renderer import render, still, sheet

import math
import numpy as np

PI = math.pi
__version__ = "0.3.0"
from .presets import Squash, Burst, burst
from .stories import SankeyStory, BumpStory
from .charts import Sankey, BumpChart
from .typefx import Roll, swap, typewrite
from .sketch import sketch, Hatch, Ink, scribble, squiggle, hand_arrow, cross_out, tick, check_mark
