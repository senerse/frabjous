"""Main GTK 3 + OpenGL (GLX / Gtk.GLArea) application: desktop clock tower and live atmosphere."""

import argparse
from datetime import datetime, timedelta
import math
import os
from pathlib import Path
import sys
import signal
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

try:
    gi.require_version("GdkX11", "3.0")
    from gi.repository import GdkX11  # noqa: E402
except Exception:
    GdkX11 = None

from . import about
from . import almanac
from . import desktop_env
from . import herald as herald_scene
from . import holiday as holiday_theme
from .ambience import AmbiencePlayer
from .atmosphere import TIME_MODES, atmosphere_status_label, compute_atmosphere, plaque_weather
from .audio import CHIME_STYLES, ChimePlayer
from . import i18n
from .i18n import format_clock_parts, tr
from .config import (
    PROJECT_ROOT,
    APP_TITLE,
    DEFAULT_SKY_MASK_PATH,
    SCENE_CLEAN_PATH,
    SCENE_FG_PATH,
    SCENE_DAY_PATH,
    SKY_PLATE_PATH,
    SCROLL_TEXT_LIMIT,
    VOLUMES,
    clean_scroll_text,
    desktop_icons_path,
    is_autostart_enabled,
    load_config,
    load_scene,
    pid_file_path,
    save_config,
    save_scene,
    set_autostart_enabled,
)
from .desktop_icons import FILE_KINDS, DesktopIconManager, build_clipboard_text, list_template_files, parse_clipboard_uris
from .gl_engine import GLTowerRenderer, GLXContextHelper, lightning_strike
from .layers import (
    build_calibration_overlay_svg,
    build_chamber_glass_svg,
    build_chamber_mask_svg,
    build_date_plaque_svg,
    build_signature_scroll_svg,
    build_door_svg,
    build_firefly_glow_svg,
    build_floating_lantern_svg,
    build_hands_svg,
    build_bracket_svg,
    build_rope_svg,
    build_second_hand_svg,
    build_pendulum_clipped_svg,
    build_pendulum_upright_svg,
    composite_layer,
    compute_layout,
    scene_crop,
    render_svg_to_pixbuf,
)
from . import rabbit as rabbit_scene
from .visibility import DesktopCoverWatcher, on_battery
from .weather import WEATHER_MODES, WeatherService


PROP_LAYERS = (
    # (texture name, SVG builder, width, height)
    ("door_frame", lambda: build_door_svg("frame"), 176, 320),
    ("door_leaf", lambda: build_door_svg("leaf"), 120, 296),
    ("rope", build_rope_svg, 80, 692),
    ("bracket", build_bracket_svg, 100, 80),
    ("second", lambda: build_second_hand_svg(load_scene()), 400, 400),
)


def pendulum_phase(wall):
    """Seconds pendulum: reaches one end on every full second (even second +1, odd second -1)."""
    return math.cos(math.pi * (wall % 2.0))


def upload_scene(renderer, full_w, full_h):
    """Everything that does not change with time; nothing is kept in memory after it reaches the GPU."""
    for name, path in (("bg", SCENE_FG_PATH), ("scene_day", SCENE_DAY_PATH), ("sky_plate", SKY_PLATE_PATH),
                       ("sky_mask", DEFAULT_SKY_MASK_PATH)):
        plate = load_scene_plate(path, full_w, full_h)
        renderer.upload_pixbuf(name, plate)
        if name == "sky_mask":
            renderer.upload_pixbuf("fog_mask", plate.scale_simple(96, 54, GdkPixbuf.InterpType.BILINEAR))
    upload_guard_rig(renderer)
    for name, pb in load_prop_pixbufs().items():
        renderer.upload_pixbuf(name, pb, mipmap=True)


def upload_layout(renderer, scene, crop, out_w, out_h, scroll_text=""):
    """The parts drawn for this very screen size: the chamber's mask and glass, the pendulum and the lights; also the parchment, in the current language."""
    ch = compute_layout(scene, crop, out_w, out_h)["chamber"]
    for name, build in (("mask", build_chamber_mask_svg), ("glass", build_chamber_glass_svg)):
        renderer.upload_pixbuf(name, render_svg_to_pixbuf(build(scene, crop, out_w, out_h), out_w, out_h))
    renderer.upload_pixbuf("pendulum", render_svg_to_pixbuf(
        build_pendulum_upright_svg(0.0), max(16, ch["pend_w"] * 2.0), max(24, ch["pend_h"] * 2.0)), mipmap=True)
    renderer.upload_pixbuf("lantern", render_svg_to_pixbuf(build_floating_lantern_svg(), 192, 256), mipmap=True)
    renderer.upload_pixbuf("firefly", render_svg_to_pixbuf(build_firefly_glow_svg(), 64, 64))
    scroll, height = build_signature_scroll_svg(tr(about.SCROLL), scroll_text)
    renderer.upload_pixbuf("scroll", render_svg_to_pixbuf(scroll, 408, height), mipmap=True)


def upload_guard_rig(renderer):
    """Parts for the New Year decorations, the Snow Hatter and the guard puppets; without the files the guards only blink."""
    for name in ("holiday", "holiday_glow", "herald", "balcony", "cat", "festival", "festival_glow"):
        renderer.upload_pixbuf(name, GdkPixbuf.Pixbuf.new_from_file(str(SCENE_DAY_PATH.with_name(f"{name}.png"))), mipmap=True)
    sheet = GdkPixbuf.Pixbuf.new_from_file(str(SCENE_DAY_PATH.with_name("snow_hatter.png")))
    w, h = rabbit_scene.HATTER_SIZE
    for i in range(rabbit_scene.HATTER_STAGES):
        renderer.upload_pixbuf(f"snow_hatter_{i}", sheet.new_subpixbuf(i * w, 0, w, h).copy(), mipmap=True)
    for name in ("guard_rig_day", "guard_rig"):
        path = SCENE_DAY_PATH.with_name(f"{name}.png")
        if not path.is_file():
            return
        renderer.upload_pixbuf(name, GdkPixbuf.Pixbuf.new_from_file(str(path)), mipmap=renderer.scene_px < 0.9)


def frame_step(seconds):
    """1 draws all 60 frames a second, 2 every second one and so on: the graphics card should be idle most of the time."""
    return next((step for limit, step in ((0.009, 1), (0.018, 2), (0.036, 4)) if seconds < limit), 8)


def second_hand_deg(wall):
    """The second hand moves as if geared to the pendulum: it advances during the swing and rests with it at the end."""
    whole = math.floor(wall)
    return 6.0 * (whole % 60 + 0.5 - 0.5 * math.cos(math.pi * (wall - whole)))


def load_prop_pixbufs():
    """Door and bell rope textures for the hourly scene."""
    return {name: render_svg_to_pixbuf(make(), w, h) for name, make, w, h in PROP_LAYERS}


def extract_bg_pixbuf(src_pb, crop, out_w, out_h):
    """Cut the shown part out of the scene picture at the given size; what lies past its edges stays dark."""
    out_w, out_h = max(1, int(out_w)), max(1, int(out_h))
    sw, sh = src_pb.get_width(), src_pb.get_height()
    x0, y0 = max(0.0, crop["x"]), max(0.0, crop["y"])
    x1, y1 = min(1.0, crop["x"] + crop["w"]), min(1.0, crop["y"] + crop["h"])
    sx, sy = min(sw - 1, int(round(x0 * sw))), min(sh - 1, int(round(y0 * sh)))
    part = src_pb.new_subpixbuf(sx, sy, max(1, min(sw - sx, int(round((x1 - x0) * sw)))),
                                max(1, min(sh - sy, int(round((y1 - y0) * sh)))))
    pw = max(1, int(round((x1 - x0) / crop["w"] * out_w)))
    ph = max(1, int(round((y1 - y0) / crop["h"] * out_h)))
    scaled = part.scale_simple(pw, ph, GdkPixbuf.InterpType.BILINEAR)
    if not scaled.get_has_alpha():
        scaled = scaled.add_alpha(False, 0, 0, 0)
    if (pw, ph) == (out_w, out_h):
        return scaled
    canvas = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, out_w, out_h)
    canvas.fill(0x04050AFF)
    dx, dy = min(out_w - 1, (out_w - pw) // 2), 0
    scaled.copy_area(0, 0, min(pw, out_w - dx), min(ph, out_h), canvas, dx, dy)
    return canvas


def load_scene_plate(path, full_w, full_h):
    """A whole-scene picture, no larger than the screen can show; never enlarged here, the GPU does that better."""
    pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
    k = max(full_w / pb.get_width(), full_h / pb.get_height())
    if k < 0.95:
        pb = pb.scale_simple(max(1, int(round(pb.get_width() * k))), max(1, int(round(pb.get_height() * k))),
                             GdkPixbuf.InterpType.BILINEAR)
    return pb


def restart_command():
    """A new instance that takes the place of this one, with the same display options."""
    kept = [arg for arg in sys.argv[1:] if arg in ("--fullscreen", "--tower", "--glarea", "--cpu")]
    return [str(PROJECT_ROOT / "bin" / "frabjous"), "--replace", *kept]


def render_scene_preview(
    scene,
    out_w,
    out_h,
    dt,
    crop=None,
    angle_deg=5.0,
    show_seconds=True,
    show_subline=True,
):
    """Build a fully layered scene Pixbuf for headless PNG previews and the CPU fallback."""
    if crop is None:
        crop = scene_crop(out_w, out_h)
    src_pb = GdkPixbuf.Pixbuf.new_from_file(str(SCENE_CLEAN_PATH))
    canvas = extract_bg_pixbuf(src_pb, crop, out_w, out_h)
    if not canvas.get_has_alpha():
        canvas = canvas.add_alpha(False, 0, 0, 0)

    layout = compute_layout(scene, crop, out_w, out_h)

    pend_pb = render_svg_to_pixbuf(
        build_pendulum_clipped_svg(scene, crop, out_w, out_h, angle_deg),
        out_w,
        out_h,
    )
    composite_layer(canvas, pend_pb, 0, 0)

    glass_pb = render_svg_to_pixbuf(build_chamber_glass_svg(scene, crop, out_w, out_h), out_w, out_h)
    composite_layer(canvas, glass_pb, 0, 0)

    d = layout["dial"]
    hands_pb = render_svg_to_pixbuf(build_hands_svg(dt, scene, show_seconds=show_seconds), d["w"], d["h"])
    composite_layer(canvas, hands_pb, d["x"], d["y"])

    pl = layout["plaque"]
    parts = format_clock_parts(dt)
    plaque_pb = render_svg_to_pixbuf(build_date_plaque_svg(parts, show_subline=show_subline), pl["w"], pl["h"])
    composite_layer(canvas, plaque_pb, pl["x"], pl["y"])
    return canvas


def build_ui_css():
    return """
window.sw-window,
window.sw-window.background {
    background-color: #0b0814;
}

window.calendar-popup {
    background-color: rgba(0, 0, 0, 0);
}

.calendar-card {
    background-color: rgba(16, 11, 28, 0.96);
    border-radius: 16px;
    border: 1.5px solid rgba(226, 189, 114, 0.45);
    box-shadow: 0 12px 28px rgba(0, 0, 0, 0.55);
    margin: 12px;
    padding: 14px 16px;
}

.about-name {
    font-family: "Noto Serif Display", serif;
    font-size: 34px;
    font-weight: 700;
    color: #e2bd72;
}

.about-tagline {
    font-family: "Noto Serif Display", serif;
    font-size: 15px;
    font-style: italic;
    color: #cbb8e6;
}

.about-gift {
    font-family: "Inter", "Noto Sans", sans-serif;
    font-size: 14px;
    font-weight: 600;
    color: #f7ebd2;
}

.about-key, .about-text, .about-meaning {
    font-family: "Inter", "Noto Sans", sans-serif;
    font-size: 12px;
    color: #f7ebd2;
}

.about-key {
    color: #e2bd72;
}

.calendar-today-btn {
    font-family: "Inter", "Noto Sans", sans-serif;
    font-size: 11px;
    font-weight: 600;
    padding: 4px 10px;
    border-radius: 8px;
    background-image: none;
    background-color: transparent;
    border: 1px solid rgba(226, 189, 114, 0.45);
    color: #f7ebd2;
}

.calendar-today-btn:hover {
    border-color: #fff0c2;
    color: #fff0c2;
}
"""


def use_language(choice):
    """Switch the texts and, for right-to-left languages, the side menus and cards start from."""
    i18n.set_language(choice)
    Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL if i18n.is_rtl() else Gtk.TextDirection.LTR)


class CardPopup(Gtk.Window):
    """Frameless card window in the middle of the screen; closes when you click outside it."""

    def __init__(self, title):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.set_title(title)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_keep_above(True)
        self.set_accept_focus(True)
        self.get_style_context().add_class("calendar-popup")

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None and screen.is_composited():
            self.set_visual(visual)

        self.card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.card.get_style_context().add_class("calendar-card")
        self.add(self.card)

        self.connect("key-press-event", self._on_key)
        self.connect("focus-out-event", lambda *_: (self.hide(), False)[1])
        self.connect("delete-event", lambda *_: (self.hide(), True)[1])

    def _on_key(self, _w, event):
        if event.keyval == Gdk.KEY_Escape:
            self.hide()
            return True
        return False

    def show_centred(self, wa):
        self.card.show_all()
        self.resize(1, 1)
        _, nat = self.get_preferred_size()
        self.move(int(wa.x + max(0, wa.width - nat.width) // 2), int(wa.y + max(0, wa.height - nat.height) // 2))
        self.show_all()
        self.present()


class AboutPopup(CardPopup):
    """About Frabjous: whose idea it was, how it was made, links."""

    def __init__(self):
        super().__init__(tr("About Frabjous"))

        def label(text, css):
            lbl = Gtk.Label(label=text, justify=Gtk.Justification.CENTER)
            lbl.get_style_context().add_class(css)
            return lbl

        self.card.set_spacing(12)
        self.card.pack_start(label(about.APP_NAME, "about-name"), False, False, 0)
        self.card.pack_start(label(tr(about.TAGLINE), "about-tagline"), False, False, 0)
        self.card.pack_start(label(tr(about.MEANING), "about-meaning"), False, False, 0)
        self.card.pack_start(label(tr(about.GIFT), "about-gift"), False, False, 6)

        grid = Gtk.Grid(column_spacing=14, row_spacing=6, halign=Gtk.Align.CENTER)
        for row, (key, value) in enumerate(about.CREDITS):
            k, v = label(tr(key), "about-key"), label(tr(value), "about-text")
            k.set_xalign(1.0)
            k.set_yalign(0.0)
            v.set_xalign(0.0)
            v.set_justify(Gtk.Justification.LEFT)
            grid.attach(k, 0, row, 1, 1)
            grid.attach(v, 1, row, 1, 1)
        self.card.pack_start(grid, False, False, 0)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, halign=Gtk.Align.CENTER)
        links = [(name, lambda _b, u=url: Gtk.show_uri_on_window(None, u, Gdk.CURRENT_TIME)) for name, url in about.LINKS]
        for name, action in (*links, (tr("Close"), lambda _b: self.hide())):
            btn = Gtk.Button(label=name)
            btn.get_style_context().add_class("calendar-today-btn")
            btn.connect("clicked", action)
            buttons.pack_start(btn, False, False, 0)
        self.card.pack_start(buttons, False, False, 6)


class TowerWallpaperWindow(Gtk.Window):
    """The live clock tower window, blended into the 4K wallpaper."""

    def __init__(self, fullscreen=None, calibrate=False, force_cpu=False, force_glarea=False, print_renderer=False):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.config = load_config()
        use_language(self.config["language"])
        self.scene = load_scene()
        self.fullscreen_mode = True
        self.calibrate_mode = bool(calibrate)
        self._calib_target = "dial"
        self._use_gl = not force_cpu
        self._gl_mode = "cpu" if force_cpu else ("glarea" if force_glarea else "glx")
        self._print_renderer = bool(print_renderer)

        self.chimer = ChimePlayer()
        self.ambience = AmbiencePlayer()
        self._festival_key = self._festival_now = None
        self._fireworks_preview = None
        self._last_strike = None
        self.weather = WeatherService()
        self.icon_manager = DesktopIconManager(
            positions_path=desktop_icons_path(),
            on_changed=self._on_icons_changed,
        )
        self._live_weather = self.weather.get_cached()
        self._weather_timer_id = None
        self._about_popup = None
        self._plaque_hover = False
        self._sheet_open = False               # the big parchment (almanac.py) is in front, or on its way there
        self._sheet_moved = (0.0, 0.0)         # when its last flight began, and from where: 0 the tower, 1 the front
        self._sheet_month = None
        self._sheet_pb = self._sheet_key = self._sheet_source = None
        self._glx = None
        self._gl_renderer = None
        self._tick_cb_id = None
        self._anim_source = None
        self._post_map_source = None
        self._geometry_source = None
        self._shown_geometry = self._gl_layout = None
        self._last_gl_frame_us = 0
        self._last_gl_sync_sec = -1
        self._gl_angle_rad = 0.0
        self._last_chime_key = None
        self._last_tick_half = None
        self._cached_atmos = None
        self._cached_atmos_key = None
        self._selected_keys = set()
        self._hover_icon_key = None
        self._drag_icon_key = None             # the icon under the pointer; the other selected ones move with it
        self._drag_origins = {}
        self._band = None                      # selection rectangle: where it began and where the pointer is
        self._band_kept = set()                # what was selected before it, when Ctrl is held
        self._clip_owner = None
        self._clip = (False, [])
        self._drag_start_pos = (0.0, 0.0)
        self._drag_moved = False

        self._rabbit_preview = None
        self._chimes_prepared = None
        self._bg_pb = None
        self._glass_pb = None
        self._hands_pb = None
        self._plaque_pb = None
        self._lantern_pb = None
        self._wall_offset = None
        self._second_deg = 0.0
        self._calib_pb = None
        self._pend_cpu_cache = {}
        self._last_hands_key = None
        self._last_plaque_key = None
        self._scroll_key = None
        self._scroll_text = ""

        self._dirty_scene = True
        self._dirty_layout = True
        self._dirty_hands = True
        self._dirty_plaque = True
        self._dirty_sheet = True
        self._dirty_icons = True
        self._dirty_calib = True

        self.set_title(APP_TITLE)
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_accept_focus(self.calibrate_mode)
        self.stick()
        self.get_style_context().add_class("sw-window")

        screen = self.get_screen()
        glx_visual = None
        if self._gl_mode == "glx":
            try:
                self._glx = GLXContextHelper(drawable_bits=GLXContextHelper.GLX_WINDOW_BIT)
                if GdkX11 is not None and isinstance(screen, GdkX11.X11Screen) and self._glx.visual_id:
                    glx_visual = screen.lookup_visual(self._glx.visual_id)
                if glx_visual is not None:
                    self.set_visual(glx_visual)
            except Exception as exc:
                if self._print_renderer:
                    print(f"GLX init fallback to Gtk.GLArea: {exc}", flush=True)
                if self._glx is not None:
                    self._glx.destroy()
                    self._glx = None
                self._gl_mode = "glarea"

        self._css_provider = Gtk.CssProvider()
        self._css_provider.load_from_data(build_ui_css().encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            screen,
            self._css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        pointer_mask = (
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.event_box = Gtk.EventBox()
        self.event_box.set_visible_window(False)
        self.event_box.set_above_child(True)
        self.event_box.add_events(pointer_mask | Gdk.EventMask.KEY_PRESS_MASK)
        self.event_box.connect("button-press-event", self._on_button_press)
        self.event_box.connect("button-release-event", self._on_button_release)
        self.event_box.connect("motion-notify-event", self._on_motion_notify)
        self.event_box.connect("leave-notify-event", self._on_leave_notify)
        self.connect("key-press-event", self._on_key_press)
        if self.calibrate_mode:
            self.event_box.set_tooltip_text(
                tr("Calibration: Tab (select item) • Arrow keys (move) • S (save) • Esc (quit)")
            )
        self.add(self.event_box)

        self.stack = Gtk.Stack()
        self.event_box.add(self.stack)

        self.glx_area = None
        if self._gl_mode == "glx":
            self.glx_area = Gtk.DrawingArea()
            if glx_visual is not None:
                self.glx_area.set_visual(glx_visual)
            self.glx_area.set_app_paintable(True)
            self.glx_area.set_double_buffered(False)
            self.glx_area.add_events(pointer_mask)
            self.glx_area.connect("button-press-event", self._on_button_press)
            self.glx_area.connect("button-release-event", self._on_button_release)
            self.glx_area.connect("motion-notify-event", self._on_motion_notify)
            self.glx_area.connect("leave-notify-event", self._on_leave_notify)
            self.glx_area.connect("realize", self._on_glx_realize)
            self.glx_area.connect("unrealize", self._on_glx_unrealize)
            self.glx_area.connect("configure-event", self._on_glx_configure)
            self.stack.add_named(self.glx_area, "glx")

        self.gl_area = None
        if self._use_gl:
            self.gl_area = Gtk.GLArea()
            self.gl_area.set_has_alpha(False)
            self.gl_area.set_has_depth_buffer(False)
            self.gl_area.set_has_stencil_buffer(False)
            self.gl_area.set_auto_render(False)
            self.gl_area.set_required_version(3, 2)
            self.gl_area.add_events(pointer_mask)
            self.gl_area.connect("button-press-event", self._on_button_press)
            self.gl_area.connect("button-release-event", self._on_button_release)
            self.gl_area.connect("motion-notify-event", self._on_motion_notify)
            self.gl_area.connect("leave-notify-event", self._on_leave_notify)
            self.gl_area.connect("realize", self._on_gl_realize)
            self.gl_area.connect("unrealize", self._on_gl_unrealize)
            self.gl_area.connect("render", self._on_gl_render)
            self.stack.add_named(self.gl_area, "gl")

        self.image = Gtk.Image()
        self.stack.add_named(self.image, "cpu")
        self.stack.set_visible_child_name(self._visible_stack_name())

        self._apply_layer()
        self.connect("map-event", self._on_map_event)
        self.connect("destroy", self._on_destroy)
        self.connect("delete-event", lambda *_: (Gtk.main_quit(), False)[1])
        for signal_name in ("size-changed", "monitors-changed"):
            screen.connect(signal_name, self._on_screen_changed)
        self.connect("notify::scale-factor", self._on_screen_changed)

        self._last_covered_frame = 0.0
        self._tick_no = self._frame_no = 0
        self._frame_costs = []
        self._frame_step = 1
        self._on_battery = on_battery()
        self._cover_watcher = DesktopCoverWatcher(self._primary_monitor_geometry, self.get_workarea)
        self._reconfigure_geometry()
        self._start_weather_loop()
        self._schedule_next_frame()

    def _visible_stack_name(self):
        if not self._use_gl:
            return "cpu"
        return "glx" if self._gl_mode == "glx" else "gl"

    def sync_visible_backend(self):
        self.stack.set_visible_child_name(self._visible_stack_name())

    def _crop_tuple(self):
        return (self._crop["x"], self._crop["y"], self._crop["w"], self._crop["h"])

    def _current_atmos(self, now):
        key = (
            now.year,
            now.month,
            now.day,
            now.hour,
            now.minute,
            now.second // 5,
            self.config.get("time_mode", "auto"),
            self.config.get("weather_mode", "auto"),
            id(self._live_weather),
        )
        if self._cached_atmos is None or key != self._cached_atmos_key:
            self._cached_atmos = compute_atmosphere(
                now,
                time_mode=self.config.get("time_mode", "auto"),
                weather_mode=self.config.get("weather_mode", "auto"),
                live_weather=self._live_weather,
            )
            self._cached_atmos_key = key
        return self._cached_atmos

    def _start_weather_loop(self):
        self._trigger_weather_refresh(force=False)
        self._weather_timer_id = GLib.timeout_add_seconds(
            20 * 60,
            lambda: (self._trigger_weather_refresh(force=True), GLib.SOURCE_CONTINUE)[1],
        )

    def _trigger_weather_refresh(self, force=False):
        def _done(data):
            GLib.idle_add(self._on_weather_updated, data)

        self.weather.refresh_async(
            city_override=self.config.get("weather_city", ""),
            lat_override=self.config.get("weather_lat"),
            lon_override=self.config.get("weather_lon"),
            force=force,
            on_done=_done,
        )

    def _on_weather_updated(self, data):
        if data is not None:
            self._live_weather = data
            self._cached_atmos_key = None
            self._sync_time_layers(datetime.now(), force=True)
            self._queue_render_once()
        return False

    def _on_destroy(self, *_):
        self.ambience.close()
        self._cover_watcher.close()
        self.icon_manager.close()
        if self._weather_timer_id is not None:
            GLib.source_remove(self._weather_timer_id)
            self._weather_timer_id = None
        if self._anim_source is not None:
            GLib.source_remove(self._anim_source)
            self._anim_source = None
        for attr in ("_post_map_source", "_geometry_source"):
            if getattr(self, attr) is not None:
                GLib.source_remove(getattr(self, attr))
                setattr(self, attr, None)
        if self.gl_area is not None and self._tick_cb_id is not None:
            self.gl_area.remove_tick_callback(self._tick_cb_id)
            self._tick_cb_id = None
        if self._gl_renderer is not None and self._glx is not None:
            try:
                if self._glx.make_current():
                    self._gl_renderer.destroy()
            except Exception:
                pass
            self._gl_renderer = None
        if self._glx is not None:
            self._glx.destroy()
            self._glx = None

    def _apply_layer(self):
        on_top = bool(self.config["always_on_top"]) or self.calibrate_mode
        self.set_keep_above(on_top)
        self.set_keep_below(not on_top)

    def _on_map_event(self, *_):
        self._apply_layer()
        self.move(self._win_x, self._win_y)
        self.sync_visible_backend()
        if self._post_map_source is not None:
            GLib.source_remove(self._post_map_source)
        self._post_map_source = GLib.timeout_add(500, self._ensure_position_and_layer)
        return False

    def _ensure_position_and_layer(self):
        self._post_map_source = None
        self._apply_layer()
        self.move(self._win_x, self._win_y)
        self._queue_render_once()
        return False

    def _primary_monitor_geometry(self):
        display = self.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        if monitor is not None:
            return monitor.get_geometry()
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = 0, 0, 1920, 1080
        return rect

    def get_workarea(self):
        display = self.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        if monitor is not None:
            return monitor.get_workarea()
        return self._primary_monitor_geometry()

    def _reconfigure_geometry(self):
        mon = self._primary_monitor_geometry()
        self.fullscreen_mode = True
        self._win_x = mon.x
        self._win_y = mon.y
        self._out_w = mon.width
        self._out_h = mon.height
        self._px = self.get_scale_factor() if self._use_gl else 1      # screen pixels per logical pixel
        self._crop = scene_crop(self._out_w, self._out_h)
        old_size = (self._gl_layout["full_w"], self._gl_layout["full_h"]) if self._gl_layout else None
        self._update_layout()
        wa = self.get_workarea()
        self._shown_geometry = self._geometry_key()
        self.icon_manager.configure_workarea((wa.x - mon.x, wa.y - mon.y, wa.width, wa.height), self._px)
        if old_size != (self._gl_layout["full_w"], self._gl_layout["full_h"]):
            self._dirty_scene = True
        self._dirty_icons = True
        self.set_size_request(self._out_w, self._out_h)
        self.resize(self._out_w, self._out_h)
        self.move(self._win_x, self._win_y)

        self._pend_cpu_cache.clear()
        self._rebuild_static_layers(force_all=True)
        if self._gl_renderer is not None:
            if self._gl_mode == "glx" and self._glx is not None and self.glx_area.get_realized():
                if self._glx.make_current():
                    self._set_gl_geometry()
                    self._render_glx_frame()
            elif self._gl_mode == "glarea" and self.gl_area is not None and self.gl_area.get_realized():
                self.gl_area.make_current()
                self._set_gl_geometry()
                self.gl_area.queue_render()
        elif not self._use_gl:
            self._render_cpu_frame()

    def _geometry_key(self):
        rects = self._primary_monitor_geometry(), self.get_workarea()
        return tuple((r.x, r.y, r.width, r.height) for r in rects) + (self.get_scale_factor(),)

    def _on_screen_changed(self, *_):
        """Resolution, scale, monitor or panel changed: wait for things to settle, then fit the scene again."""
        if self._geometry_source is not None:
            GLib.source_remove(self._geometry_source)
        self._geometry_source = GLib.timeout_add(400, self._refit)

    def _refit(self):
        self._geometry_source = None
        if self._geometry_key() != self._shown_geometry:
            self._reconfigure_geometry()
        return GLib.SOURCE_REMOVE

    def _update_layout(self):
        """Mouse clicks use logical pixels, the GPU real screen pixels."""
        self._layout = compute_layout(self.scene, self._crop, self._out_w, self._out_h)
        self._gl_layout = compute_layout(self.scene, self._crop, self._out_w * self._px, self._out_h * self._px)

    def _set_gl_geometry(self):
        self._gl_renderer.set_geometry(self._out_w * self._px, self._out_h * self._px, self._gl_layout, self._crop_tuple())

    def _rebuild_static_layers(self, force_all=False):
        out_w, out_h = self._out_w, self._out_h
        if self._use_gl:
            if force_all:
                self._dirty_layout = True      # drawn straight into GPU textures, in screen pixels
        elif force_all or self._bg_pb is None:
            src_pb = GdkPixbuf.Pixbuf.new_from_file(str(SCENE_CLEAN_PATH))
            self._bg_pb = extract_bg_pixbuf(src_pb, self._crop, out_w, out_h)
            self._glass_pb = render_svg_to_pixbuf(
                build_chamber_glass_svg(self.scene, self._crop, out_w, out_h), out_w, out_h
            )
            self._lantern_pb = render_svg_to_pixbuf(build_floating_lantern_svg(), 96, 128)

        if self.calibrate_mode:
            self._calib_pb = render_svg_to_pixbuf(
                build_calibration_overlay_svg(
                    self.scene, self._crop, out_w, out_h, selected=self._calib_target
                ),
                out_w,
                out_h,
            )
            self._dirty_calib = True

        now = datetime.now()
        self._sync_time_layers(now, force=force_all)

    def _sync_time_layers(self, now, force=False):
        # In GL the second hand is a separate layer; the hour and minute hands are redrawn every five seconds
        show_sec = bool(self.config["show_seconds"]) and not self._use_gl
        sec_key = now.second // 5 if self._use_gl else (now.second if show_sec else 0)
        hands_key = (now.hour, now.minute, sec_key, show_sec)
        if force or self._hands_pb is None or hands_key != self._last_hands_key:
            d = self._gl_layout["dial"]
            self._hands_pb = render_svg_to_pixbuf(
                build_hands_svg(now, self.scene, show_seconds=show_sec),
                d["w"],
                d["h"],
            )
            self._last_hands_key = hands_key
            self._dirty_hands = True

        parts = format_clock_parts(now)
        parts = holiday_theme.dress_parts(parts, now, self._festival(now))
        show_sub = bool(self.config["show_subline"])
        weather = None
        if show_sub:
            live = self._live_weather if self.config.get("weather_mode", "auto") == "auto" else None
            weather = plaque_weather(self._current_atmos(now), live)
        plaque_key = (
            i18n.language(),
            parts["date_str"],
            parts["weekday_upper"],
            parts.get("meta"),
            tuple(weather.values()) + (parts["time_24"],) if weather else None,
            show_sub,
        )
        if force or self._plaque_pb is None or plaque_key != self._last_plaque_key:
            pl = self._gl_layout["plaque"]
            self._plaque_pb = render_svg_to_pixbuf(
                build_date_plaque_svg(parts, show_subline=show_sub, weather=weather),
                pl["w"],
                pl["h"],
            )
            self._last_plaque_key = plaque_key
            self._dirty_plaque = True

        self._sync_sheet(now)

        # The trumpeter's parchment: the user's own words, a holiday's greeting or, if empty, the original text.
        # It changes ten seconds early, so that it is ready when he unrolls it at midnight
        day = now + timedelta(seconds=10)
        scroll_key = (i18n.language(), self.config["scroll_text"], self.config["holiday_mode"], self.config["holiday_country"], day.date())
        if scroll_key != self._scroll_key:
            self._scroll_key = scroll_key
            self._scroll_text = self.config["scroll_text"] or holiday_theme.greeting(
                self.config["holiday_mode"], day, self.config["holiday_country"])
            self._dirty_layout = True

    def _fireworks_moment(self, now):
        """Elapsed time of the fireworks show, or None; can be previewed from the menu."""
        if self._fireworks_preview is not None:
            t = time.monotonic() - self._fireworks_preview
            if t < holiday_theme.PREVIEW_SECONDS:
                return t
            self._fireworks_preview = None
        fest = self._festival(now)
        if fest is None or not self.config["animate_atmosphere"]:
            return None
        return holiday_theme.fireworks_elapsed(now, fest)

    def _festival(self, now):
        """The holiday theme for the current date, country and setting, or None."""
        key = (self.config["holiday_mode"], self.config["holiday_country"], now.date())
        if self._festival_key != key:
            self._festival_key = key
            self._festival_now = holiday_theme.current(key[0], now, key[1])
        return self._festival_now

    def play_fireworks(self, *_):
        self._fireworks_preview = time.monotonic()
        self._queue_render_once()

    def _rabbit_moment(self):
        """(elapsed time, strikes) for the hourly scene, or None; a preview takes priority."""
        if self._rabbit_preview is not None:
            started, strikes, _rung, _scene = self._rabbit_preview
            elapsed = time.monotonic() - started + rabbit_scene.START
            if elapsed <= rabbit_scene.stage_end(strikes):
                return elapsed, strikes
            self._rabbit_preview = None
        if not self.config["chime_hour"]:
            return None
        return rabbit_scene.hourly_elapsed(datetime.now(), self.config["chime_count"])

    def _herald_on_stage(self):
        """Is the scene now playing (or due on the hour) the trumpeter's?"""
        scene = self._rabbit_preview[3] if self._rabbit_preview is not None else self._hour_scene()
        return scene == herald_scene.STYLE

    def _hour_scene(self):
        """The scene of the nearest hour: the one chosen in the menu, but on a holiday the trumpeter."""
        if self.config["hour_scene"] != herald_scene.STYLE and holiday_theme.trumpeter_comes(
                self.config["holiday_mode"], datetime.now(), self.config["holiday_country"]):
            return herald_scene.STYLE
        return self.config["hour_scene"]

    def _hour_style(self):
        return herald_scene.STYLE if self._herald_on_stage() else self.config["chime_style"]

    def play_hour_scene(self, scene=None):
        """From the menu: play the hourly scene (rabbit or trumpeter) from the start without changing the setting."""
        scene = scene or self._hour_scene()
        strikes = 2 if self.config["chime_count"] else 0
        style = herald_scene.STYLE if scene == herald_scene.STYLE else self.config["chime_style"]
        self.chimer.prepare("hour_chime", volume=self.config["volume"], strikes=strikes, style=style)
        if self._needs_continuous_gl() and self._use_gl:
            skip = herald_scene.PREVIEW_START - rabbit_scene.START if scene == herald_scene.STYLE else 0.0
            self._rabbit_preview = [time.monotonic() - skip, strikes, False, scene]
        else:
            self.chimer.play_async("hour_chime", volume=self.config["volume"], strikes=strikes, style=style)

    def _check_chimes(self, now):
        # Synthesize the sound beforehand so it plays the moment the rope is pulled
        if now.minute == 59 and now.second >= 20 and self.config["chime_hour"] and self._chimes_prepared != now.hour:
            self._chimes_prepared = now.hour
            self.chimer.prepare(
                "hour_chime",
                volume=self.config["volume"],
                strikes=rabbit_scene.strikes_for_hour(now.hour + 1) if self.config["chime_count"] else 0,
                style=self._hour_style(),
            )
        chime_key = (now.year, now.month, now.day, now.hour, now.minute)
        if now.second == 0 and chime_key != self._last_chime_key:
            self._last_chime_key = chime_key
            vol = self.config["volume"]
            if now.minute == 0 and self.config["chime_hour"]:
                self.chimer.play_async("hour_chime", volume=vol, style=self._hour_style(),
                                        strikes=rabbit_scene.strikes_for_hour(now.hour) if self.config["chime_count"] else 0)
            elif now.minute == 30 and self.config["chime_half"]:
                self.chimer.play_async("ding_dong", volume=vol, style=self.config["chime_style"])

    def _fallback_to_glarea(self, reason=None):
        if reason and self._print_renderer:
            print(f"GLX fallback to Gtk.GLArea: {reason}", flush=True)
        if self._gl_renderer is not None and self._glx is not None:
            try:
                if self._glx.make_current():
                    self._gl_renderer.destroy()
            except Exception:
                pass
            self._gl_renderer = None
        if self._glx is not None:
            self._glx.destroy()
            self._glx = None
        self._gl_mode = "glarea"
        self.stack.set_visible_child_name("gl")
        self._schedule_next_frame()

    def _fallback_to_cpu(self, reason=None):
        if not self._use_gl:
            return
        if reason and self._print_renderer:
            print(f"GL fallback to CPU: {reason}", flush=True)
        if self.gl_area is not None and self._tick_cb_id is not None:
            self.gl_area.remove_tick_callback(self._tick_cb_id)
            self._tick_cb_id = None
        self._use_gl = False
        self._gl_mode = "cpu"
        self._gl_renderer = None
        self._bg_pb = None
        self._reconfigure_geometry()
        self.stack.set_visible_child_name("cpu")
        self._render_cpu_frame()
        self._schedule_next_frame()

    def _upload_dirty_textures(self, renderer):
        if self._dirty_scene:
            upload_scene(renderer, self._gl_layout["full_w"], self._gl_layout["full_h"])
            self._dirty_scene = False
        if self._dirty_layout:
            upload_layout(renderer, self.scene, self._crop, self._out_w * self._px, self._out_h * self._px, self._scroll_text)
            self._dirty_layout = False
        if self._dirty_hands and self._hands_pb is not None:
            renderer.upload_pixbuf("hands", self._hands_pb, mipmap=False)
            self._dirty_hands = False
        if self._dirty_plaque and self._plaque_pb is not None:
            renderer.upload_pixbuf("plaque", self._plaque_pb, mipmap=False)
            self._dirty_plaque = False
        if self._dirty_sheet and self._sheet_pb is not None:
            renderer.upload_pixbuf("sheet", self._sheet_pb, mipmap=True)
            self._dirty_sheet = False
        if self._dirty_icons:
            if self.icon_manager.hover_pill_pb is not None:
                renderer.upload_pixbuf("icon_hover", self.icon_manager.hover_pill_pb, mipmap=False)
            if self.icon_manager.selected_pill_pb is not None:
                renderer.upload_pixbuf("icon_selected", self.icon_manager.selected_pill_pb, mipmap=False)
            renderer.upload_pixbuf("icon_band", self.icon_manager.band_pb, mipmap=False)
            renderer.upload_pixbuf("icon_band_edge", self.icon_manager.band_edge_pb, mipmap=False)
            renderer.sync_icon_textures(self.icon_manager.get_tile_pixbuf_map())
            self._dirty_icons = False
        if self.calibrate_mode and self._dirty_calib and self._calib_pb is not None:
            renderer.upload_pixbuf("calib", self._calib_pb, mipmap=False)
            self._dirty_calib = False

    def _mark_all_gl_textures_dirty(self):
        self._dirty_scene = True
        self._dirty_layout = True
        self._dirty_hands = True
        self._dirty_plaque = True
        self._dirty_sheet = True
        self._dirty_icons = True
        self._dirty_calib = True

    def _on_icons_changed(self):
        keys = {it.key for it in self.icon_manager.items}
        self._selected_keys &= keys
        self._band_kept &= keys
        if self._hover_icon_key not in keys:
            self._hover_icon_key = None
        if self._drag_icon_key not in keys:
            self._drag_icon_key = None
            self._drag_moved = False
        self._dirty_icons = True
        self._queue_render_once()

    def _build_icon_quads(self):
        if not self.config.get("show_desktop_icons", True) or self.calibrate_mode:
            return None
        quads, moving = [], []
        px = float(self._px)
        for item in self.icon_manager.items:
            if item.key in self._selected_keys:
                state = "selected"
            elif item.key == self._hover_icon_key:
                state = "hover"
            else:
                state = "normal"
            entry = (item.key, item.x * px, item.y * px, item.w * px, item.h * px, state)
            (moving if self._is_moving(item.key) else quads).append(entry)
        band = [(None, x * px, y * px, w * px, h * px, state) for x, y, w, h, state in self._band_parts()]
        return quads + moving + band

    def _is_moving(self, key):
        return self._drag_icon_key is not None and key in self._drag_origins

    def _band_parts(self):
        """The selection rectangle as (x, y, w, h, state): the surface, then its four edges."""
        if self._band is None:
            return []
        x0, y0, x1, y1 = self._band
        x, y, w, h = min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)
        if w < 2 and h < 2:
            return []
        return [(x, y, w, h, "band"), (x, y, w, 1, "band_edge"), (x, y + h - 1, w, 1, "band_edge"),
                (x, y, 1, h, "band_edge"), (x + w - 1, y, 1, h, "band_edge")]

    def _on_glx_realize(self, area):
        if self._gl_mode != "glx" or self._glx is None:
            return
        try:
            gdk_win = area.get_window()
            if gdk_win is None:
                raise RuntimeError("DrawingArea has no GdkWindow")
            gdk_win.ensure_native()
            self.get_display().flush()
            self._glx.attach_window(gdk_win.get_xid(), vsync=False)
            self._gl_renderer = GLTowerRenderer()
            self._set_gl_geometry()
        except Exception as exc:
            self._fallback_to_glarea(str(exc))
            return
        if self._print_renderer:
            print(f"GLX Renderer: {self._gl_renderer.renderer_name}", flush=True)
        self._mark_all_gl_textures_dirty()
        self._render_glx_frame()
        self._schedule_next_frame()

    def _on_glx_unrealize(self, _area):
        if self._gl_mode == "glx" and self._gl_renderer is not None and self._glx is not None:
            try:
                if self._glx.make_current():
                    self._gl_renderer.destroy()
            except Exception:
                pass
            self._gl_renderer = None

    def _on_glx_configure(self, _area, _event):
        if self._gl_mode == "glx" and self._gl_renderer is not None:
            self._render_glx_frame()
        return False

    def _render_glx_frame(self):
        if self._gl_mode != "glx" or self._glx is None or self._gl_renderer is None:
            return
        if self.glx_area is None or not self.glx_area.get_realized():
            return
        if not self._glx.make_current():
            return
        self._upload_dirty_textures(self._gl_renderer)
        sf = self.glx_area.get_scale_factor()
        alloc = self.glx_area.get_allocation()
        vp_w = max(1, alloc.width * sf)
        vp_h = max(1, alloc.height * sf)
        now = datetime.now().astimezone()
        t_sec = time.monotonic()
        self._draw_timed(
            vp_w,
            vp_h,
            self._gl_angle_rad,
            t_sec,
            second_deg=self._second_deg if self.config["show_seconds"] else None,
            show_fireflies=bool(self.config["show_fireflies"]),
            show_calib=self.calibrate_mode,
            atmos=self._current_atmos(now),
            animate_atmosphere=bool(self.config.get("animate_atmosphere", True)),
            icon_quads=self._build_icon_quads(),
            rabbit=self._rabbit_moment(),
            show_rabbit=self._rabbit_preview is not None or bool(self.config.get("show_rabbit", True)),
            holiday=self._festival(now),
            fireworks=self._fireworks_moment(now),
            herald=self._herald_on_stage(),
            sheet=self._sheet_moment(self._px),
        )
        self._glx.swap_buffers()

    def _on_gl_realize(self, area):
        if self._gl_mode != "glarea":
            return
        area.make_current()
        err = area.get_error()
        if err is not None:
            self._fallback_to_cpu(str(err))
            return
        try:
            self._gl_renderer = GLTowerRenderer()
            self._set_gl_geometry()
        except Exception as exc:
            self._fallback_to_cpu(str(exc))
            return
        if self._print_renderer:
            print(f"GL Renderer: {self._gl_renderer.renderer_name}", flush=True)
        self._mark_all_gl_textures_dirty()
        self._schedule_next_frame()

    def _on_gl_unrealize(self, area):
        if self._gl_mode == "glarea" and self._gl_renderer is not None:
            try:
                area.make_current()
                self._gl_renderer.destroy()
            except Exception:
                pass
            self._gl_renderer = None

    def _on_gl_render(self, area, _ctx):
        if self._gl_mode != "glarea" or not self._use_gl or self._gl_renderer is None:
            return False
        err = area.get_error()
        if err is not None:
            self._fallback_to_cpu(str(err))
            return False

        self._upload_dirty_textures(self._gl_renderer)
        sf = area.get_scale_factor()
        alloc = area.get_allocation()
        vp_w = max(1, alloc.width * sf)
        vp_h = max(1, alloc.height * sf)
        t_sec = time.monotonic()
        now = datetime.now().astimezone()
        self._draw_timed(
            vp_w,
            vp_h,
            self._gl_angle_rad,
            t_sec,
            second_deg=self._second_deg if self.config["show_seconds"] else None,
            show_fireflies=bool(self.config["show_fireflies"]),
            show_calib=self.calibrate_mode,
            atmos=self._current_atmos(now),
            animate_atmosphere=bool(self.config.get("animate_atmosphere", True)),
            icon_quads=self._build_icon_quads(),
            rabbit=self._rabbit_moment(),
            show_rabbit=self._rabbit_preview is not None or bool(self.config.get("show_rabbit", True)),
            holiday=self._festival(now),
            fireworks=self._fireworks_moment(now),
            herald=self._herald_on_stage(),
            sheet=self._sheet_moment(self._px),
        )
        return True

    def _step_ambience(self, t_sec):
        """Ties the rain sound to the weather and thunder to the lightning on screen; stays well below the chime."""
        at = self._cached_atmos or {}
        muted = not self.config["weather_sound"] or (
            self.config.get("pause_when_covered", True) and self._cover_watcher.covered
        )
        vol = 0.0 if muted else float(self.config["volume"])
        rain = float(at.get("rain_amount", 0.0))
        storm = float(at.get("lightning_enable", 0.0)) > 0.5
        self.ambience.set_levels(vol * rain * (0.22 if storm else 0.17), vol if storm else 0.0)
        if storm and vol > 0.0 and self.config.get("animate_atmosphere", True):
            slot, since, far = lightning_strike(t_sec)
            if 0.0 <= since < 0.5 and slot != self._last_strike:
                self._last_strike = slot
                if far < 0.72:   # very distant flashes are silent
                    self.ambience.thunder(min(2, int(far * 4.2)), 0.35 + 3.0 * far, 0.52 - 0.44 * far)

    def _step_clock_and_pendulum(self, t_sec):
        self._step_ambience(t_sec)
        # The frame clock is smooth; its offset from the wall clock is updated only when it has really drifted
        offset = time.time() - time.monotonic()
        if self._wall_offset is None or abs(offset - self._wall_offset) > 0.003:
            self._wall_offset = offset
        wall = t_sec + self._wall_offset
        self._second_deg = second_hand_deg(wall)     # computed from the same instant as the pendulum
        if self.config["animate_pendulum"]:
            max_ang = self.scene["chamber"]["max_angle_deg"]
            self._gl_angle_rad = math.radians(max_ang * pendulum_phase(wall))
            if self.config["tick_sound"]:
                half = int(wall)
                if self._last_tick_half is not None and half != self._last_tick_half:
                    self.chimer.play_async("tick", volume=self.config["volume"])
                self._last_tick_half = half
        else:
            self._gl_angle_rad = 0.0

        pv = self._rabbit_preview
        if pv is not None and not pv[2] and time.monotonic() - pv[0] >= -rabbit_scene.START:
            pv[2] = True
            self.chimer.play_async("hour_chime", volume=self.config["volume"], strikes=pv[1], style=self._hour_style())

        # Lock to the wall clock's second so the chime and the hand are never late
        sync_sec = int(time.time())
        if sync_sec != self._last_gl_sync_sec:
            self._last_gl_sync_sec = sync_sec
            now = datetime.now()
            self._check_chimes(now)
            self._sync_time_layers(now)
            if sync_sec % 15 == 0:
                self._on_battery = on_battery()
            if sync_sec % 3 == 0 and self._geometry_source is None and self._geometry_key() != self._shown_geometry:
                self._on_screen_changed()     # e.g. the panel appeared after us at login

    def _needs_continuous_gl(self):
        return (
            bool(self.config["animate_pendulum"])
            or bool(self.config.get("animate_atmosphere", True))
            or bool(self.config["show_fireflies"])
        )

    def _skip_covered_frame(self):
        """Drops to one frame a second while nobody can see the scene."""
        if not self.config.get("pause_when_covered", True) or not self._cover_watcher.hidden:
            return False
        now = time.monotonic()
        if now - self._last_covered_frame < 1.0:
            return True
        self._last_covered_frame = now
        return False

    def _skip_for_pace(self):
        """Fewer frames on a slow graphics card and on battery, so the scene never slows the rest of the computer."""
        self._tick_no += 1
        halved = 2 if self._on_battery and self.config["save_power"] else 1
        return self._tick_no % (self._frame_step * halved) != 0

    def _draw_timed(self, *args, **kwargs):
        """Draw a frame; from time to time also measure how long the graphics card needs for it."""
        self._frame_no += 1
        probe = self._frame_no in (20, 40, 60) or self._frame_no % 900 == 0
        if probe:
            self._gl_renderer.finish()
            started = time.monotonic()
        self._gl_renderer.render(*args, **kwargs)
        if probe:
            self._gl_renderer.finish()
            self._frame_costs = [*self._frame_costs[-2:], time.monotonic() - started]
            self._frame_step = frame_step(min(self._frame_costs))

    def _on_gl_tick(self, widget, frame_clock):
        if self._gl_mode != "glarea" or not self._use_gl or not self._needs_continuous_gl():
            self._tick_cb_id = None
            return GLib.SOURCE_REMOVE

        t_us = frame_clock.get_frame_time()
        if t_us - self._last_gl_frame_us < 15_500:
            return GLib.SOURCE_CONTINUE
        self._last_gl_frame_us = t_us
        self._step_clock_and_pendulum(t_us / 1_000_000.0)
        if not self._skip_covered_frame() and not self._skip_for_pace():
            widget.queue_render()
        return GLib.SOURCE_CONTINUE

    def _on_glx_tick(self):
        if self._gl_mode != "glx" or not self._use_gl or not self._needs_continuous_gl():
            self._anim_source = None
            return GLib.SOURCE_REMOVE
        self._step_clock_and_pendulum(time.monotonic())
        if self._skip_covered_frame() or self._skip_for_pace():
            return GLib.SOURCE_CONTINUE
        self._render_glx_frame()
        return GLib.SOURCE_CONTINUE

    def _queue_render_once(self):
        if self._gl_mode == "glx" and self._gl_renderer is not None:
            self._render_glx_frame()
        elif self._gl_mode == "glarea" and self.gl_area is not None:
            self.gl_area.queue_render()
        elif not self._use_gl:
            self._render_cpu_frame()

    def _render_cpu_frame(self):
        self._step_ambience(time.monotonic())
        now = datetime.now()
        self._check_chimes(now)
        self._sync_time_layers(now)

        frame = self._bg_pb.copy()
        if not frame.get_has_alpha():
            frame = frame.add_alpha(False, 0, 0, 0)

        if self.config["animate_pendulum"]:
            wall = time.time()
            quant_ang = round(self.scene["chamber"]["max_angle_deg"] * pendulum_phase(wall) * 2.0) / 2.0
            if self.config["tick_sound"]:
                half = int(wall)
                if self._last_tick_half is not None and half != self._last_tick_half:
                    self.chimer.play_async("tick", volume=self.config["volume"])
                self._last_tick_half = half
        else:
            quant_ang = 0

        pend_pb = self._pend_cpu_cache.get(quant_ang)
        if pend_pb is None:
            pend_pb = render_svg_to_pixbuf(
                build_pendulum_clipped_svg(self.scene, self._crop, self._out_w, self._out_h, float(quant_ang)),
                self._out_w,
                self._out_h,
            )
            self._pend_cpu_cache[quant_ang] = pend_pb

        composite_layer(frame, pend_pb, 0, 0)
        composite_layer(frame, self._glass_pb, 0, 0)
        d = self._layout["dial"]
        composite_layer(frame, self._hands_pb, d["x"], d["y"])
        pl = self._layout["plaque"]
        composite_layer(frame, self._plaque_pb, pl["x"], pl["y"])
        at = self._current_atmos(now)
        if at.get("lantern_strength", 0.0) > 0.01 and self._lantern_pb is not None:
            scale_l = self._layout["full_h"] / 720.0
            crop = self._crop
            for bx, by, base_h in (
                (0.391, 0.458, 36.0),
                (0.592, 0.494, 42.0),
                (0.678, 0.434, 24.0),
                (0.712, 0.451, 32.0),
            ):
                ih = max(8, int(round(base_h * scale_l)))
                iw = max(6, int(round(ih * 0.75)))
                scaled_l = self._lantern_pb.scale_simple(iw, ih, GdkPixbuf.InterpType.BILINEAR)
                composite_layer(frame, scaled_l, (bx - crop["x"]) / crop["w"] * self._out_w - iw * 0.5,
                                (by - crop["y"]) / crop["h"] * self._out_h - ih * 0.5)
        if self.config.get("show_desktop_icons", True) and not self.calibrate_mode:
            for item in sorted(self.icon_manager.items, key=lambda it: self._is_moving(it.key)):       # the moving ones on top
                if item.key in self._selected_keys and self.icon_manager.selected_pill_pb is not None:
                    composite_layer(frame, self.icon_manager.selected_pill_pb, item.x, item.y)
                elif item.key == self._hover_icon_key and self.icon_manager.hover_pill_pb is not None:
                    composite_layer(frame, self.icon_manager.hover_pill_pb, item.x, item.y)
                composite_layer(frame, item.tile_pb, item.x, item.y)
            for x, y, w, h, state in self._band_parts():
                plain = self.icon_manager.band_pb if state == "band" else self.icon_manager.band_edge_pb
                composite_layer(frame, plain.scale_simple(max(1, round(w)), max(1, round(h)), GdkPixbuf.InterpType.NEAREST), round(x), round(y))
        if self.calibrate_mode and self._calib_pb is not None:
            composite_layer(frame, self._calib_pb, 0, 0)
        moment = self._sheet_moment(1)
        if moment is not None and self._sheet_pb is not None:
            (x, y, w, h), _billow, darkness, _opacity, _brightness = moment
            shade = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, self._out_w, self._out_h)
            shade.fill(int(255 * darkness))
            composite_layer(frame, shade, 0, 0)
            composite_layer(frame, self._sheet_pb.scale_simple(max(1, round(w)), max(1, round(h)), GdkPixbuf.InterpType.BILINEAR), x, y)
        self.image.set_from_pixbuf(frame)

    def _schedule_next_frame(self):
        if self._anim_source is not None:
            GLib.source_remove(self._anim_source)
            self._anim_source = None

        needs_gl_60 = self._use_gl and self._needs_continuous_gl()
        if needs_gl_60 and self._gl_mode == "glx":
            if self.glx_area is not None and self.glx_area.get_realized():
                self._anim_source = GLib.timeout_add(16, self._on_glx_tick)
            return

        if needs_gl_60 and self._gl_mode == "glarea":
            if self.gl_area is not None and self._tick_cb_id is None and self.gl_area.get_realized():
                self._tick_cb_id = self.gl_area.add_tick_callback(self._on_gl_tick)
            return

        if self.gl_area is not None and self._tick_cb_id is not None:
            self.gl_area.remove_tick_callback(self._tick_cb_id)
            self._tick_cb_id = None

        if not self._use_gl and self.config["animate_pendulum"]:
            delay_ms = 55
        elif self.config["show_seconds"]:
            now = datetime.now()
            delay_ms = max(60, 1000 - (now.microsecond // 1000) + 20)
        else:
            now = datetime.now()
            delay_ms = max(200, (60 - now.second) * 1000 - (now.microsecond // 1000) + 50)
        self._anim_source = GLib.timeout_add(delay_ms, self._on_anim_tick)

    def _on_anim_tick(self):
        self._anim_source = None
        if self._use_gl:
            now = datetime.now()
            self._check_chimes(now)
            self._sync_time_layers(now)
            self._gl_angle_rad = 0.0
            self._second_deg = now.second * 6.0
            self._queue_render_once()
        else:
            self._render_cpu_frame()
        self._schedule_next_frame()
        return False

    def toggle_calendar(self):
        """The parchment under the clock flies to the front and unfolds the weather and the calendar, or goes back to the tower."""
        progress, now = self._sheet_progress(), datetime.now()
        self._sheet_open = not self._sheet_open
        if self._sheet_open:
            self._sheet_month = (now.year, now.month)
            self._sync_sheet(now)
            self._trigger_weather_refresh(force=False)      # fetches only if the forecast is old
        self._sheet_moved = (time.monotonic(), progress)
        if self._sheet_source is None and not (self._use_gl and self._needs_continuous_gl()):
            self._sheet_source = GLib.timeout_add(16 if self._use_gl else 50, self._on_sheet_tick)

    def _sheet_progress(self):
        started, begun = self._sheet_moved
        gone = time.monotonic() - started
        if self._sheet_open:
            return min(1.0, begun + gone / almanac.OPEN_SECONDS)
        return max(0.0, begun - gone / almanac.CLOSE_SECONDS)

    def _on_sheet_tick(self):
        """Draws the flight when nothing else keeps the scene moving."""
        resting = self._sheet_progress() == (1.0 if self._sheet_open else 0.0)
        self._queue_render_once()
        if resting:
            self._sheet_source = None
        return GLib.SOURCE_REMOVE if resting else GLib.SOURCE_CONTINUE

    def _sheet_moment(self, px):
        """What the renderer needs to draw the big parchment now, or None while it is on the tower."""
        progress = self._sheet_progress()
        if progress <= 0.0:
            return None
        w, h, crop = self._out_w * px, self._out_h * px, self._crop
        x, y, hw, hh = almanac.HOME
        home = ((x / 2560.0 - crop["x"]) / crop["w"] * w, (y / 1440.0 - crop["y"]) / crop["h"] * h, hw / 2560.0 / crop["w"] * w, hh / 1440.0 / crop["h"] * h)
        return almanac.flight(progress, home, almanac.place(w, h))

    def _sync_sheet(self, now):
        """Redraws the big parchment when the month, the day, the hour, the weather or the language has changed."""
        if not self._sheet_open:
            return
        weather = self._live_weather
        key = (i18n.language(), now.date(), now.hour, self._sheet_month, weather and (weather.updated_ts, weather.city), self._out_w, self._out_h, self._px,
               self.config["holiday_mode"], self.config["holiday_country"])
        if key != self._sheet_key:
            self._sheet_key = key
            px = self._px if self._use_gl else 1
            _x, _y, w, h = almanac.place(self._out_w * px, self._out_h * px)
            self._sheet_pb = render_svg_to_pixbuf(almanac.build_sheet_svg(
                now, weather, *self._sheet_month, self.config["holiday_mode"], self.config["holiday_country"]), w, h)
            self._dirty_sheet = True

    def _on_sheet_click(self, x, y):
        what = almanac.button_at(x, y, almanac.place(self._out_w, self._out_h))
        if what in (None, "close"):
            self.toggle_calendar()
            return
        now = datetime.now()
        total = self._sheet_month[0] * 12 + self._sheet_month[1] - 1 + {"year-": -12, "month-": -1, "month+": 1, "year+": 12}.get(what, 0)
        if what == "today":
            self._sheet_month = (now.year, now.month)
        elif 12 < total < 9998 * 12:
            self._sheet_month = (total // 12, total % 12 + 1)
        self._sync_sheet(now)
        self._queue_render_once()

    def show_about(self, *_):
        if self._about_popup is None:
            self._about_popup = AboutPopup()
        self._about_popup.show_centred(self.get_workarea())

    def _on_plaque(self, x, y):
        pl = self._layout["plaque"]
        return not self.calibrate_mode and pl["x"] <= x < pl["x"] + pl["w"] and pl["y"] <= y < pl["y"] + pl["h"]

    def _set_plaque_hover(self, widget, hover):
        """Hand cursor over the parchment, to show that it can be clicked."""
        if hover == self._plaque_hover or widget.get_window() is None:
            return
        self._plaque_hover = hover
        widget.get_window().set_cursor(Gdk.Cursor.new_from_name(widget.get_display(), "pointer") if hover else None)

    def _on_button_press(self, _widget, event):
        show_icons = bool(self.config.get("show_desktop_icons", True)) and not self.calibrate_mode
        if event.button == 1 and time.monotonic() - self._sheet_moved[0] < 0.4:
            return True      # the second half of a double click must not send the parchment back, or open what lies behind it
        if event.button == 1 and self._sheet_open:
            if event.type == Gdk.EventType.BUTTON_PRESS:
                self._on_sheet_click(event.x, event.y)
            return True
        if event.button == 1:
            hit = self.icon_manager.hit_test(event.x, event.y) if show_icons else None
            if event.type == Gdk.EventType._2BUTTON_PRESS:
                if hit is not None:
                    self._selected_keys = {hit.key}
                    self._drag_icon_key = None
                    self._drag_moved = False
                    self._launch_icon(hit)
                    self._queue_render_once()
                    return True
                return True
            if event.type == Gdk.EventType.BUTTON_PRESS:
                adding = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
                if hit is not None:
                    if adding:
                        self._selected_keys ^= {hit.key}
                    elif hit.key not in self._selected_keys:
                        self._selected_keys = {hit.key}
                    if hit.key in self._selected_keys:
                        self._drag_icon_key = hit.key
                        self._drag_start_pos = (float(event.x), float(event.y))
                        self._drag_origins = {it.key: (it.x, it.y) for it in self.icon_manager.items if it.key in self._selected_keys}
                        self._drag_moved = False
                    self._queue_render_once()
                    return True
                if self._selected_keys and not adding:
                    self._selected_keys = set()
                    self._queue_render_once()
                if self._on_plaque(event.x, event.y):
                    self.toggle_calendar()
                elif show_icons:
                    self._band = (float(event.x), float(event.y)) * 2
                    self._band_kept = set(self._selected_keys)
                return True
        if event.type == Gdk.EventType.BUTTON_PRESS and event.button == 3:
            if self._band is not None or self._drag_icon_key is not None:
                return True      # the left button is still busy
            hit = self.icon_manager.hit_test(event.x, event.y) if show_icons else None
            if hit is not None:
                if hit.key not in self._selected_keys:
                    self._selected_keys = {hit.key}
                    self._queue_render_once()
                if len(self._selected_keys) > 1:
                    self._open_selection_context_menu(event)
                else:
                    self._open_icon_context_menu(event, hit)
            else:
                self._open_context_menu(event)
            return True
        return False

    def _on_motion_notify(self, widget, event):
        if self._band is not None:
            if not event.state & Gdk.ModifierType.BUTTON1_MASK:          # the release went to another window
                self._band = None
            else:
                self._band = (*self._band[:2], float(event.x), float(event.y))
                self._selected_keys = self._band_kept | {it.key for it in self.icon_manager.items_in_rect(*self._band)}
                self._hover_icon_key = None
            if not self._needs_continuous_gl():
                self._queue_render_once()
            return True
        if self._drag_icon_key is not None:
            dx = float(event.x) - self._drag_start_pos[0]
            dy = float(event.y) - self._drag_start_pos[1]
            if self._drag_moved or (dx * dx + dy * dy) > 36.0:
                self._drag_moved = True
                self.icon_manager.move_items(self._drag_origins, dx, dy, self._out_w, self._out_h)
                if not self._needs_continuous_gl():
                    self._queue_render_once()
            return True
        if self._sheet_open:
            self._hover_icon_key = None
            self._set_plaque_hover(widget, almanac.button_at(event.x, event.y, almanac.place(self._out_w, self._out_h)) in almanac.BUTTONS)
            return True
        show_icons = self.config.get("show_desktop_icons", True) and not self.calibrate_mode
        hit = self.icon_manager.hit_test(event.x, event.y) if show_icons else None
        self._set_plaque_hover(widget, hit is None and self._on_plaque(event.x, event.y))
        if show_icons:
            new_hover = hit.key if hit is not None else None
            if new_hover != self._hover_icon_key:
                self._hover_icon_key = new_hover
                if not self._needs_continuous_gl():
                    self._queue_render_once()
            return True
        return False

    def _on_button_release(self, _widget, event):
        if event.button == 1 and self._band is not None:
            self._band = None
            self._queue_render_once()
            return True
        if event.button == 1 and self._drag_icon_key is not None:
            if self._drag_moved:
                self.icon_manager.snap_items_to_grid(self._drag_icon_key, set(self._drag_origins))
            elif not event.state & Gdk.ModifierType.CONTROL_MASK:
                self._selected_keys = {self._drag_icon_key}              # a plain click on one of several picks that one
            self._drag_icon_key = None
            self._drag_moved = False
            self._queue_render_once()
            return True
        return False

    def _on_leave_notify(self, widget, _event):
        self._set_plaque_hover(widget, False)
        if self._drag_icon_key is None and self._hover_icon_key is not None:
            self._hover_icon_key = None
            if not self._needs_continuous_gl():
                self._queue_render_once()
        return False

    def _on_key_press(self, _widget, event):
        if event.keyval == Gdk.KEY_Escape:
            if self.calibrate_mode:
                self.calibrate_mode = False
                self.set_accept_focus(False)
                self._apply_layer()
                self._queue_render_once()
                return True
            if self._sheet_open:
                self.toggle_calendar()
                return True
            if self._selected_keys:
                self._selected_keys = set()
                self._queue_render_once()
                return True
        if not self.calibrate_mode:
            return False

        if event.keyval == Gdk.KEY_Tab:
            order = ("dial", "chamber", "plaque")
            self._calib_target = order[(order.index(self._calib_target) + 1) % len(order)]
            self._rebuild_static_layers(force_all=True)
            self._queue_render_once()
            return True

        step = 0.002 if (event.state & Gdk.ModifierType.SHIFT_MASK) else 0.0005
        dx = dy = 0.0
        if event.keyval == Gdk.KEY_Left:
            dx = -step
        elif event.keyval == Gdk.KEY_Right:
            dx = step
        elif event.keyval == Gdk.KEY_Up:
            dy = -step
        elif event.keyval == Gdk.KEY_Down:
            dy = step
        elif event.keyval in (Gdk.KEY_s, Gdk.KEY_S):
            try:
                save_scene(self.scene)
            except OSError as exc:      # an installed copy is read-only
                print(f"Not saved: {exc}", file=sys.stderr)
            return True
        else:
            return False

        sec = self.scene[self._calib_target]
        sec["cx"] = round(sec["cx"] + dx, 5)
        if self._calib_target == "chamber":
            sec["top_y"] = round(sec["top_y"] + dy, 5)
            sec["bot_y"] = round(sec["bot_y"] + dy, 5)
            sec["pivot_y"] = round(sec["pivot_y"] + dy, 5)
            sec["bob_y"] = round(sec["bob_y"] + dy, 5)
        else:
            sec["cy"] = round(sec["cy"] + dy, 5)
        self._update_layout()
        self._rebuild_static_layers(force_all=True)
        if self._gl_renderer is not None:
            if self._gl_mode == "glx" and self._glx is not None and self._glx.make_current():
                self._set_gl_geometry()
            elif self._gl_mode == "glarea" and self.gl_area is not None:
                self.gl_area.make_current()
                self._set_gl_geometry()
            self._queue_render_once()
        elif not self._use_gl:
            self._render_cpu_frame()
        return True

    def _build_clock_submenu(self):
        menu = Gtk.Menu()

        at = self._current_atmos(datetime.now().astimezone())
        status_str = atmosphere_status_label(
            at["resolved_time"],
            at["condition"],
            self._live_weather if self.config.get("weather_mode", "auto") == "auto" else None,
        )
        header_item = Gtk.MenuItem(label=tr("Now: {status}", status=status_str))
        header_item.set_sensitive(False)
        menu.append(header_item)

        refresh_w_item = Gtk.MenuItem(label=tr("Update Weather Now"))
        refresh_w_item.connect("activate", lambda *_: self._trigger_weather_refresh(force=True))
        menu.append(refresh_w_item)
        menu.append(Gtk.SeparatorMenuItem())

        cal_item = Gtk.MenuItem(label=tr("Hide Calendar") if self._sheet_open else tr("Show Calendar"))
        cal_item.connect("activate", lambda *_: self.toggle_calendar())
        menu.append(cal_item)

        scene_item = Gtk.MenuItem(label=tr("Hourly Scene"))
        scene_menu = Gtk.Menu()
        sc_head = None
        for key, label in herald_scene.HOUR_SCENES:
            radio = Gtk.RadioMenuItem.new_with_label_from_widget(sc_head, tr(label))
            if sc_head is None:
                sc_head = radio
            radio.set_active(self.config["hour_scene"] == key)
            radio.connect("toggled", self._on_choice_selected, "hour_scene", key)
            scene_menu.append(radio)
        scene_menu.append(Gtk.SeparatorMenuItem())
        for key, label in (("rabbit", tr("Try Now: White Rabbit")), (herald_scene.STYLE, tr("Try Now: Trumpeter Guard"))):
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda _w, k=key: self.play_hour_scene(k))
            scene_menu.append(item)
        scene_menu.append(Gtk.SeparatorMenuItem())
        item = Gtk.MenuItem(label=tr("Change Parchment Text..."))
        item.connect("activate", self._change_scroll_text)
        scene_menu.append(item)
        scene_item.set_submenu(scene_menu)
        menu.append(scene_item)
        menu.append(Gtk.SeparatorMenuItem())

        time_item = Gtk.MenuItem(label=tr("Time of Day"))
        time_menu = Gtk.Menu()
        t_head = None
        cur_time_mode = self.config.get("time_mode", "auto")
        for key, label in TIME_MODES:
            radio = Gtk.RadioMenuItem.new_with_label_from_widget(t_head, tr(label))
            if t_head is None:
                t_head = radio
            radio.set_active(cur_time_mode == key)
            radio.connect("toggled", self._on_choice_selected, "time_mode", key)
            time_menu.append(radio)
        time_item.set_submenu(time_menu)
        menu.append(time_item)

        weather_item = Gtk.MenuItem(label=tr("Weather"))
        weather_menu = Gtk.Menu()
        w_head = None
        cur_w_mode = self.config.get("weather_mode", "auto")
        for key, label in WEATHER_MODES:
            radio = Gtk.RadioMenuItem.new_with_label_from_widget(w_head, tr(label))
            if w_head is None:
                w_head = radio
            radio.set_active(cur_w_mode == key)
            radio.connect("toggled", self._on_choice_selected, "weather_mode", key)
            weather_menu.append(radio)
        weather_item.set_submenu(weather_menu)
        menu.append(weather_item)

        holiday_item = Gtk.MenuItem(label=tr("Holiday Themes"))
        holiday_menu = Gtk.Menu()
        h_head = None
        for key, label in holiday_theme.HOLIDAY_MODES:
            radio = Gtk.RadioMenuItem.new_with_label_from_widget(h_head, tr(label))
            if h_head is None:
                h_head = radio
            radio.set_active(self.config["holiday_mode"] == key)
            radio.connect("toggled", self._on_choice_selected, "holiday_mode", key)
            holiday_menu.append(radio)
            if key == "off":
                holiday_menu.append(Gtk.SeparatorMenuItem())
        holiday_menu.append(Gtk.SeparatorMenuItem())
        country_item = Gtk.MenuItem(label=tr("Country"))
        country_menu = Gtk.Menu()
        c_head = None
        found = tr(holiday_theme.COUNTRIES.get(holiday_theme.detect_country(), "not found"))
        for key, label in (("auto", tr("Automatic ({name})", name=found)), *holiday_theme.country_names()):
            radio = Gtk.RadioMenuItem.new_with_label_from_widget(c_head, label)
            c_head = c_head or radio
            radio.set_active(self.config["holiday_country"] == key)
            radio.connect("toggled", self._on_choice_selected, "holiday_country", key)
            country_menu.append(radio)
        country_item.set_submenu(country_menu)
        holiday_menu.append(country_item)
        show_item = Gtk.MenuItem(label=tr("Show Fireworks"))
        show_item.connect("activate", self.play_fireworks)
        holiday_menu.append(show_item)
        holiday_item.set_submenu(holiday_menu)
        menu.append(holiday_item)

        view_item = Gtk.MenuItem(label=tr("View and Effects"))
        view_menu = Gtk.Menu()
        for key, label in (
            ("show_desktop_icons", tr("Show Desktop Icons")),
            ("animate_atmosphere", tr("Live Atmosphere (Clouds/Sun/Candles)")),
            ("animate_pendulum", tr("Swing the Pendulum (60 FPS)")),
            ("show_seconds", tr("Show Second Hand")),
            ("show_fireflies", tr("Fireflies")),
            ("show_rabbit", tr("Show Hourly Scene")),
            ("show_subline", tr("Weather on the Parchment")),
            ("pause_when_covered", tr("Rest While the Scene Is Hidden")),
            ("save_power", tr("Half Speed on Battery")),
        ):
            chk = Gtk.CheckMenuItem(label=label)
            chk.set_active(bool(self.config.get(key, True)))
            chk.connect("toggled", self._on_toggle_option, key)
            view_menu.append(chk)
        view_item.set_submenu(view_menu)
        menu.append(view_item)

        sound_item = Gtk.MenuItem(label=tr("Sound"))
        sound_menu = Gtk.Menu()
        for key, label in (
            ("chime_hour", tr("Hourly Chime")),
            ("chime_count", tr("Count the Hour (3 strikes at 3)")),
            ("chime_half", tr("Single Note at Half Past")),
            ("tick_sound", tr("Pendulum Tick-Tock")),
            ("weather_sound", tr("Rain and Thunder")),
        ):
            chk = Gtk.CheckMenuItem(label=label)
            chk.set_active(bool(self.config[key]))
            chk.connect("toggled", self._on_toggle_option, key)
            sound_menu.append(chk)
        sound_menu.append(Gtk.SeparatorMenuItem())
        s_head = None
        for key, label in CHIME_STYLES:
            radio = Gtk.RadioMenuItem.new_with_label_from_widget(s_head, tr("Chime: {name}", name=tr(label)))
            if s_head is None:
                s_head = radio
            radio.set_active(self.config["chime_style"] == key)
            radio.connect("toggled", self._on_chime_style_selected, key)
            sound_menu.append(radio)
        sound_menu.append(Gtk.SeparatorMenuItem())
        v_head = None
        for label, vol in VOLUMES:
            radio = Gtk.RadioMenuItem.new_with_label_from_widget(v_head, tr("Volume: {level}", level=tr(label)))
            if v_head is None:
                v_head = radio
            radio.set_active(abs(self.config["volume"] - vol) < 0.05)
            radio.connect("toggled", self._on_volume_selected, vol)
            sound_menu.append(radio)
        sound_item.set_submenu(sound_menu)
        menu.append(sound_item)

        if desktop_env.current():
            wp_item = Gtk.MenuItem(label=tr("Use the Still Picture as Wallpaper"))
            wp_item.connect("activate", lambda *_: threading.Thread(target=desktop_env.apply_wallpaper, daemon=True).start())
            menu.append(wp_item)

        menu.append(Gtk.SeparatorMenuItem())

        top_chk = Gtk.CheckMenuItem(label=tr("Always on Top"))
        top_chk.set_active(bool(self.config["always_on_top"]))
        top_chk.connect("toggled", self._on_always_on_top_toggled)
        menu.append(top_chk)

        auto_chk = Gtk.CheckMenuItem(label=tr("Start Automatically at Login"))
        auto_chk.set_active(is_autostart_enabled())
        auto_chk.connect("toggled", lambda w: set_autostart_enabled(bool(w.get_active())))
        menu.append(auto_chk)

        menu.append(Gtk.SeparatorMenuItem())
        lang_item = Gtk.MenuItem(label=tr("Language") if i18n.language() == "en" else f"{tr('Language')} / Language")
        lang_menu = Gtk.Menu()
        l_head = None
        names = i18n.available()
        for key, label in (("auto", tr("Automatic ({name})", name=names[i18n.system_language()])), *names.items()):
            radio = Gtk.RadioMenuItem.new_with_label_from_widget(l_head, label)
            l_head = l_head or radio
            radio.set_active(self.config["language"] == key)
            radio.connect("toggled", self._on_choice_selected, "language", key)
            lang_menu.append(radio)
        lang_item.set_submenu(lang_menu)
        menu.append(lang_item)

        about_item = Gtk.MenuItem(label=tr("About Frabjous"))
        about_item.connect("activate", self.show_about)
        menu.append(about_item)

        restart_item = Gtk.MenuItem(label=tr("Restart Frabjous"))
        restart_item.connect("activate", lambda *_: desktop_env.spawn(restart_command()))
        menu.append(restart_item)

        quit_item = Gtk.MenuItem(label=tr("Quit Frabjous"))
        quit_item.connect("activate", lambda *_: Gtk.main_quit())
        menu.append(quit_item)
        return menu

    def _open_context_menu(self, event):
        menu = Gtk.Menu()
        desk_dir = str(self.icon_manager.desktop_dir)

        # Entries that need a program of the desktop in use appear only if it is there
        def command_item(label, command, delay=0):
            if command is None:
                return
            item = Gtk.MenuItem(label=label)
            item.connect("activate", lambda *_: GLib.timeout_add(
                delay, lambda: (desktop_env.spawn(command, desk_dir), GLib.SOURCE_REMOVE)[1]))
            menu.append(item)

        editor = desktop_env.launcher_editor()
        for label, kind in ((tr("Create Launcher..."), "Application"), (tr("Create Link..."), "Link")):
            command_item(label, editor and [editor, "--create-new", "--type", kind, desk_dir])

        folder_item = Gtk.MenuItem(label=tr("Create Folder..."))
        folder_item.connect("activate", lambda *_: self._prompt_create_folder())
        menu.append(folder_item)

        doc_item = Gtk.MenuItem(label=tr("Create Document"))
        doc_menu = Gtk.Menu()
        templates = list_template_files()
        for tpl in templates:
            tpl_item = Gtk.MenuItem(label=tpl.name)
            tpl_item.connect("activate", lambda _w, p=tpl: self._prompt_create_from_template(p))
            doc_menu.append(tpl_item)
        if templates:
            doc_menu.append(Gtk.SeparatorMenuItem())
        empty_doc_item = Gtk.MenuItem(label=tr("Empty File..."))
        empty_doc_item.connect("activate", lambda *_: self._prompt_create_empty_file())
        doc_menu.append(empty_doc_item)
        doc_item.set_submenu(doc_menu)
        menu.append(doc_item)

        menu.append(Gtk.SeparatorMenuItem())

        command_item(tr("Open Terminal Here"), desktop_env.terminal_command(desk_dir))

        desktop_dir_item = Gtk.MenuItem(label=tr("Open Desktop Folder"))
        desktop_dir_item.connect(
            "activate",
            lambda *_: self.icon_manager._open_uri(Path(desk_dir).as_uri()),
        )
        menu.append(desktop_dir_item)

        _, clip_paths = self._read_clipboard_paths()
        paste_item = Gtk.MenuItem(label=tr("Paste"))
        paste_item.set_sensitive(bool(clip_paths))
        paste_item.connect("activate", lambda *_: self._paste_from_clipboard())
        menu.append(paste_item)

        menu.append(Gtk.SeparatorMenuItem())

        arrange_item = Gtk.MenuItem(label=tr("Arrange Icons"))
        arrange_item.connect("activate", lambda *_: self._arrange_icons())
        menu.append(arrange_item)

        refresh_icons_item = Gtk.MenuItem(label=tr("Refresh Icons"))
        refresh_icons_item.connect("activate", lambda *_: self._refresh_icons())
        menu.append(refresh_icons_item)

        menu.append(Gtk.SeparatorMenuItem())

        clock_item = Gtk.MenuItem(label="Frabjous")
        clock_item.set_submenu(self._build_clock_submenu())
        menu.append(clock_item)

        settings, applications = desktop_env.settings_command(), desktop_env.applications_command()
        if settings or applications:
            menu.append(Gtk.SeparatorMenuItem())
        command_item(tr("Desktop Settings..."), settings)
        command_item(tr("Applications"), applications, delay=80)

        menu.show_all()
        self._popup_menu = menu
        menu.popup_at_pointer(event)

    def _open_icon_context_menu(self, event, item):
        menu = Gtk.Menu()

        if item.kind == "volume":
            mount_open = Gtk.MenuItem(label=tr("Mount and Open"))
            mount_open.connect("activate", lambda *_: self.icon_manager.mount_volume(item, open_after=True))
            menu.append(mount_open)

            mount_only = Gtk.MenuItem(label=tr("Mount"))
            mount_only.connect("activate", lambda *_: self.icon_manager.mount_volume(item, open_after=False))
            menu.append(mount_only)
        else:
            open_item = Gtk.MenuItem(label=tr("Open"))
            open_item.connect("activate", lambda *_: self._launch_icon(item))
            menu.append(open_item)
            self._append_open_with(menu, [item])

        if item.kind in (*FILE_KINDS, "home", "mount"):
            fm_item = Gtk.MenuItem(label=tr("Show in File Manager"))
            fm_item.connect("activate", lambda *_: self.icon_manager.open_in_file_manager(item))
            menu.append(fm_item)

        if item.kind == "mount":
            unmount_item = Gtk.MenuItem(label=tr("Unmount"))
            unmount_item.connect("activate", lambda *_: self.icon_manager.unmount_item(item))
            menu.append(unmount_item)
            if item.can_eject:
                eject_item = Gtk.MenuItem(label=tr("Eject"))
                eject_item.connect("activate", lambda *_: self.icon_manager.eject_item(item))
                menu.append(eject_item)

        if item.kind in FILE_KINDS:
            menu.append(Gtk.SeparatorMenuItem())
            self._append_cut_and_copy(menu, [item])
            rename_item = Gtk.MenuItem(label=tr("Rename..."))
            rename_item.connect("activate", lambda *_: self._prompt_rename_item(item))
            menu.append(rename_item)

            trash_item = Gtk.MenuItem(label=tr("Move to Trash"))
            trash_item.connect("activate", lambda *_: self.icon_manager.trash_item(item))
            menu.append(trash_item)
        elif item.kind == "trash":
            empty_item = Gtk.MenuItem(label=tr("Empty Trash"))
            empty_item.connect("activate", lambda *_: self._confirm_empty_trash())
            menu.append(empty_item)

        if item.path and item.kind in (*FILE_KINDS, "home", "mount"):
            menu.append(Gtk.SeparatorMenuItem())
            self._append_properties(menu, [item])

        menu.append(Gtk.SeparatorMenuItem())
        clock_item = Gtk.MenuItem(label="Frabjous")
        clock_item.set_submenu(self._build_clock_submenu())
        menu.append(clock_item)

        menu.show_all()
        self._popup_menu = menu
        menu.popup_at_pointer(event)

    def _open_selection_context_menu(self, event):
        """The menu of several icons; what only files can do leaves out home, trash and drives."""
        menu = Gtk.Menu()
        items = [it for it in self.icon_manager.items if it.key in self._selected_keys]
        files = [it for it in items if it.kind in FILE_KINDS and it.path]

        open_item = Gtk.MenuItem(label=tr("Open"))
        open_item.connect("activate", lambda *_: [self._launch_icon(it) for it in items])
        menu.append(open_item)
        self._append_open_with(menu, items)

        if files:
            menu.append(Gtk.SeparatorMenuItem())
            self._append_cut_and_copy(menu, files)
            trash_item = Gtk.MenuItem(label=tr("Move to Trash"))
            trash_item.connect("activate", lambda *_: [self.icon_manager.trash_item(it) for it in files])
            menu.append(trash_item)
            menu.append(Gtk.SeparatorMenuItem())
            self._append_properties(menu, files)

        menu.show_all()
        self._popup_menu = menu
        menu.popup_at_pointer(event)

    def _append_open_with(self, menu, items):
        content_type = self.icon_manager.common_content_type(items)
        if content_type is None:
            return
        parent, apps_menu = Gtk.MenuItem(label=tr("Open With")), Gtk.Menu()
        apps = Gio.AppInfo.get_recommended_for_type(content_type)
        for app in apps:
            app_item = Gtk.MenuItem(label=app.get_display_name())
            app_item.connect("activate", lambda _w, a=app: self.icon_manager.open_with(a, items))
            apps_menu.append(app_item)
        if apps:
            apps_menu.append(Gtk.SeparatorMenuItem())
        other_item = Gtk.MenuItem(label=tr("Other Application..."))
        other_item.connect("activate", lambda *_: self._choose_application(content_type, items))
        apps_menu.append(other_item)
        parent.set_submenu(apps_menu)
        menu.append(parent)

    def _choose_application(self, content_type, items):
        dialog = Gtk.AppChooserDialog.new_for_content_type(None, Gtk.DialogFlags.MODAL, content_type)
        dialog.set_keep_above(True)
        dialog.set_position(Gtk.WindowPosition.CENTER)
        dialog.present()
        answer, app = dialog.run(), dialog.get_app_info()
        dialog.destroy()
        if answer == Gtk.ResponseType.OK and app is not None:
            self.icon_manager.open_with(app, items)

    def _append_cut_and_copy(self, menu, items):
        paths = [it.path for it in items]
        for label, is_cut in ((tr("Cut"), True), (tr("Copy"), False)):
            entry = Gtk.MenuItem(label=label)
            entry.connect("activate", lambda _w, cut=is_cut: self._put_on_clipboard(paths, cut))
            menu.append(entry)

    def _append_properties(self, menu, items):
        entry = Gtk.MenuItem(label=tr("Properties"))
        entry.connect("activate", lambda *_: self.icon_manager.show_properties(items))
        menu.append(entry)

    def _put_on_clipboard(self, paths, is_cut):
        """Gtk.Clipboard cannot offer files from Python, so an invisible widget owns the selection."""
        if self._clip_owner is None:
            self._clip_owner = Gtk.Invisible()
            self._clip_owner.realize()
            for name in ("x-special/gnome-copied-files", "text/uri-list", "UTF8_STRING"):
                Gtk.selection_add_target(self._clip_owner, Gdk.SELECTION_CLIPBOARD, Gdk.Atom.intern(name, False), 0)
            self._clip_owner.connect("selection-get", self._on_clipboard_asked)
        self._clip = (is_cut, list(paths))
        Gtk.selection_owner_set(self._clip_owner, Gdk.SELECTION_CLIPBOARD, Gtk.get_current_event_time())

    def _on_clipboard_asked(self, _widget, selection, _info, _time):
        is_cut, paths = self._clip
        target = selection.get_target()
        if target.name() == "UTF8_STRING":
            text = "\n".join(paths)
        else:
            text = build_clipboard_text(paths, is_cut, gnome_format=target.name() == "x-special/gnome-copied-files")
        selection.set(target, 8, text.encode("utf-8", errors="surrogateescape"))

    def _read_clipboard_paths(self):
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        if clip is None:
            return False, []
        gnome_atom = Gdk.Atom.intern("x-special/gnome-copied-files", False)
        sel = clip.wait_for_contents(gnome_atom)
        is_cut = False
        raw_paths = []
        if sel is not None:
            data = sel.get_data()
            if data:
                is_cut, raw_paths = parse_clipboard_uris(
                    data.decode("utf-8", errors="replace"),
                    gnome_format=True,
                )
        if not raw_paths:
            uri_atom = Gdk.Atom.intern("text/uri-list", False)
            sel = clip.wait_for_contents(uri_atom)
            if sel is not None:
                data = sel.get_data()
                if data:
                    _, raw_paths = parse_clipboard_uris(
                        data.decode("utf-8", errors="replace"),
                        gnome_format=False,
                    )
        valid = [p for p in raw_paths if Path(p).exists() or Path(p).is_symlink()]
        return is_cut, valid

    def _paste_from_clipboard(self):
        is_cut, paths = self._read_clipboard_paths()
        if paths and self.icon_manager.paste_paths(paths, is_cut=is_cut) > 0:
            self._on_icons_changed()

    def _prompt_text(self, title, prompt, initial_text="", ok_label=None, select_stem=False):
        dialog = Gtk.Dialog(title=title)
        dialog.set_keep_above(True)
        dialog.set_position(Gtk.WindowPosition.CENTER)
        dialog.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        dialog.set_default_size(360, -1)
        dialog.add_button(tr("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(ok_label or tr("Create"), Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)

        box = dialog.get_content_area()
        box.set_spacing(8)
        box.set_border_width(12)
        lbl = Gtk.Label(label=prompt, xalign=0)
        box.pack_start(lbl, False, False, 0)

        entry = Gtk.Entry()
        entry.set_text(initial_text)
        entry.set_activates_default(True)
        if select_stem and "." in initial_text and not initial_text.startswith("."):
            entry.select_region(0, initial_text.rfind("."))
        elif initial_text:
            entry.select_region(0, -1)
        box.pack_start(entry, False, False, 0)

        dialog.show_all()
        dialog.present()
        resp = dialog.run()
        text = entry.get_text().strip()
        dialog.destroy()
        if resp == Gtk.ResponseType.OK and text:
            return text
        return None

    def _change_scroll_text(self, *_):
        """Asks what the trumpeter's parchment should say, then plays the scene to show it."""
        shown = self._scroll_text or tr(about.SCROLL)
        dialog = Gtk.Dialog(title=tr("Change Parchment Text...").rstrip("."))
        dialog.set_keep_above(True)
        dialog.set_position(Gtk.WindowPosition.CENTER)
        dialog.set_type_hint(Gdk.WindowTypeHint.DIALOG)
        dialog.set_default_size(420, -1)
        dialog.add_button(tr("Original Text"), Gtk.ResponseType.REJECT)
        dialog.add_button(tr("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(tr("Save"), Gtk.ResponseType.OK)

        box = dialog.get_content_area()
        box.set_spacing(8)
        box.set_border_width(12)
        view = Gtk.TextView(accepts_tab=False, wrap_mode=Gtk.WrapMode.WORD_CHAR, justification=Gtk.Justification.CENTER)
        for margin in (view.set_left_margin, view.set_right_margin, view.set_top_margin, view.set_bottom_margin):
            margin(8)
        text = view.get_buffer()
        text.set_text(shown)
        text.select_range(text.get_start_iter(), text.get_end_iter())

        def keep_short():
            if text.get_char_count() > SCROLL_TEXT_LIMIT:
                text.delete(text.get_iter_at_offset(SCROLL_TEXT_LIMIT), text.get_end_iter())
            return GLib.SOURCE_REMOVE

        text.connect("changed", lambda *_: GLib.idle_add(keep_short))       # not while GTK is still inserting
        frame = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN, min_content_height=110)
        frame.add(view)
        hint = tr("At most {count} characters. Press Enter to start a new line.", count=SCROLL_TEXT_LIMIT)
        box.pack_start(Gtk.Label(label=tr("What should the trumpeter's parchment say?"), xalign=0), False, False, 0)
        box.pack_start(frame, True, True, 0)
        box.pack_start(Gtk.Label(label=hint, xalign=0, wrap=True, max_width_chars=48), False, False, 0)

        dialog.show_all()
        view.grab_focus()
        dialog.present()
        answer = dialog.run()
        words = clean_scroll_text(text.get_text(text.get_start_iter(), text.get_end_iter(), False))
        dialog.destroy()
        if answer == Gtk.ResponseType.REJECT or (words == shown and not self.config["scroll_text"]) or words == tr(about.SCROLL):
            words = ""                                      # the original text follows the language and the holidays
        elif answer != Gtk.ResponseType.OK:
            return
        self.config["scroll_text"] = words
        save_config(self.config)
        self._sync_time_layers(datetime.now())
        self._queue_render_once()
        self.play_hour_scene(herald_scene.STYLE)

    def _confirm(self, title, text, ok_label):
        """A question whose safe answer, Cancel, is the default."""
        dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.NONE, text=title)
        dialog.format_secondary_text(text)
        dialog.set_title(APP_TITLE)
        dialog.set_keep_above(True)
        dialog.set_position(Gtk.WindowPosition.CENTER)
        dialog.add_button(tr("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(ok_label, Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)
        dialog.show_all()
        dialog.present()
        answer = dialog.run()
        dialog.destroy()
        return answer == Gtk.ResponseType.OK

    def _launch_icon(self, item):
        if not self.icon_manager.is_trusted(item):
            command = self.icon_manager.launcher_command(item)
            if len(command) > 300:
                command = command[:300] + "…"
            if not self._confirm(
                tr("Run this launcher?"),
                tr("'{name}' is not marked as trusted. Run it only if you know where it came from. It would start:",
                   name=Path(item.path).name) + f"\n\n{command}",
                tr("Trust and Run"),
            ):
                return
            try:
                self.icon_manager.trust(item)
            except OSError:
                return
        self.icon_manager.launch_item(item)

    def _confirm_empty_trash(self):
        if self._confirm(tr("Empty the trash?"), tr("Everything in it will be deleted for good."), tr("Empty Trash")):
            self.icon_manager.empty_trash()

    def _prompt_create_folder(self):
        name = self._prompt_text(tr("Create Folder"), tr("New folder name:"), tr("New Folder"), ok_label=tr("Create"))
        if name and self.icon_manager.create_folder(name) is not None:
            self._on_icons_changed()

    def _prompt_create_empty_file(self):
        name = self._prompt_text(tr("Create Empty File"), tr("New file name:"), tr("New File.txt"), ok_label=tr("Create"), select_stem=True)
        if name and self.icon_manager.create_empty_file(name) is not None:
            self._on_icons_changed()

    def _prompt_create_from_template(self, template_path):
        name = self._prompt_text(
            tr("Create Document"),
            tr("New file name from the template '{name}':", name=template_path.name),
            template_path.name,
            ok_label=tr("Create"),
            select_stem=True,
        )
        if name and self.icon_manager.create_from_template(template_path, name) is not None:
            self._on_icons_changed()

    def _prompt_rename_item(self, item):
        current_name = Path(item.path).name if item.path else item.label
        new_name = self._prompt_text(
            tr("Rename"),
            tr("New name:"),
            current_name,
            ok_label=tr("Save"),
            select_stem=(item.kind != "dir"),
        )
        if new_name and self.icon_manager.rename_item(item, new_name) is not None:
            self._on_icons_changed()

    def _arrange_icons(self):
        self.icon_manager.arrange_icons()
        self._on_icons_changed()

    def _refresh_icons(self):
        self.icon_manager.refresh()
        self._on_icons_changed()

    def _on_choice_selected(self, widget, key, value):
        if widget.get_active() and self.config.get(key) != value:
            self.config[key] = value
            if key == "language":                           # the card is rebuilt in the new language
                use_language(value)
                if self._about_popup is not None:
                    self._about_popup.destroy()
                    self._about_popup = None
                self._refresh_icons()
            self._cached_atmos_key = None
            save_config(self.config)
            self._sync_time_layers(datetime.now(), force=True)
            self._queue_render_once()

    def _on_toggle_option(self, widget, key):
        val = bool(widget.get_active())
        if self.config.get(key) != val:
            self.config[key] = val
            save_config(self.config)
            self._rebuild_static_layers(force_all=False)
            self._queue_render_once()
            self._schedule_next_frame()

    def _on_chime_style_selected(self, widget, style):
        """Save the chosen chime and play a sample right away."""
        if widget.get_active() and self.config["chime_style"] != style:
            self.config["chime_style"] = style
            save_config(self.config)
            self.chimer.play_async("hour_chime", volume=self.config["volume"], style=style)

    def _on_volume_selected(self, widget, vol):
        if widget.get_active() and abs(self.config["volume"] - vol) > 0.02:
            self.config["volume"] = vol
            save_config(self.config)

    def _on_always_on_top_toggled(self, widget):
        self.config["always_on_top"] = bool(widget.get_active())
        save_config(self.config)
        self._apply_layer()

    def refresh_presentation(self):
        self.present()


def render_gl_preview(
    out_path,
    width=1280,
    height=720,
    time_mode="auto",
    weather_mode="auto",
    dt_override=None,
    live_weather=None,
    rabbit_at=None,
    strikes=0,
    t_sec=12.4,
    holiday_mode="off",
    holiday_country="auto",
    fireworks=None,
    herald=False,
):
    """Render a standalone offscreen GPU frame using GLX Pbuffer + FBO and save as PNG."""
    scene = load_scene()
    crop = scene_crop(width, height)
    layout = compute_layout(scene, crop, width, height)
    full = layout["full_w"], layout["full_h"]
    now = dt_override if dt_override is not None else datetime.now().astimezone()
    if live_weather is None and time_mode == "auto":
        live_weather = WeatherService().get_cached()
    parts = format_clock_parts(now)
    holiday = holiday_theme.current("newyear" if holiday_mode == "on" else holiday_mode, now, holiday_country)
    parts = holiday_theme.dress_parts(parts, now, holiday)
    greeting = holiday_theme.greeting("newyear" if holiday_mode == "on" else holiday_mode, now, holiday_country)
    atmos = compute_atmosphere(now, time_mode=time_mode, weather_mode=weather_mode, live_weather=live_weather)

    d = layout["dial"]
    hands_pb = render_svg_to_pixbuf(build_hands_svg(now, scene, show_seconds=False), d["w"], d["h"])
    pl = layout["plaque"]
    plaque_pb = render_svg_to_pixbuf(
        build_date_plaque_svg(parts, show_subline=True, weather=plaque_weather(atmos, live_weather)),
        pl["w"],
        pl["h"],
    )
    lantern_pb = render_svg_to_pixbuf(build_floating_lantern_svg(), 96, 128)
    firefly_pb = render_svg_to_pixbuf(build_firefly_glow_svg(), 64, 64)

    glx = GLXContextHelper(drawable_bits=GLXContextHelper.GLX_PBUFFER_BIT)
    renderer = None
    try:
        glx.create_pbuffer(width, height)
        renderer = GLTowerRenderer()
        renderer.set_geometry(width, height, layout, (crop["x"], crop["y"], crop["w"], crop["h"]))
        upload_scene(renderer, *full)
        upload_layout(renderer, scene, crop, width, height, greeting)
        renderer.upload_pixbuf("hands", hands_pb)
        renderer.upload_pixbuf("plaque", plaque_pb)
        out = Path(out_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        moments = rabbit_at if rabbit_at else [None]
        for idx, moment in enumerate(moments):
            pb = renderer.render_to_pixbuf_offscreen(
                width,
                height,
                angle_rad=math.radians(scene["chamber"]["max_angle_deg"] * pendulum_phase(t_sec + (moment or 0.0))),
                t_sec=t_sec + (moment + 15.0 if moment is not None else 0.0),
                show_fireflies=True,
                second_deg=second_hand_deg(t_sec + (moment or 0.0)),
                atmos=atmos,
                animate_atmosphere=True,
                holiday=holiday,
                fireworks=fireworks,
                herald=herald,
                rabbit=(moment, strikes) if moment is not None else None,
            )
            target = out if len(moments) == 1 else out.with_name(f"{out.stem}_{idx:03d}{out.suffix}")
            pb.savev(str(target), "png", [], [])
        return renderer.renderer_name
    finally:
        if renderer is not None:
            try:
                renderer.destroy()
            except Exception:
                pass
        glx.destroy()


def _is_our_process(pid):
    """Only a Python process of this user that was started as Frabjous; the number in the file may be reused."""
    try:
        proc = Path(f"/proc/{pid}")
        if proc.stat().st_uid != os.getuid():
            return False
        args = (proc / "cmdline").read_bytes().decode("utf-8", errors="replace").split("\0")
    except OSError:
        return False
    if "python" not in Path(args[0]).name:
        return False
    return any(Path(arg).name == "frabjous" or arg == "frabjous.app" for arg in args[1:4])


def _read_running_pid(pid_path):
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    if pid <= 0 or pid == os.getpid():
        return None
    return pid if _is_our_process(pid) else None


def _handle_existing_instance(pid_path, replace):
    existing_pid = _read_running_pid(pid_path)
    if existing_pid is None:
        return True
    if not replace:
        try:
            os.kill(existing_pid, signal.SIGUSR1)
        except OSError:
            pass
        return False
    _stop_running(pid_path)
    return True


def _stop_running(pid_path):
    pid = _read_running_pid(pid_path)
    if pid is None:
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and _is_our_process(pid):
        time.sleep(0.05)


def main():
    parser = argparse.ArgumentParser(description=f"Frabjous — {tr(about.TAGLINE)}")
    parser.add_argument("--replace", action="store_true", help=tr("Close the running instance and start again."))
    parser.add_argument("--fullscreen", action="store_true", help=tr("Open as the full-screen live scene."))
    parser.add_argument("--tower", action="store_true", help=tr("Open only the clock tower section."))
    parser.add_argument("--calibrate", action="store_true", help=tr("Open the dial/chamber/plaque alignment mode."))
    parser.add_argument("--glarea", action="store_true", help=tr("Use Gtk.GLArea instead of direct GLX."))
    parser.add_argument("--cpu", action="store_true", help=tr("Force CPU drawing instead of OpenGL."))
    parser.add_argument("--print-renderer", action="store_true", help=tr("Print the OpenGL renderer in use."))
    parser.add_argument("--render-gl-preview", type=Path, default=None, help=tr("Write an offscreen GPU preview of the scene to a PNG file."))
    parser.add_argument("--time-mode", default="auto", choices=("auto", "morning", "noon", "evening", "night"))
    parser.add_argument("--weather-mode", default="auto", choices=("auto", "clear", "cloudy", "rain", "storm", "snow", "fog"))
    parser.add_argument("--preview-width", type=int, default=1280)
    parser.add_argument("--preview-height", type=int, default=720)
    parser.add_argument("--preview-hour", type=float, default=None, help=tr("Hour of day for the preview (e.g. 16.9)."))
    parser.add_argument("--preview-time", type=float, default=12.4, help=tr("Animation time for the preview (seconds)."))
    parser.add_argument("--preview-rabbit", default="", help=tr("Comma-separated moments of the rabbit scene (e.g. -9,-6,0)."))
    parser.add_argument("--rabbit", action="store_true", help=tr("Play the hourly scene once at startup."))
    parser.add_argument("--install", action="store_true", help=tr("Set up for this user: menu entry, start at login, still wallpaper."))
    parser.add_argument("--uninstall", action="store_true", help=tr("Undo --install and put the earlier wallpaper back."))
    parser.add_argument("--no-autostart", action="store_true", help=tr("With --install: do not start at login."))
    parser.add_argument("--no-wallpaper", action="store_true", help=tr("With --install: leave the wallpaper alone."))
    parser.add_argument("--delay", type=float, default=0.0, help=tr("Seconds to wait before starting."))
    args = parser.parse_args()

    if args.install or args.uninstall:
        if args.uninstall:
            _stop_running(pid_file_path())
            done = desktop_env.uninstall()
        else:
            done = desktop_env.install(wallpaper=not args.no_wallpaper, autostart=not args.no_autostart)
        print("\n".join(done))
        return

    if args.delay > 0:
        time.sleep(min(60.0, args.delay))

    initialized, _ = Gtk.init_check()
    if not initialized:
        raise SystemExit(tr("Frabjous could not open the graphical display."))

    if args.render_gl_preview is not None:
        dt_override = None
        if args.preview_hour is not None:
            base_day = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
            dt_override = base_day + timedelta(hours=float(args.preview_hour))
        renderer_name = render_gl_preview(
            args.render_gl_preview,
            width=args.preview_width,
            height=args.preview_height,
            time_mode=args.time_mode,
            weather_mode=args.weather_mode,
            dt_override=dt_override,
            t_sec=args.preview_time,
            rabbit_at=[float(v) for v in args.preview_rabbit.split(",") if v.strip()],
        )
        print(f"GL Preview saved ({renderer_name}): {args.render_gl_preview}")
        return

    pid_path = pid_file_path()
    if not _handle_existing_instance(pid_path, replace=args.replace):
        return

    pid_path.parent.mkdir(parents=True, exist_ok=True)
    pid_path.write_text(f"{os.getpid()}\n", encoding="utf-8")

    fs_override = True if args.fullscreen else (False if args.tower else None)
    window = TowerWallpaperWindow(
        fullscreen=fs_override,
        calibrate=args.calibrate,
        force_cpu=args.cpu,
        force_glarea=args.glarea,
        print_renderer=args.print_renderer,
    )

    def on_quit(*_):
        Gtk.main_quit()
        return GLib.SOURCE_REMOVE

    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, on_quit)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, on_quit)
    GLib.unix_signal_add(
        GLib.PRIORITY_DEFAULT,
        signal.SIGUSR1,
        lambda *_: (window.refresh_presentation(), GLib.SOURCE_CONTINUE)[1],
    )

    window.show_all()
    window.sync_visible_backend()
    if args.rabbit:
        GLib.timeout_add(1500, lambda: (window.play_hour_scene(), GLib.SOURCE_REMOVE)[1])
    try:
        Gtk.main()
    finally:
        try:
            window.destroy()
        except Exception:
            pass
        try:
            if pid_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                pid_path.unlink()
        except OSError:
            pass
