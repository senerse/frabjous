"""Draws the Mad Hatter made of snow from a 3D model (distance field, ray marching): assets/snow_hatter.png.

Five building stages stand side by side: snow pile, bottom ball, middle ball, head, dressed Hatter.
No outside images are used. The 10/6 on the hat label comes from Tenniel's 1865 drawings. Requires: numpy, opencv.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

W, H, SS = 440, 560, 2                    # output size and supersampling
SPAN = 4.9                                # image height in model units
STAGES = 5
BASE = 0.42                               # distance of the ground line from the bottom (model units)
F = np.float32
SNOW, FELT, BAND, CARD, COAL, CARROT, STICK, BOWTIE, CHINA, TEA, GOLD = range(11)
COLORS = F([(0.90, 0.93, 1.00), (0.050, 0.115, 0.085), (0.42, 0.055, 0.075), (0.86, 0.80, 0.64), (0.030, 0.030, 0.036),
            (0.90, 0.33, 0.06), (0.17, 0.105, 0.07), (0.50, 0.045, 0.08), (0.86, 0.88, 0.93), (0.30, 0.12, 0.04), (0.80, 0.55, 0.20)])
SHINE = F([0.05, 0.06, 0.25, 0.05, 0.6, 0.18, 0.05, 0.30, 0.9, 0.9, 0.8])


def hash3(i):
    i = i.astype(np.int64)
    n = (i[..., 0] * 73856093) ^ (i[..., 1] * 19349663) ^ (i[..., 2] * 83492791)
    n = (n ^ (n >> 13)) * 1274126177 & 0x7FFFFFFF
    return (n & 0xFFFF).astype(F) / 65535.0


def noise(p):
    i = np.floor(p)
    f = p - i
    f = f * f * (3 - 2 * f)
    out = 0.0
    for dx in (0, 1):
        for dy in (0, 1):
            for dz in (0, 1):
                w = (f[..., 0] if dx else 1 - f[..., 0]) * (f[..., 1] if dy else 1 - f[..., 1]) * (f[..., 2] if dz else 1 - f[..., 2])
                out = out + w * hash3(i + F((dx, dy, dz)))
    return out


def length(v):
    return np.sqrt((v * v).sum(-1))


def ellipsoid(p, c, r):
    q = (p - F(c)) / F(r)
    return (length(q) - 1.0) * min(r)


def capsule(p, a, b, ra, rb):
    a, b = F(a), F(b)
    h = np.clip(((p - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    return length(p - a - h[..., None] * (b - a)) - (ra + (rb - ra) * h)


def smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def cone(p, y0, y1, r0, r1, rnd=0.02):
    """Upright closed cylinder whose radius changes towards the top."""
    h = np.clip((p[..., 1] - y0) / (y1 - y0), 0, 1)
    d = np.hypot(p[..., 0], p[..., 2]) - (r0 + (r1 - r0) * h) + rnd
    v = np.abs(p[..., 1] - (y0 + y1) / 2) - (y1 - y0) / 2 + rnd
    return (np.minimum(np.maximum(d, v), 0) + np.hypot(np.maximum(d, 0), np.maximum(v, 0)) - rnd) * 0.93


def tilt(p, c, az, ax):
    """Local coordinates at c, tilted on the z (sideways) and x (forward) axes."""
    q = p - F(c)
    ca, sa, cx, sx = np.cos(az), np.sin(az), np.cos(ax), np.sin(ax)
    x, y = ca * q[..., 0] + sa * q[..., 1], -sa * q[..., 0] + ca * q[..., 1]
    return np.stack([x, cx * y - sx * q[..., 2], sx * y + cx * q[..., 2]], -1)


HAT = ((0.03, 3.12, -0.02), -0.15, -0.10)
CUP = ((1.25, 1.80, 0.64), 0.06, 0.16)


STAGE = STAGES - 1                        # the stage being drawn (set in the worker process)


def field(p):
    """(distance, material)"""
    lump = 0.050 * (noise(p * 3.1) - 0.5) + 0.020 * (noise(p * 9.0) - 0.5)
    body = ellipsoid(p, (0, 0.74, 0), (1.03, 0.90, 0.98)) if STAGE else ellipsoid(p, (0, 0.10, 0), (0.86, 0.42, 0.80))
    if STAGE >= 2:
        body = smin(body, ellipsoid(p, (0.01, 1.78, 0), (0.76, 0.70, 0.73)), 0.10)
    if STAGE >= 3:
        body = smin(body, ellipsoid(p, (0.02, 2.68, 0.02), (0.56, 0.54, 0.54)), 0.07)
    # Snow gathered at its foot
    body = smin(body, ellipsoid(p, (0, -0.02, 0), (1.42, 0.17, 1.25)), 0.22)
    parts = [(body + lump, SNOW)]
    if STAGE < STAGES - 1:
        return parts[0][0], np.zeros(p.shape[:-1], np.int32)

    q = tilt(p, *HAT)
    brim = q.copy()
    brim[..., 1] -= 0.17 * (q[..., 0] / 0.8) ** 2 - 0.05 * (q[..., 2] / 0.8) ** 2     # curled brim
    r = np.hypot(brim[..., 0], brim[..., 2])
    felt = np.hypot(np.maximum(r - 0.80, 0), np.maximum(np.abs(brim[..., 1]) - 0.018, 0)) - 0.022
    crown = cone(q, 0.0, 1.06, 0.45, 0.60, 0.05)
    parts.append((np.minimum(felt * 0.85, crown), FELT))
    parts.append((cone(q, 0.03, 0.27, 0.475, 0.508, 0.02), BAND))
    # Snow fallen on the brim and the crown
    cap = np.minimum(ellipsoid(q, (0, 1.05, 0), (0.55, 0.085, 0.55)), ellipsoid(brim, (0.52, 0.020, 0.34), (0.20, 0.040, 0.15)))
    parts.append((np.minimum(cap, ellipsoid(brim, (-0.50, 0.020, 0.36), (0.17, 0.034, 0.13))) + 0.5 * lump, SNOW))
    k = tilt(q, (0.25, 0.36, 0.475), -0.13, 0.12)
    k = np.stack([np.cos(0.45) * k[..., 0] - np.sin(0.45) * k[..., 2], k[..., 1], np.sin(0.45) * k[..., 0] + np.cos(0.45) * k[..., 2]], -1)
    e = np.abs(k) - F((0.165, 0.20, 0.008))
    parts.append((length(np.maximum(e, 0)) + np.minimum(e.max(-1), 0) - 0.006, CARD))

    coal = np.minimum(ellipsoid(p, (-0.185, 2.80, 0.50), (0.072, 0.082, 0.06)), ellipsoid(p, (0.225, 2.80, 0.50), (0.060, 0.070, 0.06)))
    for i, a in enumerate(np.linspace(-0.82, 0.82, 7)):                               # crooked smile
        x = 0.30 * np.sin(a)
        coal = np.minimum(coal, ellipsoid(p, (0.02 + x, 2.60 - 0.17 * np.cos(a) + 0.035 * (i / 6.0), 0.52 - 0.32 * x * x), (0.034, 0.032, 0.035)))
    for y, z in ((2.02, 0.71), (1.74, 0.755), (1.46, 0.73)):
        coal = np.minimum(coal, ellipsoid(p, (0.01, y, z), (0.062, 0.062, 0.05)))
    parts.append((coal + 0.012 * (noise(p * 22.0) - 0.5), COAL))
    parts.append((capsule(p, (0.02, 2.68, 0.48), (-0.16, 2.63, 1.00), 0.088, 0.018) + 0.006 * np.sin(p[..., 2] * 60.0), CARROT))

    # Bow tie
    b = tilt(p, (0.02, 2.215, 0.66), 0.06, 0.0)
    wing = np.abs(b[..., 0])
    bow = np.maximum(wing - 0.40, np.hypot(b[..., 1] / (0.05 + 0.50 * wing), b[..., 2] / 0.11) * 0.09 - 0.075)
    parts.append((np.minimum((bow - 0.012 + 0.008 * np.sin(wing * 48.0)) * 0.55, ellipsoid(b, (0, 0, 0.03), (0.078, 0.092, 0.09))), BOWTIE))

    # Twig arms
    stick = capsule(p, (0.40, 1.92, 0.10), (1.02, 1.62, 0.50), 0.052, 0.038)
    for a, c, ra, rb in (((1.02, 1.62, 0.50), (1.25, 1.755, 0.64), 0.038, 0.028), ((1.25, 1.755, 0.64), (1.52, 1.79, 0.74), 0.024, 0.013), ((1.06, 1.645, 0.53), (1.02, 1.83, 0.80), 0.022, 0.013),
                         ((-0.42, 1.80, 0.08), (-1.16, 2.30, 0.24), 0.050, 0.034), ((-1.16, 2.30, 0.24), (-1.36, 2.66, 0.28), 0.030, 0.014),
                         ((-1.16, 2.30, 0.24), (-1.50, 2.40, 0.30), 0.026, 0.012), ((-1.02, 2.19, 0.21), (-1.06, 2.52, 0.24), 0.022, 0.011)):
        stick = np.minimum(stick, capsule(p, a, c, ra, rb))
    parts.append((stick + 0.012 * (noise(p * F((16.0, 16.0, 16.0))) - 0.5), STICK))

    # Teacup and saucer
    t = tilt(p, *CUP)
    rr = np.hypot(t[..., 0], t[..., 2])
    bowl = np.maximum(np.abs(length(t * F((1, 1.0, 1)) - F((0, 0.27, 0))) - 0.262) - 0.014, t[..., 1] - 0.27)
    foot = cone(t, -0.03, 0.03, 0.12, 0.10, 0.01)
    saucer = np.hypot(np.maximum(rr - 0.35, 0), t[..., 1] + 0.03 - 0.10 * (rr / 0.35) ** 3) - 0.014
    h = np.stack([t[..., 0] - 0.30, t[..., 1] - 0.14, t[..., 2]], -1)
    handle = np.hypot(np.hypot(h[..., 0], h[..., 1]) - 0.085, h[..., 2]) - 0.020
    parts.append((np.minimum(np.minimum(bowl, foot), np.minimum(saucer * 0.8, np.maximum(handle, 0.235 - rr))), CHINA))
    parts.append((np.maximum(rr - 0.245, np.abs(t[..., 1] - 0.225) - 0.006), TEA))
    parts.append((np.hypot(rr - 0.262, t[..., 1] - 0.272) - 0.010, GOLD))

    d = np.stack([v for v, _ in parts], -1)
    j = d.argmin(-1)
    return np.take_along_axis(d, j[..., None], -1)[..., 0], F([m for _, m in parts])[j].astype(np.int32)


def normal(p, e=0.0035):
    k = F([(1, -1, -1), (-1, -1, 1), (-1, 1, -1), (1, 1, 1)])
    n = sum(v * field(p + v * e)[0][..., None] for v in k)
    return n / np.maximum(length(n)[..., None], 1e-6)


def shadow(p, light, far=3.2):
    t = np.full(p.shape[:-1], 0.05, F)
    res = np.ones_like(t)
    for _ in range(26):
        d = field(p + light * t[..., None])[0]
        res = np.minimum(res, np.clip(9.0 * d / t, 0, 1))
        t = np.minimum(t + np.clip(d, 0.035, 0.30), far)
    return res


def card_ink():
    img = np.zeros((200, 165), np.uint8)
    for text, y, s, w in (("In this", 38, 0.95, 2), ("Style", 74, 0.95, 2), ("10/6", 150, 2.0, 5)):
        size = cv2.getTextSize(text, cv2.FONT_HERSHEY_COMPLEX, s, w)[0]
        cv2.putText(img, text, ((165 - size[0]) // 2, y), cv2.FONT_HERSHEY_COMPLEX, s, 255, w, cv2.LINE_AA)
    return cv2.GaussianBlur(img, (0, 0), 0.8).astype(F) / 255.0


def render_rows(job):
    global STAGE
    STAGE, y0, y1 = job
    u = (np.arange(W * SS, dtype=F) + 0.5) / (H * SS) * SPAN - SPAN * W / H / 2
    v = SPAN - BASE - (np.arange(y0, y1, dtype=F) + 0.5) / (H * SS) * SPAN
    x, y = np.meshgrid(u, v)
    pitch = 0.16                                                   # the camera looks slightly from above
    f = F((0, -np.sin(pitch), -np.cos(pitch)))
    up = F((0, np.cos(pitch), -np.sin(pitch)))
    o = F((0, 0, 0)) + x[..., None] * F((1, 0, 0)) + y[..., None] * up - f * 5.0
    t = np.full(x.shape, 2.2, F)
    hit, mat = np.zeros(x.shape, bool), np.zeros(x.shape, np.int32)
    live = np.ones(x.shape, bool)
    for _ in range(110):
        idx = np.nonzero(live)
        if not len(idx[0]):
            break
        d, m = field(o[idx] + f * t[idx][..., None])
        done = d < 0.0022
        hit[idx], mat[idx] = done, m
        t[idx] += np.where(done, 0, d * 0.80)
        live[idx] = ~done & (t[idx] < 8.5)
    out = np.zeros((*x.shape, 4), F)
    idx = np.nonzero(hit)
    if not len(idx[0]):
        return out
    p, m = o[idx] + f * t[idx][..., None], mat[idx]
    n = normal(p)
    base = COLORS[m].copy()
    snow = m == SNOW
    # Surface with snow grains
    e = 0.012
    g = np.stack([noise((p + F(a) * e) * 34.0) - noise((p - F(a) * e) * 34.0) for a in np.eye(3)], -1)
    n = np.where(snow[..., None], n - 0.20 * g, n)
    n /= length(n)[..., None]
    q = tilt(p, *HAT)
    k = tilt(q, (0.25, 0.36, 0.475), -0.13, 0.12)
    kx = np.cos(0.45) * k[..., 0] - np.sin(0.45) * k[..., 2]
    ink = card_ink()[np.clip(((0.20 - k[..., 1]) / 0.40 * 200).astype(int), 0, 199), np.clip(((kx + 0.165) / 0.33 * 165).astype(int), 0, 164)]
    base = np.where((m == CARD)[..., None], base * (1 - 0.86 * ink[..., None]), base)
    b = tilt(p, (0.02, 2.215, 0.66), 0.06, 0.0)
    dots = np.hypot((b[..., 0] * 9.0 + 0.5) % 1 - 0.5, (b[..., 1] * 9.0 + 0.5) % 1 - 0.5) < 0.23
    base = np.where(((m == BOWTIE) & dots)[..., None], F((0.86, 0.74, 0.46)), base)
    base = np.where((m == FELT)[..., None], base * (0.8 + 0.4 * noise(p * 40.0))[..., None], base)

    occ = np.ones(len(p), F)
    for i, h in enumerate((0.05, 0.12, 0.24, 0.42)):
        occ -= np.clip(h - field(p + n * h)[0], 0, None) * (1.5, 1.0, 0.62, 0.36)[i]
    occ = np.clip(occ, 0.16, 1)
    ground = np.clip((p[..., 1] + 0.1) / 0.5, 0.45, 1)
    key = F((0.52, 0.66, 0.54)) / np.linalg.norm((0.52, 0.66, 0.54))       # moon: top right
    warm_l, warm_r = F((-0.92, 0.22, 0.30)) / 0.99, F((0.95, 0.10, 0.10)) / 0.96
    lam = lambda l, wrap: np.clip(((n @ l) + wrap) / (1 + wrap), 0, 1)     # noqa: E731
    wrap = np.where(snow, 0.28, 0.0)
    light = (0.72 * lam(key, wrap) * shadow(p + n * 0.02, key))[..., None] * F((0.92, 0.97, 1.08))
    light = light + (0.36 * occ * (0.62 + 0.38 * n[..., 1]) * ground)[..., None] * F((0.72, 0.80, 1.12))
    light = light + (0.20 * lam(warm_l, 0.1) * occ)[..., None] * F((1.30, 0.70, 0.34)) + (0.10 * lam(warm_r, 0.0) * occ)[..., None] * F((1.30, 0.70, 0.34))
    col = base * light
    hv = key - f
    hv = hv / np.linalg.norm(hv)
    col = col + (SHINE[m] * np.clip(n @ hv, 0, 1) ** 46 * 0.55 * occ)[..., None]
    rim = np.clip(1 + (n @ f), 0, 1) ** 3
    col = col + (rim * occ * np.where(snow, 0.10, 0.12))[..., None] * F((0.7, 0.82, 1.15))
    # The snow spreading on the ground ends softly at its edge
    edge = np.clip((p[..., 1] - 0.012) / 0.07, 0, 1)
    out[idx] = np.concatenate([np.clip(col, 0, None), np.where(snow, edge, 1.0)[..., None]], -1)
    return out


def main():
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=root / "assets")
    out = ap.parse_args().out
    step = 32
    jobs = [(k, y, min(y + step, H * SS)) for k in range(STAGES) for y in range(0, H * SS, step)]
    with ProcessPoolExecutor(8) as pool:
        rows = np.concatenate(list(pool.map(render_rows, jobs)), 0)
    sheet = []
    for k in range(STAGES):
        img = rows[k * H * SS:(k + 1) * H * SS]
        a = cv2.resize(img[..., 3], (W, H), interpolation=cv2.INTER_AREA)
        c = cv2.resize(img[..., :3] * img[..., 3:], (W, H), interpolation=cv2.INTER_AREA) / np.maximum(a, 1e-4)[..., None]
        c = np.clip(1.06 * c / (1 + 0.10 * c), 0, 1) ** (1 / 1.55)
        if k == 0:                                                 # only the lowest stage casts a shadow on the path
            yy, xx = np.mgrid[0:H, 0:W].astype(F)
            gy, gx = H * (1 - BASE / SPAN), W / 2 - 8
            s = 0.55 * np.exp(-(((xx - gx) / 150) ** 2 + ((yy - gy - 4) / 22) ** 2) ** 1.3)
            s *= np.clip(np.minimum(np.minimum(xx, W - 1 - xx) / 40, (H - 1 - yy) / 14), 0, 1)
            total = a + s * (1 - a)
            c, a = c * (a / np.maximum(total, 1e-4))[..., None], total
        sheet.append(np.dstack([c[..., ::-1], a]))
    png = np.clip(np.hstack(sheet) * 255 + 0.5, 0, 255).astype(np.uint8)
    cv2.imwrite(str(out / "snow_hatter.png"), png, [cv2.IMWRITE_PNG_COMPRESSION, 9])


if __name__ == "__main__":
    main()
