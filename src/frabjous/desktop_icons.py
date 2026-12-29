"""Scans the real desktop icons (~/Desktop, Home, Trash, mounted volumes), lays them out on a grid and draws them as SVG/Pixbuf."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Callable
from urllib.parse import unquote, urlparse
from xml.sax.saxutils import escape as xml_escape

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from .desktop_env import spawn  # noqa: E402
from .i18n import tr  # noqa: E402
from .layers import composite_layer, render_svg_to_pixbuf  # noqa: E402

ICON_SIZE = 48
FILE_KINDS = ("desktop_app", "file", "dir")      # what can be renamed, copied and moved to the trash
_KEY_LINE_RE = re.compile(r'^(\s*)("(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|[^:\s][^:]*):\s*$')
_ROW_COL_RE = re.compile(r"^\s*(row|col)\s*:\s*(-?\d+)\s*$")


def default_xfce_icons_yaml_path() -> Path:
    cfg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(cfg) if cfg else Path.home() / ".config"
    return base / "xfce4" / "desktop" / "icons.screen0.yaml"


def parse_xfce_icon_positions(yaml_path: Path | None = None) -> dict[str, tuple[int, int]]:
    """Read the current (row, col) icon positions from XFCE's icons.screen0.yaml."""
    target = Path(yaml_path) if yaml_path is not None else default_xfce_icons_yaml_path()
    try:
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}

    positions: dict[str, tuple[int, int]] = {}
    in_icons = False
    icons_indent = 0
    cur_key: str | None = None
    cur_indent = 0
    cur_row: int | None = None
    cur_col: int | None = None

    def _flush():
        nonlocal cur_key, cur_row, cur_col
        if cur_key is not None and cur_row is not None and cur_col is not None:
            positions[cur_key] = (cur_row, cur_col)
        cur_key = None
        cur_row = None
        cur_col = None

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))

        if not in_icons:
            if stripped == "icons:":
                in_icons = True
                icons_indent = indent
            continue

        if indent <= icons_indent:
            _flush()
            in_icons = False
            continue

        rc_match = _ROW_COL_RE.match(raw_line)
        if rc_match and cur_key is not None and indent > cur_indent:
            field, val = rc_match.group(1), int(rc_match.group(2))
            if field == "row":
                cur_row = val
            else:
                cur_col = val
            continue

        key_match = _KEY_LINE_RE.match(raw_line)
        if key_match:
            k_indent = len(key_match.group(1))
            if cur_key is None or k_indent <= cur_indent:
                _flush()
                raw_key = key_match.group(2).strip()
                if raw_key.startswith('"') and raw_key.endswith('"'):
                    try:
                        parsed_key = json.loads(raw_key)
                    except ValueError:
                        parsed_key = raw_key[1:-1]
                elif raw_key.startswith("'") and raw_key.endswith("'"):
                    parsed_key = raw_key[1:-1]
                else:
                    parsed_key = raw_key
                cur_key = str(parsed_key)
                cur_indent = k_indent
                cur_row = None
                cur_col = None

    _flush()
    return positions


def wrap_icon_label(text: str, max_chars: int = 13, max_lines: int = 2) -> list[str]:
    """Split an icon label into at most max_lines lines, shortening the rest with '…'."""
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return [""]
    if max_lines <= 1 or len(cleaned) <= max_chars:
        if len(cleaned) <= max_chars:
            return [cleaned]
        return [cleaned[: max(1, max_chars - 1)] + "…"]

    tokens: list[str] = []
    for part in cleaned.split(" "):
        if len(part) > max_chars and "-" in part:
            subparts = part.split("-")
            for idx, sp in enumerate(subparts):
                if sp:
                    tokens.append(sp + ("-" if idx < len(subparts) - 1 else ""))
        else:
            tokens.append(part)

    lines: list[str] = []
    idx = 0
    while idx < len(tokens) and len(lines) < max_lines:
        is_last_line = len(lines) == max_lines - 1
        cur = ""
        while idx < len(tokens):
            tok = tokens[idx]
            sep = " " if (cur and not cur.endswith("-")) else ""
            candidate = cur + sep + tok
            if len(candidate) <= max_chars:
                cur = candidate
                idx += 1
            elif not cur:
                if is_last_line:
                    cur = tok[: max(1, max_chars - 1)] + "…"
                    idx = len(tokens)
                else:
                    cur = tok[:max_chars]
                    tokens[idx] = tok[max_chars:]
                break
            else:
                break

        if is_last_line and idx < len(tokens):
            if len(cur) >= max_chars:
                cur = cur[: max(1, max_chars - 1)] + "…"
            else:
                cur = cur.rstrip() + "…"
            lines.append(cur)
            break

        lines.append(cur)

    return lines or [""]


def build_icon_label_svg(lines: list[str], cell_w: int, cell_h: int, text_top_y: int = 74) -> str:
    """Build the SVG of a white, shadowed icon label the size of a transparent cell."""
    cx = cell_w / 2.0
    text_elems = []
    for idx, line in enumerate(lines):
        y = text_top_y + idx * 15
        escaped = xml_escape(line)
        text_elems.append(
            f'<text x="{cx:.1f}" y="{y}" text-anchor="middle" '
            f'font-family="Inter, Noto Sans, sans-serif" font-size="12" font-weight="600" '
            f'fill="#ffffff" filter="url(#iconTextShadow)">{escaped}</text>'
        )
    joined = "\n  ".join(text_elems)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cell_w} {cell_h}">
<defs>
  <filter id="iconTextShadow" x="-25%" y="-25%" width="150%" height="150%">
    <feDropShadow dx="0" dy="1.2" stdDeviation="1.6" flood-color="#000000" flood-opacity="0.92"/>
  </filter>
</defs>
  {joined}
</svg>"""


def build_icon_pill_svg(cell_w: int, cell_h: int, state: str) -> str:
    """Build the SVG of the background capsule for a hovered or selected icon."""
    if state == "selected":
        fill = "rgba(226,189,114,0.28)"
        stroke = "rgba(226,189,114,0.75)"
    else:
        fill = "rgba(255,255,255,0.14)"
        stroke = "rgba(255,255,255,0.26)"
    rw = max(12, cell_w - 6)
    rh = max(12, cell_h - 6)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cell_w} {cell_h}">
  <rect x="3" y="3" width="{rw}" height="{rh}" rx="10" ry="10"
        fill="{fill}" stroke="{stroke}" stroke-width="1.3"/>
</svg>"""


def compute_grid_metrics(workarea: tuple[int, int, int, int]) -> dict[str, int]:
    """Compute the desktop icon grid for a work area rectangle."""
    wx, wy, ww, wh = (int(v) for v in workarea)
    cols = max(1, (ww - 16) // 106)
    rows = max(1, (wh - 16) // 108)
    cell_w = max(64, (ww - 16) // cols)
    cell_h = max(72, (wh - 16) // rows)
    return {
        "cols": cols,
        "rows": rows,
        "cell_w": cell_w,
        "cell_h": cell_h,
        "origin_x": wx + 8,
        "origin_y": wy + 8,
    }


def load_icon_positions(path: Path) -> dict[str, tuple[int, int]]:
    """Load the saved icon (row, col) map from its JSON file."""
    target = Path(path)
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    result: dict[str, tuple[int, int]] = {}
    for k, v in raw.items():
        if isinstance(k, str) and isinstance(v, (list, tuple)) and len(v) == 2:
            r, c = v
            if (
                isinstance(r, int)
                and not isinstance(r, bool)
                and isinstance(c, int)
                and not isinstance(c, bool)
            ):
                result[k] = (r, c)
    return result


def save_icon_positions(positions: dict[str, tuple[int, int]], path: Path) -> None:
    """Save the icon (row, col) map to its JSON file atomically."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    clean = {str(k): [int(v[0]), int(v[1])] for k, v in positions.items()}
    payload = json.dumps(clean, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".icons-", suffix=".tmp", dir=str(target.parent))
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


def _nearest_free_cell(
    target_r: int,
    target_c: int,
    occupied: set[tuple[int, int]],
    rows: int,
    cols: int,
) -> tuple[int, int]:
    best_cell = (0, 0)
    best_dist = 10**9
    for c in range(cols):
        for r in range(rows):
            if (r, c) in occupied:
                continue
            dist = abs(r - target_r) + abs(c - target_c)
            if dist < best_dist:
                best_dist = dist
                best_cell = (r, c)
                if dist == 0:
                    return best_cell
    return best_cell


def assign_grid_positions(
    keys: list[str],
    saved: dict[str, tuple[int, int]],
    xfce_seed: dict[str, tuple[int, int]],
    cols: int,
    rows: int,
) -> dict[str, tuple[int, int]]:
    """Place the icon keys in grid cells without collisions."""
    cols = max(1, int(cols))
    rows = max(1, int(rows))
    assigned: dict[str, tuple[int, int]] = {}
    occupied: set[tuple[int, int]] = set()
    unplaced: list[str] = []

    for key in keys:
        pref = saved.get(key) or xfce_seed.get(key)
        if pref is None:
            unplaced.append(key)
            continue
        r = max(0, min(rows - 1, int(pref[0])))
        c = max(0, min(cols - 1, int(pref[1])))
        if (r, c) in occupied and len(occupied) < rows * cols:
            r, c = _nearest_free_cell(r, c, occupied, rows, cols)
        assigned[key] = (r, c)
        occupied.add((r, c))

    for key in unplaced:
        placed = False
        for c in range(cols):
            for r in range(rows):
                if (r, c) not in occupied:
                    assigned[key] = (r, c)
                    occupied.add((r, c))
                    placed = True
                    break
            if placed:
                break
        if not placed:
            assigned[key] = (0, 0)

    return assigned


def _fit_icon_pixbuf(pb: GdkPixbuf.Pixbuf | None, target_size: int = ICON_SIZE) -> GdkPixbuf.Pixbuf | None:
    if pb is None:
        return None
    if not pb.get_has_alpha():
        pb = pb.add_alpha(False, 0, 0, 0)
    w = pb.get_width()
    h = pb.get_height()
    if w <= 0 or h <= 0:
        return None
    if w == target_size and h == target_size:
        return pb
    scale = min(target_size / w, target_size / h)
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    return pb.scale_simple(nw, nh, GdkPixbuf.InterpType.BILINEAR)


def unique_dest_path(dest_dir: Path, name: str, is_dir: bool = False) -> Path:
    """Return a file/folder path that does not collide in the target directory."""
    base_dir = Path(dest_dir)
    candidate = base_dir / name
    if not candidate.exists() and not candidate.is_symlink():
        return candidate
    p = Path(name)
    stem = name if is_dir or not p.suffix else p.stem
    suffix = "" if is_dir or not p.suffix else p.suffix
    idx = 2
    while True:
        alt = base_dir / f"{stem} ({idx}){suffix}"
        if not alt.exists() and not alt.is_symlink():
            return alt
        idx += 1


def parse_clipboard_uris(text: str, gnome_format: bool = False) -> tuple[bool, list[str]]:
    """Parse (is_cut, local_paths) from GNOME or URI-list clipboard text."""
    if not text:
        return False, []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return False, []

    is_cut = False
    if gnome_format:
        action = lines[0].lower()
        if action in ("copy", "cut"):
            is_cut = action == "cut"
            lines = lines[1:]

    paths: list[str] = []
    for line in lines:
        if line.startswith("#"):
            continue
        parsed = urlparse(line)
        if parsed.scheme == "file":
            local = unquote(parsed.path)
            if local:
                paths.append(local)
    return is_cut, paths


def build_clipboard_text(paths: list[str], is_cut: bool = False, gnome_format: bool = False) -> str:
    """The opposite of parse_clipboard_uris."""
    uris = [Path(p).as_uri() for p in paths]
    if gnome_format:
        return "\n".join(("cut" if is_cut else "copy", *uris))
    return "".join(uri + "\r\n" for uri in uris)


def _plain_pixbuf(rgba: int) -> GdkPixbuf.Pixbuf:
    pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 4, 4)
    pb.fill(rgba)
    return pb


def list_template_files() -> list[Path]:
    """List the non-hidden template files in the user's templates directory."""
    candidates: list[Path] = []
    raw = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_TEMPLATES)
    if raw:
        candidates.append(Path(raw))
    candidates.append(Path.home() / "Templates")
    candidates.append(Path.home() / "Şablonlar")

    tpl_dir: Path | None = None
    for cand in candidates:
        if cand.is_dir():
            tpl_dir = cand
            break
    if tpl_dir is None:
        return []

    return sorted(
        (p for p in tpl_dir.iterdir() if not p.name.startswith(".") and p.is_file()),
        key=lambda p: p.name.lower(),
    )


@dataclass
class DesktopIconItem:
    key: str
    label: str
    kind: str  # "desktop_app" | "file" | "dir" | "home" | "trash" | "mount" | "volume"
    path: str
    uri: str
    row: int
    col: int
    x: float
    y: float
    w: int
    h: int
    tile_pb: GdkPixbuf.Pixbuf
    volume: Gio.Volume | None = None
    mount: Gio.Mount | None = None
    mounted: bool = True
    can_eject: bool = False
    device_path: str = ""


class DesktopIconManager:
    """Manages the desktop icons (~/Desktop, Home, Trash, mounted volumes) and draws them for the GPU layer."""

    band_pb = _plain_pixbuf(0xE2BD7230)              # the selection rectangle and its edge
    band_edge_pb = _plain_pixbuf(0xE2BD72D0)
    scale = 1                 # screen pixels per logical pixel; icon pictures are drawn that much larger

    def __init__(
        self,
        positions_path: Path,
        on_changed: Callable[[], None] | None = None,
    ):
        self.positions_path = Path(positions_path)
        self.on_changed = on_changed
        self.desktop_dir = self._resolve_desktop_dir()
        self.metrics = compute_grid_metrics((0, 0, 1920, 1080))
        self.items: list[DesktopIconItem] = []
        self.hover_pill_pb: GdkPixbuf.Pixbuf | None = None
        self.selected_pill_pb: GdkPixbuf.Pixbuf | None = None
        self._monitors: list[Gio.FileMonitor] = []
        self._vol_monitor: Gio.VolumeMonitor | None = None
        self._vol_sigs: list[int] = []
        self._debounce_source: int | None = None
        self._xfconf_flags = self._query_xfce_desktop_icon_flags()
        self._setup_monitors()

    @staticmethod
    def _resolve_desktop_dir() -> Path:
        raw = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
        if raw:
            p = Path(raw)
            if p.is_dir():
                return p
        return Path.home() / "Desktop"

    @staticmethod
    def _query_xfce_desktop_icon_flags() -> dict[str, bool]:
        flags = {
            "show_home": True,
            "show_trash": True,
            "show_filesystem": False,
            "show_removable": True,
        }
        mapping = {
            "/desktop-icons/file-icons/show-home": "show_home",
            "/desktop-icons/file-icons/show-trash": "show_trash",
            "/desktop-icons/file-icons/show-filesystem": "show_filesystem",
            "/desktop-icons/file-icons/show-removable": "show_removable",
        }
        try:
            proc = subprocess.run(
                ["xfconf-query", "-c", "xfce4-desktop", "-lv"],
                capture_output=True,
                text=True,
                timeout=1.5,
                check=False,
            )
            if proc.returncode == 0:
                for line in proc.stdout.splitlines():
                    parts = line.split()
                    if len(parts) >= 2 and parts[0] in mapping:
                        val = parts[-1].strip().lower()
                        if val in ("true", "false"):
                            flags[mapping[parts[0]]] = val == "true"
        except Exception:
            pass
        return flags

    def _setup_monitors(self) -> None:
        try:
            if self.desktop_dir.is_dir():
                gf = Gio.File.new_for_path(str(self.desktop_dir))
                mon = gf.monitor_directory(Gio.FileMonitorFlags.NONE, None)
                mon.connect("changed", lambda *_: self._schedule_refresh())
                self._monitors.append(mon)
        except Exception:
            pass
        try:
            tf = Gio.File.new_for_uri("trash:///")
            tmon = tf.monitor_directory(Gio.FileMonitorFlags.NONE, None)
            tmon.connect("changed", lambda *_: self._schedule_refresh())
            self._monitors.append(tmon)
        except Exception:
            pass
        try:
            vm = Gio.VolumeMonitor.get()
            self._vol_monitor = vm
            for sig in (
                "mount-added",
                "mount-removed",
                "mount-changed",
                "volume-added",
                "volume-removed",
                "volume-changed",
            ):
                self._vol_sigs.append(vm.connect(sig, lambda *_: self._schedule_refresh()))
        except Exception:
            pass

    def _schedule_refresh(self) -> None:
        if self._debounce_source is not None:
            GLib.source_remove(self._debounce_source)
        self._debounce_source = GLib.timeout_add(250, self._on_debounced_refresh)

    def _on_debounced_refresh(self) -> bool:
        self._debounce_source = None
        self.refresh()
        if self.on_changed is not None:
            self.on_changed()
        return False

    def configure_workarea(self, workarea: tuple[int, int, int, int], scale: int = 1) -> None:
        self.metrics = compute_grid_metrics(workarea)
        self.scale = scale
        cw = self.metrics["cell_w"]
        ch = self.metrics["cell_h"]
        self.hover_pill_pb = render_svg_to_pixbuf(build_icon_pill_svg(cw, ch, "hover"), cw * scale, ch * scale)
        self.selected_pill_pb = render_svg_to_pixbuf(build_icon_pill_svg(cw, ch, "selected"), cw * scale, ch * scale)
        self.refresh()

    def _load_pixbuf_for_gicon(
        self,
        theme: Gtk.IconTheme,
        gicon: Gio.Icon | None,
        fallback_names: tuple[str, ...],
        custom_icon_str: str | None = None,
    ) -> GdkPixbuf.Pixbuf | None:
        size = ICON_SIZE * self.scale
        if custom_icon_str:
            custom_p = Path(custom_icon_str)
            if custom_p.is_absolute() and custom_p.is_file():
                try:
                    pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(custom_p), size, size, True)
                    return _fit_icon_pixbuf(pb, size)
                except Exception:
                    pass

        if gicon is not None:
            if isinstance(gicon, Gio.FileIcon):
                f = gicon.get_file()
                fpath = f.get_path() if f is not None else None
                if fpath and Path(fpath).is_file():
                    try:
                        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(fpath, size, size, True)
                        return _fit_icon_pixbuf(pb, size)
                    except Exception:
                        pass
            try:
                info = theme.lookup_by_gicon(gicon, size, Gtk.IconLookupFlags.FORCE_SIZE)
                if info is not None:
                    return _fit_icon_pixbuf(info.load_icon(), size)
            except Exception:
                pass

        for name in fallback_names:
            try:
                pb = theme.load_icon(name, size, Gtk.IconLookupFlags.FORCE_SIZE)
                if pb is not None:
                    return _fit_icon_pixbuf(pb, size)
            except Exception:
                continue
        return None

    @staticmethod
    def _read_desktop_icon_field(path: Path) -> str | None:
        try:
            with path.open(encoding="utf-8", errors="replace") as handle:
                head = handle.read(65536)
            for line in head.splitlines():
                if line.startswith("Icon="):
                    return line.split("=", 1)[1].strip()
        except OSError:
            pass
        return None

    def _render_tile_pixbuf(
        self,
        label: str,
        icon_pb: GdkPixbuf.Pixbuf | None,
        icon_alpha: int = 255,
    ) -> GdkPixbuf.Pixbuf:
        cw = self.metrics["cell_w"]
        ch = self.metrics["cell_h"]
        k = self.scale
        lines = wrap_icon_label(label, max_chars=13, max_lines=2)
        tile = render_svg_to_pixbuf(build_icon_label_svg(lines, cw, ch, text_top_y=74), cw * k, ch * k)
        if icon_pb is not None:
            ix = (cw * k - icon_pb.get_width()) // 2
            iy = 10 * k + (ICON_SIZE * k - icon_pb.get_height()) // 2
            composite_layer(tile, icon_pb, ix, iy, alpha=icon_alpha)
        return tile

    def _scan_entries(self) -> list[dict]:
        entries: list[dict] = []
        theme = Gtk.IconTheme.get_default()

        if self._xfconf_flags.get("show_home", True):
            home = Path.home()
            gf = Gio.File.new_for_path(str(home))
            try:
                fi = gf.query_info("standard::display-name,standard::icon", Gio.FileQueryInfoFlags.NONE, None)
                gicon = fi.get_icon()
            except Exception:
                gicon = Gio.ThemedIcon.new("user-home")
            icon_pb = self._load_pixbuf_for_gicon(theme, gicon, ("user-home", "folder-home", "folder"))
            entries.append(
                {
                    "key": str(home),
                    "label": home.name or tr("Home"),
                    "kind": "home",
                    "path": str(home),
                    "uri": gf.get_uri(),
                    "icon_pb": icon_pb,
                }
            )

        if self._xfconf_flags.get("show_filesystem", False):
            rf = Gio.File.new_for_path("/")
            icon_pb = self._load_pixbuf_for_gicon(theme, Gio.ThemedIcon.new("drive-harddisk"), ("drive-harddisk", "folder"))
            entries.append(
                {
                    "key": "/",
                    "label": tr("File System"),
                    "kind": "dir",
                    "path": "/",
                    "uri": rf.get_uri(),
                    "icon_pb": icon_pb,
                }
            )

        if self._xfconf_flags.get("show_trash", True):
            tf = Gio.File.new_for_uri("trash:///")
            label = tr("Trash")
            gicon = Gio.ThemedIcon.new("user-trash")
            try:
                fi = tf.query_info("standard::display-name,standard::icon", Gio.FileQueryInfoFlags.NONE, None)
                label = fi.get_display_name() or label
                if fi.get_icon() is not None:
                    gicon = fi.get_icon()
            except Exception:
                pass
            icon_pb = self._load_pixbuf_for_gicon(theme, gicon, ("user-trash", "user-trash-full"))
            entries.append(
                {
                    "key": "trash:///",
                    "label": label,
                    "kind": "trash",
                    "path": "",
                    "uri": "trash:///",
                    "icon_pb": icon_pb,
                }
            )

        if self._xfconf_flags.get("show_removable", True) and self._vol_monitor is not None:
            seen_mount_uris: set[str] = set()
            seen_keys: set[str] = set()
            try:
                for vol in self._vol_monitor.get_volumes():
                    mount = vol.get_mount()
                    if mount is None and not vol.can_mount():
                        continue
                    dev_path = vol.get_identifier("unix-device") or ""
                    key = (
                        vol.get_uuid()
                        or (mount.get_uuid() if mount is not None else None)
                        or dev_path
                        or vol.get_name()
                        or ""
                    )
                    if not key or key in seen_keys:
                        continue
                    if mount is not None:
                        root = mount.get_root()
                        uri = root.get_uri() if root is not None else ""
                        mpath = (root.get_path() or "") if root is not None else ""
                        if uri:
                            seen_mount_uris.add(uri)
                        seen_keys.add(key)
                        icon_pb = self._load_pixbuf_for_gicon(
                            theme,
                            mount.get_icon() or vol.get_icon(),
                            ("drive-removable-media", "drive-harddisk", "folder"),
                        )
                        entries.append(
                            {
                                "key": key,
                                "label": mount.get_name() or vol.get_name() or Path(mpath).name or tr("Volume"),
                                "kind": "mount",
                                "path": mpath,
                                "uri": uri,
                                "icon_pb": icon_pb,
                                "volume": vol,
                                "mount": mount,
                                "mounted": True,
                                "can_eject": bool(mount.can_eject() or vol.can_eject()),
                                "device_path": dev_path,
                            }
                        )
                    else:
                        seen_keys.add(key)
                        icon_pb = self._load_pixbuf_for_gicon(
                            theme,
                            vol.get_icon(),
                            ("drive-removable-media", "drive-harddisk", "folder"),
                        )
                        entries.append(
                            {
                                "key": key,
                                "label": vol.get_name() or tr("Volume"),
                                "kind": "volume",
                                "path": "",
                                "uri": "",
                                "icon_pb": icon_pb,
                                "volume": vol,
                                "mount": None,
                                "mounted": False,
                                "can_eject": bool(vol.can_eject()),
                                "device_path": dev_path,
                            }
                        )
            except Exception:
                pass
            try:
                for m in self._vol_monitor.get_mounts():
                    if m.is_shadowed():
                        continue
                    root = m.get_root()
                    if root is None:
                        continue
                    uri = root.get_uri()
                    if uri in seen_mount_uris:
                        continue
                    key = m.get_uuid() or uri
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    mpath = root.get_path() or ""
                    icon_pb = self._load_pixbuf_for_gicon(
                        theme,
                        m.get_icon(),
                        ("drive-removable-media", "drive-harddisk", "folder"),
                    )
                    entries.append(
                        {
                            "key": key,
                            "label": m.get_name() or Path(mpath).name or tr("Volume"),
                            "kind": "mount",
                            "path": mpath,
                            "uri": uri,
                            "icon_pb": icon_pb,
                            "volume": m.get_volume(),
                            "mount": m,
                            "mounted": True,
                            "can_eject": bool(m.can_eject()),
                            "device_path": "",
                        }
                    )
            except Exception:
                pass

        if self.desktop_dir.is_dir():
            for p in sorted(self.desktop_dir.iterdir(), key=lambda x: x.name.lower()):
                if p.name.startswith("."):
                    continue
                gf = Gio.File.new_for_path(str(p))
                if p.suffix == ".desktop":
                    app_info = Gio.DesktopAppInfo.new_from_filename(str(p))
                    if app_info is not None:
                        label = app_info.get_display_name() or p.stem
                        gicon = app_info.get_icon()
                        custom_icon = self._read_desktop_icon_field(p)
                        icon_pb = self._load_pixbuf_for_gicon(
                            theme,
                            gicon,
                            ("application-x-executable", "application-x-desktop"),
                            custom_icon_str=custom_icon,
                        )
                        entries.append(
                            {
                                "key": str(p),
                                "label": label,
                                "kind": "desktop_app",
                                "path": str(p),
                                "uri": gf.get_uri(),
                                "icon_pb": icon_pb,
                            }
                        )
                        continue
                try:
                    fi = gf.query_info(
                        "standard::display-name,standard::icon,standard::type",
                        Gio.FileQueryInfoFlags.NONE,
                        None,
                    )
                    label = fi.get_display_name() or p.name
                    gicon = fi.get_icon()
                    is_dir = fi.get_file_type() == Gio.FileType.DIRECTORY
                except Exception:
                    label = p.name
                    gicon = None
                    is_dir = p.is_dir()

                fallbacks = ("folder", "inode-directory") if is_dir else ("text-x-generic", "application-octet-stream")
                icon_pb = self._load_pixbuf_for_gicon(theme, gicon, fallbacks)
                entries.append(
                    {
                        "key": str(p),
                        "label": label,
                        "kind": "dir" if is_dir else "file",
                        "path": str(p),
                        "uri": gf.get_uri(),
                        "icon_pb": icon_pb,
                    }
                )

        return entries

    def _cell_xy(self, row: int, col: int) -> tuple[float, float]:
        return (
            float(self.metrics["origin_x"] + col * self.metrics["cell_w"]),
            float(self.metrics["origin_y"] + row * self.metrics["cell_h"]),
        )

    def refresh(self) -> None:
        self._xfconf_flags = self._query_xfce_desktop_icon_flags()
        entries = self._scan_entries()
        saved = load_icon_positions(self.positions_path)
        xfce_seed = parse_xfce_icon_positions()
        keys = [e["key"] for e in entries]
        grid_pos = assign_grid_positions(
            keys,
            saved=saved,
            xfce_seed=xfce_seed,
            cols=self.metrics["cols"],
            rows=self.metrics["rows"],
        )

        cw = self.metrics["cell_w"]
        ch = self.metrics["cell_h"]
        new_items: list[DesktopIconItem] = []
        for entry in entries:
            row, col = grid_pos[entry["key"]]
            px, py = self._cell_xy(row, col)
            is_mounted = bool(entry.get("mounted", True))
            tile_pb = self._render_tile_pixbuf(
                entry["label"],
                entry["icon_pb"],
                icon_alpha=255 if is_mounted else 175,
            )
            new_items.append(
                DesktopIconItem(
                    key=entry["key"],
                    label=entry["label"],
                    kind=entry["kind"],
                    path=entry["path"],
                    uri=entry["uri"],
                    row=row,
                    col=col,
                    x=px,
                    y=py,
                    w=cw,
                    h=ch,
                    tile_pb=tile_pb,
                    volume=entry.get("volume"),
                    mount=entry.get("mount"),
                    mounted=is_mounted,
                    can_eject=bool(entry.get("can_eject", False)),
                    device_path=str(entry.get("device_path", "")),
                )
            )
        self.items = new_items

    def get_tile_pixbuf_map(self) -> dict[str, GdkPixbuf.Pixbuf]:
        return {item.key: item.tile_pb for item in self.items}

    def get_item(self, key: str | None) -> DesktopIconItem | None:
        if key is None:
            return None
        for item in self.items:
            if item.key == key:
                return item
        return None

    def hit_test(self, px: float, py: float) -> DesktopIconItem | None:
        for item in reversed(self.items):
            if item.x <= px <= item.x + item.w and item.y <= py <= item.y + item.h:
                return item
        return None

    def items_in_rect(self, x0: float, y0: float, x1: float, y1: float) -> list[DesktopIconItem]:
        """The icons a selection rectangle touches; the empty edge of a cell does not count."""
        left, right, top, bottom = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        edge = 14
        return [it for it in self.items
                if it.x + edge <= right and it.x + it.w - edge >= left and it.y + edge <= bottom and it.y + it.h - edge >= top]

    def move_items(self, origins: dict[str, tuple[float, float]], dx: float, dy: float, bounds_w: int, bounds_h: int) -> None:
        """Move icons together from where they were; the group stops as a whole at the edge of the screen."""
        moving = [(it, *origins[it.key]) for it in self.items if it.key in origins]
        if not moving:
            return
        dx = max(-min(x for _it, x, _y in moving), min(min(bounds_w - it.w - x for it, x, _y in moving), dx))
        dy = max(-min(y for _it, _x, y in moving), min(min(bounds_h - it.h - y for it, _x, y in moving), dy))
        for it, x, y in moving:
            it.x, it.y = float(x + dx), float(y + dy)

    def snap_items_to_grid(self, key: str, keys: set[str]) -> None:
        """Drop the icon `key` into the nearest cell and the other `keys` with it. Icons in the way take the cells left behind."""
        lead = self.get_item(key)
        if lead is None:
            return
        cols, rows = self.metrics["cols"], self.metrics["rows"]
        group = [it for it in self.items if it.key in keys or it is lead]
        d_col = int(round((lead.x - self.metrics["origin_x"]) / self.metrics["cell_w"])) - lead.col
        d_row = int(round((lead.y - self.metrics["origin_y"]) / self.metrics["cell_h"])) - lead.row
        d_col = max(-min(it.col for it in group), min(cols - 1 - max(it.col for it in group), d_col))
        d_row = max(-min(it.row for it in group), min(rows - 1 - max(it.row for it in group), d_row))

        old = [(it.row, it.col) for it in group]
        new = {(row + d_row, col + d_col) for row, col in old}
        in_the_way = [it for it in self.items if it not in group and (it.row, it.col) in new]
        for it in group:
            it.row, it.col = it.row + d_row, it.col + d_col
        for it, cell in zip(in_the_way, sorted(set(old) - new)):
            it.row, it.col = cell
        for it in (*group, *in_the_way):
            it.x, it.y = self._cell_xy(it.row, it.col)

        saved = load_icon_positions(self.positions_path)
        for it in self.items:
            saved[it.key] = (it.row, it.col)
        save_icon_positions(saved, self.positions_path)

    @staticmethod
    def is_trusted(item: DesktopIconItem) -> bool:
        """A launcher can run any command. One that merely landed on the desktop, such as a download, is not executable."""
        if item.kind != "desktop_app" or not item.path:
            return True
        path = Path(item.path)
        try:
            real = path.resolve(strict=True)
            info = real.stat()
        except OSError:
            return False
        if info.st_uid == 0 and not info.st_mode & 0o022:           # part of an installed program
            return True
        return info.st_uid == os.getuid() and bool(info.st_mode & 0o100)

    @staticmethod
    def launcher_command(item: DesktopIconItem) -> str:
        app_info = Gio.DesktopAppInfo.new_from_filename(item.path)
        return (app_info.get_commandline() if app_info is not None else None) or "?"

    @staticmethod
    def trust(item: DesktopIconItem) -> None:
        path = Path(item.path)
        path.chmod(path.stat().st_mode | 0o100)

    def launch_item(self, item: DesktopIconItem) -> None:
        """Open a file, folder or launcher. The window asks first about launchers that are not trusted."""
        if item.kind == "volume":
            self.mount_volume(item, open_after=True)
            return

        if item.kind == "desktop_app" and item.path:
            try:
                app_info = Gio.DesktopAppInfo.new_from_filename(item.path)
                if app_info is not None:
                    app_info.launch([], None)
            except GLib.Error:
                pass
            return

        self._open_uri(item.uri)

    @staticmethod
    def _open_uri(uri: str) -> None:
        if not uri:
            return
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
            return
        except Exception:
            pass
        spawn(["xdg-open", uri])

    def mount_volume(self, item: DesktopIconItem, open_after: bool = True) -> None:
        if item.volume is not None:
            def _on_mounted(vol, res):
                try:
                    vol.mount_finish(res)
                except Exception:
                    return
                self._schedule_refresh()
                if open_after:
                    mount = vol.get_mount()
                    root = mount.get_root() if mount is not None else None
                    if root is not None:
                        self._open_uri(root.get_uri())

            try:
                op = Gtk.MountOperation.new(None)
                item.volume.mount(Gio.MountMountFlags.NONE, op, None, _on_mounted)
                return
            except Exception:
                pass

        if item.device_path:
            try:
                subprocess.Popen(
                    ["gio", "mount", "-d", item.device_path],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self._schedule_refresh()
            except Exception:
                pass

    def unmount_item(self, item: DesktopIconItem) -> None:
        if item.mount is None:
            return

        def _done(mount, res):
            try:
                mount.unmount_with_operation_finish(res)
            except Exception:
                pass
            self._schedule_refresh()

        try:
            op = Gtk.MountOperation.new(None)
            item.mount.unmount_with_operation(Gio.MountUnmountFlags.NONE, op, None, _done)
        except Exception:
            pass

    def eject_item(self, item: DesktopIconItem) -> None:
        def _done_mount(mount, res):
            try:
                mount.eject_with_operation_finish(res)
            except Exception:
                pass
            self._schedule_refresh()

        def _done_vol(vol, res):
            try:
                vol.eject_with_operation_finish(res)
            except Exception:
                pass
            self._schedule_refresh()

        try:
            op = Gtk.MountOperation.new(None)
            if item.mount is not None:
                item.mount.eject_with_operation(Gio.MountUnmountFlags.NONE, op, None, _done_mount)
            elif item.volume is not None:
                item.volume.eject_with_operation(Gio.MountUnmountFlags.NONE, op, None, _done_vol)
        except Exception:
            pass

    @staticmethod
    def _validate_new_name(name: str) -> str | None:
        clean = (name or "").strip()
        if not clean or clean in (".", "..") or "/" in clean or "\x00" in clean:
            return None
        return clean

    def create_folder(self, name: str) -> Path | None:
        clean = self._validate_new_name(name)
        if clean is None:
            return None
        self.desktop_dir.mkdir(parents=True, exist_ok=True)
        dest = unique_dest_path(self.desktop_dir, clean, is_dir=True)
        dest.mkdir(parents=False, exist_ok=False)
        self.refresh()
        return dest

    def create_empty_file(self, name: str) -> Path | None:
        clean = self._validate_new_name(name)
        if clean is None:
            return None
        self.desktop_dir.mkdir(parents=True, exist_ok=True)
        dest = unique_dest_path(self.desktop_dir, clean, is_dir=False)
        dest.touch(exist_ok=False)
        self.refresh()
        return dest

    def create_from_template(self, template_path: Path, name: str) -> Path | None:
        clean = self._validate_new_name(name)
        src = Path(template_path)
        if clean is None or not src.is_file():
            return None
        self.desktop_dir.mkdir(parents=True, exist_ok=True)
        dest = unique_dest_path(self.desktop_dir, clean, is_dir=False)
        shutil.copy2(str(src), str(dest))
        self.refresh()
        return dest

    def rename_item(self, item: DesktopIconItem, new_name: str) -> Path | None:
        if item.kind not in FILE_KINDS or not item.path:
            return None
        clean = self._validate_new_name(new_name)
        if clean is None:
            return None
        src = Path(item.path)
        if not src.exists():
            return None
        dest = src.parent / clean
        if dest == src or dest.exists() or dest.is_symlink():
            return None
        src.rename(dest)

        saved = load_icon_positions(self.positions_path)
        old_key = str(src)
        new_key = str(dest)
        if old_key in saved:
            saved[new_key] = saved.pop(old_key)
        else:
            saved[new_key] = (item.row, item.col)
        save_icon_positions(saved, self.positions_path)
        self.refresh()
        return dest

    def paste_paths(self, paths: list[str], is_cut: bool = False) -> int:
        if not paths:
            return 0
        self.desktop_dir.mkdir(parents=True, exist_ok=True)
        count = 0
        for raw in paths:
            src = Path(raw)
            if not src.exists() and not src.is_symlink():
                continue
            is_dir = src.is_dir() and not src.is_symlink()
            dest = unique_dest_path(self.desktop_dir, src.name, is_dir=is_dir)
            try:
                if is_cut:
                    if src.parent.resolve() == self.desktop_dir.resolve():
                        continue
                    shutil.move(str(src), str(dest))
                elif is_dir:
                    shutil.copytree(str(src), str(dest), symlinks=True)
                else:
                    shutil.copy2(str(src), str(dest))
                count += 1
            except Exception:
                continue
        if count:
            self.refresh()
        return count

    def arrange_icons(self) -> None:
        order_rank = {
            "home": 0,
            "dir": 1,
            "mount": 1,
            "volume": 1,
            "desktop_app": 2,
            "file": 3,
            "trash": 4,
        }
        cols = max(1, self.metrics["cols"])
        rows = max(1, self.metrics["rows"])
        sorted_items = sorted(
            self.items,
            key=lambda it: (order_rank.get(it.kind, 3), it.label.lower()),
        )
        saved = load_icon_positions(self.positions_path)
        for it in self.items:
            saved.pop(it.key, None)

        occupied: set[tuple[int, int]] = set()
        non_trash = [it for it in sorted_items if it.kind != "trash"]
        trash_items = [it for it in sorted_items if it.kind == "trash"]

        for it in trash_items:
            cell = (rows - 1, cols - 1)
            if cell in occupied and len(occupied) < rows * cols:
                cell = _nearest_free_cell(rows - 1, cols - 1, occupied, rows, cols)
            saved[it.key] = cell
            occupied.add(cell)

        r, c = 0, 0
        for it in non_trash:
            while (r, c) in occupied and c < cols:
                r += 1
                if r >= rows:
                    r = 0
                    c += 1
            if c >= cols:
                cell = _nearest_free_cell(0, 0, occupied, rows, cols)
            else:
                cell = (r, c)
            saved[it.key] = cell
            occupied.add(cell)

        save_icon_positions(saved, self.positions_path)
        self.refresh()

    @staticmethod
    def _ask_file_manager(method: str, uris: list[str], fallback: str) -> None:
        """Ask whichever file manager the desktop uses; if it cannot do that, open the folder `fallback` instead."""
        def answered(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error:
                DesktopIconManager._open_uri(fallback)

        try:
            Gio.bus_get_sync(Gio.BusType.SESSION, None).call(
                "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1",
                method, GLib.Variant("(ass)", (uris, "")), None,
                Gio.DBusCallFlags.NONE, 5000, None, answered)
        except GLib.Error:
            DesktopIconManager._open_uri(fallback)

    @staticmethod
    def open_in_file_manager(item: DesktopIconItem) -> None:
        """Show the item selected in its folder."""
        if item.kind not in FILE_KINDS or not item.path:
            DesktopIconManager._open_uri(item.uri)
            return
        path = Path(item.path)
        DesktopIconManager._ask_file_manager("ShowItems", [path.as_uri()], path.parent.as_uri())

    @staticmethod
    def show_properties(items: list[DesktopIconItem]) -> None:
        paths = [Path(it.path) for it in items if it.path]
        if paths:
            DesktopIconManager._ask_file_manager("ShowItemProperties", [p.as_uri() for p in paths], paths[0].parent.as_uri())

    @staticmethod
    def common_content_type(items: list[DesktopIconItem]) -> str | None:
        """The type of the files, or None if they differ or cannot be opened with a program of choice."""
        types = set()
        for item in items:
            if item.kind not in ("file", "dir") or not item.path:
                return None
            try:
                info = Gio.File.new_for_path(item.path).query_info("standard::content-type", Gio.FileQueryInfoFlags.NONE, None)
            except GLib.Error:
                return None
            types.add(info.get_content_type())
        return types.pop() if len(types) == 1 else None

    @staticmethod
    def open_with(app: Gio.AppInfo, items: list[DesktopIconItem]) -> None:
        try:
            app.launch([Gio.File.new_for_path(it.path) for it in items], None)
        except GLib.Error:
            pass

    def trash_item(self, item: DesktopIconItem) -> bool:
        if item.kind not in FILE_KINDS or not item.path:
            return False
        try:
            gf = Gio.File.new_for_path(item.path)
            ok = gf.trash(None)
            if ok:
                self._schedule_refresh()
            return bool(ok)
        except Exception:
            return False

    def empty_trash(self) -> None:
        try:
            subprocess.Popen(
                ["gio", "trash", "--empty"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            GLib.timeout_add(400, self._on_debounced_refresh)
        except Exception:
            pass

    def close(self) -> None:
        if self._debounce_source is not None:
            GLib.source_remove(self._debounce_source)
            self._debounce_source = None
        for mon in self._monitors:
            try:
                mon.cancel()
            except Exception:
                pass
        self._monitors.clear()
        if self._vol_monitor is not None:
            for sid in self._vol_sigs:
                try:
                    self._vol_monitor.disconnect(sid)
                except Exception:
                    pass
            self._vol_sigs.clear()
            self._vol_monitor = None
