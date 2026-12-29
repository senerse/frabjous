"""The scene of the holiday themes: which decoration goes where and how it moves.

The decorations are made by scripts/build_festival.py. No part is ever stretched; parts only move and rotate.
Positions are 2560x1440 scene pixels. The New Year tree, arch and light strings are in a separate texture (holiday.png).
"""

from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path
import re

from .holiday import NATIONAL, Festival

ASSETS = Path(__file__).resolve().parents[2] / "assets"
LONG = (((1152, 557), (824, 645), 40), ((1415, 557), (1748, 645), 40))      # from the tower to the tops of the curly trees
SHORT = (((1152, 557), (962, 716), 46), ((1415, 557), (1599, 706), 46))     # from the tower to the tips of the curls
LEDGE = (((1156, 558), (1283, 561), 9), ((1411, 558), (1283, 561), 9))      # under the clock, meeting above the arch
KEYSTONE = (1283, 566)
BAT_FRAMES = 8
MAST_FOOT = 144.0                                                          # inside the tip of the pinnacle
FLAG_TOP, FLAG_X = 21.0, 1320.5                                             # the flag on the tower: its top corner at the pole
FLAG_HEIGHT, FLAG_LENGTH = 104.0, 180.0                                     # at most; the proportions are those of the country's law
CORDS = {"wire": 2.2, "twine": 2.6, "thread": 1.4}                                       # visible thickness in scene pixels
ALONG_THE_ROPE = ("pennant",)                                  # sewn on by their top edge, so they follow its slope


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

    def rope(self, points, cord="twine", sky=False):
        x, y, w, h, *_ = sheet()["base"]["rects"][cord]
        tw, th = sheet()["base"]["size"]
        u, width = (x + w / 2) / tw, CORDS[cord] / 0.25      # the rope fills a quarter of its texture
        if points[0][0] < points[-1][0]:                     # its lit side stays on top whichever way it was given
            points = points[::-1]
        for (ax, ay), (bx, by) in zip(points, points[1:]):
            n = math.hypot(bx - ax, by - ay) or 1.0
            dx, dy = -(by - ay) / n * width / 2, (bx - ax) / n * width / 2
            (self.sky if sky else self.ground).append(
                ("festival", [(ax + dx, ay + dy), (bx + dx, by + dy), (ax - dx, ay - dy), (bx - dx, by - dy)], (u, y / th, u, (y + h) / th), 1.0, 1.0))

    def stand(self, name, at, size, width, **kw):
        """A part standing on the ground, with a soft shadow under it."""
        self.put("shadow", (at[0], at[1] - 1), width)
        self.put(name, at, size, **kw)

    def plant(self, name, at, size, **kw):
        """A part stuck in the soil of the garden: grass covers its foot. The kerb begins about ten pixels below these places."""
        self.put(name, (at[0], at[1] + 3), size, **kw)
        self.grass(at)

    def grass(self, at):
        near = at[1] > 1117
        self.put("tuft_near" if near else "tuft_far", (at[0], at[1] + 4), 21 if near else 17, flip=int(at[0]) % 2 == 1)

    def swing(self, seed, sway):
        return sway * math.sin(self.t * 1.15 + seed * 0.021) + sway * 0.4 * math.sin(self.t * 2.3 + seed)

    def breeze(self, wire):
        """The rope as the wind moves it now."""
        a, b, sag = wire
        return a, b, sag * (1 + 0.035 * math.sin(self.t * 0.8 + a[0]))

    def wire(self, wire, items, size, sway=5.0, bulbs=None, cord=None, tied=True):
        """A hanging rope; parts are strung along it in order, with bulbs in between."""
        wire, cord = self.breeze(wire), cord or ("wire" if bulbs else "twine")
        a, b, _sag = wire
        if tied:                                             # a hook on the tower and a few turns around the branch
            self.put("knot", b, 11, 8 if b[0] > a[0] else -8, flip=b[0] < a[0])
            self.put("hook", a, 9)
        self.rope([_along(wire, i / 16) for i in range(17)], cord)
        n = len(items)
        for i, name in enumerate(items):
            if name:
                u = (i + 0.5) / n
                at = _along(wire, u)
                if name.startswith(ALONG_THE_ROPE):
                    (ax, ay), (bx, by) = sorted((_along(wire, u - 0.4 / n), _along(wire, u + 0.4 / n)))
                    self.put(name, at, size, -math.degrees(math.atan2(by - ay, bx - ax)) + self.swing(at[0], 1.6))
                else:
                    self.put(name, at, size, self.swing(at[0], sway), light=self.flicker(i + at[0], 0.10))
        if bulbs:
            count = max(4, int(math.dist(a, b) / 27))
            for i in range(count):
                x, y = _along(wire, (i + 0.5) / count)
                self.put(f"bulb_{bulbs[i % len(bulbs)]}", (x, y + 6), 24.0, light=self.flicker(x, 0.22))

    def hang(self, name, at, drop, size, top=0.0, sway=4.0, sky=False, **kw):
        """A part on a thread of its own. top: how far its upper end is above its anchor, for parts that otherwise stand."""
        deg = self.swing(at[0], sway)
        dx, dy = math.sin(math.radians(deg)), math.cos(math.radians(deg))
        reach = drop + top * size
        self.rope([at, (at[0] + drop * dx, at[1] + drop * dy)], "thread", sky)
        self.put(name, (at[0] + reach * dx, at[1] + reach * dy), size, deg, sky, **kw)

    def rosette(self, at, size, colors):
        """Pleated paper discs on top of each other, the largest at the back."""
        for color, part in zip(colors, (1.0, 0.70, 0.40)):
            self.put(f"rosette_{color}", at, size * part)

    def ledge(self, items, size, colors=(), bulbs=None):
        """The line under the clock, which joins the ropes on both sides of the tower; a rosette may cover the middle."""
        for i, w in enumerate(LEDGE):
            self.wire(w, items[::-1] if i else items, size, bulbs=bulbs, tied=False)
        if colors:
            self.rosette(KEYSTONE, 21, colors)

    def drift(self, names, count, size, fall=52.0):
        """Petals coming down slowly, turning as they go."""
        for i in range(count):
            span = 1250.0 / (fall * (0.8 + 0.5 * _rand(i, 3)))
            slot, into = divmod(self.t / span + _rand(i, 1), 1.0)
            x = 560 + 1460 * _rand(slot + i * 13, 2) + 60 * math.sin(into * 9 + i) + 14 * math.sin(self.t * 0.9 + i)
            fade = min(1.0, 8 * into, 8 * (1 - into))
            self.put(names[i % len(names)], (x, 60 + 1170 * into), size * (0.8 + 0.5 * _rand(i, 6)), 70 * math.sin(self.t * (0.5 + 0.3 * _rand(i, 7)) + i) + 40 * i, alpha=fade)

    def butterfly(self, kind, home, seed, size=17):
        """Flutters around its flowers and now and then sits still with slow wings."""
        t = self.t * 0.55 + seed * 5.3
        x, y = (home[0] + 46 * math.sin(t * 0.73) + 17 * math.sin(t * 1.9 + seed), home[1] + 25 * math.sin(t * 0.57 + 1) + 9 * math.sin(t * 2.7 + seed))
        beat = (0, 1, 2, 3, 2, 1)[int(self.t * 13 + seed * 2) % 6]
        self.put(f"butterfly_{kind}_{beat}", (x, y), size, 24 * math.sin(t * 0.73 + 1.4))

    def flicker(self, seed, depth):
        t = self.t
        return 1.0 - depth * (0.5 + 0.3 * math.sin(t * (1.3 + _rand(seed)) + seed) + 0.2 * math.sin(t * (4.1 + 2 * _rand(seed, 2)) + seed * 3))

    def balloon(self, name, foot, height, size, aside=0.0):
        """A balloon on a string. Several may share one foot, each a little aside."""
        seed = foot[0] + aside
        lean = 7.0 * math.sin(self.t * 0.55 + seed) + 3.0 * math.sin(self.t * 1.27 + seed * 0.3)
        x, y = foot[0] + aside + lean, foot[1] - height
        self.rope([(foot[0] + (x - foot[0]) * u ** 1.6, foot[1] - height * u) for u in (0, .25, .5, .75, 1)], "thread")
        self.put(name, (x, y + 0.38 * size), size, -lean * 0.5)

    def rising(self, names, count, size):
        """Free balloons rising slowly in the sky."""
        for i in range(count):
            span = 46.0 + 14.0 * _rand(i, 3)
            slot, into = divmod(self.t / span + _rand(i, 1), 1.0)
            x = 470 + 1620 * _rand(slot + i * 17, 2) + 26 * math.sin(self.t * 0.31 + i * 2)
            s = size * (0.75 + 0.45 * _rand(i, 6))
            self.put(names[i % len(names)], (x, 930 - 1130 * into), s, 4 * math.sin(self.t * 0.7 + i), sky=True)
            self.rope([(x + 3 * math.sin(self.t * 0.9 + k) * k / 4, 930 - 1130 * into - 0.38 * s + 13 * k) for k in range(5)], "thread", sky=True)

    def mast(self):
        """The pole grows out of the small pinnacle at the right of the spire. The renderer hangs the country's flag on it (flag_country)."""
        self.put("mast", (FLAG_X, MAST_FOOT), 10)

    def kite(self, name, home, size, anchor, bow):
        t = self.t + home[0]
        x = home[0] + 34 * math.sin(t * 0.23) + 9 * math.sin(t * 0.71)
        y = home[1] + 20 * math.sin(t * 0.37 + 1) + 5 * math.sin(t * 1.1)
        tilt = -16 + 9 * math.sin(t * 0.23 + 1.2)
        a = math.radians(tilt)
        self.rope([(anchor[0] + (x - anchor[0]) * u, anchor[1] + (y - anchor[1]) * u + 60 * u * (1 - u)) for u in (i / 14 for i in range(15))], "thread", sky=True)
        tail = [(x + math.sin(a) * -1.05 * -size, y + math.cos(a) * 1.05 * size)]
        for k in range(1, 9):
            tail.append((tail[-1][0] + 7 * math.sin(t * 2.1 - k * 0.7) + 4, tail[-1][1] + 12))
        self.rope(tail, "thread", sky=True)
        for k in (2, 4, 6, 8):
            self.put(bow, tail[k], 9.0, 30 * math.sin(t * 2.1 - k), sky=True)
        self.put(name, (x, y), size, tilt, sky=True)


def _newyear(g, _fest):
    """The tree, the arch and the lower light strings are in holiday.png."""
    for w in LONG:
        g.wire(w, (), 0, cord="twine")
        for i, name in enumerate(("bauble_red", "gilt_star", "bauble_silver", "bauble_blue", "gilt_star", "bauble_red")):
            g.hang(name, _along(g.breeze(w), (i + 0.6) / 6.2), (16, 30, 12, 24, 14, 10)[i], 25 if name == "gilt_star" else 23)
    for i, (x, y, size) in enumerate(((826, 1139, 33), (876, 1122, 30), (1698, 1121, 30), (1748, 1139, 33))):
        g.plant("candy_cane", (x, y), size, deg=(4, -3, 3, -4)[i], flip=i > 1)


def _halloween(g, _fest):
    t = g.t
    for i, w in enumerate(LONG):
        g.put("cobweb", (w[0][0] + (1 if i else -1), w[0][1] + 3), 104, flip=i == 1)
        g.wire(w, (), 0, bulbs=("orange", "orange", "violet"))
        for u, drop, size in ((0.40, 10, 38), (0.66, 16, 44)):
            g.hang("ghost", _along(g.breeze(w), u), drop + 3 * math.sin(t * 0.7 + u * 9 + i), size, sway=6)
    climb = 0.5 - 0.5 * math.cos(t * 0.16)                  # a spider lets itself down and climbs back up
    g.hang("spider", _along(g.breeze(LONG[1]), 0.17), 26 + 92 * climb * climb, 27, sway=2.5)
    for i in range(6):                                      # a cluster of bats that also crosses the moon
        cycle = t / (23.0 + 5 * _rand(i)) + _rand(i, 4)
        slot, u = divmod(cycle, 1.0)
        left = _rand(slot, i) < 0.5
        x = 300 + 1960 * (1 - u if left else u)
        y = 150 + 330 * _rand(slot, i + 9) + 46 * math.sin(u * 19 + i) + 12 * math.sin(t * 3.1 + i)
        frame = int((t * (1.5 + 0.5 * _rand(i, 7)) + i * 0.37) * BAT_FRAMES) % BAT_FRAMES
        g.put(f"bat_{frame}", (x, y), 24 + 15 * _rand(i, 5), 10 * math.cos(u * 19 + i) * (1 if left else -1), sky=True)
    lean = 1.6 * math.sin(t * 0.8) + 0.8 * math.sin(t * 1.9)
    g.stand("pumpkin_man", (1588, 1094), 50, 60, deg=lean, light=g.flicker(3, 0.22))
    for i, (kind, x, y, size) in enumerate(((0, 872, 1166, 40), (2, 1702, 1160, 42), (1, 1098, 1206, 38), (0, 1004, 1240, 58), (2, 1466, 1204, 34), (1, 1578, 1244, 60))):
        # Now and then it hops on the spot and shakes its head
        beat = (t + 11 * i) % 19.0
        hop = abs(math.sin(math.pi * beat / 0.45)) * 13 * (1 - beat / 1.35) if beat < 1.35 else 0.0
        rock = 5 * math.sin(math.pi * beat / 0.45) * (1 - beat / 1.35) if beat < 1.35 else 0.0
        g.put("shadow", (x, y - 1), size * 1.25, alpha=1 - hop / 26)
        g.put(f"pumpkin_{kind}", (x, y + size * 0.08 - hop), size, rock, light=g.flicker(i * 7, 0.30))


def _easter(g, _fest):
    for i, w in enumerate(SHORT):                           # painted eggs on threads
        g.wire(w, (), 0)
        for k in range(4):
            g.hang(f"egg_{(k + 2 * i) % 5}", _along(g.breeze(w), (k + 0.7) / 4.2), (14, 26, 12, 20)[k], 13, top=2.4)
    for w in LONG:
        g.wire(w, [f"pennant_{c}" for c in ("pink", "gold", "sky", "white", "green")] * 2, 26)
    g.ledge([f"pennant_{c}" for c in ("sky", "gold", "pink", "white", "green")], 17, ("pink", "white", "gold"))
    tulips = [(x, y) for x, y in ((822, 1140), (854, 1130), (890, 1118), (924, 1107), (1650, 1107), (1684, 1118), (1718, 1129), (1754, 1141))]
    for i, (x, y) in enumerate(tulips):
        g.plant(f"tulip_{i % 3}", (x, y), 36 + 5 * _rand(i), deg=3 * math.sin(g.t * 0.9 + x))
    g.stand("basket", (1596, 1096), 46, 58)
    for i, (x, y, size) in enumerate(((884, 1180, 17), (852, 1192, 15), (924, 1160, 14), (1002, 1236, 27), (1038, 1243, 24), (1646, 1158, 16), (1686, 1176, 18), (1586, 1238, 27), (1498, 1116, 14), (1622, 1140, 13))):
        g.stand(f"egg_{i % 5}", (x, y), size, size * 1.15)
    for i, (x, y) in enumerate(((880, 1066), (1690, 1062), (1560, 960))):
        g.butterfly(i % 2, (x, y), i)


def _sugar(g, fest):
    if fest.country == "TR":
        # Illuminated mahya on the rope from the tower to the left column
        line, tilt = ((1178, 322), (293, 236), 44), 0.7 * math.sin(g.t * 0.5)
        g.rope([_along(line, i / 20) for i in range(21)], "wire", sky=True)
        g.rope([_along(line, 0.975), line[1]], "wire")       # over the wood of the column, up to its ring
        g.put("hook", line[1], 12)
        for dx in (-108, -54, 0, 54, 108):
            x = 1026 + dx
            g.rope([(x - 0.5, _along(line, (1178 - x) / 885)[1]), (x + 0.5, 351 - dx * math.tan(math.radians(tilt)))], "thread", sky=True)
        g.put("mahya", (1026, 345), 100, tilt, sky=True, light=g.flicker(1, 0.10))
    for w in SHORT:
        g.wire(w, (), 0, bulbs=("warm",))
    for w in LONG:
        g.wire(w, ("crescent", "fanous", "crescent", "fanous", "crescent"), 40, sway=4, bulbs=("warm",))
    g.ledge((), 0, ("gold", "white", "green"), bulbs=("warm",))
    g.plant("pole", (956, 1098), 38)                    # a lantern on a pole, across from the sweets
    g.put("fanous", (956, 1101 - 3.82 * 38), 42, g.swing(956, 3), light=g.flicker(956, 0.12))
    g.stand("candy_bowl", (1604, 1094), 40, 44)
    g.grass((1604, 1094))
    for i, (x, y, size) in enumerate(((822, 1140, 44), (866, 1126, 52), (908, 1112, 38), (1672, 1113, 38), (1712, 1126, 52), (1756, 1141, 44))):
        g.plant(f"lollipop_{i % 3}", (x, y), size, deg=(-5, 3, 6, -4, 4, -3)[i] + 1.2 * math.sin(g.t * 0.8 + x))
    for i, (x, y, size, deg) in enumerate(((1000, 1234, 21, 8), (1046, 1243, 18, -14), (1580, 1238, 21, -10), (1628, 1226, 17, 16), (1562, 1099, 11, 6), (1640, 1103, 11, -8))):
        g.stand(f"candy_{i % 5}", (x, y), size, size * 1.6, deg=deg)


def _children(g, fest):
    turk = fest.country == "TR"
    for w in LONG:
        g.wire(w, [f"pennant_{c}" for c in ("red", "gold", "sky", "green") * 2], 28)
    g.ledge([f"pennant_{c}" for c in ("red", "gold", "sky", "green", "orange")], 17, ("red", "white", "red") if turk else ("sky", "gold", "red"))
    r, roll = 25, 26 * math.sin(g.t * 0.35)                 # the ball rolls to and fro without slipping
    turn = -roll / r
    g.put("shadow", (1622 + roll, 1235), 27)
    g.put("ball", (1622 + roll + r * math.sin(turn), 1236 - r + r * math.cos(turn)), r, math.degrees(turn))
    g.rising(("balloon_red", "balloon_gold", "balloon_sky", "balloon_green", "balloon_orange"), 7, 21)
    g.kite("kite_0", (790, 170), 50, (640, 900), "bow_red")
    g.kite("kite_1", (560, 250), 42, (420, 860), "bow_gold")
    g.kite("kite_2", (1985, 250), 46, (1690, 900), "bow_sky")
    for i, (x, y, size) in enumerate(((822, 1140, 50), (868, 1125, 56), (912, 1111, 44), (1668, 1112, 44), (1710, 1126, 56), (1756, 1141, 50))):
        g.plant("stick", (x, y), size * 0.92)
        gust = 70 + 45 * math.sin(g.t * 0.21 + i) if g.t else 0
        g.put(f"pinwheel_{i % 3}", (x, y - 1.84 * size), size * 0.50, -(g.t * 95 + gust + 40 * i))
    for i, (name, dx, h) in enumerate((("red", -20, 112), ("white", 2, 144), ("sky", 24, 106))):
        g.balloon(f"balloon_{name}", (1010, 1190), h, 25, dx)
    g.stand("blocks", (1010, 1242), 33, 48)                 # the balloons are tied to the top one


def _national(g, fest):
    if fest.country == "TR":
        for w in SHORT:
            g.wire(w, (), 0, bulbs=("red", "white"))
        for w in LONG:
            g.wire(w, ("pennant_red", "pennant_white") * 5, 27)
        g.ledge(("pennant_red", "pennant_white") * 2 + ("pennant_red",), 17, ("red", "white", "red"))
        colors = ("red", "white")
    else:
        colors = NATIONAL.get(fest.country, ("", 0, 0, "red white"))[3].split()
        row = [colors[i % len(colors)] for i in range(12)]
        for w in SHORT:
            g.wire(w, (), 0, bulbs=("warm", "white"))
        for w in LONG:
            g.wire(w, [f"pennant_{c}" for c in row], 25)
        colors = [c for c in colors if c != "black"] or ["white"]            # lost against the dark tower and sky
        g.ledge([f"pennant_{colors[i % len(colors)]}" for i in range(5)], 17, (*colors, *colors)[:3])
    for x, y in ((872, 1124), (1706, 1123)):
        for i in range(3):
            g.balloon(f"balloon_{colors[i % len(colors)]}", (x, y), (150, 186, 144)[i], 25, (i - 1) * 21)
        g.grass((x, y))
    g.rising([f"balloon_{c}" for c in colors], 5, 19)


def _lunar(g, _fest):
    for w in SHORT:
        g.wire(w, (None, "red_lantern", None), 60, sway=3)
    for w in LONG:
        g.wire(w, ("red_lantern",) * 5, 44, sway=4, bulbs=("warm",))
    g.ledge((), 0, ("red", "gold", "red"), bulbs=("warm",))
    for x in (1170, 1397):                                  # beside the arch
        g.hang("firecrackers", (x, 560), 6, 46, sway=1.5)
    for x, y, size in ((872, 1124, 58), (1706, 1123, 58)):      # hanging lanterns at the start of the path
        g.plant("pole", (x, y), size * 0.92)
        g.put("red_lantern", (x, y - 3.72 * size * 0.92), size * 0.86, 3 * math.sin(g.t * 0.9 + x), light=g.flicker(x, 0.12))
    g.drift(("petal_pink",), 14, 9)


def _marigolds(g, wire, size):
    """Marigold garland with mango leaves, as hung over doors."""
    n = int((math.dist(wire[0], wire[1]) + wire[2]) / (size * 1.55))
    for i in range(n):
        x, y = _along(wire, (i + 0.5) / n)
        if i % 3 == 1:
            g.put("mango_leaf", (x, y + size * 0.5), size * 3.0, g.swing(x, 4))
        g.put(f"marigold_{i // 3 % 2}", (x, y), size, 40 * i)


def _diwali(g, _fest):
    g.put("rangoli", (1283, 1212), 176)
    for w in LEDGE:
        _marigolds(g, w, 7.5)
    for x in (1172, 1395):                                  # their loose ends beside the arch
        for k in range(9):
            g.put(f"marigold_{k // 3 % 2}", (x + g.swing(x, 0.35) * k, 566 + 12 * k), 7.5, 40 * k)
    for w in SHORT:
        g.wire(w, (), 0, bulbs=("warm",))
    for w in LONG:
        g.wire(w, (), 0, bulbs=("warm", "red", "green", "sky"))
    for side in (0, 1):
        for i in range(7):
            u = i / 6
            y = 1104 + 92 * u
            x = 958 - 180 * u if side == 0 else 1606 + 196 * u
            g.stand("diya", (x, y), 25 + 13 * u, 22 + 10 * u, light=g.flicker(i + 9 * side, 0.35), flip=side == 1)
    for i, (x, y, size) in enumerate(((1004, 1238, 44), (1070, 1250, 40), (1514, 1250, 40), (1580, 1238, 44))):
        g.stand("diya", (x, y), size, 36, light=g.flicker(i + 40, 0.35), flip=i > 1)


def _hearts(g, _fest):
    for w in SHORT:
        g.wire(w, (), 0, bulbs=("warm",))
    for w in LONG:
        g.wire(w, (), 0, bulbs=("red", "warm"))
        for i in range(5):
            g.hang("paper_heart", _along(g.breeze(w), (i + 0.6) / 5.2), (12, 26, 14, 28, 12)[i], (30, 36, 28, 34, 30)[i], sway=6)
    g.ledge((), 0, ("red", "pink", "white"), bulbs=("red", "warm"))
    g.drift(("petal_red", "petal_red", "petal_pink"), 14, 9)
    g.rising(("heart",), 6, 21)
    for x, y, dx, h in ((872, 1124, -18, 150), (872, 1124, 2, 190), (872, 1124, 20, 146), (1706, 1123, -20, 146), (1706, 1123, 0, 192), (1706, 1123, 18, 152)):
        g.balloon("heart", (x, y), h, 26, dx)
    for i, (x, y) in enumerate(((872, 1124), (1706, 1123), (820, 1141), (912, 1111), (934, 1104), (1642, 1104), (1666, 1112), (1756, 1141))):
        if i < 2:                                           # where the balloons are tied
            g.grass((x, y))
        else:
            g.plant("tulip_0", (x, y), 37, deg=3 * math.sin(g.t * 0.9 + x))


SCENES = {"newyear": _newyear, "halloween": _halloween, "easter": _easter, "sugar": _sugar, "children": _children, "national": _national,
          "lunar": _lunar, "diwali": _diwali, "hearts": _hearts}


def flag_country(fest: Festival | None) -> str:
    """Whose flag flies from the tower: on national days, and in Türkiye on 23 April too. Empty: no flag."""
    if fest is None or not (fest.theme == "national" or (fest.theme == "children" and fest.country == "TR")):
        return ""
    return fest.country if fest.country.isalpha() and flag_path(fest.country).is_file() else ""


def flag_path(country: str) -> Path:
    return ASSETS / "flags" / f"{country.lower()}.svg"


@lru_cache(maxsize=4)
def flag_size(country: str) -> tuple[float, float]:
    """Length and height in scene pixels; long flags are made lower, so that all look about equally large."""
    _x, _y, w, h = map(float, re.search(r'viewBox="([^"]+)"', flag_path(country).read_text(encoding="utf-8"))[1].split())
    height = min(FLAG_HEIGHT, FLAG_LENGTH * h / w)
    return height * w / h, height


def stage(fest: Festival | None, t: float, night: float = 1.0) -> Stage | None:
    """The theme's decorations at this moment; None on days without a theme."""
    if fest is None or fest.theme not in SCENES:
        return None
    g = Stage(t, night)
    SCENES[fest.theme](g, fest)
    if flag_country(fest):
        g.mast()
    return g
