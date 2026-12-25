"""Draws the stone balcony on the right of the tower from a 3D model: assets/balcony.png (rear railing | front | snow).

No outside images are used. The dimensions are in src/frabjous/herald.py. Requires: numpy, opencv.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import sys

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from build_herald import rbox  # noqa: E402
from build_snow_hatter import F, capsule, ellipsoid, length, noise  # noqa: E402
from frabjous import herald  # noqa: E402

SS = 3
STONE, IRON, GOLD, SNOW = range(4)
COLORS = F([(0.150, 0.150, 0.265), (0.030, 0.030, 0.050), (0.62, 0.40, 0.13), (0.62, 0.68, 0.98)])
SHINE = F([0.03, 0.25, 0.7, 0.03])
LEFT, RIGHT, DEPTH = -1.34, 1.38, 0.66
TILT = 0.13                                # eye level is below the balcony: seen slightly from underneath


def rails(p, z):
    """One run of railing: corner posts, top/bottom rails, iron bars and golden diamonds."""
    stone = 9.0
    for x in (LEFT, RIGHT):
        q = p - F((x, 0.50, z))
        stone = np.minimum(stone, np.minimum(rbox(q, (0.105, 0.52, 0.105), 0.02), rbox(q - F((0, 0.52, 0)), (0.145, 0.05, 0.145), 0.02)))
    mid, half = (LEFT + RIGHT) / 2, (RIGHT - LEFT) / 2
    stone = np.minimum(stone, rbox(p - F((mid, 0.95, z)), (half, 0.055, 0.085), 0.025))
    iron = rbox(p - F((mid, 0.10, z)), (half, 0.022, 0.03), 0.01)
    step = 2 * half / 12
    i = np.clip(np.round((p[..., 0] - LEFT) / step), 1, 11)
    x = p[..., 0] - LEFT - i * step
    iron = np.minimum(iron, np.maximum(np.hypot(x, p[..., 2] - z) - 0.020, np.abs(p[..., 1] - 0.5) - 0.45))
    d = np.maximum((np.abs(x) / 0.070 + np.abs(p[..., 1] - 0.52) / 0.115 - 1) * 0.055, np.abs(p[..., 2] - z) - 0.028)
    gold = np.where(i % 2 == 0, d, 9.0)
    for x in (LEFT, RIGHT):
        gold = np.minimum(gold, np.minimum(length(p - F((x, 1.20, z))) - 0.105, capsule(p, (x, 1.05, z), (x, 1.36, z), 0.045, 0.012)))
    return stone, iron, gold


def model(p, layer):
    if layer == 0:
        s, i, g = rails(p, -DEPTH)
        return [(s, STONE), (i, IRON), (g, GOLD)]
    s, i, g = rails(p, DEPTH)
    # Left side railing
    s = np.minimum(s, rbox(p - F((LEFT, 0.95, 0)), (0.085, 0.055, DEPTH), 0.025))
    for z in (-0.33, 0.0, 0.33):
        i = np.minimum(i, np.maximum(np.hypot(p[..., 0] - LEFT, p[..., 2] - z) - 0.020, np.abs(p[..., 1] - 0.5) - 0.45))
    slab = rbox(p - F((0.35, -0.12, 0)), (1.85, 0.125, 0.84), 0.035)
    slab = np.minimum(slab, rbox(p - F((0.40, -0.31, 0)), (1.78, 0.075, 0.76), 0.04))
    # Curved brackets that thicken towards the tower
    x, y = p[..., 0], p[..., 1]
    sweep = -0.36 - 1.25 * np.clip((x + 0.95) / 2.75, 0, 1) ** 1.9
    for z in (-0.50, 0.50):
        b = np.maximum(np.maximum(y + 0.34, (sweep - y) * 0.62), np.maximum(np.abs(p[..., 2] - z) - 0.13, x - 2.20))
        slab = np.minimum(slab, b - 0.015)
    seam = np.minimum(np.abs((x + 0.20) % 0.62 - 0.31), 0.02) - 0.02      # stone joints
    slab = slab - 0.45 * seam * (np.abs(y + 0.12) < 0.13)
    s = np.minimum(s, slab) + 0.014 * (noise(p * 9.0) - 0.5) + 0.006 * (noise(p * 27.0) - 0.5)
    out = [(s, STONE), (i, IRON), (g, GOLD)]
    if layer == 2:
        lump = 0.030 * (noise(p * 6.0) - 0.5)
        top = capsule(p, (LEFT, 1.005, DEPTH), (RIGHT, 1.005, DEPTH), 0.062, 0.062)
        top = np.minimum(top, capsule(p, (LEFT, 1.005, -DEPTH), (LEFT, 1.005, DEPTH), 0.062, 0.062))
        top = np.minimum(top, rbox(p - F((0.35, 0.02, 0.76)), (1.84, 0.050, 0.09), 0.045))
        for x0 in (LEFT, RIGHT):
            top = np.minimum(top, np.minimum(ellipsoid(p, (x0, 1.29, DEPTH), (0.090, 0.050, 0.090)), ellipsoid(p, (x0, 1.08, DEPTH), (0.155, 0.045, 0.155))))
        out.append((top + lump, SNOW))
    return out


def render(job):
    layer, y0, y1 = job
    x0, b0, x1, b1 = herald.BALCONY_BOX
    k = herald.TEX_UNIT * SS
    w = round((x1 - x0) * herald.TEX_UNIT) * SS
    x, y = np.meshgrid(x0 + (np.arange(w, dtype=F) + 0.5) / k, b1 - (np.arange(y0, y1, dtype=F) + 0.5) / k)
    f, up = F((0, np.sin(TILT), -np.cos(TILT))), F((0, np.cos(TILT), np.sin(TILT)))
    p = (x[..., None] * F((1, 0, 0)) + y[..., None] * up - f * 2.2).astype(F)

    def field(q):
        parts = model(q, layer)
        d = np.stack([v for v, _ in parts], -1)
        j = d.argmin(-1)
        return np.take_along_axis(d, j[..., None], -1)[..., 0], np.int32([m for _, m in parts])[j]

    live, hit, mat = np.ones(x.shape, bool), np.zeros(x.shape, bool), np.zeros(x.shape, np.int32)
    for _ in range(130):
        idx = np.nonzero(live)
        if not len(idx[0]):
            break
        d, m = field(p[idx])
        done = d < 0.0025
        hit[idx], mat[idx] = done, m
        p[idx] += f * np.where(done, 0, d * 0.75)[..., None]
        live[idx] = ~done & (p[idx][..., 2] > -1.7)
    out = np.zeros((*x.shape, 4), F)
    if not hit.any():
        return out
    q, m = p[hit], mat[hit]
    tet = F([(1, -1, -1), (-1, -1, 1), (-1, 1, -1), (1, 1, 1)])
    n = sum(v * field(q + v * 0.004)[0][..., None] for v in tet)
    n /= np.maximum(length(n)[..., None], 1e-6)
    base = COLORS[m] * (0.80 + 0.40 * noise(q * 7.0) * np.where(m == STONE, 1, 0.5))[..., None]
    occ = np.ones(len(q), F)
    for h, a in ((0.05, 1.8), (0.13, 1.3), (0.28, 0.8)):
        occ -= np.clip(h - field(q + n * h)[0], 0, None) * a
    occ = np.clip(occ, 0.2, 1)
    key = F((-0.30, 0.78, 0.55)) / np.linalg.norm((0.30, 0.78, 0.55))
    sh, t = np.ones(len(q), F), np.full(len(q), 0.05, F)
    for _ in range(18):
        d = field(q + n * 0.015 + key * t[..., None])[0]
        sh = np.minimum(sh, np.clip(9 * d / t, 0, 1))
        t += np.clip(d, 0.03, 0.2)
    lit = (0.62 * np.clip(n @ key, 0, 1) * sh)[..., None] * F((0.96, 0.98, 1.06)) + (0.42 * occ * (0.62 + 0.38 * n[..., 1]))[..., None] * F((0.92, 0.92, 1.08))
    # Warm light from the lantern tree below
    glow = F((-0.45, -0.80, 0.40)) / np.linalg.norm((-0.45, -0.80, 0.40))
    lit = lit + (0.20 * np.clip(n @ glow, 0, 1) * occ)[..., None] * F((1.4, 0.75, 0.35))
    col = base * lit
    hv = key - f
    hv /= np.linalg.norm(hv)
    col += (SHINE[m] * np.clip(n @ hv, 0, 1) ** 40 * 0.4 * occ)[..., None]
    alpha = np.ones((len(q), 1), F) if layer < 2 else (m == SNOW)[..., None].astype(F)
    out[hit] = np.concatenate([np.clip(col, 0, None) * alpha, alpha], -1)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "assets")
    out = ap.parse_args().out
    b = herald.BALCONY_BOX
    w, h = round((b[2] - b[0]) * herald.TEX_UNIT), round((b[3] - b[1]) * herald.TEX_UNIT)
    jobs = [(k, y, min(y + 16 * SS, h * SS)) for k in range(3) for y in range(0, h * SS, 16 * SS)]
    rows = [[], [], []]
    with ProcessPoolExecutor(8) as pool:
        for job, img in zip(jobs, pool.map(render, jobs)):
            rows[job[0]].append(img)
    sheet = []
    for r in rows:
        img = np.concatenate(r, 0)
        a = cv2.resize(img[..., 3], (w, h), interpolation=cv2.INTER_AREA)
        c = cv2.resize(img[..., :3], (w, h), interpolation=cv2.INTER_AREA)
        # Keep transparent neighbours from darkening the edge: spread the colour outwards
        soft_a, soft_c = cv2.GaussianBlur(a, (0, 0), 1.5), cv2.GaussianBlur(c, (0, 0), 1.5)
        c = np.where((a > 0.02)[..., None], c / np.maximum(a, 1e-4)[..., None], soft_c / np.maximum(soft_a, 1e-4)[..., None])
        sheet.append(np.dstack([(np.clip(c, 0, 1) ** (1 / 1.55))[..., ::-1], a]))
    cv2.imwrite(str(out / "balcony.png"), np.clip(np.hstack(sheet) * 255 + 0.5, 0, 255).astype(np.uint8), [cv2.IMWRITE_PNG_COMPRESSION, 9])


if __name__ == "__main__":
    main()
