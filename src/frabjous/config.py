"""Settings, scene calibration (scene.json) and start at login."""

import copy
import json
import math
import os
from pathlib import Path
import re
import tempfile
import unicodedata

from . import i18n
from .about import TAGLINE
from .audio import VALID_CHIME_STYLES
from .holiday import COUNTRIES, HOLIDAY_MODES
from .paths import cache_dir, config_home

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ASSETS_DIR = PROJECT_ROOT / "assets"
DEFAULT_SCENE_PATH = ASSETS_DIR / "scene.json"
APP_TITLE = "Frabjous"

VOLUMES = (
    ("High (80%)", 0.8),
    ("Medium (50%)", 0.5),
    ("Low (25%)", 0.25),
)

SCROLL_TEXT_LIMIT = 120                  # characters on the trumpeter's parchment

DEFAULT_SKY_MASK_PATH = ASSETS_DIR / "sky_mask.png"
SCENE_FG_PATH = ASSETS_DIR / "scene_fg.jpg"
SCENE_CLEAN_PATH = ASSETS_DIR / "scene_clean.jpg"
SCENE_DAY_PATH = ASSETS_DIR / "scene_fg_day.jpg"
SKY_PLATE_PATH = ASSETS_DIR / "sky_plate.jpg"
ICON_PATH = ASSETS_DIR / "icon.png"

VALID_MODES = ("fullscreen",)

DEFAULT_CONFIG = {
    "mode": "fullscreen",
    "language": "auto",
    "time_mode": "auto",
    "weather_mode": "auto",
    "holiday_mode": "auto",
    "holiday_country": "auto",
    "animate_atmosphere": True,
    "weather_city": "",
    "weather_lat": None,
    "weather_lon": None,
    "show_desktop_icons": True,
    "show_seconds": True,
    "animate_pendulum": True,
    "show_fireflies": True,
    "show_subline": True,
    "show_rabbit": True,
    "pause_when_covered": True,
    "save_power": True,
    "chime_hour": True,
    "chime_half": True,
    "chime_count": False,
    "chime_style": "vintage",
    "hour_scene": "rabbit",
    "scroll_text": "",
    "tick_sound": False,
    "weather_sound": True,
    "volume": 0.5,
    "always_on_top": False,
}

DEFAULT_SCENE = {
    "wallpaper": "wonderland_clocktower_4k.png",
    "tower_crop": {"x": 0.435, "y": 0.195, "w": 0.132, "h": 0.525},
    "dial": {
        "cx": 0.4994,
        "cy": 0.2936,
        "r_hour": 0.032,
        "r_min": 0.046,
        "r_sec": 0.051,
        "box_r": 0.068,
    },
    "chamber": {
        "cx": 0.5012,
        "top_y": 0.4174,
        "bot_y": 0.594,
        "half_w_top": 0.0225,
        "half_w_bot": 0.0245,
        "pivot_y": 0.414,
        "bob_y": 0.535,
        "bob_r": 0.0136,
        "max_angle_deg": 5.0,
    },
    "plaque": {"cx": 0.5011, "cy": 0.6692, "w": 0.084, "h": 0.0772},
}


def config_path():
    return config_home() / "frabjous" / "config.json"


def desktop_icons_path():
    return config_home() / "frabjous" / "desktop_icons.json"


def autostart_path():
    return config_home() / "autostart" / "frabjous.desktop"


def pid_file_path():
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir:
        return Path(runtime_dir) / "frabjous.pid"
    return cache_dir() / "frabjous.pid"


def write_json(target, payload_dict):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(payload_dict, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".sw-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def clean_scroll_text(text):
    """The user's own words for the trumpeter's parchment: no empty lines, nothing that cannot be drawn. Empty: the original text."""
    text = "".join(c for c in text if c == "\n" or c == "\t" or unicodedata.category(c) not in ("Cc", "Cs", "Cn", "Co"))
    lines = (" ".join(line.split()) for line in text.split("\n"))
    return "\n".join(line for line in lines if line)[:SCROLL_TEXT_LIMIT].strip()


def _sanitize_config(raw):
    cfg = dict(DEFAULT_CONFIG)
    if not isinstance(raw, dict):
        return cfg

    cfg["mode"] = "fullscreen"
    if raw.get("language") in list(i18n.available()):
        cfg["language"] = raw["language"]
    if raw.get("time_mode") in ("auto", "morning", "noon", "evening", "night"):
        cfg["time_mode"] = raw["time_mode"]
    if raw.get("weather_mode") in ("auto", "clear", "cloudy", "rain", "storm", "snow", "fog"):
        cfg["weather_mode"] = raw["weather_mode"]
    if raw.get("holiday_mode") == "on":                       # the old "New Year always on" setting
        cfg["holiday_mode"] = "newyear"
    elif raw.get("holiday_mode") in dict(HOLIDAY_MODES):
        cfg["holiday_mode"] = raw["holiday_mode"]
    if raw.get("holiday_country") in COUNTRIES:
        cfg["holiday_country"] = raw["holiday_country"]
    if raw.get("hour_scene") in ("rabbit", "herald"):
        cfg["hour_scene"] = raw["hour_scene"]
    if isinstance(raw.get("scroll_text"), str):
        cfg["scroll_text"] = clean_scroll_text(raw["scroll_text"])
    if raw.get("chime_style") in VALID_CHIME_STYLES:
        cfg["chime_style"] = raw["chime_style"]
    if isinstance(raw.get("weather_city"), str):
        cfg["weather_city"] = raw["weather_city"].strip()[:64]
    for coord_key, limit in (("weather_lat", 90.0), ("weather_lon", 180.0)):
        cv = raw.get(coord_key)
        if isinstance(cv, (int, float)) and not isinstance(cv, bool) and math.isfinite(cv) and abs(cv) <= limit:
            cfg[coord_key] = float(cv)

    for key in (
        "animate_atmosphere",
        "show_desktop_icons",
        "show_seconds",
        "animate_pendulum",
        "show_fireflies",
        "show_subline",
        "show_rabbit",
        "pause_when_covered",
        "save_power",
        "chime_hour",
        "chime_half",
        "chime_count",
        "tick_sound",
        "weather_sound",
        "always_on_top",
    ):
        if isinstance(raw.get(key), bool):
            cfg[key] = raw[key]
    vol = raw.get("volume")
    if isinstance(vol, (int, float)) and math.isfinite(vol):
        allowed = [v for _, v in VOLUMES]
        closest = min(allowed, key=lambda v: abs(v - float(vol)))
        if abs(closest - float(vol)) < 0.08:
            cfg["volume"] = closest
    return cfg


def load_config(path=None):
    target = Path(path) if path is not None else config_path()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return dict(DEFAULT_CONFIG)
    return _sanitize_config(data)


def save_config(config, path=None):
    target = Path(path) if path is not None else config_path()
    write_json(target, _sanitize_config(config))


def load_scene(path=None):
    target = Path(path) if path is not None else DEFAULT_SCENE_PATH
    scene = copy.deepcopy(DEFAULT_SCENE)
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return scene

    if isinstance(raw, dict):
        if isinstance(raw.get("wallpaper"), str) and raw["wallpaper"]:
            scene["wallpaper"] = raw["wallpaper"]
        for section in ("tower_crop", "dial", "chamber", "plaque"):
            sec_raw = raw.get(section)
            if isinstance(sec_raw, dict):
                for key, default_val in scene[section].items():
                    val = sec_raw.get(key)
                    if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
                        scene[section][key] = float(val)
    return scene


def save_scene(scene, path=None):
    target = Path(path) if path is not None else DEFAULT_SCENE_PATH
    write_json(target, scene)


def resolve_wallpaper_path(scene):
    wp = Path(scene["wallpaper"])
    if wp.is_absolute():
        return wp
    return ASSETS_DIR / wp


def is_autostart_enabled(path=None):
    target = Path(path) if path is not None else autostart_path()
    return target.is_file()


def _exec_argument(text):
    """Quote for the Exec line of a .desktop file."""
    text = text.replace("%", "%%")
    if re.fullmatch(r"[\w@%+=:,./-]+", text, re.ASCII):
        return text
    # Quoted once for the Exec rules and once more for .desktop strings
    text = re.sub(r'(["`$\\])', r"\\\1", text).replace("\\", "\\\\")
    return f'"{text}"'


def desktop_entry(arguments, exec_path=None, extra=(), icon=None):
    """The text of the menu and autostart entries."""
    program = str(exec_path or PROJECT_ROOT / "bin" / "frabjous")
    command = " ".join(map(_exec_argument, (program, *arguments)))
    icon = icon or (ICON_PATH if ICON_PATH.is_file() else "preferences-desktop-wallpaper")
    return "\n".join((
        "[Desktop Entry]",
        "Type=Application",
        "Name=Frabjous",
        *(line for key, text in (("GenericName", "Living Wallpaper"), ("Comment", TAGLINE)) for line in (
            f"{key}={text}", *(f"{key}[{code}]={other}" for code, other in i18n.in_every_language(text).items()))),
        f"Exec={command}",
        "TryExec=" + program.replace("\\", "\\\\"),       # the entry goes quiet if Frabjous is removed
        f"Icon={icon}",
        "Categories=Utility;Clock;",
        "Terminal=false",
        "StartupNotify=false",
        *extra,
    )) + "\n"


def set_autostart_enabled(enabled, exec_path=None, path=None):
    target = Path(path) if path is not None else autostart_path()
    if not enabled:
        target.unlink(missing_ok=True)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(desktop_entry(["--replace", "--delay", "2"], exec_path,
                                    ("Hidden=false", "X-GNOME-Autostart-enabled=true")), encoding="utf-8")
