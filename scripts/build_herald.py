"""Draws the parts of the diamond guard (the trumpeter) from a 3D model: assets/herald.png.

No outside images are used. The part boxes are in src/frabjous/herald.py. Requires: numpy, opencv.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from build_snow_hatter import F, capsule, ellipsoid, length, noise, smin  # noqa: E402
from frabjous import herald  # noqa: E402

SS = 3
RED, GOLD, SKIN, HAIR, CARD, BLACK, WHITE, DARK, BLUSH = range(9)
COLORS = F([(0.46, 0.025, 0.040), (0.86, 0.54, 0.15), (0.80, 0.50, 0.38), (0.70, 0.44, 0.13), (0.84, 0.79, 0.70),
            (0.025, 0.022, 0.028), (0.92, 0.92, 0.92), (0.16, 0.012, 0.02), (0.82, 0.36, 0.28)])
SHINE = F([0.10, 0.95, 0.14, 0.30, 0.10, 0.35, 0.8, 0.06, 0.16])


def yaw(p, deg, c=(0, 0, 0)):
    """Local coordinates rotated around the vertical axis at c (positive: faces left)."""
    q = p - F(c)
    a, b = np.cos(np.radians(deg)), np.sin(np.radians(deg))
    return np.stack([a * q[..., 0] + b * q[..., 2], q[..., 1], -b * q[..., 0] + a * q[..., 2]], -1)


def rbox(q, half, r):
    e = np.abs(q) - F(half) + r
    return length(np.maximum(e, 0)) + np.minimum(e.max(-1), 0) - r


def ring(q, radius, thick, y=0.0):
    return np.hypot(np.hypot(q[..., 0], q[..., 2]) - radius, q[..., 1] - y) - thick


CARD_YAW, CARD_C, CARD_HALF = 24, (0.02, 2.22, 0.14), (0.72, 0.98, 0.055)


def torso(p):
    q = yaw(p, CARD_YAW, CARD_C)
    parts = [(rbox(q, CARD_HALF, 0.05), CARD)]
    edge = rbox(q, (0.74, 1.00, 0.03), 0.03)
    parts.append((np.maximum(edge, -rbox(q, (0.695, 0.955, 0.2), 0.03)), GOLD))
    suit = smin(ellipsoid(p, (0.08, 2.45, -0.18), (0.60, 0.95, 0.34)), ellipsoid(p, (0.05, 1.42, -0.08), (0.52, 0.30, 0.36)), 0.15)
    suit = np.maximum(suit, q[..., 2] + 0.02)                 # the body stays behind the card
    suit = np.minimum(suit, capsule(p, (0.02, 3.12, -0.06), (0.0, 3.36, 0.0), 0.20, 0.17))
    # The far arm, hand on hip
    suit = np.minimum(suit, capsule(p, (0.60, 2.98, -0.12), (1.10, 2.38, -0.20), 0.150, 0.115))
    suit = np.minimum(suit, capsule(p, (1.10, 2.38, -0.20), (0.76, 1.92, 0.02), 0.115, 0.095))
    parts.append((suit, RED))
    parts.append((ellipsoid(p, (0.70, 1.86, 0.06), (0.13, 0.11, 0.12)), RED))
    cuff = capsule(p, (0.86, 2.06, -0.05), (0.80, 1.98, -0.01), 0.135, 0.135)
    collar = np.minimum(ring(p - F((0.01, 3.17, 0.02)), 0.27, 0.05), ring(p - F((0.01, 3.09, 0.03)), 0.38, 0.035))
    gold = np.minimum(np.minimum(cuff, collar), np.minimum(ellipsoid(p, (0.62, 3.04, -0.08), (0.24, 0.17, 0.24)), ellipsoid(p, (-0.52, 3.02, 0.14), (0.20, 0.14, 0.20))))
    parts.append((gold, GOLD))
    return parts


HEAD_YAW, HEAD_C = 48, (0.0, 3.72, 0.0)


def head_part(p, blow):
    q = yaw(p, HEAD_YAW, HEAD_C)
    x, y = q[..., 0], q[..., 1]
    m = np.stack([np.abs(x), y, q[..., 2]], -1)
    face = smin(ellipsoid(q, (0, 0.04, 0.02), (0.335, 0.37, 0.35)), ellipsoid(q, (0, -0.27, 0.15), (0.17, 0.17, 0.17)), 0.13)
    face = smin(face, ellipsoid(m, (0.19, -0.09, 0.22), (0.13, 0.11, 0.12) if not blow else (0.185, 0.165, 0.175)), 0.06)
    parts = [(face, SKIN)]
    nose = smin(ellipsoid(q, (0, -0.02, 0.44), (0.066, 0.075, 0.10)), capsule(q, (0, 0.12, 0.34), (0, 0.0, 0.42), 0.035, 0.045), 0.04)
    parts.append((nose, SKIN))
    parts.append((ellipsoid(m, (0.235, -0.08, 0.262), (0.075, 0.065, 0.075)) + (0.0 if not blow else -0.062), BLUSH))
    parts.append((ellipsoid(m, (0.135, 0.095, 0.315), (0.072, 0.060 if not blow else 0.030, 0.045)), WHITE))
    parts.append((ellipsoid(m, (0.130, 0.090, 0.352), (0.030, 0.036 if not blow else 0.020, 0.018)), BLACK))
    brow = capsule(m, (0.055, 0.165, 0.385), (0.235, 0.235, 0.29), 0.024, 0.016)
    stache = np.minimum(capsule(m, (0.02, -0.125, 0.425), (0.17, -0.155, 0.375), 0.038, 0.030), capsule(m, (0.17, -0.155, 0.375), (0.285, -0.075, 0.315), 0.028, 0.010))
    beard = capsule(q, (0, -0.33, 0.30), (0, -0.52, 0.32), 0.050, 0.012)
    parts.append((np.minimum(np.minimum(brow, stache), beard), BLACK))
    if blow:                                                 # lips gripping the mouthpiece
        parts.append((ellipsoid(q, (0, -0.205, 0.40), (0.055, 0.045, 0.06)), BLUSH))
    hair = np.maximum(ellipsoid(q, (0, 0.06, -0.06), (0.40, 0.40, 0.385)), np.minimum(q[..., 2] - 0.10, 9))
    curl = np.hypot(np.hypot(m[..., 1] + 0.24, q[..., 2] - 0.02) - 0.075, np.maximum(np.abs(m[..., 0] - 0.33) - 0.09, 0)) - 0.055
    parts.append((np.minimum(hair + 0.010 * np.sin(q[..., 1] * 60), curl), HAIR))
    # Red headdress widening upwards, with golden bands
    h = q - F((0, 0.20, -0.02))
    hr, hy = np.hypot(h[..., 0], h[..., 2]), h[..., 1]
    rad = 0.375 + 0.16 * np.clip(hy / 0.72, 0, 1)
    cap = np.maximum(hr - rad, np.abs(hy - 0.36) - 0.36) * 0.93 - 0.01
    parts.append((cap, RED))
    parts.append((np.minimum(np.maximum(np.abs(hr - rad) - 0.028, np.abs(hy - 0.055) - 0.062), np.maximum(np.abs(hr - rad) - 0.028, np.abs(hy - 0.69) - 0.042)) * 0.9 - 0.008, GOLD))
    a = np.arctan2(h[..., 0], h[..., 2])
    a = (a + np.pi / 5) % (2 * np.pi / 5) - np.pi / 5
    pip = np.abs(a * rad) / 0.115 + np.abs(hy - 0.37) / 0.17 - 1.0
    parts.append((np.maximum(np.abs(hr - rad) - 0.020, pip * 0.08), GOLD))
    return parts


def thigh(p):
    return [(capsule(p, (0.05, 1.42, 0), (0.05, 0.76, 0), 0.200, 0.145), RED)]


def shin(p):
    leg = capsule(p, (0.05, 0.76, 0), (0.05, 0.16, 0), 0.140, 0.095)
    shoe = smin(ellipsoid(p, (-0.02, 0.085, 0.02), (0.20, 0.095, 0.13)), capsule(p, (-0.12, 0.075, 0.03), (-0.46, 0.10, 0.06), 0.075, 0.022), 0.05)
    return [(leg, RED), (np.maximum(shoe, -0.005 - p[..., 1]), DARK), (ring(p - F((0.05, 0.62, 0)), 0.135, 0.034), GOLD), (ring(p - F((0.04, 0.20, 0)), 0.10, 0.026), GOLD)]


def upper(p):
    return [(capsule(p, (0, 0, 0), (0, -herald.UPPER, 0), 0.155, 0.115), RED), (ellipsoid(p, (0, 0.03, 0.02), (0.195, 0.165, 0.19)), GOLD)]


def fore(p):
    L = herald.FORE
    fist = smin(ellipsoid(p, (0, -L, 0.03), (0.115, 0.115, 0.13)), ellipsoid(p, (0.05, -L - 0.03, 0.10), (0.08, 0.07, 0.06)), 0.05)
    for i in range(4):
        fist = np.minimum(fist, ellipsoid(p, (-0.075 + 0.05 * i, -L - 0.055, 0.115), (0.030, 0.062, 0.045)))
    return [(capsule(p, (0, 0, 0), (0, -L + 0.12, 0), 0.115, 0.095), RED), (fist, WHITE), (ring(p - F((0, -L + 0.17, 0)), 0.095, 0.045), GOLD)]


def trumpet(p):
    s = -p[..., 0]
    r = np.hypot(p[..., 1], p[..., 2])
    flare = 0.040 + 0.375 * np.clip((s - 2.62) / 0.84, 0, 1) ** 3.2
    tube = np.maximum(np.abs(r - flare) - 0.012, np.abs(s - 1.78) - 1.68) * 0.60
    solid = np.maximum(r - 0.045, np.abs(s - 1.40) - 1.30)
    mouth = np.maximum(r - (0.035 + 0.055 * np.clip((0.16 - s) / 0.14, 0, 1)), np.abs(s - 0.13) - 0.13) * 0.8
    q = np.stack([p[..., 0], p[..., 1] + 0.17, p[..., 2]], -1)
    low = capsule(q, (-0.80, 0, 0), (-2.35, 0, 0), 0.036, 0.036)
    for cx, sgn in ((0.80, 1), (2.35, -1)):                  # the bends at both ends
        u = np.stack([s - cx, p[..., 1] + 0.085], -1)
        bend = np.hypot(np.hypot(u[..., 0], u[..., 1]) - 0.085, p[..., 2]) - 0.036
        low = np.minimum(low, np.maximum(bend, sgn * (s - cx)))
    out = np.minimum(np.minimum(tube, solid), np.minimum(mouth, low))
    for at, rr in ((0.30, 0.062), (0.78, 0.066), (2.40, 0.066), (3.445, 0.415)):
        out = np.minimum(out, np.hypot(r - rr + 0.012, s - at) - 0.022)
    return [(out, GOLD), (np.hypot(np.maximum(np.abs(s - 0.55) - 0.10, 0), np.maximum(r - 0.052, 0)) - 0.012, DARK)]


MODELS = {"torso": torso, "head": lambda p: head_part(p, False), "head_blow": lambda p: head_part(p, True), "thigh": thigh, "shin": shin, "upper": upper, "fore": fore, "trumpet": trumpet}


def card_art():
    """Ace of diamonds: border line, large diamond, A and small diamond in the corners (0: card, 1: red)."""
    w, h = 432, 588
    img = np.zeros((h, w), np.uint8)
    dia = lambda c, a, b: cv2.fillPoly(img, [np.int32([(c[0], c[1] - b), (c[0] + a, c[1]), (c[0], c[1] + b), (c[0] - a, c[1])])], 255, cv2.LINE_AA)  # noqa: E731
    cv2.rectangle(img, (22, 22), (w - 22, h - 22), 110, 3, cv2.LINE_AA)
    dia((w // 2, h // 2), 92, 128)
    for flip in (0, 1):
        cv2.putText(img, "A", (44, 112), cv2.FONT_HERSHEY_COMPLEX, 2.5, 255, 9, cv2.LINE_AA)
        dia((72, 158), 24, 33)
        img = cv2.rotate(img, cv2.ROTATE_180)
    return cv2.GaussianBlur(img, (0, 0), 1.2).astype(F) / 255


def render(job):
    name, y0, y1 = job
    x0, b0, x1, b1 = herald.BOXES[name]
    k = herald.TEX_UNIT * SS
    w = round((x1 - x0) * herald.TEX_UNIT) * SS
    x, y = np.meshgrid(x0 + (np.arange(w, dtype=F) + 0.5) / k, b1 - (np.arange(y0, y1, dtype=F) + 0.5) / k)
    model = MODELS[name]

    def field(q):
        parts = model(q)
        d = np.stack([v for v, _ in parts], -1)
        j = d.argmin(-1)
        return np.take_along_axis(d, j[..., None], -1)[..., 0], np.int32([m for _, m in parts])[j]

    p = np.stack([x, y, np.full_like(x, 1.5)], -1).astype(F)
    live, hit, mat = np.ones(x.shape, bool), np.zeros(x.shape, bool), np.zeros(x.shape, np.int32)
    for _ in range(120):
        idx = np.nonzero(live)
        if not len(idx[0]):
            break
        d, m = field(p[idx])
        done = d < 0.0022
        hit[idx], mat[idx] = done, m
        p[(*idx, np.full(len(idx[0]), 2))] -= np.where(done, 0, d * 0.75)
        live[idx] = ~done & (p[idx][..., 2] > -1.6)
    out = np.zeros((*x.shape, 4), F)
    if not hit.any():
        return out
    q, m = p[hit], mat[hit]
    tet = F([(1, -1, -1), (-1, -1, 1), (-1, 1, -1), (1, 1, 1)])
    n = sum(v * field(q + v * 0.004)[0][..., None] for v in tet)
    n /= np.maximum(length(n)[..., None], 1e-6)
    base = COLORS[m].copy()
    if name == "torso":
        c = yaw(q, CARD_YAW, CARD_C)
        art = card_art()
        ink = art[np.clip(((0.98 - c[..., 1]) / 1.96 * art.shape[0]).astype(int), 0, art.shape[0] - 1), np.clip(((c[..., 0] + 0.72) / 1.44 * art.shape[1]).astype(int), 0, art.shape[1] - 1)]
        ink = np.where((m == CARD) & (c[..., 2] > 0.03), ink, 0)[..., None]
        base = base * (1 - ink) + F((0.50, 0.03, 0.045)) * ink
    grain = np.where(m == CARD, 0.05, 0.24)
    base *= (1.0 - grain / 2 + grain * noise(q * 26.0))[..., None]
    occ = np.ones(len(q), F)
    for h, a in ((0.04, 1.8), (0.10, 1.2), (0.20, 0.8)):
        occ -= np.clip(h - field(q + n * h)[0], 0, None) * a
    occ = np.clip(occ, 0.2, 1)
    key = F((-0.50, 0.66, 0.56)) / np.linalg.norm((0.50, 0.66, 0.56))   # mirrored in the scene: the moon is on the right
    warm = F((0.90, 0.10, 0.42)) / np.linalg.norm((0.90, 0.10, 0.42))
    sh, t = np.ones(len(q), F), np.full(len(q), 0.05, F)
    for _ in range(18):
        d = field(q + n * 0.015 + key * t[..., None])[0]
        sh = np.minimum(sh, np.clip(9 * d / t, 0, 1))
        t += np.clip(d, 0.03, 0.2)
    lit = (0.74 * np.clip(n @ key, 0, 1) * sh)[..., None] * F((0.94, 0.98, 1.08))
    lit = lit + (0.34 * occ * (0.6 + 0.4 * n[..., 1]))[..., None] * F((0.76, 0.82, 1.12))
    lit = lit + (0.42 * np.clip(n @ warm, 0, 1) * occ)[..., None] * F((1.30, 0.74, 0.38))
    col = base * lit
    hv = key + F((0, 0, 1))
    hv /= np.linalg.norm(hv)
    col += (SHINE[m] * np.clip(n @ hv, 0, 1) ** 50 * 0.55 * occ)[..., None]
    metal = (m == GOLD)[..., None]                           # brass: reflection of the horizon line
    refl = 2 * n[..., 2:] * n - F((0, 0, 1))
    env = np.clip(0.5 + 0.5 * np.sin(refl[..., 1] * 5.0 + 0.6), 0, 1) * occ
    col = np.where(metal, col * 0.70 + base * (0.62 * env ** 1.6)[..., None], col)
    col += ((1 - np.clip(n[..., 2], 0, 1)) ** 3 * 0.10 * occ)[..., None] * F((0.7, 0.82, 1.15))
    out[hit] = np.concatenate([np.clip(col, 0, None), np.ones((len(q), 1), F)], -1)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "assets")
    out = ap.parse_args().out
    size = {n: (round((b[2] - b[0]) * herald.TEX_UNIT), round((b[3] - b[1]) * herald.TEX_UNIT)) for n, b in herald.BOXES.items()}
    jobs = [(n, y, min(y + 24 * SS, h * SS)) for n, (_w, h) in size.items() for y in range(0, h * SS, 24 * SS)]
    rows = {n: [] for n in size}
    with ProcessPoolExecutor(8) as pool:
        for job, img in zip(jobs, pool.map(render, jobs)):
            rows[job[0]].append(img)
    sheet, left = np.zeros((herald.ATLAS_H, herald.ATLAS_W, 4), F), 0
    for n, (w, h) in size.items():
        img = np.concatenate(rows[n], 0)
        a = cv2.resize(img[..., 3], (w, h), interpolation=cv2.INTER_AREA)
        c = cv2.resize(img[..., :3], (w, h), interpolation=cv2.INTER_AREA) / np.maximum(a, 1e-4)[..., None]
        c = np.clip(1.06 * c / (1 + 0.10 * c), 0, 1) ** (1 / 1.55)
        # Keep transparent neighbouring pixels from darkening the edge
        hole = (a < 0.02).astype(np.uint8)
        c8 = cv2.inpaint((c * 255).astype(np.uint8), cv2.dilate(hole, None) & (a < 0.5).astype(np.uint8) & cv2.dilate(1 - hole, np.ones((5, 5), np.uint8)), 2, cv2.INPAINT_TELEA)
        sheet[:h, left:left + w] = np.dstack([c8[..., ::-1].astype(F) / 255, a])
        left += w
    cv2.imwrite(str(out / "herald.png"), np.clip(sheet * 255 + 0.5, 0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 9])


if __name__ == "__main__":
    main()
