"""Private folders of the user. Nothing is ever written to shared places such as /tmp."""

from __future__ import annotations

import os
from pathlib import Path


def _xdg_home(variable: str, default: str) -> Path:
    value = os.environ.get(variable, "")
    return Path(value) if os.path.isabs(value) else Path.home() / default     # the standard ignores relative paths


def config_home() -> Path:
    return _xdg_home("XDG_CONFIG_HOME", ".config")


def data_home() -> Path:
    return _xdg_home("XDG_DATA_HOME", ".local/share")


def cache_dir(sub: str = "") -> Path:
    """~/.cache/frabjous (or a folder in it), readable only by the user."""
    top = _xdg_home("XDG_CACHE_HOME", ".cache") / "frabjous"
    path = top / sub if sub else top
    for folder in dict.fromkeys((top, path)):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def prune(folder: Path, keep_prefixes: tuple[str, ...], max_bytes: int) -> None:
    """Delete generated files of older versions, then the least recently made ones until the rest fits."""
    try:
        files = [p for p in Path(folder).iterdir() if p.is_file() and not p.is_symlink()]
        kept = []
        for path in files:
            if path.name.startswith(keep_prefixes) and not path.name.endswith(".part"):
                kept.append((path.stat().st_mtime, path.stat().st_size, path))
            else:
                path.unlink(missing_ok=True)
        total = sum(size for _t, size, _p in kept)
        for _t, size, path in sorted(kept):
            if total <= max_bytes:
                break
            path.unlink(missing_ok=True)
            total -= size
    except OSError:
        pass
