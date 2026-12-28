"""Makes the parts for moving the guards like puppets: clean background, torso, upper arm, head + forearm.

Input: assets/scene_fg.jpg and assets/sky_mask.png; output: assets/guard_rig.png and assets/guard_rig_day.png.
The right guard mirrors the left; all positions are in the left guard's 2560x1440 coordinates (x' = 2601 - x, y' = y - 1).
Atlas: columns are background | torso | upper arm | head and forearm, rows are left | right guard.
"""

import argparse
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_scene_assets import H, W, lights_off, push_pull  # noqa: E402

TW, TH, TY = 704, 800, 396          # part tile: x 0..704, y 396..1196
FLIP = np.float32([[-1, 0, 2601], [0, 1, -1]])

HEAD = [(511, 418), (530, 418), (562, 424), (604, 448), (652, 476), (694, 503), (697, 534), (682, 546), (656, 562),
        (641, 578), (634, 598), (622, 622), (612, 643), (600, 655), (598, 678), (588, 694), (570, 697), (559, 690),
        (556, 679), (541, 690), (524, 699), (511, 704), (499, 699), (491, 686), (478, 669), (467, 650), (460, 632),
        (459, 612), (446, 608), (434, 616), (412, 612), (396, 594), (388, 575), (394, 558), (416, 551), (440, 558),
        (462, 545), (482, 524), (499, 511), (489, 503), (497, 484), (502, 450)]
TORSO = [(-20, 1070), (40, 1010), (100, 925), (150, 868), (128, 832), (103, 790), (90, 776), (96, 764), (114, 753),
         (110, 722), (114, 700), (138, 678), (190, 655), (232, 638), (256, 622), (264, 598), (284, 562), (310, 560),
         (324, 564), (346, 564), (362, 576), (392, 596), (420, 606), (468, 612), (520, 672), (550, 696), (580, 706), (594, 724),
         (597, 742), (606, 756), (607, 776), (594, 796), (570, 808), (556, 812), (546, 822), (530, 850), (506, 886), (484, 926),
         (466, 974), (452, 1030), (440, 1086), (432, 1120), (428, 1134), (418, 1141), (404, 1141), (330, 1125), (250, 1101),
         (180, 1080), (152, 1072), (146, 1082), (138, 1108), (132, 1138), (-20, 1124)]
UPPER_SEEN = [(556, 806), (553, 840), (553, 866), (538, 868), (529, 882), (527, 905), (528, 922), (512, 914), (498, 902),
              (512, 880), (540, 834)]
FORE = [(553, 864), (572, 871), (596, 881), (617, 886), (626, 892), (626, 916), (617, 929), (590, 934), (566, 943),
        (550, 947), (536, 938), (527, 921), (524, 900), (530, 880), (540, 868)]
ARM_GAP = [(188, 731), (245, 704), (244, 718), (204, 784), (202, 744)]          # the column shows between the arm and the cape
# The right guard is not an exact mirror image: his own outlines, traced on his mirrored picture. Against the open sky they are
# loose, because the sky mask cuts the edge there
HEAD_RIGHT = [(500, 404), (545, 404), (590, 424), (640, 452), (690, 488), (704, 520), (698, 542), (668, 562), (646, 572),
              (640, 592), (626, 620), (612, 646), (604, 654), (602, 676), (594, 692), (576, 698), (560, 692), (552, 680),
              (540, 690), (524, 699), (511, 704), (499, 699), (491, 686), (478, 669), (467, 650), (460, 632), (458, 612),
              (446, 608), (434, 612), (416, 610), (402, 602), (391, 590), (392, 574), (394, 561), (403, 553), (412, 548),
              (436, 543), (462, 524), (482, 500), (488, 484), (494, 450)]
TORSO_RIGHT = [(-20, 1070), (40, 1010), (100, 925), (150, 866), (168, 842), (150, 826), (130, 804), (110, 784), (100, 774),
               (102, 766), (112, 758), (125, 752), (121, 740), (118, 718), (119, 700), (134, 685), (156, 672), (190, 653),
               (231, 635), (252, 622), (251, 598), (257, 580), (266, 567), (276, 562), (288, 566), (296, 569), (308, 566),
               (320, 564), (330, 570), (346, 582), (368, 592), (390, 604), (412, 614), (424, 619), (431, 611), (470, 604),
               (520, 672), (541, 684), (558, 698), (582, 708), (596, 719), (602, 731), (604, 738), (611, 746), (617, 758),
               (616, 768), (610, 780), (596, 794), (576, 807), (558, 813), (546, 828), (530, 850), (511, 880), (490, 914),
               (474, 950), (464, 990), (454, 1040), (448, 1090), (446, 1118), (440, 1132), (430, 1139), (414, 1136),
               (330, 1119), (250, 1101), (180, 1083), (152, 1074), (146, 1082), (138, 1108), (132, 1138), (-20, 1124)]
UPPER_RIGHT = [(556, 808), (571, 806), (566, 864), (556, 870), (546, 884), (541, 900), (543, 922), (532, 918), (520, 908),
               (514, 896), (513, 880), (540, 834)]
FORE_RIGHT = [(552, 872), (562, 864), (576, 858), (588, 859), (602, 865), (618, 876), (630, 882), (630, 920), (610, 929),
              (590, 938), (572, 945), (560, 945), (549, 935), (541, 920), (539, 902), (543, 884)]
NOTCH_RIGHT = [(386, 578), (402, 578), (420, 604), (440, 604), (436, 628), (386, 608)]          # a strip of sky under his curl
DISC_RIGHT = ((264, 571), (24, 63), 8)                                          # the brass disc behind his shoulder: middle, radii, tilt
GAP_RIGHT = [(239, 700), (192, 723), (204, 730), (212, 740), (214, 752), (213, 768), (224, 744), (234, 718)]
# (head, torso, visible upper arm, forearm, gap), middle line of the upper arm, right edge of the wooden column and its softness,
# candlestick arm hidden by the shoulder piece and its thickness
SIDES = (((HEAD, TORSO, UPPER_SEEN, FORE, ARM_GAP), ((540, 770), (523, 893)), (300.0, 60.0),
          ((238, 590), (258, 592), (276, 584), (289, 566), (293, 552)), (15, 10, 4)),
         ((HEAD_RIGHT, TORSO_RIGHT, UPPER_RIGHT, FORE_RIGHT, GAP_RIGHT), ((553, 770), (535, 893)), (316.0, 5.0),
          ((262, 602), (300, 610), (326, 604), (338, 590), (341, 566)), (34, 26, 9)))
SHOULDER, ELBOW = (560, 770), (524, 900)


def poly_mask(points, blur=0.9):
    m = np.zeros((H, W), np.uint8)
    cv2.fillPoly(m, [np.int32(np.round(np.float32(points) * 16))], 255, cv2.LINE_AA, 4)
    return cv2.GaussianBlur(m.astype(np.float32) / 255.0, (0, 0), blur)


def grow(mask, r):
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    return cv2.dilate((mask > 0.02).astype(np.uint8), k)


def canon(img, side):
    if side == 0:
        return img
    return cv2.warpAffine(img, FLIP, (W, H), flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_REPLICATE)


def uncanon(img):
    """The right guard back to his own side; FLIP is not its own inverse, a second canon() would move him two pixels."""
    return cv2.warpAffine(img, FLIP, (W, H), flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)


def fill(img, hole, valid):
    """Fill the hole using only the colours of the `valid` region."""
    ok = (valid > 0) & (hole == 0)
    return np.where(hole[..., None] > 0, push_pull(img, ok.astype(np.float32)), img)


def refine(img, mask, sky):
    """Fit a hand-drawn border to the real edge (alpha matting in a narrow strip)."""
    from pymatting import estimate_alpha_cf
    r = 4
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
    hard = (mask > 0.5).astype(np.uint8)
    tri = np.full(mask.shape, 0.5)
    tri[cv2.erode(hard, k) > 0] = 1.0
    tri[cv2.dilate(hard, k) == 0] = 0.0
    s = np.s_[TY - 40:TY + TH + 40, 0:TW + 60]
    out = mask.copy()
    out[s] = estimate_alpha_cf(img[s][..., ::-1].astype(np.float64).copy(order="C") / 255.0, tri[s].copy(order="C"))
    # Smooth out the jaggedness caused by the wood grain
    out = np.clip((cv2.GaussianBlur(out, (0, 0), 1.9) - 0.5) * 2.1 + 0.5, 0, 1)
    return np.minimum(out, 1.0 - sky).astype(np.float32)


def grain(fg):
    """The fine pattern of the wood, taken from a clean piece of the column and mirrored over the whole picture."""
    piece = fg[540:640, 100:172]
    fine = (piece - cv2.GaussianBlur(piece, (0, 0), 9)).mean(axis=2, keepdims=True) / (piece.mean() + 1.0)
    fine = np.clip(fine, -0.16, 0.16)
    fine = np.concatenate([fine, fine[::-1]])
    fine = np.concatenate([fine, fine[:, ::-1]], axis=1)
    return np.tile(fine, (H // fine.shape[0] + 1, W // fine.shape[1] + 1, 1))[:H, :W]


def mirrored_background(fg, opacity, removed, clutter, wild):
    """Behind the guard: on each row the narrow strip at the right edge is mirrored and extended inwards (bush, mist, log)."""
    clean = fill(fg, clutter, (removed == 0) & (clutter == 0) & (opacity > 0.9) & wild)
    solid = np.where(clutter > 0, cv2.blur(np.where(clutter > 0, 0, opacity), (61, 9)) /
                     np.maximum(cv2.blur((clutter == 0).astype(np.float32), (61, 9)), 1e-3), opacity).astype(np.float32)
    edge = np.zeros(H, np.float32)
    for y in range(TY - 20, TY + TH + 20):
        xs = np.flatnonzero(removed[y, :720])
        edge[y] = xs.max() + 1 if len(xs) else 0
    e = cv2.blur(cv2.dilate(edge[:, None], np.ones((9, 1))), (1, 25))
    gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    band = 85.0
    d = np.mod(np.maximum(e - gx, 0), 2 * band)
    sx = np.where(gx < e, e + np.where(d > band, 2 * band - d, d), gx).astype(np.float32)
    return cv2.remap(clean, sx, gy, cv2.INTER_LINEAR), cv2.remap(solid, sx, gy, cv2.INTER_LINEAR)


def build_side(fg, sky, guards, side):
    (head_line, torso_line, upper_line, fore_line, gap_line), (top, bottom), (column, soft_edge), stick, thick = SIDES[side]
    solid = 1.0 - sky
    gx, gy = np.meshgrid(np.arange(W), np.arange(H))
    # Remove the bits of blue bush and mist caught in the cut-out
    blue = np.clip((cv2.GaussianBlur(fg[..., 0] - fg[..., 2], (0, 0), 1.0) - 6.0) / 14.0, 0, 1)
    head = refine(fg, poly_mask(head_line), sky) * (1 - blue * ((gx > 584) & (gy > 600)))
    fore = refine(fg, poly_mask(fore_line), sky)
    if side == 0:                                                  # the black glove on the right shines blue itself
        fore = fore * (1 - blue)
    torso_poly = np.clip(poly_mask(torso_line) - poly_mask(gap_line), 0, 1)
    seen = poly_mask(upper_line)
    neck = poly_mask([(440, 612), (468, 612), (520, 672), (550, 696), (520, 712), (478, 690)])
    torso_all = refine(fg, torso_poly, sky * (1 - neck))
    head_hole = grow(head, 4)
    torso = np.where(head_hole > 0, torso_poly, torso_all).astype(np.float32)
    if side == 0:
        torso = torso * (1 - blue * ((gx > 440) & (gy > 690)))
    # Under the head: the collar and neck are extended inwards with their own colours at the border
    under = grow(head, 6)
    box = np.s_[TY:TY + 340, 360:TW]
    inside = (under[box] > 0) | (torso[box] < 0.9)
    torso_fg = fg.copy()
    torso_fg[box] = cv2.inpaint(np.clip(fg[box], 0, 255).astype(np.uint8), inside.astype(np.uint8), 5, cv2.INPAINT_TELEA)
    depth = np.clip(cv2.distanceTransform(under, cv2.DIST_L2, 5) / 22.0, 0, 1)
    torso_fg *= (1.0 - 0.50 * depth)[..., None]                    # shadow of the chin
    torso_fg = np.where((under > 0)[..., None], torso_fg, fg)

    # Upper arm: the part hidden behind the card is completed from the shading across the visible cloth
    p0, p1 = np.float32(top), np.float32(bottom)
    arm = np.zeros((H, W), np.uint8)
    cv2.line(arm, top, bottom, 255, 52, cv2.LINE_AA)
    arm = np.maximum(cv2.GaussianBlur(arm.astype(np.float32) / 255.0, (0, 0), 0.9), seen)
    axis = (p1 - p0) / np.linalg.norm(p1 - p0)
    off = (gx - p0[0]) * axis[1] - (gy - p0[1]) * axis[0]
    cloth = (seen > 0.9) & (grow(fore, 3) == 0) & (grow(torso, 4) == 0) & (gy < 872)
    bins = np.arange(-30, 31)
    known = [(b, np.median(fg[cloth & (np.abs(off - b) < 2.5)], axis=0)) for b in bins if (cloth & (np.abs(off - b) < 2.5)).sum() > 12]
    lo = known[0][0]
    body = known[len(known) // 3][1]
    prof = np.stack([np.interp(bins, [k for k, _ in known], [c[i] for _, c in known]) for i in range(3)], 1)
    for i, b in enumerate(bins):
        if b < lo + 6:
            prof[i] = body * (1.0 - 0.45 * np.clip((lo + 6 - b) / (lo + 36.0), 0, 1))
    prof = cv2.blur(prof.astype(np.float32), (1, 5))
    tone = np.stack([np.interp(off, bins, prof[:, i]) for i in range(3)], 2)
    w = np.clip(cv2.GaussianBlur(cloth.astype(np.float32), (0, 0), 3.5) * 2 - 0.8, 0, 1)[..., None]
    arm_fg = fg * w + tone * (1 - w)

    # Background: column and cape on the left, mirrored bush/log on the right; the hand and spear stay in place
    keep = poly_mask([(617, 860), (700, 860), (700, 960), (617, 960)]) > 0.5
    shaft = poly_mask([(700, 700), (760, 700), (690, 960), (600, 1196), (580, 1196)]) > 0.5
    parts = np.maximum.reduce([head, torso, fore, seen])
    removed = grow(parts, 5).astype(bool) & ~keep & ~shaft
    if side:
        removed |= poly_mask(NOTCH_RIGHT) > 0.5
    fly = np.hypot(gx - 623, gy - 823) < 24 if side == 0 else np.hypot(gx - 619, gy - 817) < 26
    pole = poly_mask([(772, 380), (838, 380), (676, 900), (548, 1400), (505, 1400)]) > 0.02
    limb_zone = (grow(np.maximum(fore, seen), 9) > 0) | (grow(keep.astype(np.float32), 2) > 0)
    plate, opacity = mirrored_background(fg, solid, removed & ~limb_zone, (limb_zone | pole | fly).astype(np.uint8),
                                        (gx > 450) & (guards < 0.3))
    opacity = np.where(limb_zone & (gy > 720), 1.0, np.where(gy < 580, 0.0, opacity))
    # The cape and column side
    xs = np.arange(W, dtype=np.float32)[None, :]
    ys = np.arange(H, dtype=np.float32)[:, None]
    left = np.clip((column - xs) / soft_edge, 0, 1) * (ys > 556)
    board = (~removed) & (xs < (312 if side else 262)) & ((guards < 0.3) | (poly_mask(gap_line) > 0.95)) & (sky < 0.02)
    if side:
        disc, rim = np.zeros((2, H, W), np.uint8)
        cv2.ellipse(disc, *DISC_RIGHT, 0, 360, 255, -1, cv2.LINE_AA)
        cv2.ellipse(rim, *DISC_RIGHT, 0, 360, 255, 3, cv2.LINE_AA)
        wood = push_pull(fg, (board & (disc == 0)).astype(np.float32)) * (1.0 + grain(fg))
        brass = push_pull(fg, (board & (cv2.erode(disc, np.ones((9, 9))) > 0)).astype(np.float32))
        shine = np.median(fg[545:562, 284:289], axis=(0, 1))
        for cover, colour in ((disc, brass), (rim, shine)):
            cover = cv2.GaussianBlur(cover.astype(np.float32) / 255.0, (0, 0), 0.8)[..., None]
            wood = wood * (1 - cover) + colour * cover
    else:
        wood = push_pull(fg, board.astype(np.float32))
        wood = wood * (1.0 + grain(fg) * np.clip((230 - xs) / 20.0 + (ys > 630), 0, 1)[..., None])   # not on the brass disc
    if side:                                                       # the violet slit between the column and the candlestick
        slit = (gx > 312) & (gx < 334) & (ys > 548) & (ys < 604)
        plate = np.where(slit[..., None], np.median(fg[548:557, 318:324], axis=(0, 1)), plate).astype(np.float32)
        opacity = np.where(slit, 1.0, opacity)
    plate = plate * (1 - left[..., None]) + wood * left[..., None]
    opacity = opacity * (1 - left) + left
    low = np.clip((ys - 1000) / 60.0, 0, 1) * np.clip((452 - (ys - 1030) * 0.22 - xs) / 14.0, 0, 1)
    cape = push_pull(fg, ((~removed) & (guards > 0.9) & (xs < 440) & (ys > 1085) & (ys < 1150)).astype(np.float32))
    plate = plate * (1 - low[..., None]) + cape * low[..., None]
    opacity = opacity * (1 - low) + low
    soft = cv2.GaussianBlur(removed.astype(np.float32), (0, 0), 1.2)
    soft = np.where(removed, 1.0, soft)
    plate = fg * (1 - soft[..., None]) + plate * soft[..., None]
    opacity = solid * (1 - soft) + opacity * soft
    # The mist behind the forearm: a surface that joins its surroundings seamlessly
    s = np.s_[780:1010, 440:720]
    hole = (grow(np.maximum(fore, seen), 11) > 0)[s]
    hole = (hole | (removed & (gx > 470) & (gy > 806) & (gy < 962))[s]) & (gx < 617)[s]
    if side:                                                       # the big mushroom begins right behind his cuff
        hole &= ~((gx > 598) & (gy < 890) & ~removed)[s]
    hand = poly_mask([(626, 880), (700, 855), (700, 940), (640, 934), (626, 922)])
    keep_out = (grow(hand, 3) > 0)[s] | (grow(pole.astype(np.float32), 2) > 0)[s]
    free = hole | keep_out
    calm = np.where(free[..., None], push_pull(plate[s], (~free).astype(np.float32)), plate[s]).astype(np.float32)
    kern = np.float32([[0, 1, 0], [1, 0, 1], [0, 1, 0]]) / 4.0
    for _ in range(6000):
        calm = np.where(free[..., None], cv2.filter2D(calm, -1, kern, borderType=cv2.BORDER_REFLECT), calm)
    plate[s] = np.where(hole[..., None], calm, plate[s])
    if side:                                                       # its cap goes on along its own slope
        ahead = 2 * 617.0 - gx
        cap = cv2.remap(fg, ahead.astype(np.float32), (gy - 0.42 * (ahead - gx)).astype(np.float32), cv2.INTER_LINEAR)
        plate = np.where((removed & (gx > 590) & (gx < 617) & (gy > 855) & (gy < 900))[..., None], cap, plate)
    # The candlestick arm hidden by the shoulder piece
    edge = np.clip(soft * 1.6, 0, 1)
    for width, col in zip(thick, ((18, 26, 46), (38, 58, 96), (78, 122, 176))):
        stem = np.zeros((H, W), np.uint8)
        cv2.polylines(stem, np.int32([stick]), False, 255, width, cv2.LINE_AA)
        stem = cv2.GaussianBlur(stem.astype(np.float32) / 255.0, (0, 0), 1.3 * thick[0] / 15) * edge
        plate = plate * (1 - stem[..., None]) + np.float32(col) * stem[..., None]
        opacity = np.maximum(opacity, stem)
    limb = np.maximum(head, fore)
    return [(plate, opacity), (torso_fg, torso), (arm_fg, arm), (fg, limb)]


def main():
    root = Path(__file__).resolve().parents[1]
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=root / "assets")
    args = ap.parse_args()
    fg = cv2.imread(str(args.out / "scene_fg.jpg")).astype(np.float32)
    mask = cv2.imread(str(args.out / "sky_mask.png")).astype(np.float32) / 255.0
    sky, guards = mask[:, :, 2], mask[:, :, 1]
    sides = [build_side(canon(fg, s), canon(sky, s), canon(guards, s), s) for s in (0, 1)]
    night = np.zeros((2 * TH, 4 * TW, 4), np.uint8)
    day = night.copy()
    for col in range(4):
        # The daytime version with its lights out goes through the same process as the rest of the scene
        full = fg.copy()
        back = uncanon(sides[1][col][0].astype(np.float32))
        full[:, :760], full[:, 1840:] = sides[0][col][0][:, :760], back[:, 1840:]
        lit_off = np.asarray(lights_off(np.clip(full, 0, 255), guards), np.float32)
        for s in (0, 1):
            box = np.s_[s * TH:(s + 1) * TH, col * TW:(col + 1) * TW]
            alpha = sides[s][col][1][TY:TY + TH, :TW]
            for sheet, src in ((night, sides[s][col][0]), (day, canon(lit_off, s))):
                rgb = np.clip(src[TY:TY + TH, :TW] + 0.5, 0, 255)
                if col:
                    rgb = rgb * (grow(alpha, 3) > 0)[..., None]
                sheet[box] = np.dstack([rgb, np.clip(alpha * 255 + 0.5, 0, 255)]).astype(np.uint8)
    for name, sheet in (("guard_rig.png", night), ("guard_rig_day.png", day)):
        cv2.imwrite(str(args.out / name), sheet, [cv2.IMWRITE_PNG_COMPRESSION, 9])


if __name__ == "__main__":
    main()
