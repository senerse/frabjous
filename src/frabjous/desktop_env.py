"""What differs from one Linux desktop to the next: wallpaper, terminal, settings, menu entry and autostart."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess

from . import config
from .paths import config_home, data_home

_GSETTINGS = {
    # desktop: (schema, keys that hold a file URI, keys that hold a plain path)
    "gnome": ("org.gnome.desktop.background", ("picture-uri", "picture-uri-dark"), ()),
    "cinnamon": ("org.cinnamon.desktop.background", ("picture-uri",), ()),
    "mate": ("org.mate.background", (), ("picture-filename",)),
}
_SETTINGS_TOOLS = {
    "xfce": (["xfdesktop-settings"],),
    "gnome": (["gnome-control-center", "background"],),
    "cinnamon": (["cinnamon-settings", "backgrounds"],),
    "mate": (["mate-appearance-properties", "--show-page=background"],),
    "kde": (["systemsettings"], ["systemsettings5"]),
    "lxqt": (["pcmanfm-qt", "--desktop-pref=wallpaper"],),
    "lxde": (["pcmanfm", "--desktop-pref"],),
}
_TERMINALS = (
    # The terminal of the desktop in use comes first; {dir} is for those that ignore the folder they start in
    ("xfce", ["xfce4-terminal", "--working-directory={dir}"]),
    ("gnome", ["ptyxis", "--new-window", "--working-directory={dir}"]),
    ("gnome", ["kgx", "--working-directory={dir}"]),
    ("gnome", ["gnome-terminal", "--working-directory={dir}"]),
    ("cinnamon", ["gnome-terminal", "--working-directory={dir}"]),
    ("mate", ["mate-terminal", "--working-directory={dir}"]),
    ("kde", ["konsole", "--workdir", "{dir}"]),
    ("lxqt", ["qterminal", "--workdir", "{dir}"]),
    ("lxde", ["lxterminal", "--working-directory={dir}"]),
    ("", ["xdg-terminal-exec"]),
    ("", ["x-terminal-emulator"]),
    ("", ["xterm"]),
)


def current() -> str:
    """xfce, gnome, cinnamon, mate, kde, lxqt, lxde, or '' when unknown."""
    names = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().replace("x-cinnamon", "cinnamon").split(":")
    for name in names:
        if name in ("xfce", "cinnamon", "mate", "kde", "lxqt", "lxde", "gnome"):
            return name
        if name in ("budgie", "unity", "pantheon", "ubuntu"):
            return "gnome"
    return ""


def first_available(commands):
    return next((cmd for cmd in commands if shutil.which(cmd[0])), None)


def spawn(cmd, cwd=None) -> bool:
    """Start a program without a shell and without waiting for it."""
    try:
        subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def terminal_command(folder: str):
    desktop = current()
    order = sorted(_TERMINALS, key=lambda entry: entry[0] != desktop)
    cmd = first_available([entry[1] for entry in order])
    return [part.replace("{dir}", folder) for part in cmd] if cmd else None


def settings_command():
    return first_available(_SETTINGS_TOOLS.get(current(), ()))


def applications_command():
    return first_available([["xfdesktop", "--menu"]]) if current() == "xfce" else None


def launcher_editor():
    """XFCE's window for creating launchers; other desktops have no common one."""
    return shutil.which("exo-desktop-item-edit")


# Wallpaper: the still picture behind the live scene, seen while logging in or when Frabjous is closed

def _run(cmd) -> str | None:
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=8, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def _xfce_image_properties() -> list[str]:
    listed = _run(["xfconf-query", "-c", "xfce4-desktop", "-l"]) or ""
    return [line for line in listed.splitlines() if line.startswith("/backdrop/") and line.endswith("/last-image")]


def read_wallpaper() -> dict[str, str]:
    """The current wallpaper settings, so that they can be put back later."""
    desktop, found = current(), {}
    if desktop == "xfce":
        for prop in _xfce_image_properties():
            for name in (prop, prop.replace("/last-image", "/image-style")):
                value = _run(["xfconf-query", "-c", "xfce4-desktop", "-p", name])
                if value is not None:
                    found[name] = value
    elif desktop in _GSETTINGS:
        schema, uris, paths = _GSETTINGS[desktop]
        for key in (*uris, *paths, "picture-options"):
            value = _run(["gsettings", "get", schema, key])
            if value is not None:
                found[key] = value
    return found


def write_wallpaper(values: dict[str, str]) -> bool:
    desktop, ok = current(), False
    for name, value in values.items():
        if desktop == "xfce" and name.startswith("/backdrop/"):
            kind = "int" if name.endswith("/image-style") else "string"
            ok |= _run(["xfconf-query", "-c", "xfce4-desktop", "-p", name, "-n", "-t", kind, "-s", value]) is not None
        elif desktop in _GSETTINGS and not name.startswith("/"):
            ok |= _run(["gsettings", "set", _GSETTINGS[desktop][0], name, value]) is not None
    return ok


def set_wallpaper(picture: Path) -> bool:
    """Set the still picture as wallpaper; False when this desktop has no known way."""
    desktop, picture = current(), Path(picture).resolve()
    if not picture.is_file():
        return False
    if desktop == "xfce":
        values = {}
        for prop in _xfce_image_properties():
            values[prop] = str(picture)
            values[prop.replace("/last-image", "/image-style")] = "5"       # zoomed
        return write_wallpaper(values)
    if desktop in _GSETTINGS:
        _schema, uris, paths = _GSETTINGS[desktop]
        return write_wallpaper({**{k: repr(picture.as_uri()) for k in uris}, **{k: repr(str(picture)) for k in paths},
                                "picture-options": "'zoom'"})
    if desktop == "kde":
        return _run(["plasma-apply-wallpaperimage", str(picture)]) is not None
    if desktop == "lxqt":
        return _run(["pcmanfm-qt", f"--set-wallpaper={picture}", "--wallpaper-mode=zoom"]) is not None
    if desktop == "lxde":
        return _run(["pcmanfm", f"--set-wallpaper={picture}", "--wallpaper-mode=crop"]) is not None
    return False


# Setting up and removing

def menu_entry_path() -> Path:
    return data_home() / "applications" / "frabjous.desktop"


def _saved_wallpaper_path() -> Path:
    return config_home() / "frabjous" / "previous_wallpaper.json"


def apply_wallpaper() -> bool:
    """Set our picture, remembering what was there before."""
    picture = config.resolve_wallpaper_path(config.load_scene()).resolve()
    before = read_wallpaper()
    ours = any(str(picture) in value or picture.as_uri() in value for value in before.values())
    if before and not ours:
        config.write_json(_saved_wallpaper_path(), before)
    return set_wallpaper(picture)


def install(wallpaper=True, autostart=True) -> list[str]:
    """Set up for the current user only; returns what was done."""
    done = []
    entry = menu_entry_path()
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(config.desktop_entry(["--replace"]), encoding="utf-8")
    done.append(f"Menu entry: {entry}")
    if autostart:
        config.set_autostart_enabled(True)
        done.append(f"Start at login: {config.autostart_path()}")
    if wallpaper:
        done.append("Wallpaper: set" if apply_wallpaper() else "Wallpaper: left as it is (no known way on this desktop)")
    return done


def uninstall() -> list[str]:
    """Remove the entries and put the old wallpaper back. Settings stay in ~/.config/frabjous."""
    done = []
    for path in (menu_entry_path(), config.autostart_path()):
        if path.is_file():
            path.unlink()
            done.append(f"Removed: {path}")
    saved = _saved_wallpaper_path()
    try:
        values = json.loads(saved.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        values = None
    if isinstance(values, dict) and write_wallpaper({str(k): str(v) for k, v in values.items()}):
        saved.unlink(missing_ok=True)
        done.append("Wallpaper: the earlier one is back")
    return done
