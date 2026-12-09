"""Kinetic typography: four beats, each built from one-line text presets."""
from tamba import *


class KineticType(Scene):
    duration = 15
    palette = "paper"

    def build(self):
        # beat 1 — lines rise from behind an edge, then a display italic blurs in
        a = Title("Good type", size=190).move_to(0, 110)
        b = Display("is invisible.", italic=True, size=190, color=MUTED).next_to(a, DOWN, 70)
        self.play(a.enter("mask"), b.enter("blur", by="words", delay=0.55))
        self.wait(1.0)
        self.play(a.exit("chars"), b.exit("blur"))

        # beat 2 — per-character entrance, a word that jumps, an underline drawn by hand
        c = Title("Every [letter](accent2) can move.", size=130)
        self.play(c.enter("pop", by="chars", lag=0.035))
        word = c.find("letter")
        self.play(*[g.to(dy=38, dur=0.28, ease="out_cubic") for g in word], lag=0.05)
        self.play(*[g.to(dy=-38, dur=0.5, ease="out_bounce") for g in word], lag=0.05)
        u = underline(word, color=ACCENT2, width=6, gap=24)
        self.play(u.enter("draw", dur=0.5))
        self.wait(0.6)
        self.play(c.exit("words", reverse=True), u.exit("fade"))

        # beat 3 — typewriter and scramble
        d = Mono("text.enter(\"scramble\")", size=44, color=MUTED).move_to(0, 170)
        e = Title("DECODED", size=230, font="sans", weight=800, tracking=0.06).next_to(d, DOWN, 110)
        self.play(d.enter("typewriter"))
        self.play(e.enter("scramble", dur=1.3))
        self.wait(0.5)
        self.play(d.exit("fade"), e.exit("zoom"))

        # beat 4 — a quote written on stroke by stroke (balanced lines), then the key phrase takes the accent
        q = Quote("Simplicity is the ultimate sophistication.", size=118, max_width=1500)
        key = q.find("ultimate sophistication")
        self.play(q.enter("write", dur=1.0))
        self.play(key.to(fill=ACCENT2, dur=0.6), underline(key, color=ACCENT2, width=3, gap=44).enter("draw", dur=0.9),
                  self.caption("— attributed to Leonardo da Vinci", size=32))
