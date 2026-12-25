"""Is everything Frabjous needs on this computer? Uses only the Python standard library."""

import os
import shutil
import subprocess
import sys

PACKAGES = (
    # (name of the package tool, command)
    ("apt", "sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-wnck-3.0 gir1.2-rsvg-2.0 librsvg2-common libgl1"),
    ("dnf", "sudo dnf install python3-gobject gtk3 libwnck3 librsvg2 libglvnd-glx"),
    ("pacman", "sudo pacman -S --needed python-gobject python-cairo gtk3 libwnck3 librsvg libglvnd"),
    ("zypper", "sudo zypper install python3-gobject python3-gobject-Gdk typelib-1_0-Gtk-3_0 typelib-1_0-Wnck-3_0 typelib-1_0-Rsvg-2_0 gdk-pixbuf-loader-rsvg"),
)


def install_hint():
    for tool, command in PACKAGES:
        if shutil.which(tool):
            return command
    return "Install PyGObject, GTK 3, libwnck 3 and librsvg with your package manager."


def problems():
    """What is missing, as plain sentences; an empty list when all is well."""
    if sys.version_info < (3, 11):
        return [f"Python 3.11 or newer is needed; this is {sys.version.split()[0]}."]
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import Gtk  # noqa: F401
    except (ImportError, ValueError) as exc:
        return [f"GTK 3 for Python is missing ({exc})."]
    from . import layers
    try:
        layers.render_svg_to_pixbuf('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 4 4"/>', 4, 4)
    except Exception as exc:
        return [f"SVG support (librsvg) is missing ({exc})."]
    return []


def tell(message):
    """Print it, and show it on screen too, for those who started Frabjous from the menu."""
    print(message, file=sys.stderr)
    if sys.stderr.isatty():
        return
    for cmd in (["notify-send", "-a", "Frabjous", "Frabjous", message], ["zenity", "--error", "--no-markup", f"--text={message}"],
                ["kdialog", "--error", message], ["xmessage", message]):
        if shutil.which(cmd[0]):
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return


def choose_x11():
    """The scene is an X11 window. On Wayland it runs through XWayland, which nearly every desktop includes."""
    if os.environ.get("DISPLAY"):
        os.environ["GDK_BACKEND"] = "x11"
        return None
    if os.environ.get("WAYLAND_DISPLAY"):
        return "Frabjous needs XWayland, which is not running in this Wayland session."
    return "Frabjous needs a graphical session (no DISPLAY found)."
