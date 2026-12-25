"""Draws the grinning cat frame by frame from a 3D skeleton: assets/cat.png and assets/cat.json.

No outside images are used. The look starts from the tabby cat in Tenniel's 1865 drawing.
All movement is computed here pose by pose; no frame is stretched at run time. Requires: numpy, opencv, scipy.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import sys

import cv2
import numpy as np
from scipy.interpolate import PchipInterpolator

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from build_snow_hatter import F, capsule, ellipsoid, length, noise, smin  # noqa: E402
from frabjous import cat  # noqa: E402

SS, TEX = 2, cat.TEX_UNIT
BOX = (-1.45, -0.80, 1.45, 1.55)          # drawing area of one frame (cat units)
BODY, TAIL, HEAD = range(3)
FUR, STRIPE, CREAM = F((0.52, 0.315, 0.150)), F((0.095, 0.050, 0.030)), F((0.86, 0.72, 0.53))

# (forward, up) in cat units; feet relative to the root
SIT = dict(hf=-.13, hu=.20, cf=.07, cu=.47, arch=.10, nf=.13, nu=.80, ff=.19, fu=0, bf=.07, bu=0, blat=.18, flat=.075, hock=6, pitch=0, haunch=.185, tail=0, gait=0, hpitch=0)
STAND = dict(SIT, hf=-.30, hu=.49, cf=.27, cu=.49, arch=.02, nf=.50, nu=.74, ff=.28, bf=-.34, blat=.09, flat=.08, hock=68, haunch=.150, tail=1)
CROUCH = dict(STAND, hf=-.26, hu=.32, cf=.20, cu=.33, arch=.05, nf=.42, nu=.57, ff=.25, bf=-.20, hock=42, hpitch=14)
UP_OFF = dict(STAND, hu=.44, pitch=44, ff=.36, fu=.52, bf=-.36, hock=50, nf=.50, nu=.70, hpitch=8, tail=2)
UP_MID = dict(UP_OFF, pitch=30, ff=.52, fu=.55, bf=-.58, bu=.16, hock=25)
UP_LAND = dict(STAND, pitch=4, ff=.40, fu=.10, bf=-.10, bu=.16, tail=2)
DOWN_OFF = dict(STAND, pitch=-22, ff=.44, fu=.16, bf=-.34, nu=.70, hpitch=-14, tail=2)
DOWN_MID = dict(STAND, pitch=-14, ff=.50, fu=.20, bf=-.56, bu=.34, hock=20, hpitch=-8, tail=2)
DOWN_LAND = dict(STAND, pitch=-20, ff=.36, fu=.03, bf=-.22, bu=.32, tail=2)

(AX, AY), (BX, BY) = cat.RAIL, cat.ROOF
# seconds, pose, root x, root y, body direction, head direction, tail side, extra
LEAVE = [
    (0.00, SIT, AX, AY, -25, -25, 1, {}),
    (0.16, SIT, AX, AY, -28, -52, 1, dict(nu=.83)),
    (0.52, STAND, AX - 6, AY, -80, -72, 1, dict(gait=.6)),
    (0.72, STAND, AX - 28, AY, -80, -72, 0, dict(gait=1)),
    (0.92, STAND, AX - 52, AY, -80, -72, 0, dict(gait=.6)),
    (1.10, CROUCH, AX - 62, AY, -80, -72, 0, {}),
    (1.24, CROUCH, AX - 63, AY, -80, -72, 0, dict(hu=.28)),
    (1.34, UP_OFF, AX - 72, AY, -80, -72, 0, {}),
    (1.54, UP_MID, AX - 104, None, -80, -72, 0, {}),
    (1.74, UP_LAND, 1398, BY, -80, -70, 0, {}),
    (1.86, CROUCH, 1394, BY, -80, -66, 0, dict(hpitch=0)),
    (2.02, STAND, 1386, BY, -80, -64, 0, dict(gait=.8)),
    (2.36, STAND, BX + 7, BY, -72, -40, 0, dict(gait=.5)),
    (2.60, STAND, BX + 1, BY, -10, 10, -1, dict(hu=.42, hf=-.24, cf=.20, bf=-.16, ff=.22, hock=40)),
    (2.95, SIT, BX, BY, 25, 25, -1, {}),
]
RETURN = [
    (0.00, SIT, BX, BY, 25, 25, -1, {}),
    (0.18, SIT, BX, BY, 28, 55, -1, dict(nu=.83)),
    (0.54, STAND, BX + 6, BY, 80, 72, -1, dict(gait=.5)),
    (0.80, STAND, BX + 28, BY, 80, 72, 0, dict(gait=.8)),
    (1.00, STAND, 1390, BY, 80, 72, 0, dict(gait=.3)),
    (1.24, CROUCH, 1397, BY, 80, 72, 0, dict(hpitch=-22, nu=.52, nf=.46)),
    (1.36, CROUCH, 1398, BY, 80, 72, 0, dict(hpitch=-22, nu=.52, nf=.46, hu=.30)),
    (1.46, DOWN_OFF, 1407, BY, 80, 72, 0, {}),
    (1.64, DOWN_MID, 1434, None, 80, 72, 0, {}),
    (1.82, DOWN_LAND, 1461, AY, 80, 70, 0, {}),
    (1.94, CROUCH, 1466, AY, 80, 66, 0, dict(hpitch=0)),
    (2.10, STAND, 1477, AY, 80, 64, 0, dict(gait=.8)),
    (2.42, STAND, AX - 7, AY, 72, 40, 0, dict(gait=.5)),
    (2.66, STAND, AX - 1, AY, 10, -10, 1, dict(hu=.42, hf=-.24, cf=.20, bf=-.16, ff=.22, hock=40)),
    (3.00, SIT, AX, AY, -25, -25, 1, {}),
]
# Rain: down to the balcony floor, behind the railing, and into the tower (its edge is at x = 1415)
HIDE = [
    *LEAVE[:2],
    (0.46, STAND, AX - 6, AY, -80, -72, 1, dict(gait=.6)),
    (0.62, STAND, AX - 22, AY, -80, -72, 0, dict(gait=.6)),
    (0.76, CROUCH, AX - 27, AY, -80, -72, 0, dict(hpitch=-22, nu=.52, nf=.46)),
    (0.86, DOWN_OFF, AX - 36, AY, -80, -72, 0, {}),
    (1.04, DOWN_MID, AX - 58, None, -80, -72, 0, {}),
    (1.24, DOWN_LAND, AX - 80, cat.FLOOR, -80, -72, 0, {}),
    (1.36, CROUCH, AX - 88, cat.FLOOR, -80, -72, 0, dict(hpitch=0)),
    (1.52, STAND, AX - 104, cat.FLOOR, -80, -72, 0, dict(gait=1)),
    (2.10, STAND, 1335, cat.FLOOR, -80, -72, 0, dict(gait=1)),
]
EMERGE = [
    (0.00, STAND, 1360, cat.FLOOR, 80, 72, 0, dict(gait=1)),
    (0.90, STAND, 1448, cat.FLOOR, 80, 72, 0, dict(gait=.8)),
    (1.10, CROUCH, 1458, cat.FLOOR, 80, 72, 0, dict(hpitch=22)),
    (1.24, CROUCH, 1459, cat.FLOOR, 80, 72, 0, dict(hu=.28, hpitch=22)),
    (1.34, UP_OFF, 1466, cat.FLOOR, 80, 72, 0, {}),
    (1.54, UP_MID, 1488, None, 80, 72, 0, {}),
    (1.74, UP_LAND, 1508, AY, 80, 70, 0, {}),
    (1.86, CROUCH, 1511, AY, 80, 66, 0, dict(hpitch=0)),
    (2.02, STAND, 1517, AY, 80, 64, 0, dict(gait=.6)),
    (2.26, STAND, AX - 3, AY, 72, 40, 0, dict(gait=.4)),
    *((t - 0.10, *k) for t, *k in RETURN[-2:]),
]
# Forepaws on the railing, only the head and shoulders past the edge of the tower
REAR = dict(STAND, pitch=40, nf=.66, nu=.90, ff=.24, fu=.90, bf=-.26, hock=55, tail=0)
PEEK = [
    (0.00, REAR, 1366, cat.FLOOR, 80, 72, 0, {}),
    (0.80, REAR, 1428, cat.FLOOR, 80, 66, 0, {}),
    (1.15, REAR, 1431, cat.FLOOR, 80, 34, 0, dict(hpitch=4)),
    (1.60, REAR, 1432, cat.FLOOR, 78, 42, 0, dict(hpitch=20)),
    (2.05, REAR, 1432, cat.FLOOR, 78, 46, 0, dict(hpitch=23)),
    (2.70, REAR, 1433, cat.FLOOR, 78, 10, 0, dict(hpitch=21)),
]
CLIPS = {"leave": LEAVE, "return": RETURN, "hide": HIDE, "emerge": EMERGE, "peek": PEEK}


def tail_dirs(p):
    """Tail chain: (side, up, forward) direction of every segment. 0: hangs from the ledge, 1: S-shape in the air, 2: flies behind."""
    n = 10
    s, wave = np.linspace(0, 1, n), p.get("sway", 0.0)
    ang = np.interp(s, [0, .25, .5, .75, .9, 1], [-8, -52, -86, -92, -40, 25])
    hang = np.stack([np.cos(np.radians(ang)), np.sin(np.radians(ang)), np.interp(s, [0, .3, .6, 1], [.55, .5, 0, 0])], -1)
    a = np.radians(np.interp(s, [0, .3, .7, 1], [150, 118, 92, 60]) + 14 * np.sin(p["phase"] * 2 * np.pi - 3 * s) * s)
    up = np.stack([0.12 * np.sin(4 * s), np.sin(a), np.cos(a)], -1)
    b = np.radians(np.interp(s, [0, .5, 1], [165, 178, 150]) + 10 * np.sin(p["phase"] * 2 * np.pi - 4 * s) * s)
    back = np.stack([0 * s, np.sin(b), np.cos(b)], -1)
    k = p["tail"]
    d = hang * max(0, 1 - k) + up * max(0, 1 - abs(k - 1)) + back * max(0, k - 1)
    side = p["side"]
    d[:, 0] *= side
    turn = np.radians(wave * 30) * s ** 1.4 * max(0, 1 - k)      # the sway grows towards the tip
    d[:, 0], d[:, 1] = d[:, 0] * np.cos(turn) - d[:, 1] * np.sin(turn), d[:, 0] * np.sin(turn) + d[:, 1] * np.cos(turn)
    return d / np.maximum(np.linalg.norm(d, axis=1), 1e-6)[:, None] * 0.082


def two_bone(a, b, la, lb, fwd):
    """The knee between a and b; fwd: whether it bends forward (+) or back (-). A target out of reach is brought closer."""
    v = b - a
    dist = np.linalg.norm(v)
    if dist > la + lb - 0.004:
        b = a + v * (la + lb - 0.004) / dist
        v, dist = b - a, la + lb - 0.004
    along = (la ** 2 - lb ** 2 + dist ** 2) / (2 * dist)
    off = np.sqrt(max(la ** 2 - along ** 2, 0))
    u = v / dist
    n = np.array([0, -u[2], u[1]])                          # perpendicular to the side plane
    n = n / max(np.linalg.norm(n), 1e-6)
    if n[2] * fwd < 0:
        n = -n
    return a + u * along + n * off, b


def skeleton(p):
    """Joints of the pose: (side, up, forward) → world (x right, y up, z towards the viewer)."""
    c, s = np.cos(np.radians(p["yaw"])), np.sin(np.radians(p["yaw"]))
    ca, sa = np.cos(np.radians(p["pitch"])), np.sin(np.radians(p["pitch"]))

    def tilt(f, u, side=0.0):
        u = u - 0.42
        return np.array([side, 0.42 + f * sa + u * ca, f * ca - u * sa])

    def world(v):
        v = np.asarray(v, float)
        return np.stack([v[..., 0] * c + v[..., 2] * s, v[..., 1], -v[..., 0] * s + v[..., 2] * c], -1)

    w, ph = p["gait"], p["phase"]
    bob = 0.018 * w * np.sin(4 * np.pi * ph)
    hip, chest = tilt(p["hf"], p["hu"] + bob), tilt(p["cf"], p["cu"] - bob)
    mid = (hip + chest) / 2 + p["arch"] * np.array([0, 0.45, -0.9 if p["arch"] > .06 else 0])
    t = np.linspace(0, 1, 6)[:, None]
    spine = (1 - t) ** 2 * hip + 2 * t * (1 - t) * mid + t * t * chest
    head = tilt(p["nf"], p["nu"] - 0.5 * bob)
    legs = []
    for k, side in enumerate((1, -1)):
        for front in (True, False):
            q = (ph + (0.5 if (k == 1) == front else 0.0)) % 1.0
            duty = 0.55
            if q < duty:
                df, du = 0.36 * (0.5 - q / duty), 0.0
            else:
                r = (q - duty) / (1 - duty)
                df, du = 0.36 * (-0.5 + r * r * (3 - 2 * r)), 0.13 * np.sin(np.pi * r)
            if front:
                top = tilt(p["cf"], p["cu"] - 0.05 - bob, side * 0.085)
                foot = np.array([side * p["flat"], p["fu"] + w * du + 0.035, p["ff"] + w * df])
                knee, foot = two_bone(top, foot, 0.235, 0.245, -1)
                legs.append((world(top), world(knee), world(foot), world(foot + [0, -0.004, 0.055]), None))
            else:
                top = tilt(p["hf"] + .02, p["hu"] - .02, side * (0.075 + 0.35 * (p["blat"] - .09)))
                foot = np.array([side * p["blat"], p["bu"] + w * du + 0.035, p["bf"] + w * df])
                h = np.radians(p["hock"])
                hock = foot + 0.165 * np.array([0, np.sin(h), -np.cos(h)])
                knee, hk = two_bone(top, hock, 0.235, 0.215, 1)
                foot = foot + (hk - hock)
                legs.append((world(top), world(knee), world(foot), world(foot + [0, -0.004, 0.06]), world(hk)))
    base = hip + tilt(-0.12, 0.42 + 0.02) - [0, 0.42, 0]
    chain = base + np.concatenate([np.zeros((1, 3)), np.cumsum(tail_dirs(p), 0)])
    return dict(spine=world(spine), head=world(head), legs=legs, tail=world(chain), haunch=p["haunch"], hyaw=p["hyaw"], hpitch=p["hpitch"], shut=p.get("shut", 0))


def head_local(q, sk):
    a, b = np.radians(sk["hyaw"]), np.radians(sk["hpitch"])
    v = q - F(sk["head"])
    x = v[..., 0] * np.cos(a) - v[..., 2] * np.sin(a)
    z = v[..., 0] * np.sin(a) + v[..., 2] * np.cos(a)
    y = v[..., 1]
    return np.stack([x, y * np.cos(b) - z * np.sin(b), y * np.sin(b) + z * np.cos(b)], -1)


def head_sdf(q, sk):
    v = head_local(q, sk)
    m = np.stack([np.abs(v[..., 0]), v[..., 1], v[..., 2]], -1)
    d = ellipsoid(v, (0, 0, 0), (0.232, 0.190, 0.190))
    d = smin(d, ellipsoid(m, (0.135, -0.065, 0.055), (0.115, 0.095, 0.115)), 0.05)      # wide, grinning cheeks
    d = smin(d, ellipsoid(v, (0, -0.055, 0.150), (0.090, 0.062, 0.070)), 0.04)
    e = m - F((0.128, 0.190, 0.0))
    ang = np.radians(17)
    ex, ey = e[..., 0] * np.cos(ang) - e[..., 1] * np.sin(ang), e[..., 0] * np.sin(ang) + e[..., 1] * np.cos(ang)
    width = 0.098 * np.clip((0.125 - ey) / 0.20, 0, 1) ** 0.85
    ear = np.maximum(np.maximum(np.hypot(ex, e[..., 2] * 1.7) - width, -ey - 0.10), ey - 0.125) * 0.6
    ear = np.maximum(ear, 0.026 - length((m - F((0.142, 0.205, 0.070))) / F((1, 1.6, 1))) * 0.8)
    return smin(d, ear, 0.02)


def body_sdf(p, sk):
    s = sk["spine"]
    r = np.interp(np.linspace(0, 1, 6), [0, .5, 1], [sk["haunch"], .140, .158])
    d = np.full(p.shape[:-1], 9.0, F)
    for i in range(5):
        d = smin(d, capsule(p, s[i], s[i + 1], r[i], r[i + 1]), 0.03) if i else capsule(p, s[0], s[1], r[0], r[1])
    d = smin(d, capsule(p, s[-1], sk["head"] * 0.75 + s[-1] * 0.25, 0.135, 0.120), 0.06)
    for top, knee, foot, toe, hock in sk["legs"]:
        if hock is None:
            leg = np.minimum(capsule(p, top, knee, 0.088, 0.058), capsule(p, knee, foot, 0.058, 0.043))
        else:
            leg = smin(capsule(p, top, knee, 0.125, 0.078), capsule(p, knee, hock, 0.074, 0.046), 0.03)
            leg = np.minimum(leg, capsule(p, hock, foot, 0.042, 0.042))
        leg = smin(leg, capsule(p, foot, toe, 0.044, 0.048), 0.02)
        d = smin(d, leg, 0.035)
    return d


def tail_sdf(p, sk):
    c = sk["tail"]
    n = len(c) - 1
    d = None
    for i in range(n):
        k = capsule(p, c[i], c[i + 1], 0.060 - 0.010 * i / n, 0.060 - 0.010 * (i + 1) / n)
        d = k if d is None else smin(d, k, 0.015)
    return d


def face_paint(v, col, shut):
    """Face: cream muzzle, forehead stripes, almond eyes, a grin with a wide row of teeth. (colour, glow, whether it is the grin)"""
    x, y, z = np.abs(v[..., 0]), v[..., 1], v[..., 2]
    front = z > 0.02
    aa = lambda d, w=0.007: np.clip(0.5 - d / w, 0, 1)[..., None] * front[..., None]  # noqa: E731
    col = col + (CREAM - col) * aa(np.hypot(x / 0.165, (y + 0.085) / 0.075) - 1, 0.35)
    for bx in (0.0, 0.055):
        col = col + (STRIPE - col) * aa(np.maximum(np.abs(x - bx - 0.25 * (y - 0.10)) - 0.011, np.abs(y - 0.135) - 0.045), 0.012) * 0.9
    for by in (-0.005, 0.045):
        col = col + (STRIPE - col) * aa(np.maximum(np.abs(y - by - 0.25 * (x - 0.2)) - 0.010, 0.170 - x), 0.012) * 0.85
    glow = np.zeros_like(col)
    # Eyes
    ex, ey = x - 0.088, y - 0.036
    ey2 = ey - 0.22 * ex
    eye = np.hypot(ex / 0.056, ey2 / (0.044 if not shut else 0.044)) - 1
    if shut:
        lid = np.abs(ey2 + 0.012 - 4.5 * ex * ex) - 0.007
        col = col + (STRIPE * 0.5 - col) * aa(np.maximum(lid, np.abs(ex) - 0.050))
    else:
        col = col + (F((0.02, 0.015, 0.02)) - col) * aa(eye - 0.17, 0.12)
        iris = aa(eye, 0.12)
        col = col * (1 - iris) + F((0.62, 0.86, 0.22)) * iris
        glow = glow + F((0.30, 0.46, 0.08)) * iris
        pupil = aa(np.hypot(ex / 0.017, ey2 / 0.040) - 1, 0.35)
        col, glow = col * (1 - pupil) + 0.01 * pupil, glow * (1 - pupil)
        spark = aa(np.hypot(v[..., 0] - np.sign(v[..., 0]) * 0.088 - 0.014, ey2 - 0.016) - 0.008)
        col, glow = col + spark * 0.8, glow + spark * 0.5
    # Nose
    nose = np.maximum(np.abs(y + 0.018) - 0.014, x - 0.022 - 0.7 * (y + 0.018))
    col = col + (F((0.62, 0.20, 0.17)) - col) * aa(nose)
    # A crescent grin that reaches up into the cheeks
    curve = 2.55 * x * x
    top, bot = -0.064 + curve, -0.140 + 1.02 * curve + 0.35 * x * x
    mouth = np.maximum(np.maximum(y - top, bot - y), x - 0.178)
    m = aa(mouth)
    outline = aa(mouth - 0.008)
    col = col + (F((0.05, 0.012, 0.015)) - col) * outline
    teeth = F((0.95, 0.92, 0.84)) * m
    line = np.abs((x + 0.021) % 0.042 - 0.021)
    gap = np.clip(1.15 - line / 0.0050, 0, 0.60)[..., None]
    col = col * (1 - m) + teeth * (1 - gap)
    glow = glow * (1 - m) + teeth * (1 - gap) * 0.45
    return col, glow, outline[..., 0]


def draw(job):
    """A single frame. want: which parts; returns the cropped RGBA (straight alpha) and its position relative to the root."""
    p, want, only_grin = job
    cv2.setNumThreads(1)
    sk = skeleton(p)
    parts = [(body_sdf, BODY), (tail_sdf, TAIL), (head_sdf, HEAD)]
    parts = [x for x in parts if x[1] in want]

    def field(q):
        d = np.stack([f(q, sk) for f, _ in parts], -1)
        j = d.argmin(-1)
        return np.take_along_axis(d, j[..., None], -1)[..., 0], np.int32([m for _, m in parts])[j]

    k = TEX * SS
    w, h = round((BOX[2] - BOX[0]) * TEX) * SS, round((BOX[3] - BOX[1]) * TEX) * SS
    x, y = np.meshgrid(BOX[0] + (np.arange(w, dtype=F) + 0.5) / k, BOX[3] - (np.arange(h, dtype=F) + 0.5) / k)

    def march(xx, yy, eps):
        q = np.stack([xx, yy, np.full_like(xx, 1.5)], -1).astype(F)
        live, hit, mat, near = np.ones(len(q), bool), np.zeros(len(q), bool), np.zeros(len(q), np.int32), np.full(len(q), 9.0, F)
        for _ in range(70):
            i = np.nonzero(live)[0]
            if not len(i):
                break
            d, m = field(q[i])
            near[i] = np.minimum(near[i], d)
            done = d < eps
            hit[i], mat[i] = done, m
            q[i, 2] -= np.where(done, 0, d * 0.85)
            live[i] = ~done & (q[i, 2] > -1.5)
        return q, hit, mat, near

    # A sparse scan first: empty areas are never computed
    step = 8
    _q, _h, _m, near = march(x[::step, ::step].ravel(), y[::step, ::step].ravel(), 0.004)
    coarse = (near < 1.6 * step / k).reshape(x[::step, ::step].shape).astype(np.uint8)
    todo = cv2.resize(cv2.dilate(coarse, np.ones((3, 3), np.uint8)), None, fx=step, fy=step, interpolation=cv2.INTER_NEAREST)[:h, :w] > 0
    todo = np.pad(todo, ((0, h - todo.shape[0]), (0, w - todo.shape[1])))
    q, hit, mat, _n = march(x[todo], y[todo], 0.0022)
    q, m = q[hit], mat[hit]
    tet = F([(1, -1, -1), (-1, -1, 1), (-1, 1, -1), (1, 1, 1)])
    n = sum(v * field(q + v * 0.004)[0][..., None] for v in tet)
    n /= np.maximum(length(n)[..., None], 1e-6)

    # Tabby pattern: the stripes stick to the body
    s = sk["spine"]
    seg = np.stack([capsule(q, s[i], s[i + 1], 0.0, 0.0) for i in range(5)], -1)
    i = seg.argmin(-1)
    a, b = F(s[i]), F(s[i + 1])
    along = (i + np.clip(((q - a) * (b - a)).sum(-1) / ((b - a) ** 2).sum(-1), 0, 1)) / 5
    local = np.where((m == HEAD)[:, None], head_local(q, sk), q - F(s[2]))
    wob = noise(local * 9.0)
    band = np.sin(along * 27 + 2.6 * wob)
    c = F(sk["tail"])
    td = np.stack([length(q - (c[j] + c[j + 1]) / 2) for j in range(len(c) - 1)], -1)
    tj = td.argmin(-1)
    ta = np.clip(((q - c[tj]) * (c[tj + 1] - c[tj])).sum(-1) / 0.082 ** 2, 0, 1) + tj
    band = np.where(m == TAIL, np.sin(ta * 2 * np.pi / 2.1), band)
    ink = np.clip((band - 0.15) / 0.45, 0, 1) * 0.86
    ink = np.where(m == TAIL, np.maximum(ink, np.clip(ta - 8.6, 0, 1)), ink)
    ink = np.where(m == HEAD, np.clip((np.sin(local[:, 0] * 46) - 0.35) * 2, 0, 1) * (local[:, 2] < 0.0) * 0.8, ink)
    pale = np.zeros(len(q), F)
    for top, knee, foot, toe, hock in sk["legs"]:                # cream paws, ringed legs
        near_leg = np.minimum(capsule(q, knee, foot if hock is None else hock, 0.06, 0.05), capsule(q, foot, toe, 0.05, 0.05)) < 0.012
        up = q[:, 1] - foot[1]
        ring = np.clip((np.sin(up * 62) - 0.25) * 2.5, 0, 1) * 0.75
        ink = np.where(near_leg & (m == BODY), ring, ink)
        pale = np.where(m == BODY, np.maximum(pale, np.clip(1.4 - capsule(q, foot, toe, 0.03, 0.03) / 0.030, 0, 1)), pale)
    chest = np.clip(1.5 - length((q - F(s[-1] * 0.75 + sk["head"] * 0.25)) / F((1, 1.5, 1))) / 0.15, 0, 1)
    hy = np.radians(sk["hyaw"])
    chest *= np.clip((n[:, 0] * np.sin(hy) + n[:, 2] * np.cos(hy)) * 1.6 - 0.2, 0, 1)
    pale = np.maximum(pale, chest * (m == BODY)) * np.where(m == TAIL, 0, 1)
    base = FUR * (0.80 + 0.40 * noise(local * 30.0))[:, None]
    base = base + (STRIPE - base) * ink[:, None]
    base = base + (CREAM - base) * pale[:, None]
    glow, grin = np.zeros_like(base), np.zeros(len(q), F)
    if HEAD in want:
        hv = head_local(q, sk)
        hc, hg, gr = face_paint(hv, base, sk["shut"])
        inner = np.clip(1.3 - length((np.stack([np.abs(hv[:, 0]), hv[:, 1], hv[:, 2]], -1) - F((0.146, 0.225, 0.03))) / F((0.036, 0.055, 0.05))), 0, 1)[:, None]
        hc = hc + (F((0.60, 0.26, 0.20)) - hc) * np.clip(inner * 2, 0, 1) * (hv[:, 1:2] > 0.16)
        sel = m == HEAD
        base, glow, grin = np.where(sel[:, None], hc, base), np.where(sel[:, None], hg, glow), np.where(sel, gr, 0)

    # Fur: fine tufts break up the normal
    n = n + (np.stack([noise(local * 46.0 + o) for o in (0, 31, 67)], -1) - 0.5) * 0.42 * (1 - grin[:, None])
    n /= np.maximum(length(n)[..., None], 1e-6)
    occ = np.ones(len(q), F)
    for r, amt in ((0.03, 2.4), (0.08, 1.6), (0.16, 1.0)):
        occ -= np.clip(r - field(q + n * r)[0], 0, None) * amt
    occ = np.clip(occ, 0.25, 1)
    key = F((0.52, 0.66, 0.54))
    key /= np.linalg.norm(key)
    lit = (0.80 * np.clip(0.18 + 0.82 * (n @ key), 0, 1))[:, None] * F((1.0, 0.98, 0.98))
    lit = lit + (0.40 * (0.62 + 0.38 * n[:, 1]))[:, None] * F((0.80, 0.84, 1.10))
    lit = lit + (0.20 * np.clip(n @ F((-0.90, 0.05, 0.42)), 0, 1))[:, None] * F((1.25, 0.80, 0.45))
    col = base * lit * occ[:, None] + glow
    # The moon shines from behind: the fur tips turn silver
    rim = (1 - np.clip(n[:, 2], 0, 1)) ** 2.6 * np.clip(0.45 + 0.65 * n[:, 0] + 0.35 * n[:, 1], 0, 1)
    col += (0.42 * rim * (1 - grin))[:, None] * F((1.0, 0.94, 0.90))

    out = np.zeros((h * w, 4), F)
    idx = np.nonzero(todo.ravel())[0][hit]
    out[idx] = np.concatenate([np.clip(col, 0, None), (grin if only_grin else np.ones(len(q), F))[:, None]], -1)
    out = out.reshape(h, w, 4)
    out[..., :3] *= out[..., 3:]
    out = cv2.resize(out, (w // SS, h // SS), interpolation=cv2.INTER_AREA)
    a = out[..., 3]
    c = out[..., :3] / np.maximum(a, 1e-4)[..., None]
    c = np.clip(1.06 * c / (1 + 0.10 * c), 0, 1) ** (1 / 1.55)
    ys, xs = np.nonzero(a > 0.004)
    y0, y1, x0, x1 = max(ys.min() - 1, 0), min(ys.max() + 2, a.shape[0]), max(xs.min() - 1, 0), min(xs.max() + 2, a.shape[1])
    img = np.dstack([c[..., ::-1], a])[y0:y1, x0:x1]
    return np.clip(img * 255 + 0.5, 0, 255).astype(np.uint8), [x0 / TEX + BOX[0], BOX[3] - y0 / TEX]


def airborne(keys):
    """(time, height) at take-off and landing; the same twice when there is no leap."""
    air = next((i for i, k in enumerate(keys) if k[3] is None), None)
    a, b = (keys[0], keys[0]) if air is None else (keys[air - 1], keys[air + 1])
    return (a[0], a[3]), (b[0], b[3])


def behind(keys):
    """First and last frame drawn behind the railing: on the balcony floor and during the leap to or from it."""
    (t0, y0), (t1, y1) = airborne(keys)
    first = 0 if y0 == cat.FLOOR else round(t0 * cat.CLIP_FPS)
    last = round((keys[-1][0] if y1 == cat.FLOOR else t1) * cat.CLIP_FPS)
    return [first, last]


def clip(keys):
    """A 30-frame sequence from key poses; steps depend on the distance covered, so the feet never slide."""
    t = [k[0] for k in keys]
    tracks = {name: PchipInterpolator(t, [{**k[1], **k[7]}[name] for k in keys]) for name in SIT}
    for i, name in ((2, "x"), (4, "yaw"), (5, "hyaw"), (6, "side")):
        tracks[name] = PchipInterpolator(t, [k[i] for k in keys])
    (t0, y0), (t1, y1) = airborne(keys)
    frames, dist, last = [], 0.0, None
    for i in range(round(t[-1] * cat.CLIP_FPS) + 1):
        now = min(i / cat.CLIP_FPS, t[-1])
        p = {name: float(f(now)) for name, f in tracks.items()}
        s = np.clip((now - t0) / max(t1 - t0, 1e-6), 0, 1)
        p["y"] = y0 + (y1 - y0) * s - 4 * cat.HOP * s * (1 - s) if t1 > t0 else y0
        dist += abs(p["x"] - last) / cat.UNIT if last is not None else 0.0
        last = p["x"]
        p["phase"] = dist / 0.655                            # stride length / share of the step on the ground
        frames.append(p)
    return frames


def jobs():
    out = {}
    for perch, yaw, side in (("rail", -25, 1), ("roof", 25, -1)):
        base = dict(SIT, yaw=yaw, side=side, phase=0.0, hyaw=yaw)
        out[f"{perch}_body"] = (base, (BODY,), False)
        for i in range(cat.TAILS):
            out[f"{perch}_tail_{i}"] = (dict(base, sway=2 * i / (cat.TAILS - 1) - 1), (TAIL,), False)
    for i, hy in enumerate(cat.HEAD_YAWS):
        base = dict(SIT, yaw=0, side=1, phase=0.0, hyaw=hy, nf=0.0, nu=0.0)
        out[f"head_{i}"] = (base, (HEAD,), False)
        out[f"shut_{i}"] = (dict(base, shut=1), (HEAD,), False)
        if hy == cat.GRIN_YAW:
            out["grin"] = (base, (HEAD,), True)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "assets")
    ap.add_argument("--sheet", type=Path, help="contact sheet of the frames for checking by eye")
    args = ap.parse_args()
    todo, roots = jobs(), {}
    for name, keys in CLIPS.items():
        frames = clip(keys)
        roots[name] = [[round(p["x"], 2), round(p["y"], 2)] for p in frames]
        todo |= {f"{name}_{i}": (p, (BODY, TAIL, HEAD), False) for i, p in enumerate(frames)}
    with ProcessPoolExecutor() as pool:
        done = dict(zip(todo, pool.map(draw, todo.values(), chunksize=2)))
    # Frames are packed into shelves by height
    width, x, y, shelf, rects = 3072, 0, 0, 0, {}
    for name in sorted(done, key=lambda n: -done[n][0].shape[0]):
        h, w = done[name][0].shape[:2]
        if x + w + 2 > width:
            x, y, shelf = 0, y + shelf + 2, 0
        rects[name] = [x, y, w, h, *(round(v, 4) for v in done[name][1])]
        x, shelf = x + w + 2, max(shelf, h)
    sheet = np.zeros((y + shelf, width, 4), np.uint8)
    for name, (x, y, w, h, *_o) in rects.items():
        sheet[y:y + h, x:x + w] = done[name][0]
    cv2.imwrite(str(args.out / "cat.png"), sheet, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    meta = {"size": [width, sheet.shape[0]], "roots": roots, "behind": {name: behind(CLIPS[name]) for name in ("hide", "emerge", "peek")}, "rects": rects}
    (args.out / "cat.json").write_text(json.dumps(meta, separators=(",", ":")) + "\n")
    print(sheet.shape, len(rects))


if __name__ == "__main__":
    main()
