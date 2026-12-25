"""The scene of the holiday themes: which decoration goes where and how it moves.

The decorations are made by scripts/build_festival.py. No part is ever stretched; parts only move and rotate.
Positions are 2560x1440 scene pixels. The New Year decorations are in a separate texture (holiday.png).
"""

from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path

from .holiday import NATIONAL, Festival

ASSETS = Path(__file__).resolve().parents[2] / "assets"
LONG = (((1152, 557), (824, 645), 40), ((1415, 557), (1748, 645), 40))      # from the tower to the tops of the curly trees
SHORT = (((1152, 557), (962, 716), 46), ((1415, 557), (1599, 706), 46))     # from the tower to the tips of the curls
FLAG_FRAMES, BAT_FRAMES = 24, 8


@lru_cache(maxsize=1)
def sheet():
    return json.loads((ASSETS / "festival.json").read_text())


def _rand(n, salt=0.0):
    v = math.sin(n * 127.1 + salt * 311.7) * 43758.5453
    return v - math.floor(v)


def _along(wire, u):
    (ax, ay), (bx, by), sag = wire
    return ax + (bx - ax) * u, ay + (by - ay) * u + 4 * sag * u * (1 - u)


class Stage:
    """Quads to draw: sky (sky-masked), ground and glow (night glow)."""

    def __init__(self, t, night=1.0):
        self.t, self.night = t, night
        self.sky, self.ground, self.glow = [], [], []

    def put(self, name, at, size, deg=0.0, sky=False, light=1.0, shade=1.0, alpha=1.0, flip=False):
        """at: the part's anchor; size: pixels per unit; light: strength of its glow, if it has one."""
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        if name.startswith(("pumpkin", "red_lantern")):     # the shell darkens at night so the light inside stands out
            shade *= 1.0 - 0.45 * self.night
        for kind, out, value in (("base", self.sky if sky else self.ground, shade), ("glow", self.glow, light)):
            data = sheet()[kind]
            if name not in data["rects"] or (kind == "glow" and light <= 0.01):
                continue
            x, y, w, h, ox, oy, tex = data["rects"][name]
            tw, th = data["size"]
            corners = []
            for px, py in ((ox, oy), (ox + w / tex, oy), (ox, oy - h / tex), (ox + w / tex, oy - h / tex)):
                px = -px if flip else px
                corners.append((at[0] + (px * c - py * s) * size, at[1] - (px * s + py * c) * size))
            tag = "festival" if kind == "base" else "festival_glow"
            out.append((tag, corners, (x / tw, y / th, (x + w) / tw, (y + h) / th), value, alpha))

    def rope(self, points, width=1.3, sky=False):
        x, y, w, h, *_ = sheet()["base"]["rects"]["wire"]
        tw, th = sheet()["base"]["size"]
        u, width = (x + w / 2) / tw, width * 2.6             # its edge is softened in the texture
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            n = math.hypot(bx - ax, by - ay) or 1.0
            dx, dy = -(by - ay) / n * width / 2, (bx - ax) / n * width / 2
            (self.sky if sky else self.ground).append(
                ("festival", [(ax + dx, ay + dy), (bx + dx, by + dy), (ax - dx, ay - dy), (bx - dx, by - dy)], (u, y / th, u, (y + h) / th), 1.0, 1.0))

    def stand(self, name, at, size, width, **kw):
        """A part standing on the ground, with a soft shadow under it."""
        self.put("shadow", (at[0], at[1] - 1), width)
        self.put(name, at, size, **kw)

    def wire(self, wire, items, size, every=1, sway=5.0, bulbs=None):
        """A hanging wire; parts are strung along it in order, with bulbs in between."""
        self.rope([_along(wire, i / 24) for i in range(25)])
        n = len(items)
        for i, name in enumerate(items):
            if name:
                at = _along(wire, (i + 0.5) / n)
                self.put(name, at, size, sway * math.sin(self.t * 1.15 + at[0] * 0.021) + sway * 0.4 * math.sin(self.t * 2.3 + i), light=self.flicker(i + at[0], 0.10))
        if bulbs:
            count = max(4, int(math.dist(wire[0], wire[1]) / 27))
            for i in range(count):
                x, y = _along(wire, (i + 0.5) / count)
                self.put(f"bulb_{bulbs[i % len(bulbs)]}", (x, y + 4), 24.0, light=self.flicker(x, 0.22))

    def flicker(self, seed, depth):
        t = self.t
        return 1.0 - depth * (0.5 + 0.3 * math.sin(t * (1.3 + _rand(seed)) + seed) + 0.2 * math.sin(t * (4.1 + 2 * _rand(seed, 2)) + seed * 3))

    def balloon(self, name, foot, height, size):
        """A balloon tied to the ground by its string."""
        lean = 7.0 * math.sin(self.t * 0.55 + foot[0]) + 3.0 * math.sin(self.t * 1.27 + foot[0] * 0.3)
        x, y = foot[0] + lean, foot[1] - height
        self.rope([(foot[0] + (x - foot[0]) * u ** 1.6, foot[1] - height * u) for u in (0, .25, .5, .75, 1)], 0.9)
        self.put(name, (x, y + 0.35 * size), size, -lean * 0.5)

    def rising(self, names, count, size):
        """Free balloons rising slowly in the sky."""
        for i in range(count):
            span = 46.0 + 14.0 * _rand(i, 3)
            slot, into = divmod(self.t / span + _rand(i, 1), 1.0)
            x = 470 + 1620 * _rand(slot + i * 17, 2) + 26 * math.sin(self.t * 0.31 + i * 2)
            s = size * (0.75 + 0.45 * _rand(i, 6))
            self.put(names[i % len(names)], (x, 930 - 1130 * into), s, 4 * math.sin(self.t * 0.7 + i), sky=True)
            self.rope([(x + 3 * math.sin(self.t * 0.9 + k) * k / 4, 930 - 1130 * into - 0.35 * s + 13 * k) for k in range(5)], 0.8, sky=True)

    def flag(self, foot, unit, size):
        self.stand("pole", foot, unit, 30)
        frame = int(self.t * 9.0 + foot[0]) % FLAG_FRAMES
        self.put(f"flag_{frame}", (foot[0] + 0.045 * unit, foot[1] - 3.88 * unit), size)

    def kite(self, name, home, size, anchor, bow):
        t = self.t + home[0]
        x = home[0] + 34 * math.sin(t * 0.23) + 9 * math.sin(t * 0.71)
        y = home[1] + 20 * math.sin(t * 0.37 + 1) + 5 * math.sin(t * 1.1)
        tilt = -16 + 9 * math.sin(t * 0.23 + 1.2)
        a = math.radians(tilt)
        self.rope([(anchor[0] + (x - anchor[0]) * u, anchor[1] + (y - anchor[1]) * u + 60 * u * (1 - u)) for u in (i / 14 for i in range(15))], 0.8, sky=True)
        tail = [(x + math.sin(a) * -1.05 * -size, y + math.cos(a) * 1.05 * size)]
        for k in range(1, 9):
            tail.append((tail[-1][0] + 7 * math.sin(t * 2.1 - k * 0.7) + 4, tail[-1][1] + 12))
        self.rope(tail, 1.0, sky=True)
        for k in (2, 4, 6, 8):
            self.put(bow, tail[k], 9.0, 30 * math.sin(t * 2.1 - k), sky=True)
        self.put(name, (x, y), size, tilt, sky=True)


def _halloween(g, _fest):
    t = g.t
    for w in LONG:
        g.wire(w, (), 0, bulbs=("orange", "orange", "violet"))
    for i in range(6):                                      # a cluster of bats that also crosses the moon
        cycle = t / (23.0 + 5 * _rand(i)) + _rand(i, 4)
        slot, u = divmod(cycle, 1.0)
        left = _rand(slot, i) < 0.5
        x = 300 + 1960 * (1 - u if left else u)
        y = 150 + 330 * _rand(slot, i + 9) + 46 * math.sin(u * 19 + i) + 12 * math.sin(t * 3.1 + i)
        frame = int((t * (1.5 + 0.5 * _rand(i, 7)) + i * 0.37) * BAT_FRAMES) % BAT_FRAMES
        g.put(f"bat_{frame}", (x, y), 24 + 15 * _rand(i, 5), 10 * math.cos(u * 19 + i) * (1 if left else -1), sky=True)
    lean = 1.6 * math.sin(t * 0.8) + 0.8 * math.sin(t * 1.9)
    g.stand("pumpkin_man", (1552, 1098), 52, 62, deg=lean, light=g.flicker(3, 0.22))
    for i, (kind, x, y, size) in enumerate(((0, 872, 1166, 40), (2, 1702, 1160, 42), (1, 1098, 1206, 38), (0, 1004, 1240, 58), (2, 1466, 1204, 34), (1, 1578, 1244, 60))):
        # Now and then it hops on the spot and shakes its head
        beat = (t + 11 * i) % 19.0
        hop = abs(math.sin(math.pi * beat / 0.45)) * 13 * (1 - beat / 1.35) if beat < 1.35 else 0.0
        rock = 5 * math.sin(math.pi * beat / 0.45) * (1 - beat / 1.35) if beat < 1.35 else 0.0
        g.put("shadow", (x, y - 1), size * 1.25, alpha=1 - hop / 26)
        g.put(f"pumpkin_{kind}", (x, y + size * 0.08 - hop), size, rock, light=g.flicker(i * 7, 0.30))


def _easter(g, _fest):
    for w in LONG:
        g.wire(w, [f"pennant_{c}" for c in ("pink", "gold", "sky", "white", "green")] * 2, 26)
    tulips = [(x, y) for x, y in ((838, 1170), (868, 1158), (904, 1142), (936, 1128), (1628, 1122), (1664, 1136), (1702, 1150), (1742, 1168))]
    for i, (x, y) in enumerate(tulips):
        g.stand(f"tulip_{i % 3}", (x, y), 36 + 5 * _rand(i), 14, deg=3 * math.sin(g.t * 0.9 + x))
    g.stand("basket", (1548, 1104), 56, 70)
    for i, (x, y, size) in enumerate(((884, 1180, 17), (852, 1192, 15), (924, 1160, 14), (1002, 1236, 27), (1038, 1243, 24), (1646, 1158, 16), (1686, 1176, 18), (1586, 1238, 27), (1498, 1116, 14), (1622, 1140, 13))):
        g.stand(f"egg_{i % 5}", (x, y), size, size * 1.15)


def _sugar(g, fest):
    if fest.country == "TR":
        # Illuminated mahya on the rope from the tower to the left column
        g.rope([_along(((1178, 322), (380, 300), 26), i / 20) for i in range(21)], 1.2, sky=True)
        g.put("mahya", (1026, 345), 100, 0.7 * math.sin(g.t * 0.5), sky=True, light=g.flicker(1, 0.10))
    for w in LONG:
        g.wire(w, ("crescent", "fanous", "crescent", "fanous", "crescent"), 40, sway=4, bulbs=("warm",))
    g.stand("candy_bowl", (1550, 1106), 60, 62)
    for i, (x, y, size) in enumerate(((842, 1176, 46), (884, 1164, 56), (930, 1140, 40), (1642, 1136, 42), (1690, 1158, 58), (1736, 1176, 48))):
        g.stand(f"lollipop_{i % 3}", (x, y), size, 16, deg=(-5, 3, 6, -4, 4, -3)[i] + 1.2 * math.sin(g.t * 0.8 + x))
    for i, (x, y, size, deg) in enumerate(((1000, 1234, 21, 8), (1046, 1243, 18, -14), (1580, 1238, 21, -10), (1628, 1226, 17, 16), (1478, 1112, 12, 6), (1624, 1116, 12, -8))):
        g.stand(f"candy_{i % 5}", (x, y), size, size * 1.6, deg=deg)


def _children(g, fest):
    turk = fest.country == "TR"
    for w in LONG:
        g.wire(w, ["small_flag" if turk else f"pennant_{c}" for c in ("red", "gold", "sky", "green") * 2][:8], 27 if turk else 28)
    g.rising(("balloon_red", "balloon_gold", "balloon_sky", "balloon_green", "balloon_orange"), 7, 21)
    g.kite("kite_0", (1010, 300), 52, (640, 900), "bow_red")
    g.kite("kite_1", (742, 210), 42, (420, 860), "bow_gold")
    g.kite("kite_2", (1985, 250), 46, (1690, 900), "bow_sky")
    for i, (x, y, size) in enumerate(((846, 1176, 54), (890, 1160, 62), (934, 1140, 48), (1640, 1136, 48), (1690, 1158, 62), (1738, 1178, 54))):
        g.stand("stick", (x, y), size * 0.92, 10)
        gust = 70 + 45 * math.sin(g.t * 0.21 + i) if g.t else 0
        g.put(f"pinwheel_{i % 3}", (x, y - 1.84 * size), size * 0.50, -(g.t * 95 + gust + 40 * i))
    if turk:
        g.flag((1548, 1100), 58, 104)
    for i, (name, dx, h) in enumerate((("red", -16, 150), ("white", 2, 182), ("sky", 20, 144))):
        g.balloon(f"balloon_{name}", (1010 + dx, 1238), h, 25)


def _national(g, fest):
    if fest.country == "TR":
        for w in LONG:
            g.wire(w, ("small_flag",) * 8, 28)
        for w in SHORT:
            g.wire(w, (), 0, bulbs=("red", "white"))
        g.flag((1548, 1100), 62, 112)
        g.flag((884, 1164), 66, 118)
        colors = ("red", "white")
    else:
        colors = NATIONAL.get(fest.country, ("", 0, 0, "red white"))[3].split()
        row = [colors[i % len(colors)] for i in range(12)]
        for w in LONG:
            g.wire(w, [f"pennant_{c}" for c in row], 25)
        for w in SHORT:
            g.wire(w, (), 0, bulbs=("warm", "white"))
        colors = [c for c in colors if c != "black"] or ["white"]
        for side, x, y in ((0, 884, 1166), (1, 1690, 1162)):
            for i in range(3):
                g.balloon(f"balloon_{colors[i % len(colors)]}", (x + (i - 1) * 17, y), (150, 186, 144)[i], 25)
    g.rising([f"balloon_{c}" for c in colors], 5, 19)


def _lunar(g, _fest):
    for w in LONG:
        g.wire(w, ("red_lantern",) * 5, 44, sway=4, bulbs=("warm",))
    for w in SHORT:
        g.wire(w, (None, "red_lantern", None), 60, sway=3)
    for x, y, size in ((884, 1166, 62), (1690, 1162, 62)):      # hanging lanterns at the start of the path
        g.stand("pole", (x, y), size * 0.92, 26)
        g.put("red_lantern", (x, y - 3.72 * size * 0.92), size * 0.86, 3 * math.sin(g.t * 0.9 + x), light=g.flicker(x, 0.12))


def _diwali(g, _fest):
    for w in LONG:
        g.wire(w, (), 0, bulbs=("warm", "red", "green", "sky"))
    for w in SHORT:
        g.wire(w, (), 0, bulbs=("warm",))
    for side in (0, 1):
        for i in range(7):
            u = i / 6
            y = 1104 + 92 * u
            x = 958 - 180 * u if side == 0 else 1606 + 196 * u
            g.stand("diya", (x, y), 25 + 13 * u, 22 + 10 * u, light=g.flicker(i + 9 * side, 0.35), flip=side == 1)
    for i, (x, y, size) in enumerate(((1004, 1238, 44), (1070, 1250, 40), (1514, 1250, 40), (1580, 1238, 44))):
        g.stand("diya", (x, y), size, 36, light=g.flicker(i + 40, 0.35), flip=i > 1)


def _hearts(g, _fest):
    for w in LONG:
        g.wire(w, (), 0, bulbs=("red", "warm"))
    g.rising(("heart",), 6, 21)
    for x, y, dx, h in ((884, 1166, -18, 150), (884, 1166, 2, 190), (884, 1166, 20, 146), (1690, 1162, -20, 146), (1690, 1162, 0, 192), (1690, 1162, 18, 152)):
        g.balloon("heart", (x + dx, y), h, 26)
    for i, (x, y) in enumerate(((838, 1172), (924, 1138), (944, 1128), (1628, 1124), (1650, 1134), (1738, 1168))):
        g.stand("tulip_0", (x, y), 37, 14, deg=3 * math.sin(g.t * 0.9 + x))


SCENES = {"halloween": _halloween, "easter": _easter, "sugar": _sugar, "children": _children, "national": _national,
          "lunar": _lunar, "diwali": _diwali, "hearts": _hearts}


def stage(fest: Festival | None, t: float, night: float = 1.0) -> Stage | None:
    """The theme's decorations at this moment; None for New Year or days without a theme."""
    if fest is None or fest.theme not in SCENES:
        return None
    g = Stage(t, night)
    SCENES[fest.theme](g, fest)
    return g
