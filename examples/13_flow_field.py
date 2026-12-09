"""A flow field: 8,000 particles trace an invisible current that gathers into a vortex, then lets go (GPU)."""
from tamba import *


class FlowFieldScene(Scene):
    duration = 16
    palette = "tide"

    def build(self):
        field = FlowField(8000, eddy=520, octaves=1, speed=120, trail=1.6, line_width=1.2, strength=0.75,
                          window=0, density=0)
        self.add(field)

        # 1. a calm current appears through a soft round opening
        self.play(field.to(window=500, density=1, dur=3.5, ease="out_cubic"))
        self.wait(1.0)
        # 2. it gathers into a vortex
        self.play(field.to(swirl=1.4, pull=0.1, evolve=0.12, dur=4.0, ease="in_out_sine"))
        self.wait(0.8)
        # 3. it lets go: a broad stream opens to the whole frame, then thins away
        self.play(field.to(swirl=0, pull=0, drift=(0.9, 0.1), window=1300, strength=0.6, dur=4.0, ease="in_out_sine"))
        self.wait(0.9)
        self.play(field.to(density=0, dur=1.8, ease="in_cubic"))
