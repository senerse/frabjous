"""When can the scene rest? Behind a full-screen window, behind the lock screen, and at half speed on battery."""

from __future__ import annotations

import ctypes
from pathlib import Path

import gi

try:
    gi.require_version("Wnck", "3.0")
    from gi.repository import Wnck  # noqa: E402
except (ImportError, ValueError):
    Wnck = None

gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, GdkX11, Gio, GLib  # noqa: E402


def _covers(geometry, area, slack=0):
    """Does the window reach every edge? `slack` allows for a title bar."""
    x, y, w, h = geometry
    return (x <= area.x and y <= area.y + slack
            and x + w >= area.x + area.width and y + h >= area.y + area.height)


def _has_property(xid, name):
    """Gdk.property_get cannot be called from Python, so Xlib is asked directly."""
    x11, gdk = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libgdk-3.so.0")
    pointer, number = ctypes.c_void_p, ctypes.c_ulong
    gdk.gdk_x11_get_default_xdisplay.restype = pointer
    x11.XInternAtom.argtypes, x11.XInternAtom.restype = [pointer, ctypes.c_char_p, ctypes.c_int], number
    x11.XGetWindowProperty.argtypes = [pointer, number, number, ctypes.c_long, ctypes.c_long, ctypes.c_int, number,
                                       *[pointer] * 5]
    x11.XFree.argtypes = [pointer]
    display = gdk.gdk_x11_get_default_xdisplay()
    kind, form, count, left, data = number(), ctypes.c_int(), number(), number(), pointer()
    x11.XGetWindowProperty(display, xid, x11.XInternAtom(display, name, 0), 0, 1, 0, 0,
                           *map(ctypes.byref, (kind, form, count, left, data)))
    if data.value:
        x11.XFree(data)
    return kind.value != 0


def _is_opaque(xid):
    """Can nothing behind this window be seen? When in doubt, no."""
    display = Gdk.Display.get_default()
    if not display.get_default_screen().is_composited():
        return True                                     # without compositing there is no transparency
    display.error_trap_push()
    try:
        window = GdkX11.X11Window.foreign_new_for_display(display, xid)
        if window is None or _has_property(xid, b"_NET_WM_WINDOW_OPACITY"):
            return False
        if window.get_visual().get_depth() != 32:       # no transparency channel
            return True
        # Many programs have the channel but never use it: look at a few scattered pixels
        width, height = window.get_width(), window.get_height()
        for i in range(12):
            pixel = Gdk.pixbuf_get_from_window(window, int(width * (0.04 + 0.92 * (i * 0.618 % 1.0))),
                                               int(height * (i + 0.5) / 12.0), 1, 1)
            if pixel is None or not pixel.get_has_alpha() or pixel.get_pixels()[3] != 255:
                return False
        return True
    finally:
        display.error_trap_pop_ignored()


class DesktopCoverWatcher:
    """Without Wnck, `hidden` stays False and the scene is drawn at normal speed."""

    def __init__(self, monitor_geometry, workarea=None, interval_ms=700):
        self._behind_window = self._behind_opaque = self._locked = False
        self._workarea = workarea or monitor_geometry
        self._monitor_geometry = monitor_geometry
        self._source = self._asked = None
        self._screen = Wnck.Screen.get_default() if Wnck is not None else None
        if self._screen is not None:
            self._source = GLib.timeout_add(interval_ms, self._poll)
        self._bus, self._subscriptions = None, []
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            for name in ("org.freedesktop.ScreenSaver", "org.gnome.ScreenSaver", "org.xfce.ScreenSaver",
                         "org.cinnamon.ScreenSaver", "org.mate.ScreenSaver"):
                self._subscriptions.append(self._bus.signal_subscribe(
                    None, name, "ActiveChanged", None, None, Gio.DBusSignalFlags.NONE, self._on_lock_changed))
        except GLib.Error:
            pass

    @property
    def covered(self):
        """The computer is busy with something else: rest, and keep quiet too."""
        return self._behind_window or self._locked

    @property
    def hidden(self):
        """Nobody can see the scene."""
        return self.covered or self._behind_opaque

    def _on_lock_changed(self, _bus, _sender, _path, _interface, _signal, parameters):
        self._locked = bool(parameters.unpack()[0]) if parameters.get_type_string() == "(b)" else False

    def _poll(self):
        try:
            self._behind_window, self._behind_opaque = self._look()
        except Exception:
            self._behind_window = self._behind_opaque = False
        return GLib.SOURCE_CONTINUE

    def _look(self):
        """(behind a full-screen window, behind a maximized window that lets nothing through)"""
        workspace = self._screen.get_active_workspace()
        mon, area = self._monitor_geometry(), self._workarea()
        opaque = False
        for win in self._screen.get_windows_stacked():
            if win.get_window_type() not in (Wnck.WindowType.NORMAL, Wnck.WindowType.DIALOG):
                continue
            if win.is_minimized() or win.is_below():
                continue
            if workspace is not None and not win.is_visible_on_workspace(workspace):
                continue
            if win.is_fullscreen() and _covers(win.get_geometry(), mon):
                return True, True
            # A maximized window may be a transparent terminal that still shows the scene
            if win.is_maximized() and _covers(win.get_client_window_geometry(), area, slack=60) and _covers(win.get_geometry(), area):
                opaque = opaque or self._known_opaque(win.get_xid())
        return False, opaque

    def _known_opaque(self, xid):
        """The answer is kept for a few seconds, since asking costs a little."""
        now = GLib.get_monotonic_time()
        if self._asked is None or self._asked[0] != xid or now - self._asked[1] > 4_000_000:
            self._asked = (xid, now, _is_opaque(xid))
        return self._asked[2]

    def close(self):
        if self._source is not None:
            GLib.source_remove(self._source)
            self._source = None
        for subscription in self._subscriptions:
            self._bus.signal_unsubscribe(subscription)
        self._subscriptions = []


def on_battery(root="/sys/class/power_supply"):
    """True while a laptop runs on its own battery (batteries of mice and phones do not count)."""
    def read(folder, name):
        try:
            return (folder / name).read_text(encoding="ascii", errors="replace").strip()
        except OSError:
            return ""

    try:
        supplies = list(Path(root).iterdir())
    except OSError:
        return False
    if any(read(s, "type") in ("Mains", "USB") and read(s, "online") == "1" for s in supplies):
        return False
    return any(read(s, "type") == "Battery" and read(s, "scope") != "Device" and read(s, "status") == "Discharging"
               for s in supplies)
