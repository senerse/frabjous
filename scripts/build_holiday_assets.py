"""Makes the New Year decorations: assets/holiday.png (decorations) and assets/holiday_glow.png (bulb glow; alpha = twinkle phase).

Everything is drawn by code; no outside images are used. Positions are 2560x1440 scene pixels. Requires: numpy, opencv.
"""

import argparse
from pathlib import Path

import cv2
import numpy as np

X0, Y0, RW, RH = 730, 520, 1100, 570     # region in the scene (same as in holiday.py)
K = 4                                    # supersampling
rng = np.random.default_rng(2027)
WARM, RED, GREEN, BLUE = (1.0, 0.60, 0.20), (1.0, 0.20, 0.13), (0.35, 0.95, 0.42), (0.36, 0.58, 1.0)

# Fir garland along the arch frame; light strings and curly trees
ARCH = [(1210, 862), (1210, 800), (1212, 722), (1222, 668), (1246, 620), (1283, 583),
        (1320, 620), (1343, 668), (1353, 722), (1355, 800), (1355, 862)]
CURL_L = [(762, 742), (780, 692), (830, 656), (885, 651), (930, 670), (964, 720), (964, 760), (930, 802), (886, 800), (853, 770), (853, 736), (885, 713)]
CURL_R = [(1794, 742), (1770, 692), (1725, 663), (1675, 655), (1630, 670), (1598, 712), (1593, 745), (1611, 780), (1643, 800), (1680, 785), (1702, 746), (1676, 718)]
WIRES = [((1152, 557), (962, 716), 46), ((1415, 557), (1599, 706), 46)]
TREE = (1532, 1040, 300, 96)             # base x, base y, height, half width at the bottom


def smooth_path(points, step=1.0):
    p = np.float32(points)
    out = []
    for i in range(len(p) - 1):
        a, b, c, d = p[max(i - 1, 0)], p[i], p[i + 1], p[min(i + 2, len(p) - 1)]
        n = max(2, int(np.linalg.norm(c - b) / step))
        for u in np.linspace(0, 1, n, endpoint=False):
            out.append(0.5 * (2 * b + (c - a) * u + (2 * a - 5 * b + 4 * c - d) * u * u + (3 * b - a - 3 * c + d) * u ** 3))
    return np.array(out + [p[-1]])


class Layer:
    """Premultiplied RGB + alpha canvas (supersampled)."""

    def __init__(self):
        self.rgb = np.zeros((RH * K, RW * K, 3), np.float32)
        self.a = np.zeros((RH * K, RW * K), np.float32)

    def px(self, p):
        return int(round((p[0] - X0) * K * 16)), int(round((p[1] - Y0) * K * 16))

    def line(self, p, q, color, width):
        w = max(1, int(round(width * K)))
        cv2.line(self.rgb, self.px(p), self.px(q), color, w, cv2.LINE_8, 4)
        cv2.line(self.a, self.px(p), self.px(q), 1.0, w, cv2.LINE_8, 4)

    def puffy(self, polys, color, bulge, light=(-0.45, -0.70, 0.55), spec=0.5):
        """Give a closed shape volume from its distance field (ribbon, bauble, box)."""
        m = np.zeros(self.a.shape, np.uint8)
        for poly in polys:
            cv2.fillPoly(m, [np.int32([self.px(p) for p in poly])], 255, cv2.LINE_8, 4)
        x, y, w, h = cv2.boundingRect(m)
        s = np.s_[max(0, y - 2):y + h + 2, max(0, x - 2):x + w + 2]
        mm = m[s] > 0
        d = np.minimum(cv2.distanceTransform(m[s], cv2.DIST_L2, 5) / (bulge * K), 1.0)
        z = cv2.GaussianBlur(np.sqrt(1 - (1 - d) ** 2) * bulge * K, (0, 0), 0.25 * bulge * K)
        gy, gx = np.gradient(z)
        n = np.dstack([-gx, -gy, np.ones_like(z)])
        n /= np.linalg.norm(n, axis=2, keepdims=True)
        lv = np.float32(light) / np.linalg.norm(light)
        dif = np.clip((n * lv).sum(2), 0, 1)
        hv = lv + np.float32([0, 0, 1])
        hi = np.clip((n * (hv / np.linalg.norm(hv))).sum(2), 0, 1) ** 40
        c = np.float32(color) * (0.24 + 0.86 * dif)[..., None] + spec * hi[..., None] * np.float32([1.0, 0.92, 0.82])
        self.rgb[s] = np.where(mm[..., None], c, self.rgb[s])
        self.a[s] = np.where(mm, 1.0, self.a[s])

    def ball(self, c, r, color):
        t = np.linspace(0, 2 * np.pi, 40)
        self.puffy([[(c[0] + r * np.cos(v), c[1] + r * np.sin(v)) for v in t]], color, r, spec=0.8)

    def result(self):
        a = cv2.resize(self.a, (RW, RH), interpolation=cv2.INTER_AREA)
        c = cv2.resize(self.rgb * self.a[..., None], (RW, RH), interpolation=cv2.INTER_AREA) / np.maximum(a, 1e-4)[..., None]
        return np.clip(c, 0, 1), a


def needles(layer, p, along, length, count, tone):
    """Needles on both sides of a branch point, slanting towards the tip."""
    base = np.arctan2(along[1], along[0])
    for _ in range(count):
        ang = base + rng.choice((-1, 1)) * rng.uniform(0.25, 1.05)
        l = length * rng.uniform(0.6, 1.15)
        t = tone * rng.uniform(0.62, 1.30)
        col = (0.085 * t + 0.02, 0.215 * t + 0.02, 0.165 * t + 0.025)
        layer.line(p, (p[0] + l * np.cos(ang), p[1] + l * np.sin(ang)), col, 0.55)


def garland(layer, path, thick):
    for depth in (0.45, 0.75, 1.1):
        for i in range(0, len(path) - 1, 2):
            d = path[min(i + 3, len(path) - 1)] - path[max(i - 3, 0)]
            d = d / (np.linalg.norm(d) + 1e-6)
            n = np.array((-d[1], d[0]))
            p = path[i] + n * rng.uniform(-0.30, 0.30) * thick
            needles(layer, p, d if rng.random() < 0.65 else -d, thick * 0.62, 5, depth)


def fir(layer, bulbs):
    bx, by, height, half = TREE
    layer.line((bx, by + 2), (bx, by - 40), (0.10, 0.065, 0.055), 9)
    levels = 30
    for lv in range(levels):
        u = lv / (levels - 1)
        y = by - 22 - (height - 34) * u ** 0.93
        w = half * (1 - u) ** 0.88 * (1.0 + 0.12 * np.sin(lv * 2.4)) + 3
        k = max(11, int(30 * (1 - u) + 6))
        turns = np.sort(rng.uniform(0, 2 * np.pi, k))
        for th in sorted(turns, key=np.sin):              # the ones at the back first
            front = np.sin(th)
            reach = w * rng.uniform(0.80, 1.10)
            tip = np.array((bx + reach * np.cos(th), y + (0.30 - 0.20 * (1 - u) ** 6) * reach + 0.17 * reach * front))
            root = np.array((bx, y - 4))
            nodes = max(4, int(reach / 5))
            prev = root
            for s in range(1, nodes + 1):
                v = s / nodes
                p = root + (tip - root) * v + np.array((0, 0.16 * reach * (v * v - v) * 1.4))
                d = p - prev
                d = d / (np.linalg.norm(d) + 1e-6)
                side = 1.0 - 0.22 * np.cos(th)            # the left side faces away from the moonlight, the right is a little lighter
                tone = (0.30 + 0.95 * v ** 1.6) * (0.62 + 0.38 * front) * (2 - side)
                needles(layer, p, d, 5.0 + 3.2 * (1 - u), 5, tone)
                prev = p
            if front > -0.05 and rng.random() < 0.20:
                bulbs.append((*tip, WARM if rng.random() < 0.72 else (RED, GREEN, BLUE)[rng.integers(3)], 1.0))
    # Baubles
    placed = []
    for _ in range(900):
        u = rng.uniform(0.03, 0.86)
        w = half * (1 - u) ** 0.88
        x, y = bx + rng.uniform(-0.88, 0.88) * w, by - 14 - (height - 34) * u ** 0.93 + 0.2 * w
        if all(np.hypot(x - a, y - b) > 23 for a, b in placed):
            placed.append((x, y))
            col = ((0.62, 0.055, 0.060), (0.74, 0.50, 0.17), (0.58, 0.60, 0.68), (0.62, 0.055, 0.060))[len(placed) % 4]
            layer.ball((x, y), 4.6 - 1.4 * u, col)
    top = (bx, by - height - 2)
    star = [(top[0] + (12 if i % 2 == 0 else 5) * np.sin(i * np.pi / 5), top[1] - (12 if i % 2 == 0 else 5) * np.cos(i * np.pi / 5)) for i in range(10)]
    layer.puffy([star], (0.95, 0.70, 0.27), 6.5, spec=0.12)
    bulbs.append((*top, WARM, 1.9))


def gift(layer, x, y, w, h, color, ribbon):
    layer.puffy([[(x, y), (x + w, y), (x + w, y - h), (x, y - h)]], color, 3.0, spec=0.10)
    layer.puffy([[(x - 1.5, y - h + 1), (x + w + 1.5, y - h + 1), (x + w + 1.5, y - h - 6), (x - 1.5, y - h - 6)]], tuple(c * 1.15 for c in color), 2.4, spec=0.12)
    layer.puffy([[(x + w * 0.42, y), (x + w * 0.58, y), (x + w * 0.58, y - h - 6), (x + w * 0.42, y - h - 6)]], ribbon, 2.0, spec=0.35)
    bow(layer, (x + w * 0.5, y - h - 7), 0.34, ribbon, tails=False)


def bow(layer, c, s, color, tails=True):
    def shape(points, mirror):
        pts = smooth_path([(c[0] + (-px if mirror else px) * s, c[1] + py * s) for px, py in points], 0.5)
        return [tuple(p) for p in pts]
    if tails:
        for m in (False, True):
            layer.puffy([shape([(2, 2), (10, 18), (13, 36), (17, 52), (26, 44), (23, 28), (16, 10), (4, 0)], m)], tuple(v * 0.80 for v in color), 4.5 * s)
    for m in (False, True):
        layer.puffy([shape([(0, 0), (12, -14), (27, -17), (34, -7), (31, 7), (18, 9), (0, 2)], m)], color, 7.5 * s)
        layer.puffy([shape([(8, -3), (17, -8), (26, -8), (27, -1), (18, 2), (8, -1)], m)], tuple(v * 0.35 for v in color), 3.0 * s, spec=0.1)
    layer.ball(c, 5.6 * s, tuple(v * 1.05 for v in color))


def main():
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=root / "assets")
    out = ap.parse_args().out
    layer, bulbs = Layer(), []

    for a, b, sag in WIRES:
        a, b = np.float32(a), np.float32(b)
        pts = [a + (b - a) * u + np.float32((0, 4 * sag * u * (1 - u))) for u in np.linspace(0, 1, 60)]
        for p, q in zip(pts, pts[1:]):
            layer.line(p, q, (0.045, 0.040, 0.060), 1.2)
        for i in range(4, 58, 5):
            bulbs.append((pts[i][0], pts[i][1] + 5, WARM, 1.35))
    for curl in (CURL_L, CURL_R):
        path = smooth_path(curl)
        across = np.sin(np.arange(len(path)) / 9.0) * 7.0  # wire wound around the branch
        for i in range(len(path) - 1):
            d = path[i + 1] - path[i]
            n = np.array((-d[1], d[0])) / (np.linalg.norm(d) + 1e-6)
            path[i] = path[i] + n * across[i]
        for i in range(6, len(path) - 1, 21):
            bulbs.append((*path[i], WARM, 0.95))

    arch = smooth_path(ARCH)
    garland(layer, arch, 17.0)
    for i in range(12, len(arch) - 6, 23):
        side = rng.uniform(-5, 5)
        if abs(arch[i][0] - 1283) > 26:
            bulbs.append((arch[i][0] + side, arch[i][1] + rng.uniform(-3, 3), WARM, 0.95))
    for i in range(24, len(arch) - 6, 46):
        if abs(arch[i][0] - 1283) > 34:
            layer.ball(arch[i] + rng.uniform(-4, 4, 2), 4.2, (0.66, 0.050, 0.055) if (i // 46) % 2 else (0.76, 0.52, 0.18))
    bow(layer, (1283, 588), 0.92, (0.62, 0.035, 0.050))

    fir(layer, bulbs)
    bx, by = TREE[:2]
    gift(layer, bx - 62, by + 15, 34, 24, (0.46, 0.045, 0.060), (0.78, 0.55, 0.20))
    gift(layer, bx + 22, by + 18, 28, 30, (0.10, 0.17, 0.36), (0.70, 0.70, 0.76))
    for x, y, col, s in bulbs:                              # lamp sockets
        if s < 1.5:
            layer.line((x, y - 2.6 * min(s, 1.3)), (x, y), (0.05, 0.06, 0.05), 1.6)
            layer.ball((x, y + 1.4 * s), 1.9 * s, tuple(0.75 * v for v in col))      # the glass, for when they are not lit

    rgb, alpha = layer.result()
    # Soft shadow of the tree and gifts on the ground
    yy, xx = np.mgrid[Y0:Y0 + RH, X0:X0 + RW].astype(np.float32)
    shade = 0.62 * np.exp(-(((xx - bx) / 82) ** 2 + ((yy - by - 9) / 13) ** 2) ** 1.4)
    total = alpha + shade * (1 - alpha)
    rgb = rgb * (alpha / np.maximum(total, 1e-4))[..., None]

    glow, phase, best = np.zeros((RH, RW, 3), np.float32), np.zeros((RH, RW), np.float32), np.zeros((RH, RW), np.float32)
    for x, y, col, s in bulbs:
        d2 = (xx - x) ** 2 + (yy - y) ** 2
        core = np.exp(-d2 / (2 * (1.7 * s) ** 2))
        halo = 0.40 * np.exp(-d2 / (2 * (5.5 * s) ** 2)) + 0.085 * np.exp(-np.sqrt(d2) / (13.0 * s))
        glow += core[..., None] * (0.25 + 0.75 * np.float32(col)) + halo[..., None] * np.float32(col)
        near = d2 < np.where(best > 0, best, 1e9)
        phase[near], best[near] = rng.random(), d2[near]
    glow = 1 - np.exp(-1.15 * glow)
    q = [cv2.IMWRITE_PNG_COMPRESSION, 9]
    cv2.imwrite(str(out / "holiday.png"), np.dstack([rgb[..., ::-1], total]).clip(0, 1).__mul__(255).round().astype(np.uint8), q)
    cv2.imwrite(str(out / "holiday_glow.png"), np.dstack([glow[..., ::-1], np.maximum(phase, 1 / 255)]).clip(0, 1).__mul__(255).round().astype(np.uint8), q)
    print(f"{len(bulbs)} ampul")


if __name__ == "__main__":
    main()
