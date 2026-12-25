#!/usr/bin/python3
"""Makes headless PNG previews of the full scene and a close-up of the tower."""

import argparse
from datetime import datetime
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = str(PROJECT_ROOT / "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from frabjous.app import render_scene_preview  # noqa: E402
from frabjous.config import load_scene  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Frabjous PNG preview maker")
    parser.add_argument("--out-full", default="/tmp/frabjous-preview-full.png")
    parser.add_argument("--out-tower", default="/tmp/frabjous-preview-tower.png")
    args = parser.parse_args()

    scene = load_scene()
    dt = datetime(2026, 12, 1, 21, 45, 25)

    full_pb = render_scene_preview(
        scene,
        out_w=1920,
        out_h=1080,
        dt=dt,
        crop={"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0},
        angle_deg=6.0,
    )
    full_pb.savev(args.out_full, "png", [], [])
    print(f"Full preview saved: {args.out_full} ({full_pb.get_width()}x{full_pb.get_height()})")

    tc = scene["tower_crop"]
    tower_w = 528
    tower_h = int(round(tower_w * (tc["h"] * 1080) / (tc["w"] * 1920)))
    tower_pb = render_scene_preview(
        scene,
        out_w=tower_w,
        out_h=tower_h,
        dt=dt,
        crop=tc,
        angle_deg=6.0,
    )
    tower_pb.savev(args.out_tower, "png", [], [])
    print(f"Tower preview saved: {args.out_tower} ({tower_pb.get_width()}x{tower_pb.get_height()})")


if __name__ == "__main__":
    main()
