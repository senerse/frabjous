"""The hourly White Rabbit scene: a pure timeline (gl_engine does the drawing).

Time is in seconds relative to the hour: at 0 the bell rope is pulled for the first time and the melody starts;
it is pulled again on the "dong" at second 1. If counting the hour is on, it is also pulled on every strike. Positions are 2560x1440 scene pixels.
"""

from __future__ import annotations

from datetime import datetime
import math

from .audio import FIRST_GONG, GONG_STEP

START = -12.5            # rustling of the bush
TAIL = 11.0              # end of the scene after the last strike
STAGE_END = 16.0         # in the trumpeter scene, the cat returning to its place (cat.py)

HORIZON_Y = 963.0        # vanishing line of the stone path
SCALE_PER_PX = 0.86      # rabbit height for each pixel below the horizon
UNITS_TALL = 1.90        # rabbit height up to the ear tips (in its own units)

BUSH = (984.0, 1073.0)   # the grass beside the stem of the rear mushroom without a candle
CURB = (1086.0, 1093.0)
DOOR = (1137.0, 1049.0)
DOOR_SIZE = (54.0, 97.0)
CHAMBER_FLOOR = (1317.0, 854.0)
CHAMBER_UNIT = (DOOR[1] - HORIZON_Y) * SCALE_PER_PX / UNITS_TALL   # same height as at the door
ROPE_X = 1331.0          # bell rope: hangs from a pulley screwed to the inner right edge of the arch
ROPE_HUB_Y = 668.0
ROPE_TOP = 641.0         # the y=0 line of the rope SVG (the rope starts at the pulley, y=108)
ROPE_GRIP = 807.0        # height of the handle at rest
ROPE_TRAVEL = 18.0
CHAMBER_SIDE = 1196.0    # behind the left edge of the arch: it hops in from here


def strikes_for_hour(hour: int) -> int:
    return (int(hour) % 12) or 12


def pull_times(strikes: int) -> list[float]:
    return [0.0, 1.0] + [FIRST_GONG + GONG_STEP * i for i in range(max(0, min(12, int(strikes))))]


def scene_end(strikes: int) -> float:
    return pull_times(strikes)[-1] + TAIL


def stage_end(strikes: int) -> float:
    """The latest time by which an hourly scene (rabbit or trumpeter) has ended."""
    return max(scene_end(strikes), STAGE_END)


def hourly_elapsed(now: datetime, count_hours: bool = False) -> tuple[float, int] | None:
    """(elapsed time, number of strikes) by the wall clock; None outside the scene."""
    into = now.minute * 60 + now.second + now.microsecond / 1e6
    if into - 3600.0 >= START:
        return into - 3600.0, strikes_for_hour(now.hour + 1) if count_hours else 0
    strikes = strikes_for_hour(now.hour) if count_hours else 0
    if into <= stage_end(strikes):
        return into, strikes
    return None


HATTER_FOOT = (1283.0, 1356.0)   # Snow Hatter: the middle of the path, in front of the rabbit's route
HATTER_SIZE = (440, 560)         # texture height of one stage; the foot line is 8.6% above the bottom
HATTER_SCALE = 0.62
HATTER_STAGES = 5                # snow pile, bottom ball, middle ball, head, dressed


def snow_hatter_layers(cover: float) -> list[float]:
    """Opacity of the building stages for the snow cover; each stage is added on top of the previous one."""
    p = (cover - 0.25) / 0.70 * HATTER_STAGES
    return [_ease((p - i) / 0.9) for i in range(HATTER_STAGES) if p > i]


def snow_hatter_rect() -> tuple[float, float, float, float]:
    """(left, top, width, height)"""
    w, h = HATTER_SIZE[0] * HATTER_SCALE, HATTER_SIZE[1] * HATTER_SCALE
    return HATTER_FOOT[0] - w / 2, HATTER_FOOT[1] - h * 0.914, w, h


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _seg(e: float, a: float, b: float) -> float:
    return max(0.0, min(1.0, (e - a) / (b - a)))


def _mix(a, b, t):
    return a + (b - a) * t


def _outside(x, ground, **kw):
    pose = {
        "x": x, "ground": ground, "unit": max(20.0, (ground - HORIZON_Y) * SCALE_PER_PX) / UNITS_TALL,
        "yaw": 0.0, "lean": 0.0, "stride": 0.0, "run": 0.0, "hop": 0.0, "squash": 1.0, "ears": 0.1,
        "hand_r": (-0.20, 0.50, 0.10), "hand_l": (0.20, 0.50, 0.10), "watch": 0.0,
        "sink": 0.0, "alpha": 1.0, "glow": 0.0,
        "bound": 0.0, "head_yaw": 0.0, "head_pitch": 0.0, "chamber": False,
    }
    pose.update(kw)
    return pose


def _run_path(p: float) -> tuple[float, float]:
    """Curved running path from the pavement to the door (p: 0..1)."""
    mid = (1196.0, 1110.0)
    a, b = 1.0 - p, p
    return (a * a * CURB[0] + 2 * a * b * mid[0] + b * b * DOOR[0],
            a * a * CURB[1] + 2 * a * b * mid[1] + b * b * DOOR[1])


def _bound(cycle: float) -> tuple[float, dict]:
    """A rabbit's bound: (progress within the cycle, pose). Stretches out in the air, springs on landing and pushes off again."""
    f = cycle - math.floor(cycle)
    if f < 0.62:
        a = f / 0.62
        air = math.sin(math.pi * a)
        pose = dict(stride=-math.pi / 2 + math.pi * a, hop=0.36 * air, squash=1.0 + 0.09 * math.sin(math.pi * min(1.0, a * 1.5)),
                    lean=_mix(0.52, 0.06, _ease(a)), ears=_mix(1.0, 0.12, _ease(a)))
        reach, advance = _ease(a), 0.86 * a
    else:
        b = (f - 0.62) / 0.38
        pose = dict(stride=math.pi / 2 + math.pi * b, hop=0.0, squash=1.0 - 0.20 * math.sin(math.pi * b),
                    lean=_mix(0.06, 0.52, _ease(b)), ears=_mix(0.12, 1.0, _ease(b)))
        reach, advance = 1.0 - _ease(b), 0.86 + 0.14 * b
    pose.update(
        run=1.0, bound=1.0, head_pitch=0.75 * pose["lean"],
        hand_r=(-0.13, _mix(0.62, 0.78, reach), _mix(0.12, 0.34, reach)),
        hand_l=(0.13, _mix(0.60, 0.74, reach), _mix(0.10, 0.31, reach)),
    )
    return math.floor(cycle) + advance, pose


OUT_BOUNDS, HALT_AFTER, HOME_BOUNDS = 4, 2, 4


def _out_cycle(e: float) -> float:
    """The run to the door: two bounds, a pause as the door appears, two quick bounds."""
    if e < -6.5:
        return HALT_AFTER * _seg(e, -7.4, -6.5)
    return HALT_AFTER + (OUT_BOUNDS - HALT_AFTER) * _seg(e, -5.2, -4.3)


def _running(cycle: float, total: int, homeward: bool) -> dict:
    done, pose = _bound(cycle)
    p = min(1.0, done / total)
    q = 1.0 - p if homeward else p
    x, y = _run_path(q)
    # On its run its face turns right, then towards the tower; on the way back it looks close to the camera
    yaw = -1.05 if homeward else _mix(1.25, 2.45, _ease((q - 0.45) / 0.55))
    return _outside(x, y, yaw=yaw, **pose)


def _halted(e: float) -> dict:
    """Stands up in the middle of the path, looks over its shoulder, then crouches and dashes off."""
    x, y = _run_path(HALT_AFTER / OUT_BOUNDS)
    up = _ease(_seg(e, -6.5, -6.25)) * (1.0 - _ease(_seg(e, -5.36, -5.2)))
    settle = math.sin(_seg(e, -6.5, -6.2) * math.pi)
    yaw = _mix(1.25, 2.45, _ease((HALT_AFTER / OUT_BOUNDS - 0.45) / 0.55))
    return _outside(
        x, y, yaw=yaw, lean=_mix(0.52, -0.04, up), ears=_mix(1.0, 0.0, up), squash=1.0 + 0.06 * up - 0.12 * settle,
        stride=-math.pi / 2, run=1.0 - up, bound=1.0, head_yaw=-1.15 * up * _ease(_seg(e, -6.3, -6.0)) * (1.0 - _ease(_seg(e, -5.7, -5.4))), head_pitch=0.39 * (1.0 - up),
        hand_r=(-0.13, 0.62, 0.12 + 0.08 * up), hand_l=(0.13, 0.60 + 0.04 * up, 0.10 + 0.10 * up),
    )


def _leap(p: float, clock: float, homeward: bool) -> dict:
    """The big leap between the bush and the pavement."""
    q = 1.0 - p if homeward else p
    x, y = _mix(BUSH[0], CURB[0], q), _mix(BUSH[1], CURB[1], q)
    arc = math.sin(math.pi * p)
    clip = _ease((0.28 - q) / 0.28) * 0.30
    return _outside(
        x, y, yaw=-1.25 if homeward else 1.25, lean=_mix(0.50, 0.08, p), head_pitch=_mix(0.38, 0.05, p), stride=-math.pi / 2 + math.pi * p, bound=1.0, run=arc, hop=0.55 * arc,
        squash=1.0 + 0.10 * arc - 0.12 * (1.0 - arc), ears=0.25 + 0.7 * arc,
        hand_r=(-0.24, 0.72, 0.30), hand_l=(0.24, 0.72, 0.30), sink=clip,
    )


def rope_pull(e: float, strikes: int) -> float:
    """How far the rope is pulled: 0 at rest, 1 all the way."""
    pull = 0.0
    for t in pull_times(strikes):
        d = e - t
        if -0.20 < d < 0.90:
            k = _ease((d + 0.20) / 0.20) if d < 0.0 else 1.0 - _ease((d - 0.16) / 0.52)
            pull = max(pull, k)
    return pull


def _reach(tip, pose) -> tuple[float, float, float]:
    """Convert a point on screen to the rabbit's own axes (target for the end of its arm)."""
    vx = (tip[0] - pose["x"]) / pose["unit"]
    vy = (pose["ground"] - tip[1]) / pose["unit"] - pose["hop"]
    vz = 0.24
    c, s = math.cos(pose["yaw"]), math.sin(pose["yaw"])
    return c * vx - s * vz, vy, s * vx + c * vz


def _in_chamber(e: float, strikes: int) -> dict:
    last = pull_times(strikes)[-1]
    x, y = CHAMBER_FLOOR
    arrive, leave = _seg(e, -2.7, -1.45), _seg(e, last + 1.95, last + 2.95)
    if arrive < 1.0 or leave > 0.0:   # enters / leaves from the edge of the arch in three small hops
        going = leave > 0.0
        done, pose = _bound(3.0 * (leave if going else arrive))
        t = done / 3.0
        pose["hop"] *= 0.62
        pose["lean"] *= 0.6
        blend = _ease(_seg(arrive, 0.86, 1.0)) if not going else 1.0 - _ease(_seg(leave, 0.0, 0.12))
        for key, rest in (("lean", 0.0), ("ears", 0.05), ("run", 0.0), ("head_pitch", 0.0), ("hop", 0.0)):
            pose[key] = _mix(pose[key], rest, blend)
        pose["squash"] = _mix(pose["squash"], 1.0, blend)
        for hand, side in (("hand_r", -0.20), ("hand_l", 0.20)):
            pose[hand] = tuple(_mix(pose[hand][i], (side, 0.50, 0.10)[i], blend) for i in range(3))
        yaw = _mix(1.25, 0.15, blend) if not going else _mix(-1.25, 0.15, blend)
        return _outside(_mix(x, CHAMBER_SIDE, t) if going else _mix(CHAMBER_SIDE, x, t), y,
                        unit=CHAMBER_UNIT, chamber=True, yaw=yaw, **pose)
    grab = _ease(_seg(e, -1.3, -0.75)) * (1.0 - _ease(_seg(e, last + 0.75, last + 1.1)))
    pull = rope_pull(e, strikes)
    # It leaps up first, then hangs with all its weight; its feet lift slightly as the rope pulls back
    jump = recoil = 0.0
    for t in pull_times(strikes):
        d = e - t
        if -0.42 < d < 0.02:
            jump = max(jump, math.sin(math.pi * _seg(d, -0.42, 0.02)))
        if 0.24 < d < 0.62:
            recoil = max(recoil, math.sin(math.pi * _seg(d, 0.24, 0.62)))
    pose = _outside(
        x, y, unit=CHAMBER_UNIT, chamber=True, yaw=_mix(0.15, 0.95, grab),
        hop=(0.24 * jump + 0.09 * recoil) * grab, squash=1.0 + (0.08 * jump - 0.17 * pull) * grab,
        ears=0.05 + 0.75 * pull + 0.15 * jump, lean=(0.10 * jump - 0.24 * pull) * grab,
        run=0.55 * jump * grab, stride=-0.9, bound=1.0,
        head_pitch=(0.42 * (1.0 - pull) - 0.10 * pull) * grab,
    )
    # When the strikes end it looks at its pocket watch and shakes its head
    check = _ease(_seg(e, last + 0.95, last + 1.25)) * (1.0 - _ease(_seg(e, last + 1.65, last + 1.95)))
    grip = ROPE_GRIP + ROPE_TRAVEL * pull
    for hand, dy in (("hand_r", -3.0), ("hand_l", 4.0)):   # it hangs on the rope with both hands
        goal = _reach((ROPE_X, grip + dy), pose)
        pose[hand] = tuple(_mix(pose[hand][i], goal[i], grab) for i in range(3))
    pose["watch"] = check
    pose["hand_l"] = tuple(_mix(pose["hand_l"][i], (0.10, 0.78, 0.30)[i], check) for i in range(3))
    pose["lean"] += 0.06 * check
    pose["head_pitch"] -= check * (0.30 + 0.10 * math.sin((e - last) * 14.0))
    return pose


def _rope_sway(e: float, strikes: int) -> float:
    """Decaying swing of the rope after the last pull (degrees)."""
    d = e - pull_times(strikes)[-1] - 0.75
    return 0.0 if d < 0.0 else 1.6 * math.exp(-0.75 * d) * math.sin(d * 5.2)


_BLEND = 0.22            # blending time of the poses between sections
_BLEND_KEYS = ("yaw", "lean", "stride", "run", "hop", "squash", "ears", "bound", "head_yaw", "head_pitch")


def scene_state(e: float, strikes: int) -> dict | None:
    """State of the scene at this moment; the sections of movement are joined smoothly."""
    out = _scene_raw(e, strikes)
    if out is None or out["rabbit"] is None:
        return out
    back = pull_times(strikes)[-1] + 3.4
    for joint in (-8.2, -7.4, back + 0.4, back + 2.2, back + 3.0):
        if joint <= e < joint + _BLEND:
            old = _scene_raw(joint - 1e-4, strikes)["rabbit"]
            pose, k = out["rabbit"], _ease((e - joint) / _BLEND)
            turn = (pose["stride"] - old["stride"] + math.pi) % (2.0 * math.pi) - math.pi
            pose["stride"] = old["stride"] + turn
            for key in _BLEND_KEYS:
                pose[key] = _mix(old[key], pose[key], k)
            for hand in ("hand_r", "hand_l"):
                pose[hand] = tuple(_mix(old[hand][i], pose[hand][i], k) for i in range(3))
    return out


def _scene_raw(e: float, strikes: int) -> dict | None:
    """Rabbit pose, door, rope and effect values at the given moment."""
    end = scene_end(strikes)
    if e < START or e > end:
        return None
    last = pull_times(strikes)[-1]
    out = {
        "rabbit": None, "rustle": 0.0, "door": 0.0, "door_open": 0.0,
        "rope": rope_pull(e, strikes),
        "rope_sway": _rope_sway(e, strikes),
        "trail": [], "mist": 0.0,
    }

    back = last + 3.4   # the moment it comes out
    out["door"] = max(_ease(_seg(e, -7.4, -6.2)) * (1.0 - _ease(_seg(e, -2.4, -1.4))),
                      _ease(_seg(e, last + 2.0, last + 2.9)) * (1.0 - _ease(_seg(e, back + 2.2, back + 3.6))))
    out["door_open"] = max(_ease(_seg(e, -5.3, -4.6)) * (1.0 - _ease(_seg(e, -3.3, -2.7))),
                           _ease(_seg(e, last + 2.8, last + 3.4)) * (1.0 - _ease(_seg(e, back + 0.9, back + 1.5))))
    out["rustle"] = max(_seg(e, START, START + 0.4) * (1.0 - _seg(e, -8.3, -7.2)),
                        _seg(e, back + 2.6, back + 2.9) * (1.0 - _seg(e, back + 4.0, back + 5.2)))

    out["mist"] = max(_ease(_seg(e, START, START + 1.0)) * (1.0 - _ease(_seg(e, -7.6, -6.4))),
                      _ease(_seg(e, back + 2.2, back + 3.0)) * (1.0 - _ease(_seg(e, back + 4.2, back + 5.5))))

    if e < -12.2:
        pass
    elif e < -8.2:
        # First only its shining eyes and ears; then it slowly rises out of the shadows
        peek = _ease(_seg(e, -12.2, -11.6))
        up = _ease(_seg(e, -10.9, -10.1))
        look = _ease(_seg(e, -9.9, -9.5)) * (1.0 - _ease(_seg(e, -8.6, -8.3)))
        turn = math.sin(_seg(e, -11.5, -10.3) * math.pi * 2.0) * 0.85
        crouch = _ease(_seg(e, -8.5, -8.2))
        out["rabbit"] = _outside(
            *BUSH, yaw=0.20 * turn + 0.30 * look, head_yaw=0.8 * turn - 0.15 * look,
            head_pitch=-0.30 * look + 0.05 * math.sin(e * 9.0) * (1.0 - look), sink=_mix(_mix(2.0, 0.93, peek), 0.30, up), glow=1.0 - 0.75 * up, squash=1.0 - 0.22 * crouch + 0.07 * math.sin(math.pi * _seg(e, -10.4, -9.95)),
            ears=0.25 * (1.0 - up) + 0.25 * crouch, watch=look, lean=0.14 * look,
            hand_l=(_mix(0.25, 0.10, look), _mix(0.46, 0.84, look), _mix(0.12, 0.32, look)),
        )
    elif e < -7.4:
        out["rabbit"] = _leap(_seg(e, -8.2, -7.4), e, False)
    elif -6.5 <= e < -5.2:
        out["rabbit"] = _halted(e)
    elif e < -4.3:
        out["rabbit"] = _running(_out_cycle(e), OUT_BOUNDS, False)
    elif e < -3.7:
        k = _ease(_seg(e, -4.3, -3.7))
        r = _outside(*DOOR, **_bound(_seg(e, -4.3, -3.7) * 1.6)[1])
        r.update(yaw=_mix(2.45, math.pi, k), alpha=1.0 - k, hop=0.45 * r["hop"],
                 unit=r["unit"] * (1.0 - 0.14 * k), ground=r["ground"] - 4.0 * k)
        out["rabbit"] = r
    elif -2.7 <= e <= last + 2.95:
        out["rabbit"] = _in_chamber(e, strikes)
    elif back <= e < back + 0.4:
        k = _ease(_seg(e, back, back + 0.4))
        r = _running(0.0, HOME_BOUNDS, True)
        r.update(alpha=k, unit=r["unit"] * (0.86 + 0.14 * k), yaw=-0.3)
        out["rabbit"] = r
    elif back + 0.4 <= e < back + 2.2:
        out["rabbit"] = _running(HOME_BOUNDS * _seg(e, back + 0.4, back + 2.2), HOME_BOUNDS, True)
    elif back + 2.2 <= e < back + 3.0:
        out["rabbit"] = _leap(_seg(e, back + 2.2, back + 3.0), e, True)
    elif back + 3.0 <= e < back + 4.0:
        k = _ease(_seg(e, back + 3.0, back + 3.8))
        out["rabbit"] = _outside(*BUSH, yaw=-0.4 + 0.7 * k, sink=_mix(0.30, 2.0, k), ears=0.3)

    # Gold dust it leaves behind as it runs
    for i in range(26):
        age = 0.055 * i + 0.03
        past = e - age
        if -7.4 <= past < -4.3:
            x, y = _run_path(_bound(_out_cycle(past))[0] / OUT_BOUNDS)
        elif back + 0.4 <= past < back + 2.2:
            x, y = _run_path(1.0 - _bound(HOME_BOUNDS * _seg(past, back + 0.4, back + 2.2))[0] / HOME_BOUNDS)
        else:
            continue
        slot = math.floor(past / 0.055)
        h1 = math.sin(slot * 12.9898) * 43758.5453 % 1.0
        h2 = math.sin(slot * 78.233) * 12345.678 % 1.0
        tall = (y - HORIZON_Y) * SCALE_PER_PX
        fade = (1.0 - i / 26.0) ** 1.5
        out["trail"].append((x + (h1 - 0.5) * tall * 0.45, y - tall * (0.08 + 0.42 * h2) - age * 9.0,
                             (2.0 + 4.5 * h1) * tall / 80.0, 0.85 * fade * (0.4 + 0.6 * h2)))
    return out


GUARD_FACES = ((560.0, 590.0), (2040.0, 585.0))


def guard_gaze(e: float, strikes: int) -> tuple[tuple[float, float], tuple[float, float], float]:
    """Where the guards look (left, right; each axis -1..1) and how much attention they pay to the rabbit."""
    last = pull_times(strikes)[-1]
    back = last + 3.4
    weight = _ease(_seg(e, -10.9, -10.4)) * (1.0 - _ease(_seg(e, back + 3.6, back + 4.3)))
    if weight <= 0.0:
        return (0.0, 0.0), (0.0, 0.0), 0.0
    door, inside = (DOOR[0], DOOR[1] - 30.0), (ROPE_X - 10.0, CHAMBER_FLOOR[1] - 30.0)
    k = _ease(_seg(e, -3.7, -2.7)) * (1.0 - _ease(_seg(e, last + 2.4, back)))
    x, y = _mix(door[0], inside[0], k), _mix(door[1], inside[1], k)
    # The eyes follow the rabbit with a very slight delay
    seen = scene_state(e - 0.12, strikes)
    pose = seen["rabbit"] if seen else None
    if pose and not pose["chamber"] and -4.0 > e - 0.12 or pose and not pose["chamber"] and e - 0.12 > back + 0.4:
        x, y = pose["x"], pose["ground"] - (0.9 + pose["hop"]) * pose["unit"]
    return gaze_at((x, y), weight)


def gaze_at(target, weight):
    """(left direction, right direction, attention) for a target point."""
    x, y = target
    out = []
    for fx, fy in GUARD_FACES:
        dx, dy = x - fx, y - fy
        n = math.hypot(dx, dy) + 200.0
        out.append((dx / n, dy / n))
    return out[0], out[1], weight


IDLE_PERIOD = 180.0      # each guard stirs at most once every three minutes
# Puppet joints (left guard's coordinates; the right guard mirrors them)
GUARD_HIP, GUARD_NECK = (290.0, 1100.0), (500.0, 690.0)
GUARD_SHOULDER, GUARD_ELBOW, GUARD_WRIST = (560.0, 770.0), (524.0, 900.0), (620.0, 903.0)

# Key poses: (time, torso angle°, head angle°, jaw, eyelid); a positive angle leans back
_YAWN = (
    (0.0, 0.0, 0.0, 0.0, 0.0), (0.7, -0.4, -1.0, 0.0, 0.25), (1.9, 1.6, 6.5, 0.70, 0.80), (2.6, 2.1, 9.0, 1.0, 1.0),
    (3.7, 2.2, 9.6, 0.94, 1.0), (4.6, 0.7, 2.0, 0.12, 0.85), (5.2, 0.0, -0.9, 0.0, 0.45), (6.2, 0.0, 0.0, 0.0, 0.0),
)
_STRETCH = (
    (0.0, 0.0, 0.0, 0.0, 0.0), (0.9, -0.8, -1.4, 0.0, 0.30), (2.4, 5.6, 4.0, 0.0, 0.70), (3.2, 7.0, 6.5, 0.0, 1.0),
    (4.4, 7.4, 7.0, 0.0, 1.0), (5.2, 5.2, -0.8, 0.0, 0.55), (6.4, 0.6, -1.0, 0.0, 0.15), (7.4, 0.0, 0.0, 0.0, 0.0),
)


def _pose_at(keys, d):
    """Transition between key poses with continuous speed (Catmull-Rom, still at the ends)."""
    if d <= 0.0 or d >= keys[-1][0]:
        return (0.0, 0.0, 0.0, 0.0)
    i = max(k for k in range(len(keys) - 1) if keys[k][0] <= d)
    p1, p2 = keys[i], keys[i + 1]
    span = p2[0] - p1[0]
    u = (d - p1[0]) / span
    out = []
    for c in range(1, 5):
        m1 = 0.0 if i == 0 else (p2[c] - keys[i - 1][c]) / (p2[0] - keys[i - 1][0])
        m2 = 0.0 if i + 2 >= len(keys) else (keys[i + 2][c] - p1[c]) / (keys[i + 2][0] - p1[0])
        u2, u3 = u * u, u * u * u
        out.append((2 * u3 - 3 * u2 + 1) * p1[c] + (u3 - 2 * u2 + u) * span * m1
                   + (3 * u2 - 2 * u3) * p2[c] + (u3 - u2) * span * m2)
    return (out[0], out[1], min(1.0, max(0.0, out[2])), min(1.0, max(0.0, out[3])))


def _rig_weight(d, length):
    """The puppet slowly appears and blends back into the original picture while it is still, before and after the movement."""
    return _ease((d + 0.6) / 0.6) * (1.0 - _ease((d - length) / 0.9))


def guard_idle(t: float, side: int) -> tuple[float, float, float, float, float]:
    """(torso°, head°, jaw, eyelid, puppet weight): an occasional yawn or back stretch, at separate times for the two guards."""
    t += side * 77.0
    slot = math.floor(t / IDLE_PERIOD)
    r1 = math.sin(slot * 17.23 + side * 5.1) * 9341.77 % 1.0
    r2 = math.sin(slot * 43.71 + side * 9.7) * 5127.31 % 1.0
    d = t - slot * IDLE_PERIOD - 10.0 - r1 * (IDLE_PERIOD - 30.0)
    if r2 < 0.40:
        return (*_pose_at(_YAWN, d), _rig_weight(d, _YAWN[-1][0]))
    if r2 < 0.75:
        return (*_pose_at(_STRETCH, d), _rig_weight(d, _STRETCH[-1][0]))
    first = _YAWN[-1][0]                             # now and then both, one after the other
    pose = _pose_at(_YAWN, d) if d < first else _pose_at(_STRETCH, d - first)
    return (*pose, _rig_weight(d, first + _STRETCH[-1][0]))


def guard_joint(p, deg, pivot=GUARD_HIP):
    a = math.radians(deg)
    x, y = p[0] - pivot[0], p[1] - pivot[1]
    return pivot[0] + x * math.cos(a) + y * math.sin(a), pivot[1] - x * math.sin(a) + y * math.cos(a)


def guard_arm(torso_deg: float) -> tuple[float, float, float, float]:
    """With the hand fixed on the spear: elbow position and upper arm/forearm rotations (degrees, two-bone solution)."""
    sx, sy = guard_joint(GUARD_SHOULDER, torso_deg)
    (ex, ey), (wx, wy) = GUARD_ELBOW, GUARD_WRIST
    upper, fore = math.dist(GUARD_SHOULDER, GUARD_ELBOW), math.dist(GUARD_ELBOW, GUARD_WRIST)
    reach = min(math.hypot(wx - sx, wy - sy), upper + fore - 0.01)
    bend = math.acos(max(-1.0, min(1.0, (upper ** 2 + reach ** 2 - fore ** 2) / (2 * upper * reach))))
    a = math.atan2(wy - sy, wx - sx) + bend
    nx, ny = sx + upper * math.cos(a), sy + upper * math.sin(a)
    upper_deg = math.degrees(math.atan2(ey - GUARD_SHOULDER[1], ex - GUARD_SHOULDER[0]) - a)
    fore_deg = math.degrees(math.atan2(wy - ey, wx - ex) - math.atan2(wy - ny, wx - nx))
    return nx, ny, upper_deg, fore_deg


def guard_blink(t: float, side: int) -> float:
    """How closed the eyelids are; the guards blink irregularly and independently of each other."""
    period = 4.1 + 0.9 * side
    slot = math.floor(t / period)
    rnd = math.sin(slot * 12.9898 + side * 41.3) * 43758.5453 % 1.0
    into = t - slot * period - 0.3 - rnd * (period - 1.3)
    lid = 0.0
    for start in (0.0, 0.34) if rnd > 0.72 else (0.0,):   # an occasional double blink
        d = into - start
        if 0.0 < d < 0.26:
            lid = max(lid, _ease(d / 0.08) if d < 0.11 else 1.0 - _ease((d - 0.11) / 0.15))
    return lid


def chime_pulse(e: float, strikes: int) -> tuple[float, float]:
    """(brightness, age) of the last strike; for the dial glow and the golden ring."""
    past = [t for t in pull_times(strikes) if t <= e]
    if not past:
        return 0.0, 9.0
    age = e - past[-1]
    return math.exp(-2.4 * age), age
