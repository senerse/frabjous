"""The grinning cat: sits at the end of the balcony railing, flees to the roof as the trumpeter comes and returns when he goes in.
It cannot stand rain: it hops down to the balcony and goes inside, puts its head out now and then to look at the sky, and comes back when it is dry.

The frames are drawn from a 3D skeleton by scripts/build_cat.py (assets/cat.png, cat.json); this file only chooses
which frame goes where. Parts are never stretched.
"""

from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path

SHEET_PATH = Path(__file__).resolve().parents[2] / "assets" / "cat.png"
UNIT = 58.0                               # scene pixels per unit (the sitting cat is about 1.1 units)
TEX_UNIT = 100
RAIL, ROOF = (1528.0, 372.0), (1349.0, 299.0)     # end of the railing; ledge in front of the roof
HOP = 20.0                                # arc height of the leap (px)
CLIP_FPS = 30
TAILS = 15
HEAD_YAWS = tuple(range(-60, 61, 5))
GRIN_YAW = -10
HEAD_AT = (0.13, 0.80)                    # (forward, up) position of the head when sitting
SETTLE = 0.45                             # pricks up its ears before fleeing
LEAVE_AT, RETURN_AT = -8.4, 11.6          # before the trumpeter appears from behind the roof; after he is fully inside
VANISH_EVERY = 420.0                      # now and then its body fades and the grin remains
FLOOR = 425.0                             # the balcony floor, behind the railing
RAIN_IN, RAIN_OUT = 0.35, 0.12            # rain amount at which it goes in / dares to come back
PEEK_EVERY, PEEK_HOLD = 34.0, 1.2         # how often it looks at the sky while inside; the pause with its head up


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _seg(t, a, b):
    return _ease((t - a) / (b - a))


def _rand(n, salt):
    v = math.sin(n * 127.1 + salt * 311.7) * 43758.5453
    return v - math.floor(v)


@lru_cache(maxsize=1)
def sheet():
    return json.loads(SHEET_PATH.with_suffix(".json").read_text())


def clip_length(name):
    return (len(sheet()["roots"][name]) - 1) / CLIP_FPS


def end_time():
    """The moment the cat is back and sitting in its place (relative to the hour)."""
    return RETURN_AT + clip_length("return") + 1.0


def place(e):
    """(place, time within the clip, freedom): at freedom 0 the cat stands as in the first/last frame of the clip."""
    if e is None:
        return "rail", None, 1.0
    if e < LEAVE_AT:
        return "rail", None, 1.0 - _seg(e, LEAVE_AT - SETTLE, LEAVE_AT)
    up = LEAVE_AT + clip_length("leave")
    if e < up:
        return "leave", e - LEAVE_AT, 0.0
    if e < RETURN_AT:
        return "roof", None, _seg(e, up, up + 0.8) * (1.0 - _seg(e, RETURN_AT - SETTLE, RETURN_AT))
    down = RETURN_AT + clip_length("return")
    if e < down:
        return "return", e - RETURN_AT, 0.0
    return "rail", None, _seg(e, down, down + 1.0)


def idle_head(t):
    """Where it looks when idle: turns somewhere else every few seconds."""
    slot, into = divmod(t, 7.0)
    look = [(-46.0, -10.0, 8.0, -30.0, 34.0)[int(_rand(slot + d, 1.7) * 4.999)] for d in (0, 1)]
    return look[0] + (look[1] - look[0]) * _seg(into, 6.1, 7.0)


def blink(t):
    slot, into = divmod(t, 4.6)
    d = abs(into - 1.0 - 3.0 * _rand(slot, 5.3))
    return 1.0 - _seg(d, 0.07, 0.15)


def vanish(t):
    """0: visible, 1: only the grin is left."""
    into = t % VANISH_EVERY - VANISH_EVERY * 0.5
    return _seg(into, 0.0, 2.4) * (1.0 - _seg(into, 6.0, 8.4))


class Shelter:
    """Whether the cat is inside because of the rain, and which movement it is in."""

    def __init__(self):
        self.away = None                  # None until the first frame: then it is simply inside or not
        self.clip, self.into = None, 0.0  # "hide", "emerge", "peek" or None, and the time within it
        self._last = 0.0

    def update(self, rain, t, animate=True, busy=False):
        """busy: the trumpeter scene is on, so nothing new starts. Returns the state for draw_list; None: it is outside."""
        dt, self._last = t - self._last, t
        want = rain > (RAIN_OUT if self.away else RAIN_IN)
        if self.away is None or not animate or not 0.0 <= dt <= 5.0:
            self.away, self.clip = want, None
        else:
            self.into += dt
            if self.clip and self.into >= move_length(self.clip):
                self.clip = None
            if self.clip is None and not busy:
                if want != self.away:
                    self.away, self.clip, self.into = want, "hide" if want else "emerge", 0.0
                elif self.away and dt > 0.0 and 0.0 <= t - peek_at(t) < dt:
                    self.clip, self.into = "peek", 0.0
        return (self.clip, self.into) if self.clip or self.away else None


def peek_at(t):
    slot = t // PEEK_EVERY
    return (slot + 0.15 + 0.55 * _rand(slot, 3.1)) * PEEK_EVERY


def move_length(name):
    n = clip_length(name)
    return {"hide": SETTLE + n, "peek": 2.0 * n + PEEK_HOLD, "emerge": n + 1.0}[name]


def shelter_pose(name, into):
    """(clip, time within the clip, freedom); the clip is None while it sits on the railing."""
    if name == "hide":
        return ("hide", into - SETTLE, 0.0) if into >= SETTLE else (None, None, 1.0 - _seg(into, 0.0, SETTLE))
    n = clip_length(name)
    if name == "peek":                    # draws its head back the way it came
        return "peek", min(into, n, 2.0 * n + PEEK_HOLD - into), 0.0
    return ("emerge", into, 0.0) if into < n else (None, None, _seg(into, n, n + 1.0))


def behind_railing(shelter):
    """Whether it is on the balcony floor: then it is drawn behind the railing and the edge of the tower."""
    if shelter is None or shelter[0] is None:
        return False
    name, into, _free = shelter_pose(*shelter)
    if name is None:
        return False
    first, last = sheet()["behind"][name]
    return first <= into * CLIP_FPS + 0.5 < last + 1


def draw_list(t, e=None, watch=None, shelter=None):
    """[("cat", four corners (scene px), (u0, v0, u1, v1), brightness, opacity)]. watch: what it follows (scene x, attention).

    shelter: the state from Shelter.update; it takes priority over the trumpeter scene.
    """
    if shelter is not None and shelter[0] is None:
        return []
    data = sheet()
    tw, th = data["size"]
    out = []

    def frame(name, root, alpha=1.0, at=(0.0, 0.0)):
        x, y, w, h, ox, oy = data["rects"][name]
        k = UNIT / TEX_UNIT
        left, top = root[0] + (at[0] + ox) * UNIT, root[1] - (at[1] + oy) * UNIT
        if alpha > 0.004:
            out.append(("cat", [(left, top), (left + w * k, top), (left, top + h * k), (left + w * k, top + h * k)],
                        (x / tw, y / th, (x + w) / tw, (y + h) / th), 1.0, min(1.0, alpha)))

    where, into, free = place(e)
    if shelter is not None:
        where, into, free = shelter_pose(*shelter)
        where = where or "rail"
    if into is not None:
        roots = data["roots"][where]
        f = min(into * CLIP_FPS, len(roots) - 1.0)
        i = min(int(f), len(roots) - 2)
        k = f - i
        root = tuple(a + (b - a) * k for a, b in zip(roots[i], roots[i + 1]))
        frame(f"{where}_{int(f + 0.5)}", root)
        return out

    root, rest = (RAIL, -25.0) if where == "rail" else (ROOF, 25.0)
    gone = vanish(t) * free if where == "rail" else 0.0
    seen = 1.0 - gone
    # Tail: the tip sways slowly
    sway = (0.75 * math.sin(t * 0.9) + 0.25 * math.sin(t * 2.3 + 1.0)) * free
    pos = (sway + 1.0) / 2.0 * (TAILS - 1)
    frame(f"{where}_tail_{int(pos + 0.5)}", root, seen)
    frame(f"{where}_body", root, seen)
    look = idle_head(t)
    if watch is not None:
        look += (max(-58.0, min(58.0, (watch[0] - root[0]) * 0.14)) - look) * watch[1]
    look = rest + (look - rest) * free
    still = _seg(gone, 0.0, 0.25)
    look += (GRIN_YAW - look) * still                       # turns to the viewer while fading
    pos = (look - HEAD_YAWS[0]) / (HEAD_YAWS[1] - HEAD_YAWS[0])
    i = max(0, min(len(HEAD_YAWS) - 2, int(pos)))
    k = pos - i
    s = math.sin(math.radians(rest))
    at = (HEAD_AT[0] * s, HEAD_AT[1] + 0.006 * math.sin(t * 1.5) * free)
    if k < 0.999:
        frame(f"head_{i}", root, seen, at)
    frame(f"head_{i + 1}", root, seen * _seg(k, 0.0, 1.0), at)
    shut = blink(t) * free * (1.0 - still)
    frame(f"shut_{i + int(k + 0.5)}", root, seen * shut, at)
    if gone > 0.0:
        frame("grin", root, _seg(gone, 0.0, 0.3), at)
    return out
