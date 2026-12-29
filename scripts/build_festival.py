"""Makes the holiday theme decorations: assets/festival.png (decorations), festival_glow.png (glows) and festival.json.

Everything is drawn by code; no outside images are used. Placement is in src/frabjous/festival.py. Requires: numpy, opencv.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import json
from pathlib import Path
import sys

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts")]
from build_snow_hatter import F, capsule, ellipsoid, length, noise, smin  # noqa: E402

cv2.setNumThreads(1)                     # before the processes fork: open threads would deadlock the child processes
SS = 2
GOLD, RED, CREAM, WOOD = (0.86, 0.54, 0.15), (0.62, 0.03, 0.04), (0.90, 0.80, 0.62), (0.17, 0.10, 0.055)
PALETTE = {"red": (0.72, 0.035, 0.045), "white": (0.88, 0.87, 0.84), "blue": (0.045, 0.12, 0.52), "sky": (0.16, 0.46, 0.80),
           "green": (0.04, 0.36, 0.12), "gold": (0.90, 0.60, 0.07), "orange": (0.88, 0.28, 0.03), "black": (0.03, 0.03, 0.035),
           "pink": (0.85, 0.25, 0.42), "violet": (0.32, 0.12, 0.55)}


def turn(p, deg, axis="z", c=(0, 0, 0)):
    a, b = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    q = p - F(c)
    x, y, z = q[..., 0], q[..., 1], q[..., 2]
    if axis == "z":
        return np.stack([a * x + b * y, -b * x + a * y, z], -1)
    return np.stack([a * x + b * z, y, -b * x + a * z], -1)


def cyl(q, r, half, y=0.0):
    return np.maximum(np.hypot(q[..., 0], q[..., 2]) - r, np.abs(q[..., 1] - y) - half)


def torus(q, r, t, y=0.0):
    return np.hypot(np.hypot(q[..., 0], q[..., 2]) - r, q[..., 1] - y) - t


def poly_mask(polys, span=1.2, n=512):
    """Soft-edged mask of shapes whose corners are given in unit space (x right, y up, ±span)."""
    m = np.zeros((n, n), np.uint8)
    for p in polys:
        cv2.fillPoly(m, [np.int32([((x + span) / 2 / span * n * 16, (span - y) / 2 / span * n * 16) for x, y in p])], 255, cv2.LINE_AA, 4)
    return cv2.GaussianBlur(m, (0, 0), 1.5).astype(F) / 255


def look(mask, x, y, span=1.2):
    n = mask.shape[0]
    i = np.clip(((span - y) / 2 / span * n).astype(int), 0, n - 1)
    j = np.clip(((x + span) / 2 / span * n).astype(int), 0, n - 1)
    return mask[i, j]


# --- Halloween ------------------------------------------------------------------------------------------------
def _mouth(top, bottom, teeth, half=0.62, bend=0.30):
    """Jagged grin: a crescent with teeth on its top and bottom edges."""
    xs = np.linspace(-half, half, teeth * 2 + 1)
    up = [(x, top + bend * x * x / half ** 2 - (0.11 if i % 4 == 2 else 0.0)) for i, x in enumerate(xs)]
    low = [(x, bottom + (bend + top - bottom) * x * x / half ** 2 + (0.11 if i % 4 == 0 and 0 < i < len(xs) - 1 else 0.0)) for i, x in enumerate(xs)]
    return up + low[::-1]


FACES = (
    [[(-.58, .30), (-.20, .22), (-.36, .56)], [(.58, .30), (.20, .22), (.36, .56)], [(-.08, .02), (.08, .02), (0, .18)], _mouth(-.18, -.46, 6)],
    [[(-.62, .56), (-.18, .26), (-.24, .18), (-.56, .24)], [(.62, .56), (.18, .26), (.24, .18), (.56, .24)], _mouth(-.06, -.44, 8, .70, .34)],
    [[(-.38 + .17 * np.cos(a), .32 + .21 * np.sin(a)) for a in np.linspace(0, 6.28, 24)], [(.38 + .17 * np.cos(a), .32 + .21 * np.sin(a)) for a in np.linspace(0, 6.28, 24)],
     [(.24 * np.cos(a), -.26 + .19 * np.sin(a)) for a in np.linspace(0, 6.28, 28)]],
)


def pumpkin(face, squash=0.80):
    mask = poly_mask(FACES[face])

    def model(p, c=(0, 0.0, 0), r=1.0):
        q = (p - F(c)) / r
        q = q - F((0, squash * 0.95, 0))
        a = np.arctan2(q[..., 0], q[..., 2])
        rib = np.abs(np.sin(a * 5 + 0.3)) ** 0.55
        flat = np.hypot(q[..., 0], q[..., 2])
        v = q / F((1, squash, 1))
        rad = (0.86 + 0.13 * rib * np.clip(flat * 1.6, 0, 1)) - 0.20 * np.exp(-(flat / 0.30) ** 2) * (q[..., 1] > 0)
        body = (length(v) - rad) * 0.62 * r
        stem = capsule(q, (0, squash * .72, 0), (0.05, squash * 1.02, 0), 0.13, 0.085)
        stem = smin(stem, capsule(q, (0.05, squash * 1.02, 0), (0.24, squash * 1.22, 0.04), 0.085, 0.075), 0.05) * r
        return [(body, (0.86, 0.255, 0.022), 0.22), (stem, (0.20, 0.23, 0.07), 0.05)]

    def paint(q, n, m, col, c=(0, 0.0, 0), r=1.0, base=0):
        v = (q - F(c)) / r - F((0, squash * 0.95, 0))
        on = (m == base) & (v[:, 2] > 0.05)
        cut = np.where(on, look(mask, v[:, 0], v[:, 1] / squash * 0.95), 0)
        rim = np.where(on, np.clip(look(mask, v[:, 0] - 0.030, v[:, 1] / squash * 0.95 + 0.035) - cut, 0, 1), 0)
        col = col * (0.80 + 0.35 * noise(q * 5 / r))[:, None]
        col = col * (1 - cut[:, None]) + F((0.055, 0.020, 0.008)) * cut[:, None]
        col = col + rim[:, None] * F((0.55, 0.26, 0.05))
        heat = np.clip(1.10 - 0.75 * np.hypot(v[:, 0], v[:, 1] + 0.25), 0.35, 1)[:, None]
        # The candle inside shines through the eyes, the mouth and the thin shell
        glow = cut[:, None] * F((1.5, 0.80, 0.17)) * heat + (on * 0.035)[:, None] * F((1.0, 0.30, 0.03)) * heat
        return col, glow
    return model, paint


def pumpkin_sprite(face, squash=0.80):
    model, paint = pumpkin(face, squash)
    return dict(model=model, paint=paint, box=(-1.12, -0.10, 1.12, 2.05), tex=75, halo=10)


def pumpkin_man():
    """Pumpkin-headed scarecrow: pointed hat, torn coat, a lantern in its hand."""
    head, face = pumpkin(1, 0.86)
    at, r = (0.0, 2.62, 0.10), 0.56

    def model(p):
        q = turn(p, 6, "z", (0, 0, 0))
        flat = np.hypot(q[..., 0] / 1.0, q[..., 2] / 0.72)
        a = np.arctan2(q[..., 0], q[..., 2])
        hem = 0.13 * np.abs(np.sin(a * 6)) + 0.05 * np.sin(a * 17)
        coat = np.maximum(flat - (0.30 + 0.17 * np.clip((2.6 - q[..., 1]) / 1.9, 0, 1) + 0.020 * np.sin(a * 9) * np.clip(2.2 - q[..., 1], 0, 1)), np.abs(q[..., 1] - 1.65) - 0.95)
        coat = np.maximum(coat, 0.70 + hem - q[..., 1]) * 0.75
        arm_l = smin(capsule(p, (-0.30, 2.42, 0), (-0.72, 1.98, 0.10), 0.17, 0.15), capsule(p, (-0.72, 1.98, 0.10), (-0.98, 2.36, 0.20), 0.14, 0.17), 0.04)
        arm_r = smin(capsule(p, (0.30, 2.42, 0), (0.70, 1.96, 0.10), 0.17, 0.15), capsule(p, (0.70, 1.96, 0.10), (0.98, 1.78, 0.25), 0.14, 0.17), 0.04)
        coat = np.minimum(coat, np.minimum(arm_l, arm_r))
        legs = np.minimum(capsule(p, (-0.18, 0.95, 0), (-0.21, 0.14, 0.02), 0.13, 0.10), capsule(p, (0.18, 0.95, 0), (0.22, 0.14, 0.02), 0.13, 0.10))
        boots = np.minimum(smin(ellipsoid(p, (-0.24, 0.10, 0.10), (0.15, 0.10, 0.22)), capsule(p, (-0.3, .1, .2), (-.44, .16, .28), .07, .03), .05),
                           smin(ellipsoid(p, (0.25, 0.10, 0.10), (0.15, 0.10, 0.22)), capsule(p, (0.3, .1, .2), (.46, .16, .28), .07, .03), .05))
        straw = np.full(p.shape[:-1], 9.0, F)
        for hx, hy, hz, da in ((-0.98, 2.38, 0.20, 90), (0.99, 1.76, 0.25, -70)):
            for i in range(5):
                t = np.radians(da + (i - 2) * 24)
                straw = np.minimum(straw, capsule(p, (hx, hy, hz), (hx + .24 * np.cos(t), hy + .24 * np.sin(t), hz + .04 * (i % 2)), .030, .014))
        for i in range(9):
            t = np.radians(200 + i * 17.5)
            straw = np.minimum(straw, capsule(p, (0.18 * np.cos(t), 2.62, .12), (0.40 * np.cos(t), 2.52 + .13 * np.sin(t), .30), .030, .012))
        h = turn(p, -9, "z", (0.0, 3.42, 0.06))
        fold = 0.03 * np.sin(h[..., 1] * 11)
        cone = np.maximum(np.hypot(h[..., 0] + 0.10 * np.clip(h[..., 1], 0, 2) ** 2, h[..., 2]) - (0.40 + fold) * np.clip(1 - h[..., 1] / 1.06, 0, 1) - 0.015, np.abs(h[..., 1] - 0.50) - 0.50) * 0.72
        brim = np.maximum(np.hypot(h[..., 0], h[..., 2]) - 0.78, np.abs(h[..., 1] - 0.02 - 0.05 * np.sin(h[..., 0] * 5)) - 0.022) * 0.8
        band = np.maximum(np.abs(np.hypot(h[..., 0], h[..., 2]) - 0.375) - 0.035, np.abs(h[..., 1] - 0.10) - 0.055) * 0.8
        buckle = np.maximum(np.maximum(np.abs(h[..., 0]) - 0.085, np.abs(h[..., 1] - 0.10) - 0.080), np.abs(h[..., 2] - 0.40) - 0.03)
        buttons = np.minimum(np.minimum(ellipsoid(p, (0.02, 2.12, 0.27), (.05, .05, .05)), ellipsoid(p, (0.02, 1.82, 0.30), (.05, .05, .05))), ellipsoid(p, (0.02, 1.52, 0.33), (.05, .05, .05)))
        patch = np.maximum(coat - 0.012, np.maximum(np.abs(q[..., 0] + 0.22) - 0.12, np.abs(q[..., 1] - 1.30) - 0.13))
        lan = p - F((1.05, 1.18, 0.36))
        frame = np.minimum(np.minimum(cyl(lan, .16, .025, -.19), cyl(lan, .16, .025, .17)), np.maximum(np.hypot(lan[..., 0], lan[..., 2]) - .13 * np.clip((.36 - lan[..., 1]) / .2, 0, 1), np.abs(lan[..., 1] - .27) - .08) * .7)
        for i in range(4):
            t = np.radians(45 + 90 * i)
            frame = np.minimum(frame, capsule(lan, (.14 * np.cos(t), -.19, .14 * np.sin(t)), (.14 * np.cos(t), .17, .14 * np.sin(t)), .014, .014))
        frame = np.minimum(frame, capsule(lan, (0, .33, 0), (-.05, .60, -.08), .012, .012))
        pane = cyl(lan, .115, .17, -.01)
        return head(p, at, r) + [(coat, (0.115, 0.075, 0.150), 0.05), (legs, (0.10, 0.085, 0.075), 0.03), (boots, (0.045, 0.032, 0.030), 0.35), (straw, (0.72, 0.50, 0.17), 0.05),
                                 (np.minimum(cone, brim), (0.050, 0.038, 0.070), 0.06), (band, (0.42, 0.13, 0.02), 0.15), (np.minimum(buckle, buttons), GOLD, 0.8),
                                 (patch, (0.36, 0.12, 0.05), 0.03), (frame, (0.10, 0.08, 0.07), 0.5), (pane, (0.55, 0.33, 0.12), 0.4)]

    def paint(q, n, m, col):
        col, glow = face(q, n, m, col, at, r, 0)
        col = np.where((m > 1)[:, None], col / (0.80 + 0.35 * noise(q * 5 / r))[:, None] * (0.72 + 0.5 * noise(q * F((22, 9, 22))))[:, None], col)
        lamp = np.clip(1.15 - 2.6 * np.abs(q[:, 1] - 1.14), 0.3, 1)
        return col, glow + ((m == 11) * lamp)[:, None] * F((1.0, 0.55, 0.16))
    return dict(model=model, paint=paint, box=(-1.40, -0.05, 1.45, 4.60), tex=78, halo=9)


# --- Lights and lanterns --------------------------------------------------------------------------------------
def fanous():
    """Festive lantern: six-sided brass frame with coloured glass. Its anchor is the hanging ring."""
    def hexa(q, r):
        a = np.arctan2(q[..., 0], q[..., 2])
        a = (a + np.pi / 6) % (np.pi / 3) - np.pi / 6
        return np.hypot(q[..., 0], q[..., 2]) * np.cos(a) - r

    def model(p):
        q = turn(p, 14, "y")
        y = q[..., 1]
        glass = np.maximum(hexa(q, 0.34 + 0.10 * np.clip((y + 1.35) / 0.8, 0, 1)), np.abs(y + 0.95) - 0.40)
        dome = np.maximum(hexa(q, 0.50 * np.sqrt(np.clip(1 - ((y + 0.52) / 0.36) ** 2, 0, 1)) + .01), np.abs(y + 0.34) - 0.19) * 0.6
        rims = np.minimum(np.maximum(hexa(q, 0.51), np.abs(y + 0.53) - 0.045), np.maximum(hexa(q, 0.41), np.abs(y + 1.37) - 0.05))
        foot = np.maximum(hexa(q, 0.30 - 0.9 * np.clip(-y - 1.42, 0, .2)), np.abs(y + 1.50) - 0.09)
        bars = np.full(y.shape, 9.0, F)
        for i in range(6):
            t = np.radians(60 * i + 30)
            c, s = np.sin(t), np.cos(t)
            bars = np.minimum(bars, capsule(q, (0.40 * c, -1.36, 0.40 * s), (0.51 * c, -0.54, 0.51 * s), 0.026, 0.026))
        ring = np.hypot(np.hypot(p[..., 0], p[..., 1] + 0.05) - 0.06, p[..., 2]) - 0.018
        top = np.minimum(capsule(p, (0, -.20, 0), (0, -.10, 0), .035, .02), ring)
        return [(glass, (0.10, 0.36, 0.40), 0.6), (np.minimum(np.minimum(np.minimum(dome, rims), np.minimum(foot, bars)), top), GOLD, 0.9)]

    def paint(q, n, m, col):
        v = turn(q, 14, "y")
        a = np.degrees(np.arctan2(v[:, 0], v[:, 2])) + 30
        side = (a // 60).astype(int) % 3
        tint = F([(0.10, 0.55, 0.55), (0.90, 0.42, 0.08), (0.62, 0.07, 0.12)])[side]
        u, w = (a % 60) / 60 - 0.5, v[:, 1] + 0.95
        star = np.abs(np.cos(3 * np.arctan2(w, u * 0.55))) * 0.10 + 0.13 - np.hypot(u * 0.55, w)
        star = np.clip(star / 0.02, 0, 1)[:, None]
        tint = tint * (1 - star) + F((1.0, 0.80, 0.42)) * star
        on = (m == 0)[:, None]
        heat = np.clip(1.25 - 1.5 * np.hypot(q[:, 0], w), 0.35, 1.1)[:, None]
        return np.where(on, tint * 0.55, col), on * (tint * 0.9 + 0.07) * heat
    return dict(model=model, paint=paint, box=(-0.62, -1.66, 0.62, 0.06), tex=80, halo=10)


def red_lantern():
    def model(p):
        q = p + F((0, 0.80, 0))
        a = np.arctan2(q[..., 0], q[..., 2])
        body = (length(q / F((0.62, 0.46, 0.62))) - 1 + 0.030 * np.abs(np.sin(a * 8))) * 0.42
        caps = np.minimum(cyl(q, .25, .05, .45), cyl(q, .25, .05, -.45))
        cord = np.minimum(capsule(p, (0, 0, 0), (0, -.32, 0), .018, .018), capsule(p, (0, -1.28, 0), (0, -1.42, 0), .02, .02))
        knot = ellipsoid(p, (0, -1.45, 0), (.06, .06, .06))
        tassel = np.maximum(np.hypot(p[..., 0], p[..., 2]) - .055 - .03 * np.clip(-1.5 - p[..., 1], 0, 1) - .008 * np.sin(np.arctan2(p[..., 0], p[..., 2]) * 9), np.abs(p[..., 1] + 1.72) - .24) * .8
        return [(body, (0.70, 0.025, 0.020), 0.25), (np.minimum(caps, knot), GOLD, 0.8), (np.minimum(cord, tassel), (0.75, 0.10, 0.04), 0.1)]

    def paint(q, n, m, col):
        on = (m == 0)[:, None]
        heat = np.clip(1.15 - 1.3 * np.hypot(q[:, 0] * .9, (q[:, 1] + .85) * 1.4), 0.10, 1)[:, None]
        return col, on * (F((0.55, 0.045, 0.012)) * heat + F((0.80, 0.46, 0.13)) * np.clip(heat - 0.50, 0, 1) * 1.3)
    return dict(model=model, paint=paint, box=(-0.70, -2.0, 0.70, 0.04), tex=80, halo=10)


def crescent():
    """Illuminated crescent and star; its anchor is the hanging point."""
    def model(p):
        q = turn(p + F((0, .62, 0)), -28)
        ring = np.hypot(q[..., 0], q[..., 1]) - 0.42
        cut = 0.355 - np.hypot(q[..., 0] - 0.17, q[..., 1])
        moon = np.maximum(np.maximum(ring, cut), np.abs(q[..., 2]) - 0.05) - 0.012
        s = p + F((-.16, .56, 0))
        a = (np.arctan2(s[..., 0], s[..., 1]) + np.pi / 5) % (2 * np.pi / 5) - np.pi / 5
        r = np.hypot(s[..., 0], s[..., 1])
        star = np.maximum((r * np.cos(a) + 1.38 * r * np.sin(np.abs(a)) - .150) * .58, np.abs(s[..., 2]) - .04)
        wire = capsule(p, (0, 0, 0), (0, -.24, 0), .012, .012)
        return [(np.minimum(moon, star), (0.92, 0.66, 0.24), 0.5), (wire, (0.05, 0.05, 0.06), 0.1)]

    def paint(q, n, m, col):
        return col, (m == 0)[:, None] * F((0.95, 0.62, 0.22)) * 0.85
    return dict(model=model, paint=paint, box=(-0.52, -1.12, 0.52, 0.03), tex=70, halo=8)


def diya():
    """Clay oil lamp and its flame."""
    def model(p):
        q = p - F((0, .30, 0))
        spout = np.clip(q[..., 0] / .5, 0, 1) * .16
        v = q / F((0.52, 0.30, 0.44))
        bowl = np.maximum((length(v) - 1 - spout) * .28, q[..., 1] - .03)
        bowl = np.maximum(bowl, -(length((q - F((0, .10, 0))) / F((0.44, 0.24, 0.36))) - 1 - spout) * .22)
        oil = np.maximum((length(v) - .86) * .28, np.abs(q[..., 1] + .06) - .012)
        dots = np.full(q.shape[:-1], 9.0, F)
        for i in range(12):
            t = 2 * np.pi * i / 12
            dots = np.minimum(dots, ellipsoid(q, (.49 * np.cos(t), -.06, .42 * np.sin(t)), (.035, .035, .035)))
        flame = smin(ellipsoid(p, (.44, .48, .05), (.075, .11, .06)), capsule(p, (.44, .52, .05), (.45, .78, .05), .055, .004), .05)
        return [(bowl, (0.46, 0.15, 0.06), 0.12), (oil, (0.40, 0.22, 0.05), 0.9), (dots, GOLD, 0.7), (flame, (1.0, 0.62, 0.20), 0)]

    def paint(q, n, m, col):
        near = np.exp(-np.hypot(q[:, 0] - .44, q[:, 1] - .45) * 3.0)[:, None]
        return col, (m == 3)[:, None] * F((1.0, 0.68, 0.26)) + (m < 3)[:, None] * near * F((0.60, 0.26, 0.06))
    return dict(model=model, paint=paint, box=(-0.62, -0.02, 0.72, 0.84), tex=70, halo=12)


# --- Easter ---------------------------------------------------------------------------------------------------
EGGS = (((0.80, 0.27, 0.40), (0.95, 0.86, 0.62), "zig"), ((0.14, 0.44, 0.68), (0.92, 0.92, 0.88), "dot"), ((0.88, 0.60, 0.10), (0.55, 0.08, 0.20), "band"), ((0.30, 0.55, 0.22), (0.96, 0.84, 0.35), "zig"), ((0.42, 0.22, 0.62), (0.94, 0.76, 0.84), "dot"))


def _egg_field(p, c, r, tilt):
    q = turn(p, tilt, "z", c)
    return (length(q / F((1, 1.34, 1)) / (1 - 0.16 * np.clip(q[..., 1:2] / r, -1, 1))) - r) * 0.72


def _egg_paint(q, c, r, tilt, k):
    base, ink, kind = EGGS[k]
    v = turn(q, tilt, "z", c) / r
    a, y = np.arctan2(v[:, 0], v[:, 2]), v[:, 1]
    if kind == "zig":
        z = np.abs(((a * 5 / np.pi) % 1) - .5) * .30
        d = np.minimum(np.abs(np.abs(y) - .28 - z) - .055, np.abs(np.abs(y) - .92) - .035)
    elif kind == "dot":
        row = np.round(y / .42)
        u = (a * 4 / np.pi + .5 * (row % 2)) % 1 - .5
        d = np.hypot(u * .75 * np.sqrt(np.clip(1 - (y / 1.34) ** 2, .05, 1)), y - row * .42) - .10
    else:
        d = np.minimum(np.abs(np.abs(y) - .16) - .05, np.where(np.abs(y) > .3, np.abs((y * 3.2) % 1 - .5) - .16, 1))
    w = np.clip(.5 - d / .03, 0, 1)[:, None]
    return F(base) * (1 - w) + F(ink) * w


def egg(k):
    c, r, tilt = (0, 1.20, 0), 0.92, (-9, 7, 12, -6, 4)[k]
    return dict(model=lambda p: [(_egg_field(p, c, r, tilt), (1, 1, 1), 0.45)], paint=lambda q, n, m, col: (_egg_paint(q, c, r, tilt, k), None),
                box=(-1.10, -0.10, 1.10, 2.60), tex=48)


def basket():
    """Painted eggs in a wicker basket."""
    eggs = [((-.62, 1.08, .28), .40, 22, 0), ((.02, 1.16, .42), .42, -6, 1), ((.62, 1.06, .24), .40, -24, 2), ((-.30, 1.40, -.12), .40, 12, 3), ((.36, 1.40, -.14), .40, -14, 4)]

    def model(p):
        y = p[..., 1]
        a = np.arctan2(p[..., 0], p[..., 2])
        flat = np.hypot(p[..., 0], p[..., 2] * 1.25)
        row = np.floor(y / .13)
        weave = .035 * np.sin(a * 16 + np.pi * row) + .030 * np.sqrt(np.clip(1 - ((y / .13) % 1 * 2 - 1) ** 2, 0, 1))
        side = np.maximum(np.abs(flat - .82 - .24 * y - weave) - .05, np.abs(y - .47) - .46) * .55
        rim = np.hypot(flat - 1.08, y - .95) - .075 - .018 * np.sin(a * 30)
        handle = np.maximum(np.hypot(np.hypot(p[..., 0] / 1.06, (y - .95) / 1.28) - 1, p[..., 2]) - .060 - .012 * np.sin(np.arctan2(p[..., 0], y - .95) * 26), .90 - y) * .7
        grass = np.maximum(length((p - F((0, .82, 0))) / F((.98, .26, .78))) - 1 - .10 * np.sin(p[..., 0] * 31) * np.sin(p[..., 2] * 27 + p[..., 0] * 9), -9) * .22
        parts = [(np.minimum(np.minimum(side, rim * .8), handle), (0.50, 0.28, 0.11), 0.12), (grass, (0.16, 0.42, 0.08), 0.05)]
        return parts + [(_egg_field(p, c, r, t), (1, 1, 1), 0.45) for c, r, t, _k in eggs]

    def paint(q, n, m, col):
        for i, (c, r, t, k) in enumerate(eggs):
            col = np.where((m == i + 2)[:, None], _egg_paint(q, c, r, t, k), col)
        return col * np.where(m < 2, .7 + .6 * noise(q * 14), 1)[:, None], None
    return dict(model=model, paint=paint, box=(-1.25, -0.05, 1.25, 2.34), tex=82)


def tulip(color):
    def model(p):
        a = np.arctan2(p[..., 0], p[..., 2])
        q = p - F((0.05, 1.62, 0))
        flat = np.hypot(q[..., 0], q[..., 2])
        cup = np.maximum(length(q / F((.30, .40, .30))) - 1, (q[..., 1] - .16 - .16 * np.abs(np.cos(a * 1.5)))) * .28 + .010 * np.abs(np.cos(a * 1.5)) * (flat > .1)
        stem = capsule(p, (0, 0, 0), (.05, 1.3, 0), .045, .04)
        leaf = np.minimum(ellipsoid(turn(p, -17, "z", (-.13, .52, .05)), (0, 0, 0), (.10, .56, .05)), ellipsoid(turn(p, 20, "z", (.18, .44, .04)), (0, 0, 0), (.09, .48, .05)))
        return [(cup, color, 0.2), (np.minimum(stem, leaf), (0.10, 0.33, 0.07), 0.12)]
    return dict(model=model, paint=lambda q, n, m, col: (col * (.75 + .5 * noise(q * F((16, 3, 16))))[:, None], None), box=(-.52, -.02, .56, 2.05), tex=48)


# --- Sugar Feast ----------------------------------------------------------------------------------------------
def _spiral(x, y, colors, arms=2.0, tight=5.0):
    r, a = np.hypot(x, y), np.arctan2(y, x)
    k = (a * arms / (2 * np.pi) + r * tight) % 1 * len(colors)
    i = np.floor(k).astype(int) % len(colors)
    f = np.clip((k % 1) / .10, 0, 1)[:, None]
    c = F(colors)
    return c[i - 1] * (1 - f) + c[i] * f


def lollipop(colors, tight):
    def model(p):
        q = turn(p, 16, "y", (0, 3.0, 0))
        disc = length(np.stack([np.maximum(np.hypot(q[..., 0], q[..., 1]) - .72, 0), q[..., 2]], -1)) - .17
        stick = capsule(p, (0, 0, 0), (0, 2.6, -.02), .055, .055)
        b = p - F((0, 2.08, .08))
        m = np.stack([np.abs(b[..., 0]), b[..., 1], b[..., 2]], -1)
        bow = np.minimum(np.maximum(ellipsoid(m, (.24, .04, 0), (.23, .15, .08)), -ellipsoid(m, (.28, .04, .08), (.11, .07, .08))), ellipsoid(m, (0, 0, .04), (.085, .085, .075)))
        bow = np.minimum(bow, capsule(m, (.03, -.05, 0), (.17, -.44, 0), .035, .055))
        return [(disc, (1, 1, 1), 0.75), (stick, (0.88, 0.84, 0.76), 0.3), (bow, colors[0], 0.3)]

    def paint(q, n, m, col):
        v = turn(q, 16, "y", (0, 3.0, 0))
        return np.where((m == 0)[:, None], _spiral(v[:, 0], v[:, 1], colors, len(colors) / 2, tight), col), None
    return dict(model=model, paint=paint, box=(-.98, -.02, .98, 3.96), tex=56)


WRAPS = ((0.72, 0.05, 0.10), (0.88, 0.58, 0.08), (0.08, 0.38, 0.55), (0.30, 0.50, 0.12), (0.50, 0.12, 0.45))


def _candy(p, c, deg, r=.22):
    q = turn(p, deg, "z", c) / r
    m = np.stack([np.abs(q[..., 0]), q[..., 1], q[..., 2]], -1)
    a = np.arctan2(m[..., 1], m[..., 2])
    body = ellipsoid(m, (0, 0, 0), (1.05, .82, .82))
    ends = np.maximum(np.hypot(m[..., 1], m[..., 2] * 1.6) - .14 - .72 * np.clip(m[..., 0] - 1.0, 0, 1) - .07 * np.sin(a * 8), np.abs(m[..., 0] - 1.32) - .36) * .55
    return np.minimum(body, ends) * r


def candy(k):
    return dict(model=lambda p: [(_candy(p, (0, .82, 0), 12, 1.0), WRAPS[k], .9)],
                paint=lambda q, n, m, col: (col + (F((.92, .88, .80)) - col) * np.clip((np.sin(turn(q, 12, "z", (0, .82, 0))[:, 0] * 9 + 3 * q[:, 1]) - .35) * 5, 0, 1)[:, None] * .85, None),
                box=(-1.85, -.05, 1.85, 1.95), tex=38)


def candy_bowl():
    """Silver footed sweet bowl with wrapped holiday sweets."""
    rng = np.random.default_rng(5)
    spots = [((x + rng.uniform(-.05, .05), y, z), rng.uniform(-60, 60), i % 5) for i, (x, y, z) in enumerate(
        [(-.72, 1.30, .30), (-.28, 1.34, .52), (.20, 1.33, .55), (.68, 1.31, .32), (-.50, 1.56, .10), (0, 1.60, .28), (.48, 1.56, .12), (-.22, 1.82, .0), (.26, 1.82, .02), (.02, 2.03, .0)])]

    def model(p):
        y, flat = p[..., 1], np.hypot(p[..., 0], p[..., 2])
        a = np.arctan2(p[..., 0], p[..., 2])
        bowl = np.maximum(length((p - F((0, 1.28, 0))) / F((1.12, .72, 1.12))) - 1 + .025 * np.abs(np.sin(a * 9)), y - 1.28) * .55
        rim = np.hypot(flat - 1.12, y - 1.28) - .055 - .02 * np.sin(a * 24)
        foot = np.minimum(np.maximum(flat - .10 - .34 * np.clip((.32 - y) / .32, 0, 1) ** 2 - .10 * np.clip((y - .42) / .2, 0, 1), np.abs(y - .32) - .32) * .7, np.hypot(flat - .13, y - .40) - .05)
        return [(np.minimum(np.minimum(bowl, rim), foot), (0.62, 0.64, 0.70), 1.0)] + [(_candy(p, c, d), WRAPS[k], .9) for c, d, k in spots]
    return dict(model=model, metal=(0,), paint=lambda q, n, m, col: (col, None), box=(-1.25, -.02, 1.25, 2.34), tex=80)


# --- Children's Day, Valentine's Day --------------------------------------------------------------------------
def balloon(color, heart=False):
    def model(p):
        q = p - F((0, 1.35, 0))
        if heart:
            m = np.stack([np.abs(q[..., 0]), q[..., 1], q[..., 2]], -1)
            v = turn(m, -40, "z", (.36, .24, 0))
            body = smin(ellipsoid(v, (0, 0, 0), (.50, .80, .42)), ellipsoid(v, (0, -.12, 0), (.42, .80, .40)), .1)
            body = smin(body, capsule(m, (.0, -.72, 0), (.25, -.1, 0), .10, .30), .12)
        else:
            body = length(q / F((.80, .98, .80)) / (1 + .12 * np.clip(q[..., 1:2], -1, 1))) - 1
            body = body * .74
        low = -.84 if not heart else -.83
        knot = np.maximum(np.hypot(q[..., 0], q[..., 2]) - .04 - .55 * np.clip(low - q[..., 1], 0, .2), np.abs(q[..., 1] - low + .06) - .07) * .7
        return [(np.minimum(body, knot), color, 1.0)]
    # Thin latex: the edges let light through
    return dict(model=model, paint=lambda q, n, m, col: (col * (.85 + .55 * (1 - np.clip(n[:, 2], 0, 1)) ** 2)[:, None], None), box=(-1.02, .20, 1.02, 2.60), tex=60)


def pinwheel_head(colors):
    """Four-bladed pinwheel; its anchor is the hub and it turns rigidly in the scene."""
    def paint2d(x, y):
        rgb, a = np.zeros((*x.shape, 3), F), np.zeros(x.shape, F)
        for i in range(4):
            t = np.pi / 2 * i
            u, v = x * np.cos(t) + y * np.sin(t), -x * np.sin(t) + y * np.cos(t)
            # Blade: a half square curling outwards from the hub
            d = np.maximum(np.maximum(-u, -v + u * .02), u + v * .28 - .92 + .25 * v * v)
            d = np.maximum(d, v - .66 * np.sqrt(np.clip(u, 0, 1) + .02) * 1.0)
            w = np.clip(.5 - d / .02, 0, 1)
            fold = np.clip(v / (.62 * np.sqrt(np.clip(u, 0, 1) + .02)), 0, 1)
            c = F(colors[i % len(colors)]) * (.55 + .75 * fold[..., None]) + .10 * np.exp(-((fold - .8) / .08) ** 2)[..., None]
            rgb, a = rgb * (1 - w[..., None]) + c * w[..., None], np.maximum(a, w)
        r = np.hypot(x, y)
        w = np.clip(.5 - (r - .10) / .02, 0, 1)
        c = F(GOLD) * (1.2 - 5 * np.hypot(x - .03, y - .03))[..., None]
        return rgb * (1 - w[..., None]) + c * w[..., None], np.maximum(a, w)
    return dict(flat=paint2d, box=(-1.05, -1.05, 1.05, 1.05), tex=64)


def kite(colors):
    def paint2d(x, y):
        rgb, a = np.zeros((*x.shape, 3), F), np.zeros(x.shape, F)
        top, side, low = .80, .62, -1.05
        edge = np.where(y > .12, np.abs(x) / side + (y - .12) / (top - .12), np.abs(x) / side + (y - .12) / (low - .12)) - 1
        w = np.clip(.5 - edge / .025, 0, 1)
        quad = (x > 0).astype(int) + 2 * (y > .12)
        c = F(colors)[F([0, 1, 1, 0]).astype(int)[quad] % len(colors)] * (.72 + .30 * (x > 0) + .16 * (y > .12))[..., None]
        c = c * (1 + .10 * np.sin(x * 9 + y * 4))[..., None]
        spar = np.minimum(np.abs(x), np.abs(y - .12)) < .014
        c = np.where(spar[..., None], F(WOOD) * 1.6, c)
        rgb, a = c, w
        return rgb, a
    return dict(flat=paint2d, box=(-.70, -1.12, .70, .88), tex=100)


def tail_bow(color):
    def paint2d(x, y):
        d = np.maximum(np.abs(y) - .10 - .42 * np.abs(x), np.abs(x) - .8)
        w = np.clip(.5 - d / .05, 0, 1)
        return F(color) * (.65 + .6 * np.abs(x))[..., None], w
    return dict(flat=paint2d, box=(-.9, -.5, .9, .5), tex=20)


# --- Flags and pennants ---------------------------------------------------------------------------------------
def turkish_flag(x, y):
    """Official proportions: x 0-1.5 (from the hoist), y 0-1 (from the top). Returns the colour."""
    red, white = F((0.77, 0.012, 0.028)), F((0.93, 0.92, 0.90))
    y = y - .5
    aa = .006
    moon = np.clip(.5 + (.25 - np.hypot(x - .5, y)) / aa, 0, 1) * np.clip(.5 + (np.hypot(x - .5625, y) - .2) / aa, 0, 1)
    sx, sy = x - (.3625 + 1 / 3 + .125), y                  # the star, with one point facing the crescent
    a = np.arctan2(sy, -sx)
    a = np.abs((a + np.pi / 5) % (2 * np.pi / 5) - np.pi / 5)
    r = np.hypot(sx, sy)
    inner = .125 * np.sin(np.pi / 10) / np.sin(7 * np.pi / 10)
    ex, ey = r * np.cos(a) - .125, r * np.sin(a)
    tx, ty = inner * np.cos(np.pi / 5) - .125, inner * np.sin(np.pi / 5)
    star = np.clip(.5 + (ex * ty - ey * tx) / np.hypot(tx, ty) * -1 / aa, 0, 1)
    w = np.maximum(moon, star)[..., None]
    return red * (1 - w) + white * w


def flag_wave(phase):
    """One frame of a flag waving on its pole; its anchor is the top hoist corner."""
    def paint2d(x, y):
        # Ripple of the cloth: grows away from the pole; the light comes from the slope
        g = np.clip(x, 0, 2)
        wave = lambda u: .062 * u * np.sin(5.2 * u - phase) + .009 * u * np.sin(9.1 * u - 2 * phase + 1.0)  # noqa: E731
        u = g * 1.07
        slope = (wave(u + .01) - wave(u - .01)) / .02
        v = -y - wave(u) - .05 * u * u
        w = np.clip(.5 - np.maximum(np.maximum(-x, u - 1.5), np.maximum(-v, v - 1)) / .008, 0, 1)
        lit = .82 + .62 * slope + .05 * np.sin(40 * v) * 0
        c = turkish_flag(u, v) * np.clip(lit, .42, 1.28)[..., None]
        return c, w
    return dict(flat=paint2d, box=(-.02, -1.36, 1.50, .24), tex=130)


def small_flag():
    return dict(flat=lambda x, y: (turkish_flag(x + .75, -y) * (.90 + .16 * np.sin(x * 4))[..., None], np.clip(.5 - np.maximum(np.abs(x) - .75, np.abs(y + .5) - .5) / .02, 0, 1)), box=(-.80, -1.04, .80, .04), tex=34)


def pennant(color):
    def paint2d(x, y):
        d = np.maximum(np.abs(x) - .42 * (1 + y / 1.15), y)
        shade = .84 + .28 * np.sin(x * 5 + .8)
        return F(color) * shade[..., None], np.clip(.5 - d / .03, 0, 1) * (y > -1.2)
    return dict(flat=paint2d, box=(-.48, -1.22, .48, .04), tex=30)


def pole():
    def model(p):
        rod = capsule(p, (0, 0, 0), (0, 4.0, 0), .050, .040)
        return [(rod, (0.42, 0.30, 0.18), .35), (np.minimum(ellipsoid(p, (0, 4.08, 0), (.10, .10, .10)), torus(p, .055, .02, 3.96)), GOLD, .9), (np.maximum(length(p / F((.26, .16, .22))) - 1, -p[..., 1] - .02) * .15, (0.10, 0.09, 0.11), .1)]
    return dict(model=model, paint=lambda q, n, m, col: (col, None), box=(-.30, -.02, .30, 4.22), tex=60)


def stick():
    return dict(model=lambda p: [(capsule(p, (0, 0, 0), (0, 2.0, 0), .040, .034), (0.80, 0.74, 0.62), .2)], paint=lambda q, n, m, col: (col, None), box=(-.08, -.02, .08, 2.05), tex=50)


def bat(i, n=8):
    """Bat: one frame of the wing beat."""
    lift = np.sin(2 * np.pi * i / n)

    def paint2d(x, y):
        m = np.abs(x)
        arm = lift * .42 * np.sin(np.clip(m, 0, 1) * 1.7) + .10 * m
        top = arm + .10 * np.exp(-((m - .45) / .16) ** 2)
        low = arm - .34 * np.clip(1 - m, 0, 1) ** .6 - .06 + .11 * np.abs(np.sin(m * np.pi * 3))
        wing = np.maximum(np.maximum(y - top, low - y), m - (1 - .10 * abs(lift)))
        body = np.hypot(m / .10, (y + .03) / .21) - 1
        head = np.hypot(m / .085, (y - .16) / .085) - 1
        ear = np.maximum(np.abs(m - .055) * 2.2 + (y - .32), .16 - y)
        d = np.minimum(np.minimum(wing, body * .1), np.minimum(head * .08, ear))
        c = F((0.035, 0.024, 0.055)) * (1 + 1.6 * np.clip(y - low, 0, .4))[..., None]
        return c, np.clip(.5 - d / .03, 0, 1)
    return dict(flat=paint2d, box=(-1.05, -.75, 1.05, .75), tex=46)


def hook():
    """Brass ring on the tower that a line is tied to."""
    return dict(model=lambda p: [(np.minimum(ellipsoid(p, (0, .05, 0), (.42, .42, .30)), np.hypot(np.hypot(p[..., 0], p[..., 1] + .30) - .30, p[..., 2]) - .10), GOLD, .9)],
                paint=lambda q, n, m, col: (col, None), box=(-.50, -.75, .50, .52), tex=24)


def finial():
    """Gilt ball on top of a flagpole."""
    return dict(model=lambda p: [(np.minimum(ellipsoid(p, (0, .55, 0), (.55, .55, .55)), cyl(p, .40, .12, -.05)), GOLD, .9)], paint=lambda q, n, m, col: (col, None), box=(-.62, -.22, .62, 1.16), tex=22)


def tuft(color, seed):
    """Grass around the foot of something stuck in the ground."""
    rng = np.random.default_rng(seed)
    blades = [(x, x * 1.25 + rng.uniform(-.28, .28), rng.uniform(.38, .92) * (1.1 - .5 * abs(x)), rng.uniform(.6, 1.35)) for x in np.linspace(-.72, .72, 26) + rng.uniform(-.04, .04, 26)]
    rng.shuffle(blades)

    def paint2d(x, y):
        a = .75 * np.exp(-((x / .80) ** 2 + (y / .11) ** 2) ** 1.5)
        c = np.broadcast_to(F(color) * .30, (*x.shape, 3)) * 1.0
        for root, tip, high, tone in blades:
            u = np.clip((y + .06) / (high + .06), 0, 1)
            d = np.abs(x - root - (tip - root) * u ** 1.7) - .052 * (1 - u) ** .7
            w = np.clip(.5 - d / .03, 0, 1) * ((y > -.06) & (y < high))
            c = c * (1 - w[..., None]) + F(color) * (tone * (.45 + .85 * u))[..., None] * w[..., None]
            a = np.maximum(a, w)
        return c, a
    return dict(flat=paint2d, box=(-1.10, -.20, 1.10, 1.04), tex=40)


def cord(color):
    """Cross-section of a rope, lit from above; festival.py lays it along a curve. It fills a quarter of the height: the clear border keeps thin ropes smooth."""
    def paint2d(x, y):
        v = np.clip(y / .125, -1, 1)
        shade = .30 + .62 * np.sqrt(1 - v * v) + .38 * v
        return F(color) * shade[..., None], np.clip(.5 + (.125 - np.abs(y)) / .035, 0, 1)
    return dict(flat=paint2d, box=(0, -.5, .5, .5), tex=32)


def knot():
    """Turns of rope around the branch or hook that a line is tied to."""
    def model(p):
        d = np.full(p.shape[:-1], 9.0, F)
        for i, y in enumerate((-.34, -.02, .30)):
            q = turn(p - F((0, y, 0)), (-9, 6, -5)[i])
            d = np.minimum(d, np.hypot(np.hypot(q[..., 0], q[..., 2]) - .46, q[..., 1]) - .17)
        return [(np.minimum(d, capsule(p, (.30, -.30, .40), (.42, -1.0, .35), .11, .07)), (0.50, 0.36, 0.20), .05)]
    return dict(model=model, paint=lambda q, n, m, col: (col * (.72 + .30 * np.sin(q[:, 0] * 22 + q[:, 1] * 16))[:, None], None), box=(-.70, -1.12, .70, .60), tex=26)


def shadow():
    return dict(flat=lambda x, y: (np.zeros((*x.shape, 3), F), .62 * np.exp(-((x * x + (y / .20) ** 2) * 1.6) ** 1.3)), box=(-1.5, -.34, 1.5, .34), tex=40)


def bulb(color):
    """A small glass bulb in its socket, and its glow. The wire passes at y = .25."""
    def glass(x, y):
        d = (np.hypot(x / .135, (y + .03) / .175) - 1) * .15
        socket = np.maximum(np.abs(x) - .062, np.abs(y - .20) - .075)
        w, k = np.clip(.5 - d / .03, 0, 1), np.clip(.5 - socket / .03, 0, 1)
        shade = .42 + .42 * np.clip(1 - np.hypot(x + .03, y - .02) / .17, 0, 1)
        shine = np.exp(-((x + .045) ** 2 + (y - .04) ** 2) / (2 * .026 ** 2))
        c = F(color) * shade[..., None] + .75 * shine[..., None]
        return c * (1 - k[..., None]) + F((0.030, 0.045, 0.035)) * k[..., None], np.maximum(w * .92, k)

    def light(x, y):
        d2 = x * x + y * y
        core, halo = np.exp(-d2 / (2 * .085 ** 2)), .40 * np.exp(-d2 / (2 * .27 ** 2)) + .085 * np.exp(-np.sqrt(d2) / .30) * np.clip(1.5 - np.sqrt(d2) * 1.4, 0, 1)
        return core[..., None] * (.25 + .75 * F(color)) + halo[..., None] * F(color)
    return dict(flat=glass, light=light, box=(-1.08, -1.08, 1.08, 1.08), tex=26)


# Mahya text: 5x7 dot letters (the dot of İ is a separate row on top)
GLYPHS = {"İ": ("00100", "00000", "01110", "00100", "00100", "00100", "00100", "01110"), "Y": ("00000", "10001", "10001", "01010", "00100", "00100", "00100", "00100"),
          "B": ("00000", "11110", "10001", "10001", "11110", "10001", "10001", "11110"), "A": ("00000", "01110", "10001", "10001", "11111", "10001", "10001", "10001"),
          "R": ("00000", "11110", "10001", "10001", "11110", "10100", "10010", "10001"), "M": ("00000", "10001", "11011", "10101", "10101", "10001", "10001", "10001"),
          "L": ("00000", "10000", "10000", "10000", "10000", "10000", "10000", "11111"), "C": ("00000", "01111", "10000", "10000", "10000", "10000", "10000", "01111")}


def mahya():
    """Illuminated text hung between minarets. Unit: 100 scene pixels; its anchor is the top centre."""
    dots = []
    for line, (text, top) in enumerate((("İYİ", .08), ("BAYRAMLAR", .52))):
        width = len(text) * 6 - 1
        for c, ch in enumerate(text):
            for r, row in enumerate(GLYPHS[ch]):
                dots += [((c * 6 + i - width / 2 + .5) * .041, -(top + r * .043)) for i, on in enumerate(row) if on == "1"]
    pts = F(dots)

    def light(x, y):
        out = np.zeros(x.shape, F)
        for px, py in pts:
            d2 = (x - px) ** 2 + (y - py) ** 2
            out += np.exp(-d2 / (2 * .0125 ** 2)) + .10 * np.exp(-d2 / (2 * .045 ** 2))
        return out[..., None] * F((1.0, 0.60, 0.17))

    def ropes(x, y):
        d = np.full(x.shape, 9.0, F)
        for yy in (-.06, -.40, -.50, -.86):
            d = np.minimum(d, np.maximum(np.abs(y - yy) - .003, np.abs(x) - 1.12))
        lamp = np.full(x.shape, 9.0, F)
        for px, py in pts:
            lamp = np.minimum(lamp, np.hypot(x - px, y - py) - .0185)
        w = np.clip(.5 - lamp / .006, 0, 1)
        c = F((0.05, 0.045, 0.06)) * (1 - w[..., None]) + F((1.0, 0.50, 0.06)) * w[..., None]
        return c, np.maximum(np.clip(.5 - d / .006, 0, 1) * .75, w)
    return dict(flat=ropes, light=light, box=(-1.2, -.98, 1.2, .06), tex=150)


# --- More for every theme ---------------------------------------------------------------------------------------
def rosette(color):
    """Pleated paper disc; discs of different colours and sizes are laid on top of each other."""
    def paint2d(x, y):
        r, a = np.hypot(x, y), np.arctan2(y, x)
        fold = np.abs(((a * 14 / np.pi) % 1) * 2 - 1)
        shade = (.62 + .48 * fold) * (.72 + .30 * np.clip(r, 0, 1)) * (1 + .12 * y)
        return F(color) * shade[..., None], np.clip(.5 - (r - .95 - .045 * fold) / .025, 0, 1)
    return dict(flat=paint2d, box=(-1.04, -1.04, 1.04, 1.04), tex=40)


def ghost():
    """Little cloth ghost; its anchor is the thread it hangs from."""
    def model(p):
        y, a = p[..., 1], np.arctan2(p[..., 0], p[..., 2])
        u = np.clip((-.50 - y) / .95, 0, 1)
        skirt = np.maximum(np.hypot(p[..., 0], p[..., 2]) - .28 - .20 * u - .055 * u * np.sin(a * 7 + .6), np.maximum(y + .50, -1.42 + .07 * np.sin(a * 7) - y)) * .7
        body = smin(ellipsoid(p, (0, -.48, 0), (.32, .34, .30)), skirt, .08)
        for m in (-1, 1):
            body = smin(body, capsule(p, (m * .24, -.88, .08), (m * .55, -.72, .22), .115, .070), .07)
        return [(body, (0.80, 0.81, 0.86), .08), (capsule(p, (0, 0, 0), (0, -.16, 0), .012, .012), (.5, .5, .5), .1)]

    def paint(q, n, m, col):
        x, y = np.abs(q[:, 0]), q[:, 1]
        eye = np.minimum(np.hypot((x - .115) / .052, (y + .45) / .082), np.hypot(q[:, 0] / .062, (y + .66) / .085))
        ink = (np.clip((1.08 - eye) / .16, 0, 1) * ((m == 0) & (q[:, 2] > 0)))[:, None]
        return col * (1 - ink) + F((.02, .015, .03)) * ink, (m == 0)[:, None] * (1 - ink) * F((.085, .10, .15))
    return dict(model=model, paint=paint, box=(-.68, -1.56, .68, .03), tex=66, halo=6)


def spider():
    """Spider hanging head down on its thread."""
    def model(p):
        body = smin(ellipsoid(p, (0, -.24, 0), (.20, .25, .20)), ellipsoid(p, (0, -.54, .03), (.125, .13, .12)), .04)
        legs = np.full(p.shape[:-1], 9.0, F)
        for m in (-1, 1):
            for i, (kx, ky, fx, fy) in enumerate(((.40, -.18, .52, .16), (.48, -.38, .72, -.12), (.46, -.62, .70, -.86), (.34, -.80, .42, -1.12))):
                hip, knee = (m * .08, -.46 - .05 * i, .03), (m * kx, ky, .16)
                legs = np.minimum(legs, np.minimum(capsule(p, hip, knee, .030, .026), capsule(p, knee, (m * fx, fy, .02), .026, .012)))
        eyes = np.minimum(ellipsoid(p, (-.048, -.60, .13), (.030, .030, .03)), ellipsoid(p, (.048, -.60, .13), (.030, .030, .03)))
        return [(body, (0.060, 0.045, 0.075), .7), (legs, (0.050, 0.040, 0.060), .4), (eyes, (0.85, 0.20, 0.03), .8)]
    return dict(model=model, paint=lambda q, n, m, col: (col, (m == 2)[:, None] * F((1.0, .28, .04))), box=(-.78, -1.18, .78, .22), tex=50, halo=3)


def cobweb():
    """Web between the tower (straight down) and the rope (down to the left)."""
    first, last, n = -90.0, -143.0, 4

    def paint2d(x, y):
        r, a = np.hypot(x, y), (np.degrees(np.arctan2(y, x)) - first) / (last - first)
        k = np.clip(np.round(a * n), 0, n) / n
        d = np.abs(r * np.sin(np.radians((a - k) * (last - first))))
        d = np.where(r < 1.0 - .10 * np.abs(np.sin(k * 9)), d, 9.0)
        hang = 1 - .13 * np.abs(np.sin(np.pi * a * n))
        for ring in (.20, .32, .45, .59, .74, .90):
            d = np.minimum(d, np.where((a > 0) & (a < 1), np.abs(r - ring * hang), 9.0))
        return np.broadcast_to(F((.62, .64, .72)), (*x.shape, 3)) * 1.0, np.clip(1 - d / .011, 0, 1) * .62
    return dict(flat=paint2d, box=(-.86, -1.03, .04, .04), tex=120)


def butterfly(frame, wing, spot):
    """Seen from above; the four frames go from open to nearly closed wings."""
    s = (1.0, .82, .52, .26)[frame]

    def paint2d(x, y):
        m = np.abs(x) / s
        up = np.hypot((m - .46 - .25 * y) / .40, (y - .26) / .34) - 1
        low = np.hypot((m - .34 + .15 * y) / .29, (y + .27) / .28) - 1
        d = np.minimum(up, low)
        rim = np.clip((d + .26) / .10, 0, 1)[..., None]
        dot = np.clip(1.3 - np.hypot(m - .56, y - .32) / .085, 0, 1)[..., None]
        c = F(wing) * (.72 + .45 * m)[..., None]
        c = (c * (1 - dot) + F(spot) * dot) * (1 - rim) + F((.035, .02, .025)) * rim
        body = np.hypot(x / .055, (y + .02) / .40) - 1
        k = np.clip(.5 - body / .3, 0, 1)[..., None]
        return c * (1 - k) + F((.04, .025, .02)) * k, np.maximum(np.clip(.5 - d / .06, 0, 1), k[..., 0])
    return dict(flat=paint2d, box=(-.98, -.66, .98, .70), tex=26)


def petal(color):
    def paint2d(x, y):
        half = .46 * np.sqrt(np.clip(1 - (y / .8) ** 2, 0, 1)) * (1 + .35 * y)
        d = np.maximum(np.abs(x - .10 * y * y) - half, y - .72 + .5 * np.exp(-(x / .16) ** 2) * .3)
        return F(color) * (.80 + .35 * y - .25 * np.abs(x))[..., None], np.clip(.5 - d / .07, 0, 1) * (np.abs(y) < .8)
    return dict(flat=paint2d, box=(-.72, -.88, .72, .88), tex=18)


def firecrackers():
    """String of red firecrackers with gilt ends; its anchor is the hanging point."""
    def model(p):
        red = gilt = np.full(p.shape[:-1], 9.0, F)
        for i in range(10):
            y = -.36 - .19 * i
            for m in (-1, 1):
                z = .10 if (i + (m > 0)) % 2 else -.04
                a, b = (m * .055, y, z), (m * .27, y - .17, z + .03)
                red = np.minimum(red, capsule(p, a, b, .070, .070))
                gilt = np.minimum(gilt, ellipsoid(p, (m * .285, y - .182, z + .032), (.064, .064, .064)))
        gilt = np.minimum(np.minimum(gilt, ellipsoid(p, (0, -.22, 0), (.13, .10, .13))), ellipsoid(p, (0, -2.36, 0), (.09, .09, .09)))
        line = capsule(p, (0, 0, 0), (0, -2.3, 0), .018, .018)
        tassel = np.maximum(np.hypot(p[..., 0], p[..., 2]) - .06 - .05 * np.clip(-2.4 - p[..., 1], 0, 1), np.abs(p[..., 1] + 2.60) - .20) * .8
        return [(red, (0.70, 0.025, 0.025), .5), (gilt, GOLD, .9), (np.minimum(line, tassel), (0.75, 0.10, 0.04), .1)]
    return dict(model=model, paint=lambda q, n, m, col: (col, None), box=(-.40, -2.84, .40, .03), tex=52)


def marigold(color):
    def paint2d(x, y):
        r, a = np.hypot(x, y), np.arctan2(y, x)
        shade = .74 + .20 * np.sin(a * 9 + 2 * np.round(r * 3.2)) - .34 * np.abs(np.sin(r * 3.2 * np.pi)) ** 6 + .20 * y - .10 * x
        return F(color) * np.clip(shade, .25, 1.2)[..., None], np.clip(.5 - (r - .90 - .07 * np.sin(a * 11)) / .05, 0, 1)
    return dict(flat=paint2d, box=(-1.04, -1.04, 1.04, 1.04), tex=24)


def mango_leaf():
    def paint2d(x, y):
        u = np.clip(-y, 0, 1)
        d = np.abs(x) - .21 * np.sin(np.pi * u ** .72)
        rib = np.exp(-(x / .018) ** 2) + .35 * np.exp(-(((y * 9 + np.abs(x) * 14) % 1 - .5) / .16) ** 2)
        c = F((.055, .26, .055)) * (.85 + .5 * (x < 0))[..., None] + rib[..., None] * F((.07, .13, .03))
        return c, np.clip(.5 - d / .025, 0, 1) * ((y <= 0) & (y >= -1))
    return dict(flat=paint2d, box=(-.26, -1.02, .26, .02), tex=42)


def rangoli():
    """Pattern of coloured powder on the path, already in the path's perspective."""
    pink, yellow, white, blue, green, orange = (.80, .07, .30), (.95, .62, .05), (.92, .90, .86), (.07, .25, .66), (.08, .42, .14), (.92, .30, .03)

    def paint2d(x, y):
        v = y / .27
        r, a = np.hypot(x, v), np.arctan2(v, x)
        c, w = np.zeros((*x.shape, 3), F), np.zeros(x.shape, F)

        def lay(d, color):
            nonlocal c, w
            k = np.clip(.5 - d / .014, 0, 1)
            c, w = c * (1 - k[..., None]) + F(color) * k[..., None], np.maximum(w, k)

        def leaves(n, inner, outer, wide, turned=0.0):
            t = ((a * n / (2 * np.pi) + turned) % 1 - .5) * 2 * np.pi / n
            u = np.clip((r - inner) / (outer - inner), 0, 1)
            return np.where((r > inner) & (r < outer), np.abs(r * np.sin(t)) - wide * np.sin(np.pi * u ** .8), .2)
        for d, color in ((leaves(16, .62, .97, .095), white), (leaves(16, .64, .93, .070), pink), (np.abs(r - .63) - .035, yellow), (r - .60, blue),
                         (leaves(12, .26, .59, .080, .5), white), (leaves(12, .28, .56, .055, .5), green), (leaves(12, .24, .50, .060), orange),
                         (r - .27, yellow), (leaves(8, .02, .25, .045), pink), (r - .06, white)):
            lay(d, color)
        t = ((a * 16 / (2 * np.pi) + .5) % 1 - .5) * 2 * np.pi / 16
        lay(np.hypot(r * np.cos(t) - .94, r * np.sin(t)) - .034, yellow)
        grain = noise(np.stack([x * 60, v * 60, np.zeros_like(x)], -1).reshape(-1, 3)).reshape(x.shape)
        return c * (.72 + .45 * grain)[..., None], w * .88
    return dict(flat=paint2d, box=(-1.02, -.29, 1.02, .29), tex=200)


def paper_heart():
    """Folded paper heart; its anchor is the notch at the top."""
    def paint2d(x, y):
        u, v = x / .46, (y + .56) / .46
        f = (u * u + v * v - 1) ** 3 - u * u * v ** 3
        gy, gx = np.gradient(f)
        d = f / np.maximum(np.hypot(gx, gy), 1e-5)              # in pixels
        shade = np.where(x < 0, 1.10, .70) + .12 * v
        return F((.80, .035, .10)) * shade[..., None], np.clip(.5 - d / 2, 0, 1)
    return dict(flat=paint2d, box=(-.60, -1.08, .60, .04), tex=44)


def bauble(color):
    def model(p):
        cap = np.minimum(cyl(p, .10, .055, -.20), np.hypot(np.hypot(p[..., 0], p[..., 1] + .09) - .06, p[..., 2]) - .018)
        return [(length(p - F((0, -.70, 0))) - .47, color, 1.0), (cap, GOLD, .9)]

    def paint(q, n, m, col):
        band = (np.abs(np.abs(q[:, 1] + .70) - .13) < .025) & (m == 0)
        return np.where(band[:, None], F((.90, .82, .62)), col), None
    return dict(model=model, paint=paint, box=(-.52, -1.20, .52, .03), tex=56)


def gilt_star():
    def model(p):
        q = turn(p + F((0, .64, 0)), 12, "y")
        a = (np.arctan2(q[..., 0], q[..., 1]) + np.pi / 5) % (2 * np.pi / 5) - np.pi / 5
        r = np.hypot(q[..., 0], q[..., 1])
        star = (r * np.cos(a) + 1.38 * r * np.sin(np.abs(a)) - .50 + np.abs(q[..., 2]) * 2.2) * .38
        return [(np.minimum(star, np.hypot(np.hypot(p[..., 0], p[..., 1] + .08) - .055, p[..., 2]) - .018), GOLD, .9)]
    return dict(model=model, paint=lambda q, n, m, col: (col, None), box=(-.56, -1.14, .56, .03), tex=56)


def candy_cane():
    def model(p):
        q = p - F((.42, 2.10, 0))
        hook = np.where(q[..., 1] > 0, np.hypot(np.hypot(q[..., 0], q[..., 1]) - .42, q[..., 2]) - .135, 9.0)
        rod = np.minimum(capsule(p, (0, 0, 0), (0, 2.10, 0), .135, .135), capsule(p, (.84, 2.10, 0), (.84, 1.92, 0), .135, .135))
        m = np.stack([np.abs(p[..., 0]), p[..., 1] - 1.45, p[..., 2] - .12], -1)
        bow = np.minimum(np.minimum(ellipsoid(m, (.24, .05, 0), (.22, .13, .07)), ellipsoid(m, (0, 0, .05), (.08, .08, .07))), capsule(m, (.03, -.05, 0), (.16, -.42, 0), .035, .055))
        return [(np.minimum(hook, rod), (1, 1, 1), .8), (bow, (0.04, 0.30, 0.10), .3)]

    def paint(q, n, m, col):
        a = np.arctan2(q[:, 1] - 2.10, .42 - q[:, 0])
        along = np.where(q[:, 1] < 2.10, np.where(q[:, 0] < .42, q[:, 1], 2.10 + .42 * np.pi + 2.10 - q[:, 1]), 2.10 + .42 * a)
        side = np.where(q[:, 1] < 2.10, q[:, 0] - .84 * (q[:, 0] > .42), np.hypot(q[:, 0] - .42, q[:, 1] - 2.10) - .42)
        red = np.clip((np.sin(along * 13 + side * 9) - .05) * 5, 0, 1)[:, None]
        return np.where((m == 0)[:, None], F((.90, .87, .82)) * (1 - red) + F((.72, .025, .045)) * red, col), None
    return dict(model=model, paint=paint, box=(-.48, -.02, 1.02, 2.68), tex=52)


def ball():
    inks = F([PALETTE["red"], PALETTE["white"], PALETTE["sky"], PALETTE["white"], PALETTE["gold"], PALETTE["white"]])

    def paint(q, n, m, col):
        v = turn(q - F((0, 1, 0)), 20)
        c, s = np.cos(.75), np.sin(.75)                      # the pole is tipped towards the viewer
        v = np.stack([v[:, 0], c * v[:, 1] + s * v[:, 2], c * v[:, 2] - s * v[:, 1]], -1)
        c = inks[(np.arctan2(v[:, 0], v[:, 2]) / (np.pi / 3)).astype(int) % 6]
        return np.where((np.abs(v[:, 1]) > .955)[:, None], F(PALETTE["white"]), c), None
    return dict(model=lambda p: [(length(p - F((0, 1, 0))) - 1, (1, 1, 1), .8)], paint=paint, box=(-1.04, -.02, 1.04, 2.04), tex=36)


def blocks():
    """Three wooden letter blocks."""
    cubes = (((-.63, .46, 0), 20, "A", "red"), ((.63, .46, .05), -16, "B", "blue"), ((.02, 1.38, 0), 10, "C", "green"))

    def model(p):
        out = []
        for c, deg, _t, _k in cubes:
            q = np.abs(turn(p, deg, "y", c)) - .40
            out.append((length(np.maximum(q, 0)) + np.minimum(q.max(-1), 0) - .055, (0.78, 0.58, 0.34), .25))
        return out

    def paint(q, n, m, col):
        for i, (c, deg, text, ink) in enumerate(cubes):
            v, on = turn(q, deg, "y", c), m == i
            face = np.where(np.abs(v[:, 2]) > .43, v[:, 0], np.where(v[:, 0] > 0, -v[:, 2], v[:, 2]))
            rows = GLYPHS[text][1:]
            gx, gy = np.floor(face / .098 + 2.5).astype(int), np.floor(3.5 - v[:, 1] / .098).astype(int)
            grid = np.array([[ch == "1" for ch in row] for row in rows])
            letter = on & (gx >= 0) & (gx < 5) & (gy >= 0) & (gy < 7) & grid[np.clip(gy, 0, 6), np.clip(gx, 0, 4)]
            frame = on & (np.maximum(np.abs(face), np.abs(v[:, 1])) > .375)
            col = np.where((letter | frame)[:, None], F(PALETTE[ink]), col)
        return col, None
    return dict(model=model, paint=paint, box=(-1.20, -.02, 1.20, 1.90), tex=56)


@lru_cache(maxsize=1)
def sprites():
    out = {f"pumpkin_{i}": pumpkin_sprite(i, s) for i, s in enumerate((0.80, 0.70, 0.94))}
    out |= {"pumpkin_man": pumpkin_man(), "fanous": fanous(), "red_lantern": red_lantern(), "crescent": crescent(), "diya": diya(), "basket": basket(), "candy_bowl": candy_bowl(),
            "pole": pole(), "stick": stick(), "small_flag": small_flag(), "wire": cord((0.055, 0.075, 0.060)), "twine": cord((0.62, 0.46, 0.27)), "thread": cord((0.74, 0.71, 0.66)), "mast": cord((0.60, 0.61, 0.64)), "finial": finial(), "tuft_near": tuft((0.20, 0.20, 0.07), 3), "tuft_far": tuft((0.075, 0.125, 0.115), 8), "knot": knot(), "hook": hook(), "shadow": shadow(), "mahya": mahya(), "heart": balloon((0.78, 0.03, 0.09), True)}
    out |= {f"egg_{i}": egg(i) for i in range(5)} | {f"candy_{i}": candy(i) for i in range(5)}
    out |= {f"tulip_{i}": tulip(c) for i, c in enumerate(((0.80, 0.07, 0.10), (0.92, 0.62, 0.08), (0.72, 0.24, 0.52)))}
    cream = (0.93, 0.88, 0.78)
    out |= {f"lollipop_{i}": lollipop(c, t) for i, (c, t) in enumerate(((((0.80, 0.04, 0.10), cream), 3.2), (((0.05, 0.42, 0.58), cream, (0.92, 0.62, 0.10), cream), 1.7), (((0.55, 0.14, 0.50), cream, (0.86, 0.26, 0.40), cream), 1.7)))}
    out |= {f"balloon_{k}": balloon(PALETTE[k]) for k in ("red", "white", "sky", "gold", "green", "orange", "violet", "blue")}
    out |= {f"pennant_{k}": pennant(v) for k, v in PALETTE.items()} | {f"bow_{k}": tail_bow(PALETTE[k]) for k in ("red", "gold", "sky", "white")}
    out |= {f"pinwheel_{i}": pinwheel_head([PALETTE[k] for k in c]) for i, c in enumerate((("red", "white"), ("sky", "gold"), ("orange", "green")))}
    out |= {f"kite_{i}": kite([PALETTE[k] for k in c]) for i, c in enumerate((("red", "white"), ("gold", "sky"), ("green", "orange")))}
    out |= {f"flag_{i}": flag_wave(2 * np.pi * i / 24) for i in range(24)} | {f"bat_{i}": bat(i) for i in range(8)}
    out |= {f"bulb_{k}": bulb(c) for k, c in {"warm": (1.0, .60, .20), "orange": (1.0, .34, .06), "violet": (.60, .26, 1.0), "red": (1.0, .16, .10), "white": (.95, .92, .85), "green": (.35, .95, .42), "sky": (.36, .62, 1.0)}.items()}
    out |= {f"rosette_{k}": rosette(v) for k, v in PALETTE.items()} | {f"petal_{k}": petal(c) for k, c in (("pink", (.90, .48, .58)), ("red", (.70, .03, .07)))}
    out |= {f"butterfly_{k}_{i}": butterfly(i, w, d) for k, (w, d) in enumerate((((.92, .42, .05), (.95, .85, .55)), ((.20, .46, .85), (.92, .92, .95)))) for i in range(4)}
    out |= {f"marigold_{i}": marigold(c) for i, c in enumerate(((0.92, 0.30, 0.02), (0.96, 0.62, 0.04)))} | {f"bauble_{k}": bauble(c) for k, c in (("red", (.62, .025, .04)), ("blue", (.05, .16, .46)), ("silver", (.62, .64, .70)))}
    out |= {"ghost": ghost(), "spider": spider(), "cobweb": cobweb(), "firecrackers": firecrackers(), "mango_leaf": mango_leaf(), "rangoli": rangoli(), "paper_heart": paper_heart(),
            "gilt_star": gilt_star(), "candy_cane": candy_cane(), "ball": ball(), "blocks": blocks()}
    return out


def tone(c):
    return np.clip(1.06 * c / (1 + 0.10 * c), 0, 1) ** (1 / 1.55)


def render_solid(s, band=None):
    """Colour, alpha and glow of a 3D part; band: only that range of rows (the work is split across cores)."""
    model, k = s["model"], s["tex"] * SS
    x0, b0, x1, b1 = s["box"]
    w, h = round((x1 - x0) * s["tex"]) * SS, round((b1 - b0) * s["tex"]) * SS
    r0, r1 = band or (0, h)
    h = r1 - r0
    x, y = np.meshgrid(x0 + (np.arange(w, dtype=F) + .5) / k, b1 - (np.arange(r0, r1, dtype=F) + .5) / k)

    def field(q):
        d = np.stack([v[0] for v in model(q)], -1)
        j = d.argmin(-1)
        return np.take_along_axis(d, j[..., None], -1)[..., 0], j

    p = np.stack([x, y, np.full_like(x, 1.6)], -1).reshape(-1, 3).astype(F)
    parts = model(p[:1])
    colors, shine = F([v[1] for v in parts]), F([v[2] for v in parts])
    live, hit, mat = np.ones(len(p), bool), np.zeros(len(p), bool), np.zeros(len(p), np.int64)
    for _ in range(110):
        i = np.nonzero(live)[0]
        if not len(i):
            break
        d, m = field(p[i])
        done = d < .0022
        hit[i], mat[i] = done, m
        p[i, 2] -= np.where(done, 0, d * .85)
        live[i] = ~done & (p[i, 2] > -1.6)
    if not hit.any():
        return np.zeros((h, w, 3), F), np.zeros((h, w), F), np.zeros((h, w, 3), F)
    q, m = p[hit], mat[hit]
    tet = F([(1, -1, -1), (-1, -1, 1), (-1, 1, -1), (1, 1, 1)])
    n = sum(v * field(q + v * .004)[0][..., None] for v in tet)
    n /= np.maximum(length(n)[..., None], 1e-6)
    base, glow = s["paint"](q, n, m, colors[m].copy())
    base = np.clip(base, 0, None)
    occ = np.ones(len(q), F)
    for r, amt in ((.04, 1.8), (.10, 1.2), (.20, .8)):
        occ -= np.clip(r - field(q + n * r)[0], 0, None) * amt
    occ = np.clip(occ, .22, 1)
    key = F((.50, .66, .56)) / np.linalg.norm((.50, .66, .56))
    sh, t = np.ones(len(q), F), np.full(len(q), .05, F)
    for _ in range(16):
        d = field(q + n * .015 + key * t[..., None])[0]
        sh = np.minimum(sh, np.clip(9 * d / t, 0, 1))
        t += np.clip(d, .03, .2)
    lit = (.78 * np.clip(n @ key, 0, 1) * (.25 + .75 * sh))[:, None] * F((.96, .97, 1.05))
    lit = lit + (.40 * occ * (.62 + .38 * n[:, 1]))[:, None] * F((.80, .84, 1.10))
    lit = lit + (.26 * np.clip(n @ F((-.90, .10, .42)), 0, 1) * occ)[:, None] * F((1.28, .76, .42))
    col = base * lit
    hv = key + F((0, 0, 1))
    hv /= np.linalg.norm(hv)
    col += (shine[m] * np.clip(n @ hv, 0, 1) ** 55 * .55 * sh * occ)[:, None]
    metal = (np.abs(colors[m] - F(GOLD)).sum(-1) < .01) | np.isin(m, s.get("metal", ()))
    env = np.clip(.5 + .5 * np.sin(2 * n[:, 2] * n[:, 1] * 5 + .6), 0, 1) * occ
    col = np.where(metal[:, None], col * .70 + base * (.62 * env ** 1.6)[:, None], col)
    col += ((1 - np.clip(n[:, 2], 0, 1)) ** 3 * .10 * occ)[:, None] * F((.7, .82, 1.15))
    rgb, light, a = np.zeros((h * w, 3), F), np.zeros((h * w, 3), F), np.zeros(h * w, F)
    rgb[hit], a[hit] = np.clip(col, 0, None), 1
    if glow is not None:
        light[hit] = glow
    return rgb.reshape(h, w, 3), a.reshape(h, w), light.reshape(h, w, 3)


def band_job(job):
    return render_solid(sprites()[job[0]], job[1])


def render(item):
    """(name, decoration RGBA, glow RGB, top left of the box, texture scale). The box is widened for the glow halo."""
    name, solid = item
    s = sprites()[name]
    tex, (x0, b0, x1, b1) = s["tex"], s["box"]
    rgb = a = light = None
    if "model" in s:
        rgb, a, light = solid
        light = light if light.any() else None
    else:
        w, h = round((x1 - x0) * tex) * SS, round((b1 - b0) * tex) * SS
        x, y = np.meshgrid(x0 + (np.arange(w, dtype=F) + .5) / tex / SS, b1 - (np.arange(h, dtype=F) + .5) / tex / SS)
        if "flat" in s:
            rgb, a = s["flat"](x, y)
            a = a.astype(F)
        if "light" in s:
            light = s["light"](x, y).astype(F)
    pad = 0
    small = lambda v: cv2.resize(v, (v.shape[1] // SS, v.shape[0] // SS), interpolation=cv2.INTER_AREA)  # noqa: E731
    base = lamp = None
    if rgb is not None:
        aa = small(a.astype(F))
        c = small((np.clip(rgb, 0, None) * a[..., None]).astype(F)) / np.maximum(aa, 1e-4)[..., None]
        base = np.dstack([tone(c)[..., ::-1], aa])
    if light is not None:
        lamp = small(light)
        if "halo" in s:
            pad = s["halo"] * 3
            lamp = cv2.copyMakeBorder(lamp, pad, pad, pad, pad, cv2.BORDER_CONSTANT)
            wide = sum(k * cv2.GaussianBlur(lamp, (0, 0), s["halo"] * f) for k, f in ((.55, .35), (.55, 1.0)))
            edge = np.ones(lamp.shape[:2], F)
            ramp = np.clip(np.arange(1, pad + 1, dtype=F) / (pad * .7), 0, 1)
            edge[:pad] *= ramp[:, None]
            edge[-pad:] *= ramp[::-1, None]
            edge[:, :pad] *= ramp
            edge[:, -pad:] *= ramp[::-1]
            lamp = lamp + wide * edge[..., None]
        lamp = (1 - np.exp(-1.15 * lamp))[..., ::-1]
    return name, base, lamp, (x0, b1), tex, pad


def pack(images, width):
    x = y = shelf = 0
    spots = {}
    for name in sorted(images, key=lambda n: -images[n].shape[0]):
        h, w = images[name].shape[:2]
        if x + w + 2 > width:
            x, y, shelf = 0, y + shelf + 2, 0
        spots[name] = (x, y, w, h)
        x, shelf = x + w + 2, max(shelf, h)
    sheet = np.zeros((y + shelf, width, 4), np.uint8)
    for name, (x, y, w, h) in spots.items():
        sheet[y:y + h, x:x + w] = np.clip(images[name] * 255 + .5, 0, 255).astype(np.uint8)
    return sheet, spots


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "assets")
    out = ap.parse_args().out
    with ProcessPoolExecutor() as pool:
        bands = [(n, (y, min(y + 24, h))) for n, s in sprites().items() if "model" in s
                 for h in [round((s["box"][3] - s["box"][1]) * s["tex"]) * SS] for y in range(0, h, 24)]
        parts = {}
        for (n, _b), part in zip(bands, pool.map(band_job, bands)):
            parts.setdefault(n, []).append(part)
        solids = {n: tuple(np.concatenate(v) for v in zip(*p)) for n, p in parts.items()}
        done = list(pool.map(render, [(n, solids.get(n)) for n in sprites()]))
    base = {n: b for n, b, *_ in done if b is not None}
    lamps = {n: np.dstack([g, np.full(g.shape[:2], 9 / 255, F)]) for n, _b, g, *_ in done if g is not None}   # alpha: twinkle phase, with brightness 1
    info = {n: (o, t, p) for n, _b, _g, o, t, p in done}
    meta = {}
    for kind, images, file in (("base", base, "festival.png"), ("glow", lamps, "festival_glow.png")):
        sheet, spots = pack(images, 2048 if kind == "base" else 1536)
        cv2.imwrite(str(out / file), sheet, [cv2.IMWRITE_PNG_COMPRESSION, 9])
        rects = {}
        for n, (x, y, w, h) in spots.items():
            (ox, oy), tex, pad = info[n]
            pad = pad if kind == "glow" else 0
            rects[n] = [x, y, w, h, round(ox - pad / tex, 4), round(oy + pad / tex, 4), tex]
        meta[kind] = {"size": [sheet.shape[1], sheet.shape[0]], "rects": rects}
        print(file, sheet.shape, len(rects))
    (out / "festival.json").write_text(json.dumps(meta, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
