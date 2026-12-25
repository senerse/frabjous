#!/usr/bin/env python3
"""Makes the scene layers from the 4K illustration (a development tool only).

Required packages: numpy, opencv-python-headless, pymatting (the application itself does not
need them; the output files come ready in assets/).

Outputs (2560x1440):
  scene_fg.jpg   foreground with the sky colour removed from its edges
  sky_plate.jpg  sky with the silhouette, moon, lantern and flame traces erased
  scene_clean.jpg  the two combined (for the CPU fallback and previews)
  sky_mask.png   R: sky alpha | G: guard mask | B: depth of surfaces that hold snow
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

W, H = 2560, 1440
SKY_BOTTOM = 960  # there is no sky below this row
BAND = 5          # radius of the edge strip for alpha matting (px)

FLAMES = (((331, 364), (30, 52)), ((2208, 366), (32, 56)))
GROUND_FLAMES = (((739, 1060), (15, 25)), ((1837, 1058), (15, 25)))
LANTERNS = (((1002, 654), (42, 40)), ((1516, 704), (48, 46)), ((1736, 617), (30, 26)),
            ((1822, 646), (28, 34)))
MOON = ((1567, 251), 128)
# Parchment: (x0, x1, y0, top of stretch zone, bottom of stretch zone, y1) and how far it is lengthened
SCROLL = (1150, 1416, 880, 916, 981, 1022)
SCROLL_GROW = 30

# Thin pointed tips: (x, y_top, y_bottom, half width of the uncertain zone)
SPIRES = ((1177, 238, 296, 9), (1389, 234, 296, 9), (1244, 143, 180, 7), (1321, 140, 178, 7),
          (1284, 14, 60, 10))
# Certain sky / certain foreground rectangles that GrabCut misses (x0, y0, x1, y1)
SKY_HINTS = ((281, 430, 290, 480), (358, 555, 383, 566), (2268, 480, 2276, 506),
             (2200, 566, 2226, 590), (1434, 790, 1440, 820), (1448, 850, 1462, 880), (1790, 660, 1838, 676),
             (1440, 878, 1450, 900), (700, 645, 710, 672))
FG_HINTS = ((680, 650, 690, 688), (694, 690, 704, 720))
LOOSE = ((1080, 740, 1200, 930), (1380, 740, 1500, 930), (260, 0, 400, 600), (2150, 0, 2300, 620),
         (700, 560, 1000, 920), (1560, 560, 1860, 920), (500, 400, 540, 480),
         (930, 740, 1130, 900), (1440, 740, 1700, 900), (560, 600, 760, 740))


def _ellipse(radius):
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))


def _blob(shapes, grow=0):
    m = np.zeros((H, W), np.uint8)
    for center, axes in shapes:
        cv2.ellipse(m, center, (axes[0] + grow, axes[1] + grow), 0, 0, 360, 1, -1)
    return m


def push_pull(img, valid):
    """Fill invalid pixels softly with a multi-scale average."""
    levels = [(img.astype(np.float32) * valid[..., None], valid.astype(np.float32))]
    while min(levels[-1][1].shape) > 4:
        c, w = levels[-1]
        levels.append((cv2.pyrDown(c), cv2.pyrDown(w)))
    acc = levels[-1][0] / np.maximum(levels[-1][1][..., None], 1e-4)
    for c, w in reversed(levels[:-1]):
        up = cv2.pyrUp(acc, dstsize=(w.shape[1], w.shape[0]))
        a = np.clip(w, 0, 1)[..., None]
        acc = c / np.maximum(w[..., None], 1e-4) * a + up * (1 - a)
    return acc


def segment_sky(img, seed_mask):
    seed = (seed_mask > 127).astype(np.uint8)
    lab = np.where(seed > 0, cv2.GC_PR_BGD, cv2.GC_PR_FGD).astype(np.uint8)
    lab[cv2.erode(seed, _ellipse(9)) > 0] = cv2.GC_BGD
    lab[cv2.dilate(seed, _ellipse(9)) == 0] = cv2.GC_FGD
    for x0, y0, x1, y1 in LOOSE:
        r = lab[y0:y1, x0:x1]
        r[r == cv2.GC_BGD] = cv2.GC_PR_BGD
        r[r == cv2.GC_FGD] = cv2.GC_PR_FGD
    for x0, y0, x1, y1 in SKY_HINTS:
        lab[y0:y1, x0:x1] = cv2.GC_BGD
    for x0, y0, x1, y1 in FG_HINTS:
        lab[y0:y1, x0:x1] = cv2.GC_FGD
    out = lab.copy()
    for x0, x1 in ((0, 700), (600, 1200), (1080, 1480), (1400, 1960), (1860, W)):
        sub = lab[:SKY_BOTTOM, x0:x1].copy()
        cv2.grabCut(img[:SKY_BOTTOM, x0:x1], sub, None, np.zeros((1, 65)), np.zeros((1, 65)), 5,
                    cv2.GC_INIT_WITH_MASK)
        a, b = x0 + (50 if x0 else 0), x1 - (50 if x1 < W else 0)
        out[:SKY_BOTTOM, a:b] = sub[:, a - x0:b - x0]
    sky = np.isin(out, (cv2.GC_BGD, cv2.GC_PR_BGD)).astype(np.uint8)
    sky[SKY_BOTTOM:] = 0
    # Clear small islands and holes left by the paint/lanterns
    before = sky.copy()
    for value, limit in ((1, 260), (0, 900)):
        n, lbl, stats, _ = cv2.connectedComponentsWithStats((sky == value).astype(np.uint8), connectivity=4)
        for i in range(1, n):
            if stats[i, cv2.CC_STAT_AREA] < limit:
                sky[lbl == i] = 1 - value
    return sky, ((sky == 1) & (before == 0)).astype(np.uint8)


def _solve_tile(args):
    from pymatting import estimate_alpha_cf, estimate_foreground_ml
    img, trimap = args
    if not ((trimap > 0) & (trimap < 1)).any() or trimap.min() == trimap.max():
        alpha = trimap.copy()
    else:
        alpha = estimate_alpha_cf(img, trimap)
    fg, bg = estimate_foreground_ml(img, alpha, return_background=True)
    return alpha, fg, bg


def matte(img, sky):
    """Solve closed-form alpha + pure foreground colour in the edge strip."""
    tri = np.full((H, W), 0.5, np.float64)
    tri[cv2.erode(sky, _ellipse(BAND)) > 0] = 0.0
    tri[cv2.dilate(sky, _ellipse(BAND)) == 0] = 1.0
    for x, y0, y1, half in SPIRES:
        tri[y0 - 6:y1, x - half:x + half + 1] = 0.5
        tri[y0:y1, x:x + 1] = 1.0
    f = img[..., ::-1].astype(np.float64) / 255.0
    pad, step = 24, 320
    jobs, spots = [], []
    for y in range(0, SKY_BOTTOM + 40, step):
        for x in range(0, W, step):
            ya, yb, xa, xb = max(0, y - pad), min(H, y + step + pad), max(0, x - pad), min(W, x + step + pad)
            jobs.append((f[ya:yb, xa:xb].copy(order="C"), tri[ya:yb, xa:xb].copy(order="C")))
            spots.append((y, min(H, y + step), x, min(W, x + step), ya, xa))
    alpha, fg = tri.copy(), f.copy()
    with ProcessPoolExecutor(max_workers=8) as pool:
        for (y0, y1, x0, x1, ya, xa), (al, fo, _bg) in zip(spots, pool.map(_solve_tile, jobs)):
            s = np.s_[y0 - ya:y1 - ya, x0 - xa:x1 - xa]
            alpha[y0:y1, x0:x1], fg[y0:y1, x0:x1] = al[s], fo[s]
    alpha = np.clip((alpha - 0.04) / 0.92, 0, 1)
    return alpha.astype(np.float32), (fg[..., ::-1] * 255).astype(np.float32)


def membrane(img, valid, scale=4, steps=1800):
    """Fill gaps with a seamless membrane tangent to the surroundings (Laplace)."""
    size = (W // scale, H // scale)
    w = cv2.resize(valid.astype(np.float32), size, interpolation=cv2.INTER_AREA)
    c = cv2.resize(img.astype(np.float32) * valid[..., None], size, interpolation=cv2.INTER_AREA)
    known = (w > 0.6)[..., None]
    base = np.where(known, c / np.maximum(w[..., None], 1e-3), 0)
    cur = np.where(known, base, push_pull(base, known[..., 0].astype(np.uint8)))
    for _ in range(steps):
        cur = np.where(known, base, cv2.blur(cur, (3, 3)))
    return cv2.resize(cur, (W, H), interpolation=cv2.INTER_CUBIC)


def build_sky_plate(img, alpha, specks):
    valid = (cv2.erode((alpha < 0.02).astype(np.uint8), _ellipse(8)) > 0).astype(np.uint8)
    valid[SKY_BOTTOM:] = 0
    holes = _blob(LANTERNS) | _blob(FLAMES, 10) | cv2.dilate(specks, _ellipse(12))
    cv2.circle(holes, MOON[0], MOON[1], 1, -1)
    valid[holes > 0] = 0
    fill = membrane(img, valid)
    # Do not leave the moon's gap as a flat blur: add the mirrored texture of the clouds on the left
    (mx, my), r = MOON
    size = r + 40
    dx, dy = 640, 175
    donor = img.astype(np.float32)[dy - size:dy + size, dx - size:dx + size][:, ::-1]
    detail = donor - cv2.GaussianBlur(donor, (0, 0), 40)
    fill[my - size:my + size, mx - size:mx + size] += detail
    fill += np.random.default_rng(7).normal(0, 1.1, (H, W, 1)).astype(np.float32)
    # Soft transition from the valid pixels to the fill
    keep = np.clip(cv2.distanceTransform(valid, cv2.DIST_L2, 5) / 26.0, 0, 1)[..., None]
    return np.clip(img * keep + fill * (1 - keep), 0, 255)


def extend_scroll(img):
    """Lengthen the date parchment downwards without distorting its corners and rolls."""
    x0, x1, y0, ya, yb, y1 = SCROLL
    src = img[y0:y1, x0:x1].copy()
    lab = np.full(src.shape[:2], cv2.GC_BGD, np.uint8)
    lab[6:-10, 9:-9] = cv2.GC_PR_FGD
    lab[32:-28, 22:-22] = cv2.GC_FGD
    cv2.grabCut(src, lab, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_MASK)
    a = np.isin(lab, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8)
    a = cv2.morphologyEx(cv2.morphologyEx(a, cv2.MORPH_CLOSE, _ellipse(4)), cv2.MORPH_OPEN, _ellipse(2))
    a = cv2.GaussianBlur(a.astype(np.float32), (0, 0), 0.9)

    def stretch(m):
        mid = cv2.resize(m[ya - y0:yb - y0], (x1 - x0, yb - ya + SCROLL_GROW), interpolation=cv2.INTER_CUBIC)
        return np.concatenate([m[:ya - y0], mid, m[yb - y0:]], axis=0)

    tall, mask = stretch(src).astype(np.float32), np.clip(stretch(a), 0, 1)
    out = img.astype(np.float32)
    area = out[y0:y1 + SCROLL_GROW, x0:x1]
    shadow = cv2.GaussianBlur(np.roll(mask, 5, axis=0), (0, 0), 7)[..., None]
    # The shadow is added only to the newly lengthened lower part (the original shadow is already at the top)
    ramp = np.clip((np.arange(area.shape[0]) - (yb - y0)) / 30.0, 0, 1)[:, None, None]
    area *= 1 - 0.55 * shadow * ramp
    area[:] = tall * mask[..., None] + area * (1 - mask[..., None])
    return np.clip(out, 0, 255).astype(np.uint8)


def guard_mask(img):
    """Separate the two playing-card guards with GrabCut (including sword/spear)."""
    lab = np.full((H, W), cv2.GC_BGD, np.uint8)
    body = {
        "red": [(0, 1130), (95, 760), (170, 640), (290, 560), (390, 590), (430, 540), (500, 415), (700, 480),
                (660, 590), (600, 700), (610, 780), (560, 860), (700, 880), (690, 950), (560, 950), (470, 1000),
                (440, 1200), (500, 1400), (330, 1440), (0, 1440)],
        "black": [(2560, 1130), (2500, 760), (2380, 590), (2330, 560), (2210, 610), (2210, 540), (2105, 465), (2094, 408),
                  (1900, 520), (1970, 600), (1990, 690), (1990, 780), (2050, 870), (1890, 860), (1900, 950),
                  (2050, 945), (2110, 1000), (2150, 1130), (2090, 1400), (2300, 1440), (2560, 1440)],
    }
    core = {
        "red": [[(380, 640), (560, 760), (420, 1130), (170, 1040)], [(520, 440), (670, 510), (590, 680), (490, 600)],
                [(110, 1200), (180, 1150), (110, 1400), (50, 1400)], [(350, 1150), (420, 1150), (420, 1360), (350, 1360)],
                [(140, 680), (300, 610), (330, 680), (190, 790)], [(520, 880), (680, 890), (680, 930), (540, 930)],
                [(515, 425), (560, 420), (690, 505), (640, 570), (505, 500)], [(560, 740), (600, 745), (590, 800), (565, 810)]],
        "black": [[(2060, 740), (2240, 650), (2440, 1050), (2170, 1110)], [(1930, 520), (2085, 435), (2130, 580), (2010, 670)],
                  [(2160, 1180), (2220, 1130), (2240, 1370), (2160, 1370)], [(2430, 1160), (2500, 1200), (2550, 1400), (2490, 1400)],
                  [(2300, 640), (2440, 690), (2470, 760), (2360, 760)], [(1920, 880), (2040, 890), (2030, 930), (1920, 930)],
                  [(1912, 505), (2085, 415), (2105, 490), (1970, 565)], [(2000, 740), (2030, 740), (2045, 800), (2010, 780)]],
    }
    for poly in body.values():
        cv2.fillPoly(lab, [np.array(poly)], cv2.GC_PR_FGD)
    for polys in core.values():
        for poly in polys:
            cv2.fillPoly(lab, [np.array(poly)], cv2.GC_FGD)
    # Spear shafts and heads
    for shaft, head in (
        (((528, 1400), (800, 440)), [(845, 238), (905, 350), (880, 470), (815, 515), (760, 545), (780, 420), (680, 405), (790, 360)]),
        (((2048, 1390), (1790, 380)), [(1757, 236), (1810, 370), (1922, 408), (1825, 420), (1850, 540), (1780, 515), (1705, 450), (1725, 335)]),
    ):
        cv2.line(lab, shaft[0], shaft[1], cv2.GC_PR_FGD, 34)
        cv2.line(lab, shaft[0], shaft[1], cv2.GC_FGD, 8)
        cv2.fillPoly(lab, [np.array(head)], cv2.GC_PR_FGD)
    for x0, x1 in ((0, 940), (1660, W)):
        sub = lab[:, x0:x1].copy()
        cv2.grabCut(img[:, x0:x1], sub, None, np.zeros((1, 65)), np.zeros((1, 65)), 5, cv2.GC_INIT_WITH_MASK)
        lab[:, x0:x1] = sub
    g = np.isin(lab, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8)
    g = cv2.morphologyEx(g, cv2.MORPH_CLOSE, _ellipse(4))
    return cv2.morphologyEx(g, cv2.MORPH_OPEN, _ellipse(2))


def snow_ledges(solid, depth):
    """Snow-holding depth, falling from the top edge downwards (1→0)."""
    solid = solid.astype(bool)
    dist = np.full((H, W), 1e6, np.float32)
    run = np.full(W, 1e6, np.float32)
    for y in range(H):
        open_above = ~solid[y - 1] if y else np.zeros(W, bool)
        run = np.where(solid[y] & open_above, 0.0, run + 1.0)
        dist[y] = np.where(solid[y], run, 1e6)
    # No snow on steep side edges: measure the horizontal support of the top edge
    top = ((dist < 1).astype(np.float32))
    support = cv2.blur(cv2.dilate(top, np.ones((9, 1), np.uint8)), (17, 1))
    slope = np.zeros((H, W), np.float32)
    carry = np.zeros(W, np.float32)
    for y in range(H):
        carry = np.where(dist[y] < 1, support[y], carry)
        slope[y] = carry
    flat = np.clip((slope - 0.35) / 0.5, 0, 1)
    return np.clip(1 - dist / depth, 0, 1) * flat


# Painted lights (2560x1440): fireflies erased completely when they go out (x, y, r)
FIREFLIES = [
    (623, 823, 13), (849, 843, 13), (1021, 854, 12), (936, 953, 10), (935, 1068, 21), (1982, 818, 17),
    (1458, 925, 10), (1467, 943, 11), (1505, 921, 9), (1573, 930, 10), (1519, 983, 11), (1741, 1056, 12),
    (1726, 1012, 10), (1448, 899, 9), (1060, 943, 9), (1081, 943, 8), (1496, 959, 9), (1716, 866, 9), (1468, 916, 8),
    (1101, 1029, 9), (1474, 1046, 9), (1487, 1032, 7),
]
# Lanterns whose glass goes dark (x, y, half width, half height)
LAMPS = [
    (725, 811, 17, 22), (1011, 916, 20, 27), (1682, 846, 18, 25), (1626, 930, 11, 14),
    (1585, 963, 11, 15), (892, 900, 10, 12), (1091, 891, 11, 14),
]


def lights_off(fg, guards):
    """Daytime foreground: puts out the painted light of the mushrooms, lanterns and fireflies."""
    src = fg.astype(np.uint8)
    lit = src @ np.array([0.114, 0.587, 0.299]) / 255
    dots = np.zeros((H, W), np.uint8)
    for x, y, r in FIREFLIES:
        cv2.circle(dots, (x, y), r, 1, -1)
    img = cv2.inpaint(src, dots, 7, cv2.INPAINT_TELEA).astype(np.float32) / 255
    # Light halos: return to the colour of the mist around them
    for x, y, rad in [(x, y, r * 3.0) for x, y, r in FIREFLIES] + [(x, y, 2.6 * hh) for x, y, _hw, hh in LAMPS]:
        m = int(rad * 2)
        sl = (slice(max(0, y - m), min(H, y + m)), slice(max(0, x - m), min(W, x + m)))
        yy, xx = np.mgrid[sl]
        d = np.hypot(xx - x, yy - y) / rad
        patch = img[sl]
        cool = patch[(d > 1.2) & (patch[..., 0] > patch[..., 2] + 0.04)]
        if len(cool) < 30:
            continue
        ref = cool.mean(0)
        pl = patch @ np.array([0.114, 0.587, 0.299], np.float32)
        lamp_y = float(ref @ np.array([0.114, 0.587, 0.299]))
        excess = np.clip((patch[..., 2] - patch[..., 0] + 0.16) / 0.12, 0, 1) * np.clip(1.5 - d, 0, 1)
        target = ref / lamp_y * np.minimum(pl, 0.35 * pl + 0.65 * lamp_y)[..., None]
        excess = cv2.GaussianBlur(excess.astype(np.float32), (0, 0), 2.0)[..., None]
        img[sl] = patch * (1 - excess) + target * excess
    # The area the light reaches: excluding guards, wooden posts, tower and parchment
    region = np.zeros((H, W), np.float32)
    region[770:, 430:2130] = 1
    region[700:1046, 1140:1425] = 0
    region = cv2.GaussianBlur(region, (0, 0), 14) * (1 - np.clip(cv2.GaussianBlur(guards.astype(np.float32), (0, 0), 1.5) * 1.6, 0, 1))
    b, g, r = cv2.split(img)
    luma = 0.114 * b + 0.587 * g + 0.299 * r
    warm = np.clip((r - b - 0.02) / 0.22, 0, 1)
    warm = cv2.GaussianBlur(warm, (0, 0), 1.2) * region
    # Bright areas drop to the shadow tone; texture (local contrast) is kept
    soft = cv2.GaussianBlur(luma, (0, 0), 16)
    flat = np.clip(luma / np.maximum(soft, 0.05), 0.4, 1.7)
    level = np.minimum(soft, 0.17 + 0.42 * soft)
    dim = level * flat ** 0.85
    # Little of the original colour remains: pinkish caps, greenish grass
    hue = img / np.maximum(luma, 0.03)[..., None]
    grass = np.zeros((H, W), np.float32)
    for poly in ([(430, 1100), (1130, 1060), (1130, 1062), (430, 1275)], [(1440, 1062), (2130, 1090), (2130, 1290), (1440, 1072)]):
        cv2.fillPoly(grass, [np.array(poly, np.int32)], 1.0)
    # Mushroom stems, candles and stone are broad and bright; only finely textured grass turns green
    grass = cv2.GaussianBlur(grass, (0, 0), 9) * np.clip((g - b) / 0.12, 0, 1) * np.clip((0.50 - cv2.GaussianBlur(luma, (0, 0), 5)) / 0.12, 0, 1)
    tint = np.array([1.10, 1.0, 0.97]) * (1 - grass[..., None]) + np.array([0.80, 1.07, 0.90]) * grass[..., None]
    off = dim[..., None] * (0.70 * tint + 0.30 * np.clip(hue, 0.4, 1.7))
    out = img * (1 - warm[..., None]) + off * warm[..., None]
    # Unlit lantern glass: dark glass with a slight reflection of the sky
    for x, y, hw, hh in LAMPS:
        yy, xx = np.mgrid[y - 3 * hh:y + 3 * hh, x - 3 * hw:x + 3 * hw]
        sl = (slice(y - 3 * hh, y + 3 * hh), slice(x - 3 * hw, x + 3 * hw))
        d = ((xx - x) / (hw * 1.25)) ** 4 + ((yy - y) / (hh * 1.25)) ** 4
        w = np.exp(-d) * np.clip((lit[sl] - 0.42) / 0.25, 0, 1)
        sheen = 0.25 + 0.13 * np.clip((y - yy) / hh, -1, 1) + 0.10 * np.clip(((x - xx) / hw), -1, 1)
        glass = sheen[..., None] * np.array([1.22, 1.05, 0.92])
        out[sl] = out[sl] * (1 - w[..., None]) + glass * w[..., None]
    return np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8)


def write_day(out_dir, fg, guards):
    cv2.imwrite(str(out_dir / "scene_fg_day.jpg"), lights_off(fg, guards),
                [cv2.IMWRITE_JPEG_QUALITY, 94, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444])


def main():
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", type=Path, default=root / "assets" / "wonderland_clocktower_4k.png")
    ap.add_argument("--seed-mask", type=Path, default=root / "assets" / "sky_seed.png")
    ap.add_argument("--out", type=Path, default=root / "assets")
    ap.add_argument("--day-only", action="store_true", help="only rebuild scene_fg_day.jpg")
    args = ap.parse_args()
    if args.day_only:
        write_day(args.out, cv2.imread(str(args.out / "scene_fg.jpg")),
                  cv2.imread(str(args.out / "sky_mask.png"))[:, :, 1] / 255.0)
        return

    img = cv2.resize(cv2.imread(str(args.src))[:, :, :3], (W, H), interpolation=cv2.INTER_AREA)
    seed = cv2.resize(cv2.imread(str(args.seed_mask), cv2.IMREAD_GRAYSCALE), (W, H), interpolation=cv2.INTER_LINEAR)

    # Erase the candle flames on the ground (the shader draws live flames) and lengthen the parchment
    img = extend_scroll(cv2.inpaint(img, _blob(GROUND_FLAMES), 5, cv2.INPAINT_TELEA))
    guards = guard_mask(img)
    # Fill the flame/lantern/moon spots in the sky first so the segmentation is clean
    sky_marks = _blob(LANTERNS) | _blob(FLAMES)
    cv2.circle(sky_marks, MOON[0], MOON[1], 1, -1)
    candles = seed < 128
    ok = 1 - (sky_marks & (~candles).astype(np.uint8))
    flat = push_pull(img, ok)
    clean = np.where(ok[..., None] > 0, img, np.clip(flat, 0, 255)).astype(np.uint8)

    sky, specks = segment_sky(clean, seed)
    alpha, fg = matte(clean, sky)
    plate = build_sky_plate(img, alpha, specks)

    solid = alpha > 0.5
    ledge_sky = snow_ledges(solid, 15.0)
    ledge_sky[SKY_BOTTOM:] = 0
    ledge_guard = snow_ledges(guards > 0, 17.0)
    ledge = np.maximum(ledge_sky, ledge_guard)
    guards_f = cv2.GaussianBlur(guards.astype(np.float32), (0, 0), 1.2)
    mask = np.dstack([ledge, guards_f, 1 - alpha])  # OpenCV BGR order: B, G, R
    cv2.imwrite(str(args.out / "sky_mask.png"), np.clip(mask * 255 + 0.5, 0, 255).astype(np.uint8),
                [cv2.IMWRITE_PNG_COMPRESSION, 9])
    q = [cv2.IMWRITE_JPEG_QUALITY, 95, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444]
    cv2.imwrite(str(args.out / "scene_fg.jpg"), np.clip(fg + 0.5, 0, 255).astype(np.uint8), q)
    write_day(args.out, np.clip(fg + 0.5, 0, 255), guards_f)
    cv2.imwrite(str(args.out / "sky_plate.jpg"), np.clip(plate + 0.5, 0, 255).astype(np.uint8), q)
    clean_scene = fg * alpha[..., None] + plate * (1 - alpha[..., None])
    cv2.imwrite(str(args.out / "scene_clean.jpg"), np.clip(clean_scene + 0.5, 0, 255).astype(np.uint8), q)
    print(f"Sky share: {1 - alpha.mean():.4f}")


if __name__ == "__main__":
    main()
