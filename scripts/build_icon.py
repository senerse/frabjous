#!/usr/bin/env python3
"""Draws assets/icon.png: the tower's dial, cut out of the scene, with its hands at ten past ten."""

from datetime import datetime
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from frabjous import config, layers  # noqa: E402

SIZE = 256


def main():
    scene = config.load_scene()
    dial = scene["dial"]
    source = cv2.imread(str(config.resolve_wallpaper_path(scene)))
    h, w = source.shape[:2]
    radius = 0.0828 * h                                     # up to the outer edge of the gold rim
    cx, cy = 0.4992 * w, 0.2953 * h
    big = SIZE * 4
    k = (big / 2 - 8) / radius
    face = cv2.warpAffine(source, np.float32([[k, 0, big / 2 - cx * k], [0, k, big / 2 - cy * k]]), (big, big), flags=cv2.INTER_CUBIC)
    box = int(round(2 * dial["box_r"] * h * k))
    hands = layers.render_svg_to_pixbuf(layers.build_hands_svg(datetime(2026, 1, 1, 10, 9), scene, show_seconds=False), box, box)
    raw = np.frombuffer(hands.get_pixels(), np.uint8)
    rows = np.stack([raw[y * hands.get_rowstride():][:box * 4] for y in range(box)]).reshape(box, box, 4).astype(float)
    x0 = int(round(big / 2 + (dial["cx"] * w - cx) * k - box / 2))
    y0 = int(round(big / 2 + (dial["cy"] * h - cy) * k - box / 2))
    alpha = rows[..., 3:] / 255.0
    part = face[y0:y0 + box, x0:x0 + box]
    part[:] = part * (1 - alpha) + rows[..., 2::-1] * alpha
    yy, xx = np.mgrid[:big, :big]
    r = np.hypot(xx - big / 2 + 0.5, yy - big / 2 + 0.5)
    mask = np.clip(big / 2 - 8 - r, 0, 1) * 255
    icon = np.dstack([face, mask]).astype(np.uint8)
    cv2.imwrite(str(ROOT / "assets" / "icon.png"), cv2.resize(icon, (SIZE, SIZE), interpolation=cv2.INTER_AREA))


if __name__ == "__main__":
    main()
