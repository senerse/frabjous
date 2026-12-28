"""The Trumpeter Guard: the diamond guard steps onto the tower's balcony and plays a fanfare; a signed parchment hangs from his trumpet.

Units: x left, y up, origin between the feet (the model faces left; in the scene it is mirrored to face right, towards the moon). Parts are never stretched; they only rotate and move.
"""

from __future__ import annotations

import math

from .audio import FANFARE

STYLE = "herald"                          # sound name of the fanfare and value of the hour_scene setting
HOUR_SCENES = (("rabbit", "White Rabbit"), (STYLE, "Trumpeter Guard (on the Balcony)"))
PREVIEW_START = -8.9                      # the preview starts as the cat pricks up its ears
UNIT = 39.0                               # scene pixels per unit
STAND, HIDDEN, GROUND = 1493.0, 1283.0, 425.0      # middle of the dial; when hidden, behind the roof and the clock case
BALCONY_X, BALCONY_UNIT = 1489.0, 48.0
BALCONY_BOX = (-1.60, -1.85, 2.10, 1.50)  # left, bottom, right, top (ground = 0)
STONE = (1.14, 1.38, 1.46)               # matches the colour measured from the tower wall
STONE_DAY = (0.42, 0.36, 0.19)           # daytime brightening per channel
TEX_UNIT = 112                            # texture pixels per unit

# Part boxes (left, bottom, right, top); the texture holds them left to right in this order (scripts/build_herald.py)
BOXES = {
    "torso": (-1.10, 1.05, 1.35, 3.50),
    "head": (-0.90, 3.10, 0.80, 4.95),
    "head_blow": (-0.90, 3.10, 0.80, 4.95),
    "thigh": (-0.30, 0.55, 0.30, 1.60),
    "shin": (-0.65, -0.10, 0.35, 0.95),
    "upper": (-0.25, -0.90, 0.25, 0.25),
    "fore": (-0.25, -0.95, 0.25, 0.20),
    "trumpet": (-3.60, -0.50, 0.15, 0.50),
}
HIP, KNEE, NECK = (0.05, 1.42), (0.05, 0.76), (0.0, 3.30)
SHOULDER = (-0.52, 2.98)
UPPER, FORE = 0.62, 0.62
MOUTH = (-0.42, 3.575)
GRIP = 0.62                               # from the mouthpiece to the grip
SCROLL = (0.98, 3.02)                     # ends of the parchment along the trumpet
SCROLL_H = 1.62
STRIPS = 28

ATLAS_W = sum(round((b[2] - b[0]) * TEX_UNIT) for b in BOXES.values())
ATLAS_H = max(round((b[3] - b[1]) * TEX_UNIT) for b in BOXES.values())


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _seg(e, a, b):
    return _ease((e - a) / (b - a))


def _turn(p, pivot, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    x, y = p[0] - pivot[0], p[1] - pivot[1]
    return pivot[0] + c * x - s * y, pivot[1] + s * x + c * y


def blowing(e):
    """0-1: loudness of the note being blown at that moment."""
    return max((min(1.0, (e - at) / 0.04) * min(1.0, (at + dur - e) / 0.08 + 0.15) * amp
                for at, _f, dur, amp in FANFARE if at <= e < at + dur), default=0.0)


def pose(e):
    """Pose at second e relative to the hour; None when he is off stage."""
    if not -6.4 < e < 11.8:
        return None
    out = _seg(e, -6.2, -3.5) * (1.0 - _seg(e, 9.2, 11.8))
    raised = _seg(e, -3.6, -2.2) * (1.0 - _seg(e, 7.7, 9.0))
    opened = _seg(e, -2.3, -1.1) * (1.0 - _seg(e, 6.4, 7.6))
    breath = _seg(e, -0.9, -0.15) * (1.0 - _seg(e, 0.0, 0.5))
    bow = _seg(e, 4.2, 4.8) * (1.0 - _seg(e, 5.1, 5.9))
    blow = blowing(e)
    x = HIDDEN + (STAND - HIDDEN) * out
    walk = _seg(e, -6.2, -5.8) * (1.0 - _seg(e, -4.0, -3.5)) + _seg(e, 9.2, 9.6) * (1.0 - _seg(e, 11.4, 11.8))
    return {
        "x": x, "walk": walk, "phase": (STAND - x) / UNIT / 1.35 * 2.0 * math.pi,
        "raised": raised, "opened": opened, "blow": blow,
        "torso": -2.4 * breath + 5.0 * bow + 0.5 * math.sin(e * 1.3) * (1.0 - walk) + 0.6 * blow,
        "head": -2.0 * breath + 4.0 * bow - 1.2 * blow,
        "sway": 5.0 * math.exp(-1.3 * max(0.0, e + 1.1)) * math.sin(4.2 * (e + 1.1)) if e > -1.1 else 0.0,
        "time": e,
    }


def gaze_target(e):
    """The point the guards watch, and how attentively."""
    p = pose(e)
    if p is None:
        return (0.0, 0.0), 0.0
    return (max(p["x"], 1446.0), GROUND - 3.7 * UNIT), _seg(e, -5.7, -5.0) * (1.0 - _seg(e, 10.2, 11.0))


def _leg(p, side):
    """(hip°, knee°, height of the foot above the ground)"""
    a = p["phase"] + (math.pi if side else 0.0)
    hip = 21.0 * math.sin(a) * p["walk"]
    knee = -34.0 * max(0.0, math.cos(a)) * p["walk"]
    k = _turn(KNEE, HIP, hip)
    foot = _turn(_turn((HIP[0], 0.0), KNEE, knee), HIP, hip)
    return hip, knee, k, foot[1]


def balcony_rect():
    """(left, top, width, height) in scene pixels"""
    x0, y0, x1, y1 = BALCONY_BOX
    k = BALCONY_UNIT
    return BALCONY_X - x1 * k, GROUND - y1 * k, (x1 - x0) * k, (y1 - y0) * k


def draw_list(p, length=1.0):
    """[(part, four corners (scene px), (u0, v0, u1, v1), brightness, opacity)]; length: of the parchment, 1 for the usual one"""
    legs = [_leg(p, 1), _leg(p, 0)]
    drop = min(legs[0][3], legs[1][3])                      # the standing foot is always on the ground

    def scene(q):
        return p["x"] - q[0] * UNIT, GROUND - (q[1] - drop) * UNIT

    offsets, left = {}, 0
    for name, b in BOXES.items():
        offsets[name] = left
        left += round((b[2] - b[0]) * TEX_UNIT)
    out = []

    def part(name, move, shade=1.0, alpha=1.0):
        x0, y0, x1, y1 = BOXES[name]
        w, h = round((x1 - x0) * TEX_UNIT), round((y1 - y0) * TEX_UNIT)
        uv = (offsets[name] / ATLAS_W, 0.0, (offsets[name] + w) / ATLAS_W, h / ATLAS_H)
        out.append((name, [scene(move(c)) for c in ((x0, y1), (x1, y1), (x0, y0), (x1, y0))], uv, shade, alpha))

    for (hip, knee, _k, _f), dx, shade in ((legs[0], 0.24, 0.62), (legs[1], -0.16, 1.0)):
        part("shin", lambda q: (lambda r: (r[0] + dx, r[1]))(_turn(_turn(q, KNEE, knee), HIP, hip)), shade)
        part("thigh", lambda q: (lambda r: (r[0] + dx, r[1]))(_turn(q, HIP, hip)), shade)

    def body(q):
        return _turn(q, HIP, p["torso"])

    def head(q):
        return body(_turn(q, NECK, p["head"]))

    part("torso", body)
    part("head", head)
    if p["blow"] > 0.01:
        part("head_blow", head, 1.0, min(1.0, p["blow"] * 1.3))

    # Trumpet: bell down while carried, at the lips while playing
    r = p["raised"]
    angle = -80.0 + (7.0 + 80.0 - p["torso"] * 0.6) * r + 0.8 * p["blow"]
    mouth = head(MOUTH)
    d = (-math.cos(math.radians(angle)), math.sin(math.radians(angle)))
    carry = body((-1.00, 2.86))
    play = (mouth[0] + GRIP * d[0], mouth[1] + GRIP * d[1])
    grip = (carry[0] + (play[0] - carry[0]) * r - 0.22 * math.sin(math.pi * r), carry[1] + (play[1] - carry[1]) * r)
    origin = (grip[0] - GRIP * d[0], grip[1] - GRIP * d[1])
    part("trumpet", lambda q: (lambda t: (origin[0] + t[0], origin[1] + t[1]))(_turn(q, (0.0, 0.0), -angle)))

    # Parchment: unrolls down from the top rod; the cloth hangs straight and ripples slightly
    k = p["opened"]
    t = p["time"]
    swing = math.sin(math.radians(p["sway"] + 1.2 * math.sin(t * 1.1)))
    span = SCROLL[1] - SCROLL[0]
    height = SCROLL_H * (0.10 + (length - 0.10) * k)
    roll = 0.12 / length                                    # share of the texture

    def tube(s):
        v = SCROLL[0] + span * s
        return origin[0] + d[0] * v + d[1] * -0.10 * (1 - r), origin[1] + d[1] * v - 0.06

    for i in range(STRIPS):
        a, b = i / STRIPS, (i + 1) / STRIPS
        corners = []
        for s in (b, a):                                    # the tip of the trumpet comes first
            top = tube(s)
            wave = 0.022 * k * math.sin(5.2 * s + 2.1 * t)
            # While closed the roll lies parallel to the trumpet; it drops as it unrolls
            corners.append((top, (top[0] + swing * height + wave * 0.6, top[1] - height + wave)))
        light = 1.0 + 0.08 * k * math.cos(5.2 * (a + b) / 2 + 2.1 * t)
        quad = [scene(corners[0][0]), scene(corners[1][0]), scene(corners[0][1]), scene(corners[1][1])]
        # Texture: the top 88% is parchment, the bottom 12% is the roll (less of a longer one)
        if k > 0.02:
            body_h = 1.0 - roll / (roll + (1.0 - roll) * k)
            mids = [tuple(quad[j][n] + (quad[j + 2][n] - quad[j][n]) * body_h for n in (0, 1)) for j in (0, 1)]
            out.append(("scroll", [quad[0], quad[1], *mids], (b, 0.0, a, (1.0 - roll) * k), light, 1.0))
            quad = [*mids, quad[2], quad[3]]
        out.append(("scroll", quad, (b, 1.0 - roll, a, 1.0), light, 1.0))

    # Arm: two joints, from the shoulder to the grip
    sh = body(SHOULDER)
    dx, dy = grip[0] - sh[0], grip[1] - sh[1]
    dist = min(math.hypot(dx, dy), UPPER + FORE - 1e-3)
    base = math.atan2(dy, dx)
    bend = math.acos(max(-1.0, min(1.0, (UPPER ** 2 + dist ** 2 - FORE ** 2) / (2 * UPPER * dist))))
    up = base + bend
    elbow = (sh[0] + UPPER * math.cos(up), sh[1] + UPPER * math.sin(up))
    low = math.atan2(grip[1] - elbow[1], grip[0] - elbow[0])
    for name, at, ang in (("upper", sh, up), ("fore", elbow, low)):
        part(name, lambda q: (lambda v: (at[0] + v[0], at[1] + v[1]))(_turn(q, (0.0, 0.0), math.degrees(ang) + 90.0)))
    return out
