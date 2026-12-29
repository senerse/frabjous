"""OpenGL 3.2 Core (libGL.so.1) GPU engine: GLX surfaces and the sky/cloud/sun/candle/weather shaders."""

from __future__ import annotations

import ctypes
import math
from typing import Any

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, GLib  # noqa: E402

from . import cat as cat_scene
from . import festival as festival_scene
from . import herald as herald_scene
from . import holiday as holiday_theme
from . import rabbit as rabbit_scene  # noqa: E402
from .atmosphere import blend_atmosphere  # noqa: E402
from .layers import render_svg_to_pixbuf  # noqa: E402
from .shaders import (  # noqa: E402
    ATMOS_BG_FRAGMENT_SHADER,
    FLAG_FRAGMENT_SHADER,
    FLAG_VERTEX_SHADER,
    GL_FRAGMENT_SHADER,
    GL_VERTEX_SHADER,
    RABBIT_FRAGMENT_SHADER,
    HOLIDAY_FRAGMENT_SHADER,
    WEATHER_FG_FRAGMENT_SHADER,
)

# Fixed seed table for the fireflies drifting around the tower
_FIREFLY_SEEDS = (   # small ones, among the grass and mushrooms
    (0.235, 0.735, 0.020, 0.018, 0.45, 0.0, 5.5),
    (0.765, 0.725, 0.022, 0.016, 0.38, 1.3, 5.0),
    (0.305, 0.690, 0.018, 0.020, 0.52, 2.6, 4.5),
    (0.695, 0.700, 0.020, 0.018, 0.41, 4.1, 5.0),
    (0.275, 0.790, 0.024, 0.014, 0.33, 5.2, 5.5),
    (0.735, 0.785, 0.022, 0.016, 0.48, 3.4, 5.0),
    (0.365, 0.715, 0.016, 0.014, 0.36, 1.9, 4.0),
    (0.640, 0.710, 0.016, 0.014, 0.43, 4.7, 4.0),
)

# Seeds of the sky lanterns that drift and rise in the evening and at night:
# (is_rising, bx, by, base_h, ax, ay, speed, phase)
_LANTERN_SEEDS = (
    (False, 0.391, 0.458, 36.0, 0.010, 0.012, 0.42, 0.30),
    (False, 0.592, 0.494, 42.0, 0.011, 0.013, 0.36, 1.80),
    (False, 0.678, 0.434, 24.0, 0.008, 0.010, 0.48, 3.10),
    (False, 0.712, 0.451, 32.0, 0.009, 0.011, 0.39, 4.60),
    (True,  0.295, 0.560, 26.0, 0.014, 0.018, 0.016, 0.15),
    (True,  0.355, 0.575, 22.0, 0.012, 0.015, 0.013, 0.62),
    (True,  0.640, 0.570, 28.0, 0.013, 0.016, 0.015, 0.38),
    (True,  0.755, 0.550, 20.0, 0.011, 0.014, 0.012, 0.84),
)


class _XVisualInfo(ctypes.Structure):
    _fields_ = [
        ("visual", ctypes.c_void_p),
        ("visualid", ctypes.c_ulong),
        ("screen", ctypes.c_int),
        ("depth", ctypes.c_int),
        ("c_class", ctypes.c_int),
        ("red_mask", ctypes.c_ulong),
        ("green_mask", ctypes.c_ulong),
        ("blue_mask", ctypes.c_ulong),
        ("colormap_size", ctypes.c_int),
        ("bits_per_rgb", ctypes.c_int),
    ]


def lightning_strike(t_sec: float) -> tuple[int, float, float]:
    """(index, time since the flash, 0..1 distance): sound and picture share the same lightning."""
    t_sec %= 14400.0
    slot = math.floor(t_sec / 6.2)
    r1 = abs(math.sin(slot * 91.17 + 0.7) * 4375.85) % 1.0
    return slot, t_sec - slot * 6.2 - (0.8 + 3.6 * r1), abs(math.sin(slot * 53.23 + 2.4) * 6151.7) % 1.0


def _lightning_state(t_sec: float, enable: float) -> tuple[float, float]:
    """(brightness, seed): lightning at irregular intervals, in a different place each time."""
    if enable <= 0.01:
        return 0.0, 0.0
    slot, c, _far = lightning_strike(t_sec)
    r2 = abs(math.sin(slot * 37.71 + 1.9) * 9173.13) % 1.0
    if c < -0.05 or c > 1.4:
        return 0.0, slot % 97.0
    attack = min(1.0, max(0.0, (c + 0.03) / 0.03))
    strike = math.exp(-max(0.0, c) * 7.5) * (0.72 + 0.28 * math.sin(c * 95.0))
    again = 0.75 * math.exp(-((c - 0.24 - 0.16 * r2) / 0.05) ** 2)
    return max(0.0, min(1.0, (attack * strike + again) * enable)), slot % 97.0


def compute_lightning_flash(t_sec: float, enable: float) -> float:
    return _lightning_state(t_sec, enable)[0]


def _load_glx_funcs():
    gl = ctypes.CDLL("libGL.so.1")
    x11 = ctypes.CDLL("libX11.so.6")
    gdk = ctypes.CDLL("libgdk-3.so.0")

    c_vp = ctypes.c_void_p
    c_i = ctypes.c_int
    c_u = ctypes.c_uint
    c_ul = ctypes.c_ulong

    gdk.gdk_x11_get_default_xdisplay.restype = c_vp
    gdk.gdk_x11_get_default_screen.restype = c_i
    x11.XFree.argtypes = [c_vp]

    gl.glXChooseFBConfig.argtypes = [c_vp, c_i, ctypes.POINTER(c_i), ctypes.POINTER(c_i)]
    gl.glXChooseFBConfig.restype = ctypes.POINTER(c_vp)
    gl.glXGetVisualFromFBConfig.argtypes = [c_vp, c_vp]
    gl.glXGetVisualFromFBConfig.restype = ctypes.POINTER(_XVisualInfo)
    gl.glXMakeCurrent.argtypes = [c_vp, c_ul, c_vp]
    gl.glXMakeCurrent.restype = c_i
    gl.glXSwapBuffers.argtypes = [c_vp, c_ul]
    gl.glXDestroyContext.argtypes = [c_vp, c_vp]
    gl.glXCreatePbuffer.argtypes = [c_vp, c_vp, ctypes.POINTER(c_i)]
    gl.glXCreatePbuffer.restype = c_ul
    gl.glXDestroyPbuffer.argtypes = [c_vp, c_ul]
    gl.glXGetProcAddressARB.argtypes = [ctypes.c_char_p]
    gl.glXGetProcAddressARB.restype = c_vp

    ctx_fn_type = ctypes.CFUNCTYPE(c_vp, c_vp, c_vp, c_vp, c_i, ctypes.POINTER(c_i))
    ptr = gl.glXGetProcAddressARB(b"glXCreateContextAttribsARB")
    if not ptr:
        raise RuntimeError("glXCreateContextAttribsARB not found")
    create_ctx_arb = ctx_fn_type(ptr)

    swap_interval_fn = None
    si_ptr = gl.glXGetProcAddressARB(b"glXSwapIntervalEXT")
    if si_ptr:
        swap_interval_fn = ctypes.CFUNCTYPE(None, c_vp, c_ul, c_i)(si_ptr)

    return gl, x11, gdk, create_ctx_arb, swap_interval_fn


class GLXContextHelper:
    """Direct native X11 GLX OpenGL 3.2 Core context (no Cairo FBO overhead)."""

    GLX_RGBA_BIT = 0x0001
    GLX_WINDOW_BIT = 0x0001
    GLX_PBUFFER_BIT = 0x0004
    GLX_RENDER_TYPE = 0x8011
    GLX_DRAWABLE_TYPE = 0x8010
    GLX_X_RENDERABLE = 0x8012
    GLX_X_VISUAL_TYPE = 0x22
    GLX_TRUE_COLOR = 0x8002
    GLX_RED_SIZE = 8
    GLX_GREEN_SIZE = 9
    GLX_BLUE_SIZE = 10
    GLX_ALPHA_SIZE = 11
    GLX_DOUBLEBUFFER = 5
    GLX_PBUFFER_WIDTH = 0x8041
    GLX_PBUFFER_HEIGHT = 0x8040
    GLX_CONTEXT_MAJOR_VERSION_ARB = 0x2091
    GLX_CONTEXT_MINOR_VERSION_ARB = 0x2092
    GLX_CONTEXT_PROFILE_MASK_ARB = 0x9126
    GLX_CONTEXT_CORE_PROFILE_BIT_ARB = 0x00000001

    def __init__(self, drawable_bits=None):
        self.gl, self.x11, self.gdk, self._create_ctx_arb, self._swap_interval = _load_glx_funcs()
        self.dpy = self.gdk.gdk_x11_get_default_xdisplay()
        self.screen = self.gdk.gdk_x11_get_default_screen()
        if not self.dpy:
            raise RuntimeError("Could not get the X11 display")

        bits = drawable_bits if drawable_bits is not None else self.GLX_WINDOW_BIT
        if bits & self.GLX_WINDOW_BIT:
            attribs = (ctypes.c_int * 19)(
                self.GLX_X_RENDERABLE, 1,
                self.GLX_DRAWABLE_TYPE, bits,
                self.GLX_RENDER_TYPE, self.GLX_RGBA_BIT,
                self.GLX_X_VISUAL_TYPE, self.GLX_TRUE_COLOR,
                self.GLX_DOUBLEBUFFER, 1,
                self.GLX_RED_SIZE, 8,
                self.GLX_GREEN_SIZE, 8,
                self.GLX_BLUE_SIZE, 8,
                self.GLX_ALPHA_SIZE, 0,
                0,
            )
        else:
            attribs = (ctypes.c_int * 17)(
                self.GLX_X_RENDERABLE, 1,
                self.GLX_DRAWABLE_TYPE, bits,
                self.GLX_RENDER_TYPE, self.GLX_RGBA_BIT,
                self.GLX_X_VISUAL_TYPE, self.GLX_TRUE_COLOR,
                self.GLX_RED_SIZE, 8,
                self.GLX_GREEN_SIZE, 8,
                self.GLX_BLUE_SIZE, 8,
                self.GLX_ALPHA_SIZE, 8,
                0,
            )
        n_cfg = ctypes.c_int(0)
        cfgs = self.gl.glXChooseFBConfig(self.dpy, self.screen, attribs, ctypes.byref(n_cfg))
        if not cfgs or n_cfg.value <= 0:
            raise RuntimeError("No suitable GLX FBConfig found")
        self.fbc = cfgs[0]
        vi_ptr = self.gl.glXGetVisualFromFBConfig(self.dpy, self.fbc)
        self.visual_id = int(vi_ptr.contents.visualid) if vi_ptr else 0
        if vi_ptr:
            self.x11.XFree(vi_ptr)
        self.x11.XFree(cfgs)

        ctx_attribs = (ctypes.c_int * 7)(
            self.GLX_CONTEXT_MAJOR_VERSION_ARB, 3,
            self.GLX_CONTEXT_MINOR_VERSION_ARB, 2,
            self.GLX_CONTEXT_PROFILE_MASK_ARB, self.GLX_CONTEXT_CORE_PROFILE_BIT_ARB,
            0,
        )
        self.ctx = self._create_ctx_arb(self.dpy, self.fbc, None, 1, ctx_attribs)
        if not self.ctx:
            raise RuntimeError("Could not create an OpenGL 3.2 core GLX context")
        self.xid = 0
        self.pbuffer = 0

    def attach_window(self, xid: int, vsync: bool = False) -> None:
        self.xid = int(xid)
        ok = self.gl.glXMakeCurrent(self.dpy, self.xid, self.ctx)
        if not ok:
            raise RuntimeError("glXMakeCurrent (window) failed")
        if self._swap_interval is not None:
            try:
                self._swap_interval(self.dpy, self.xid, 1 if vsync else 0)
            except Exception:
                pass

    def create_pbuffer(self, width: int, height: int) -> None:
        pb_attribs = (ctypes.c_int * 5)(
            self.GLX_PBUFFER_WIDTH, width,
            self.GLX_PBUFFER_HEIGHT, height,
            0,
        )
        self.pbuffer = self.gl.glXCreatePbuffer(self.dpy, self.fbc, pb_attribs)
        if not self.pbuffer:
            raise RuntimeError("glXCreatePbuffer failed")
        if not self.gl.glXMakeCurrent(self.dpy, self.pbuffer, self.ctx):
            raise RuntimeError("glXMakeCurrent (pbuffer) failed")

    def make_current(self) -> bool:
        target = self.xid or self.pbuffer
        if not target or not self.ctx:
            return False
        return bool(self.gl.glXMakeCurrent(self.dpy, target, self.ctx))

    def swap_buffers(self) -> None:
        if self.xid:
            self.gl.glXSwapBuffers(self.dpy, self.xid)

    def destroy(self) -> None:
        try:
            if self.dpy and self.ctx:
                self.gl.glXMakeCurrent(self.dpy, 0, None)
                self.gl.glXDestroyContext(self.dpy, self.ctx)
        except Exception:
            pass
        try:
            if self.dpy and self.pbuffer:
                self.gl.glXDestroyPbuffer(self.dpy, self.pbuffer)
        except Exception:
            pass
        self.ctx = None
        self.pbuffer = 0
        self.xid = 0


class GLTowerRenderer:
    """Draws the 4K wallpaper, live atmosphere/day cycle/weather, pendulum and clock."""

    GL_COLOR_BUFFER_BIT = 0x00004000
    GL_TRIANGLE_STRIP = 0x0005
    GL_BLEND = 0x0BE2
    GL_ONE = 1
    GL_SRC_ALPHA = 0x0302
    GL_ONE_MINUS_SRC_ALPHA = 0x0303
    GL_TEXTURE_2D = 0x0DE1
    GL_TEXTURE0 = 0x84C0
    GL_TEXTURE1 = 0x84C1
    GL_TEXTURE2 = 0x84C2
    GL_TEXTURE_MAG_FILTER = 0x2800
    GL_TEXTURE_MIN_FILTER = 0x2801
    GL_TEXTURE_WRAP_S = 0x2802
    GL_TEXTURE_WRAP_T = 0x2803
    GL_LINEAR = 0x2601
    GL_LINEAR_MIPMAP_LINEAR = 0x2703
    GL_CLAMP_TO_EDGE = 0x812F
    GL_UNPACK_ROW_LENGTH = 0x0CF2
    GL_UNPACK_ALIGNMENT = 0x0CF5
    GL_PACK_ALIGNMENT = 0x0D05
    GL_RGBA = 0x1908
    GL_RGBA8 = 0x8058
    GL_UNSIGNED_BYTE = 0x1401
    GL_ARRAY_BUFFER = 0x8892
    GL_STATIC_DRAW = 0x88E4
    GL_DYNAMIC_DRAW = 0x88E8
    GL_FLOAT = 0x1406
    GL_TRIANGLES = 0x0004
    GL_FRAGMENT_SHADER = 0x8B30
    GL_VERTEX_SHADER = 0x8B31
    GL_COMPILE_STATUS = 0x8B81
    GL_LINK_STATUS = 0x8B82
    GL_RENDERER = 0x1F01
    GL_FRAMEBUFFER = 0x8D40
    GL_COLOR_ATTACHMENT0 = 0x8CE0
    GL_FRAMEBUFFER_COMPLETE = 0x8CD5

    def __init__(self):
        gl = ctypes.CDLL("libGL.so.1")
        self._bind_gl(gl)
        self.gl = gl
        self.program = 0
        self.atmos_program = 0
        self.weather_program = 0
        self.holiday_program = 0
        self.rabbit_program = 0
        self.flag_program = 0
        self.vao = 0
        self.vbo = 0
        self.ff_vao = 0
        self.ff_vbo = 0
        self.flag_vao = 0
        self.flag_vbo = 0
        self._flag_shown = None             # country and size of the flag in the texture
        self.textures = {}
        self._icon_textures: dict[str, int] = {}
        self.renderer_name = "Unknown"
        self._view_w = 1.0
        self._view_h = 1.0
        self._pivot = (0.5, 0.5)
        self._crop_rect = (0.0, 0.0, 1.0, 1.0)
        self.scene_px = self._px = 1.0
        self._has_sky_mask = False
        self._has_rig = False
        self._scroll_length = 1.0
        self._cloud_phase = 0.0
        self._last_cloud_t = None
        self._shown_atmos = None
        self._last_t = None
        self._snow_cover = 0.0
        self._wetness = 0.0
        self._cat_shelter = cat_scene.Shelter()

        raw_name = gl.glGetString(self.GL_RENDERER)
        if raw_name:
            self.renderer_name = raw_name.decode("utf-8", errors="replace")

        self.program, self.u = self._build_program(GL_VERTEX_SHADER, GL_FRAGMENT_SHADER, (
            "uViewSize", "uPivot", "uCosA", "uSinA", "uRotate", "uCropRect",
            "uTex", "uMask", "uUseMask", "uAlpha", "uTint", "uEdge",
        ))
        self.atmos_program, self.ua = self._build_program(GL_VERTEX_SHADER, ATMOS_BG_FRAGMENT_SHADER, (
            "uViewSize", "uPivot", "uCosA", "uSinA", "uRotate", "uCropRect",
            "uTex", "uSkyMask", "uTime", "uAspect",
            "uSkyTop", "uSkyMid", "uSkyHorizon", "uSkyReplace",
            "uFgTint", "uFgBright",
            "uSunPos", "uSunIntensity", "uSunColor", "uGodrayStrength",
            "uStarStrength", "uMoonKeep", "uMoonHaze", "uCandleStrength",
            "uCloudDensity", "uCloudDark", "uCloudPhase", "uCloudBrightRgb", "uCloudDarkRgb",
            "uMoonPhase", "uMoonIllum", "uMoonHemi", "uRainAmount",
            "uLightningFlash", "uLightningSeed", "uSkyPlate", "uDayTex", "uWetness", "uSnowCover", "uWind", "uCold",
            "uDaylight", "uSunny", "uStorm", "uChime", "uChimeAge", "uCrisp", "uRustle", "uLids", "uGaze", "uGazeW", "uRig", "uRigDay", "uPose[0]", "uPose[1]", "uArm[0]", "uArm[1]", "uJoint[0]", "uJoint[1]",
        ))
        self.weather_program, self.uw = self._build_program(GL_VERTEX_SHADER, WEATHER_FG_FRAGMENT_SHADER, (
            "uViewSize", "uPivot", "uCosA", "uSinA", "uRotate", "uCropRect",
            "uTime", "uAspect",
            "uRainAmount", "uSnowAmount", "uFogAmount", "uLightningFlash", "uFogColor",
            "uSkyMask", "uFogMask", "uWind", "uCold", "uSunny", "uDaylight",
        ))
        self.holiday_program, self.uh = self._build_program(GL_VERTEX_SHADER, HOLIDAY_FRAGMENT_SHADER, (
            "uViewSize", "uPivot", "uCosA", "uSinA", "uRotate", "uCropRect", "uTex", "uSkyMask", "uTime", "uAspect", "uGlow", "uAlpha",
        ))
        self.flag_program, self.uf = self._build_program(FLAG_VERTEX_SHADER, FLAG_FRAGMENT_SHADER, (
            "uViewSize", "uOrigin", "uHeight", "uPhase", "uGust", "uLength", "uTex", "uTint", "uLight", "uDaylight",
        ))
        self.rabbit_program, self.ur = self._build_program(GL_VERTEX_SHADER, RABBIT_FRAGMENT_SHADER, (
            "uViewSize", "uPivot", "uCosA", "uSinA", "uRotate", "uCropRect", "uMask", "uUseMask", "uTime",
            "uBox", "uPix", "uYaw", "uLean", "uStride", "uRunAmt", "uHop", "uSquash", "uEarBack", "uHandR", "uHandL",
            "uWatch", "uClipY", "uAlpha", "uBlink", "uKeyDir", "uKeyCol", "uSkyCol", "uRimCol", "uHaze", "uEyeGlow", "uBound", "uHead", "uSnowCover", "uWetness",
        ))

        self.vao = self._gen_one(gl.glGenVertexArrays)
        self.vbo = self._gen_one(gl.glGenBuffers)
        self.ff_vao = self._gen_one(gl.glGenVertexArrays)
        self.ff_vbo = self._gen_one(gl.glGenBuffers)

        gl.glBindVertexArray(self.ff_vao)
        gl.glBindBuffer(self.GL_ARRAY_BUFFER, self.ff_vbo)
        gl.glBufferData(self.GL_ARRAY_BUFFER, 16 * ctypes.sizeof(ctypes.c_float), None, self.GL_DYNAMIC_DRAW)
        stride = 4 * ctypes.sizeof(ctypes.c_float)
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 2, self.GL_FLOAT, 0, stride, None)
        gl.glEnableVertexAttribArray(1)
        gl.glVertexAttribPointer(1, 2, self.GL_FLOAT, 0, stride, ctypes.c_void_p(2 * ctypes.sizeof(ctypes.c_float)))
        gl.glBindVertexArray(0)

        # The cloth of the flag: a fine net of triangles, with a little more than the flag itself for soft edges
        self.flag_vao = self._gen_one(gl.glGenVertexArrays)
        self.flag_vbo = self._gen_one(gl.glGenBuffers)
        cols, rows = 60, 12
        net = [(i / cols * 1.02, j / rows * 1.06 - 0.03) for a in range(cols) for b in range(rows)
               for i, j in ((a, b), (a + 1, b), (a, b + 1), (a + 1, b), (a + 1, b + 1), (a, b + 1))]
        self._flag_vertices = len(net)
        data = (ctypes.c_float * (2 * len(net)))(*(v for point in net for v in point))
        gl.glBindVertexArray(self.flag_vao)
        gl.glBindBuffer(self.GL_ARRAY_BUFFER, self.flag_vbo)
        gl.glBufferData(self.GL_ARRAY_BUFFER, ctypes.sizeof(data), data, self.GL_STATIC_DRAW)
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 2, self.GL_FLOAT, 0, 2 * ctypes.sizeof(ctypes.c_float), None)
        gl.glBindVertexArray(0)

        names = (
            "bg", "sky_mask", "sky_plate", "scene_day", "guard_rig", "guard_rig_day", "holiday", "holiday_glow", "herald", "scroll", "balcony", "cat", "festival", "festival_glow", *(f"snow_hatter_{i}" for i in range(rabbit_scene.HATTER_STAGES)), "door_frame", "door_leaf", "rope", "bracket", "second", "mask", "pendulum", "glass", "hands",
            "plaque", "lantern", "firefly", "calib", "icon_hover", "icon_selected", "icon_band", "icon_band_edge", "sheet", "wall", "fog_mask", "flag",
        )
        tex_arr = (ctypes.c_uint * len(names))()
        gl.glGenTextures(len(names), tex_arr)
        for name, tid in zip(names, tex_arr):
            self.textures[name] = tid
        # The dark that the side walls fade into on very wide screens
        shade = bytearray()
        for i in range(64):
            s = 1.0 - i / 63.0
            shade += bytes((4, 5, 10, int(round(255.0 * s * s * (3.0 - 2.0 * s)))))
        self.upload_pixbuf("wall", GdkPixbuf.Pixbuf.new_from_bytes(
            GLib.Bytes.new(bytes(shade)), GdkPixbuf.Colorspace.RGB, True, 8, 64, 1, 256))

    @staticmethod
    def _gen_one(fn):
        arr = (ctypes.c_uint * 1)()
        fn(1, arr)
        return arr[0]

    @staticmethod
    def _bind_gl(gl):
        c_u = ctypes.c_uint
        c_i = ctypes.c_int
        c_f = ctypes.c_float
        c_vp = ctypes.c_void_p
        gl.glViewport.argtypes = [c_i, c_i, c_i, c_i]
        gl.glClearColor.argtypes = [c_f, c_f, c_f, c_f]
        gl.glClear.argtypes = [c_u]
        gl.glEnable.argtypes = [c_u]
        gl.glBlendFunc.argtypes = [c_u, c_u]
        gl.glGetString.argtypes = [c_u]
        gl.glGetString.restype = ctypes.c_char_p
        gl.glCreateShader.argtypes = [c_u]
        gl.glCreateShader.restype = c_u
        gl.glShaderSource.argtypes = [c_u, c_i, ctypes.POINTER(ctypes.c_char_p), ctypes.POINTER(c_i)]
        gl.glCompileShader.argtypes = [c_u]
        gl.glGetShaderiv.argtypes = [c_u, c_u, ctypes.POINTER(c_i)]
        gl.glGetShaderInfoLog.argtypes = [c_u, c_i, ctypes.POINTER(c_i), ctypes.c_char_p]
        gl.glDeleteShader.argtypes = [c_u]
        gl.glCreateProgram.restype = c_u
        gl.glAttachShader.argtypes = [c_u, c_u]
        gl.glBindAttribLocation.argtypes = [c_u, c_u, ctypes.c_char_p]
        gl.glLinkProgram.argtypes = [c_u]
        gl.glGetProgramiv.argtypes = [c_u, c_u, ctypes.POINTER(c_i)]
        gl.glGetProgramInfoLog.argtypes = [c_u, c_i, ctypes.POINTER(c_i), ctypes.c_char_p]
        gl.glDeleteProgram.argtypes = [c_u]
        gl.glUseProgram.argtypes = [c_u]
        gl.glGetUniformLocation.argtypes = [c_u, ctypes.c_char_p]
        gl.glGetUniformLocation.restype = c_i
        gl.glUniform1i.argtypes = [c_i, c_i]
        gl.glUniform1f.argtypes = [c_i, c_f]
        gl.glUniform2f.argtypes = [c_i, c_f, c_f]
        gl.glUniform3f.argtypes = [c_i, c_f, c_f, c_f]
        gl.glUniform4f.argtypes = [c_i, c_f, c_f, c_f, c_f]
        gl.glGenVertexArrays.argtypes = [c_i, ctypes.POINTER(c_u)]
        gl.glBindVertexArray.argtypes = [c_u]
        gl.glDeleteVertexArrays.argtypes = [c_i, ctypes.POINTER(c_u)]
        gl.glGenBuffers.argtypes = [c_i, ctypes.POINTER(c_u)]
        gl.glBindBuffer.argtypes = [c_u, c_u]
        gl.glBufferData.argtypes = [c_u, ctypes.c_ssize_t, c_vp, c_u]
        gl.glBufferSubData.argtypes = [c_u, ctypes.c_ssize_t, ctypes.c_ssize_t, c_vp]
        gl.glDeleteBuffers.argtypes = [c_i, ctypes.POINTER(c_u)]
        gl.glEnableVertexAttribArray.argtypes = [c_u]
        gl.glVertexAttribPointer.argtypes = [c_u, c_i, c_u, ctypes.c_ubyte, c_i, c_vp]
        gl.glGenTextures.argtypes = [c_i, ctypes.POINTER(c_u)]
        gl.glBindTexture.argtypes = [c_u, c_u]
        gl.glDeleteTextures.argtypes = [c_i, ctypes.POINTER(c_u)]
        gl.glActiveTexture.argtypes = [c_u]
        gl.glTexParameteri.argtypes = [c_u, c_u, c_i]
        gl.glPixelStorei.argtypes = [c_u, c_i]
        gl.glTexImage2D.argtypes = [c_u, c_i, c_i, c_i, c_i, c_i, c_u, c_u, c_vp]
        gl.glGenerateMipmap.argtypes = [c_u]
        gl.glDrawArrays.argtypes = [c_u, c_i, c_i]
        gl.glGenFramebuffers.argtypes = [c_i, ctypes.POINTER(c_u)]
        gl.glBindFramebuffer.argtypes = [c_u, c_u]
        gl.glFramebufferTexture2D.argtypes = [c_u, c_u, c_u, c_u, c_i]
        gl.glCheckFramebufferStatus.argtypes = [c_u]
        gl.glCheckFramebufferStatus.restype = c_u
        gl.glDeleteFramebuffers.argtypes = [c_i, ctypes.POINTER(c_u)]
        gl.glReadPixels.argtypes = [c_i, c_i, c_i, c_i, c_u, c_u, c_vp]

    def _compile_shader(self, shader_type, src_bytes):
        gl = self.gl
        sh = gl.glCreateShader(shader_type)
        c_str = ctypes.c_char_p(src_bytes)
        c_len = ctypes.c_int(len(src_bytes))
        gl.glShaderSource(sh, 1, ctypes.byref(c_str), ctypes.byref(c_len))
        gl.glCompileShader(sh)
        status = ctypes.c_int(0)
        gl.glGetShaderiv(sh, self.GL_COMPILE_STATUS, ctypes.byref(status))
        if not status.value:
            buf = ctypes.create_string_buffer(2048)
            gl.glGetShaderInfoLog(sh, 2048, None, buf)
            gl.glDeleteShader(sh)
            raise RuntimeError(f"GL shader compile error: {buf.value.decode('utf-8', 'replace')}")
        return sh

    def _build_program(self, vs_src, fs_src, uniform_names):
        gl = self.gl
        vs = self._compile_shader(self.GL_VERTEX_SHADER, vs_src)
        try:
            fs = self._compile_shader(self.GL_FRAGMENT_SHADER, fs_src)
        except Exception:
            gl.glDeleteShader(vs)
            raise
        prog = gl.glCreateProgram()
        gl.glAttachShader(prog, vs)
        gl.glAttachShader(prog, fs)
        gl.glBindAttribLocation(prog, 0, b"aPos")
        gl.glBindAttribLocation(prog, 1, b"aUv")
        gl.glLinkProgram(prog)
        gl.glDeleteShader(vs)
        gl.glDeleteShader(fs)

        status = ctypes.c_int(0)
        gl.glGetProgramiv(prog, self.GL_LINK_STATUS, ctypes.byref(status))
        if not status.value:
            buf = ctypes.create_string_buffer(2048)
            gl.glGetProgramInfoLog(prog, 2048, None, buf)
            gl.glDeleteProgram(prog)
            raise RuntimeError(f"GL program link error: {buf.value.decode('utf-8', 'replace')}")

        uniforms = {
            name: gl.glGetUniformLocation(prog, name.encode("ascii"))
            for name in uniform_names
        }
        return prog, uniforms

    @staticmethod
    def build_geometry_vertices(out_w, out_h, layout, crop_rect=(0.0, 0.0, 1.0, 1.0)):
        ch = layout["chamber"]
        d = layout["dial"]
        pl = layout["plaque"]

        def quad(x, y, w, h):
            return (
                x, y, 0.0, 0.0,
                x + w, y, 1.0, 0.0,
                x, y + h, 0.0, 1.0,
                x + w, y + h, 1.0, 1.0,
            )

        cx, cy, cw, chh = crop_rect
        w, h = float(out_w), float(out_h)
        return (
            (0.0, 0.0, cx, cy, w, 0.0, cx + cw, cy, 0.0, h, cx, cy + chh, w, h, cx + cw, cy + chh)
            + quad(float(ch["pend_x"]), float(ch["pend_y"]), float(ch["pend_w"]), float(ch["pend_h"]))
            + quad(0.0, 0.0, float(out_w), float(out_h))
            + quad(float(d["x"]), float(d["y"]), float(d["w"]), float(d["h"]))
            + quad(float(pl["x"]), float(pl["y"]), float(pl["w"]), float(pl["h"]))
        )

    def finish(self):
        """Wait until the graphics card has drawn everything asked of it."""
        self.gl.glFinish()

    def set_geometry(self, out_w, out_h, layout, crop_rect=(0.0, 0.0, 1.0, 1.0)):
        """Upload the viewport rectangles to the VBO and store the crop uv map."""
        self._view_w = float(out_w)
        self._view_h = float(out_h)
        self._crop_rect = tuple(float(v) for v in crop_rect)
        ch = layout["chamber"]
        self._pivot = (float(ch["pivot_x"]), float(ch["pivot_y"]))
        self._dial = layout["dial"]
        self.scene_px = self._px = self._view_h / (1440.0 * self._crop_rect[3])      # viewport pixels per scene pixel

        verts = self.build_geometry_vertices(out_w, out_h, layout, self._crop_rect)
        gl = self.gl
        arr = (ctypes.c_float * len(verts))(*verts)
        gl.glBindVertexArray(self.vao)
        gl.glBindBuffer(self.GL_ARRAY_BUFFER, self.vbo)
        gl.glBufferData(self.GL_ARRAY_BUFFER, ctypes.sizeof(arr), arr, self.GL_STATIC_DRAW)
        stride = 4 * ctypes.sizeof(ctypes.c_float)
        gl.glEnableVertexAttribArray(0)
        gl.glVertexAttribPointer(0, 2, self.GL_FLOAT, 0, stride, None)
        gl.glEnableVertexAttribArray(1)
        gl.glVertexAttribPointer(1, 2, self.GL_FLOAT, 0, stride, ctypes.c_void_p(2 * ctypes.sizeof(ctypes.c_float)))
        gl.glBindVertexArray(0)

    def _upload_texture_id(self, tid: int, pixbuf, mipmap: bool = False):
        if not pixbuf.get_has_alpha():
            pixbuf = pixbuf.add_alpha(False, 0, 0, 0)

        w = pixbuf.get_width()
        h = pixbuf.get_height()
        rs = pixbuf.get_rowstride()
        pixels = pixbuf.get_pixels()

        gl = self.gl
        gl.glActiveTexture(self.GL_TEXTURE0)
        gl.glBindTexture(self.GL_TEXTURE_2D, tid)
        gl.glTexParameteri(self.GL_TEXTURE_2D, self.GL_TEXTURE_WRAP_S, self.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(self.GL_TEXTURE_2D, self.GL_TEXTURE_WRAP_T, self.GL_CLAMP_TO_EDGE)
        gl.glTexParameteri(self.GL_TEXTURE_2D, self.GL_TEXTURE_MAG_FILTER, self.GL_LINEAR)
        gl.glTexParameteri(
            self.GL_TEXTURE_2D,
            self.GL_TEXTURE_MIN_FILTER,
            self.GL_LINEAR_MIPMAP_LINEAR if mipmap else self.GL_LINEAR,
        )
        gl.glPixelStorei(self.GL_UNPACK_ALIGNMENT, 4)
        gl.glPixelStorei(self.GL_UNPACK_ROW_LENGTH, rs // 4)
        gl.glTexImage2D(self.GL_TEXTURE_2D, 0, self.GL_RGBA8, w, h, 0, self.GL_RGBA, self.GL_UNSIGNED_BYTE, pixels)
        gl.glPixelStorei(self.GL_UNPACK_ROW_LENGTH, 0)
        if mipmap:
            gl.glGenerateMipmap(self.GL_TEXTURE_2D)

    def upload_pixbuf(self, name, pixbuf, mipmap=False):
        if pixbuf is None:
            return
        if name == "sky_mask":
            self._has_sky_mask = True
        if name == "guard_rig":
            self._has_rig = True
        if name == "scroll":                     # longer for a long text of the user's own
            self._scroll_length = pixbuf.get_height() / pixbuf.get_width() * 408.0 / 324.0
        self._upload_texture_id(self.textures[name], pixbuf, mipmap=mipmap)

    def sync_icon_textures(self, pixbuf_map: dict[str, GdkPixbuf.Pixbuf]):
        """Sync the RGBA textures of the desktop icons with OpenGL textures."""
        gl = self.gl
        stale = [k for k in self._icon_textures if k not in pixbuf_map]
        if stale:
            tids = [self._icon_textures.pop(k) for k in stale]
            arr = (ctypes.c_uint * len(tids))(*tids)
            gl.glDeleteTextures(len(tids), arr)

        for key, pb in pixbuf_map.items():
            if pb is None:
                continue
            tid = self._icon_textures.get(key)
            if tid is None:
                tid = self._gen_one(gl.glGenTextures)
                self._icon_textures[key] = tid
            self._upload_texture_id(tid, pb, mipmap=False)

    def _advance_atmosphere(self, atmos, t_sec):
        """Smooths weather changes; snow and wetness build up and melt over time."""
        if not atmos:
            return {}
        dt = -1.0 if self._last_t is None else t_sec - self._last_t
        self._last_t = t_sec
        shown = self._shown_atmos = blend_atmosphere(self._shown_atmos, atmos, dt)
        snow, wet = float(atmos.get("snow_amount", 0.0)), float(atmos.get("wetness", 0.0))
        if dt < 0.0 or dt > 5.0:
            self._snow_cover, self._wetness = min(1.0, snow * 1.1), wet
        else:
            def step(cur, goal, rise, fall):
                return min(goal, cur + dt / rise) if goal > cur else max(goal, cur - dt / fall)
            self._snow_cover = step(self._snow_cover, min(1.0, snow * 1.1), 75.0, 120.0)
            self._wetness = step(self._wetness, wet, 10.0, 90.0)
        return shown

    def render(
        self,
        vp_w: int,
        vp_h: int,
        angle_rad: float,
        t_sec: float,
        show_fireflies: bool = True,
        show_calib: bool = False,
        atmos: dict[str, Any] | None = None,
        animate_atmosphere: bool = True,
        icon_quads: list[tuple[str, float, float, float, float, str]] | None = None,
        rabbit: tuple[float, int] | None = None,
        show_rabbit: bool = True,
        second_deg: float | None = None,
        holiday: holiday_theme.Festival | None = None,
        fireworks: float | None = None,
        herald: bool = False,
        sheet: tuple | None = None,
    ):
        gl = self.gl
        # Keep float precision in the shader intact over long running times
        t_sec = t_sec % 14400.0
        at = self._advance_atmosphere(atmos, t_sec)
        eff_t = t_sec if animate_atmosphere else 0.0
        flash, flash_seed = (
            _lightning_state(eff_t, float(at.get("lightning_enable", 0.0))) if animate_atmosphere else (0.0, 0.0)
        )
        chime, chime_age = rabbit_scene.chime_pulse(*rabbit) if rabbit else (0.0, 9.0)
        act = rabbit_scene.scene_state(*rabbit) if rabbit and show_rabbit and not herald else None
        trumpeter = herald_scene.pose(rabbit[0]) if rabbit and show_rabbit and herald else None

        gl.glViewport(0, 0, vp_w, vp_h)
        gl.glClearColor(0.0, 0.0, 0.0, 1.0)
        gl.glClear(self.GL_COLOR_BUFFER_BIT)
        gl.glEnable(self.GL_BLEND)
        gl.glBlendFunc(self.GL_ONE, self.GL_ONE_MINUS_SRC_ALPHA)

        cx, cy, cw, ch_r = self._crop_rect
        aspect = 16.0 / 9.0

        # 1. Atmospheric background pass (sky gradient, moon, stars, clouds, sun/godrays, candle flames)
        if self._has_sky_mask and at:
            gl.glUseProgram(self.atmos_program)
            ua = self.ua
            gl.glBindVertexArray(self.vao)
            gl.glUniform2f(ua["uViewSize"], self._view_w, self._view_h)
            gl.glUniform2f(ua["uPivot"], self._pivot[0], self._pivot[1])
            gl.glUniform1f(ua["uCosA"], 1.0)
            gl.glUniform1f(ua["uSinA"], 0.0)
            gl.glUniform1i(ua["uRotate"], 0)
            gl.glUniform4f(ua["uCropRect"], cx, cy, cw, ch_r)
            gl.glUniform1i(ua["uTex"], 0)
            gl.glUniform1i(ua["uSkyMask"], 1)
            gl.glUniform1f(ua["uTime"], float(eff_t))
            gl.glUniform1f(ua["uAspect"], aspect)

            gl.glUniform3f(ua["uSkyTop"], *at.get("sky_top_rgb", (0.05, 0.06, 0.20)))
            gl.glUniform3f(ua["uSkyMid"], *at.get("sky_mid_rgb", (0.12, 0.12, 0.34)))
            gl.glUniform3f(ua["uSkyHorizon"], *at.get("sky_horiz_rgb", (0.20, 0.18, 0.42)))
            gl.glUniform1f(ua["uSkyReplace"], float(at.get("sky_replace", 0.04)))
            fg_t = at.get("fg_tint_rgb", (1.0, 1.0, 1.0))
            gl.glUniform3f(ua["uFgTint"], *fg_t)
            fg_b = float(at.get("fg_bright", 1.0))
            gl.glUniform1f(ua["uFgBright"], fg_b)

            gl.glUniform2f(ua["uSunPos"], *at.get("sun_pos", (0.5, 0.2)))
            gl.glUniform1f(ua["uSunIntensity"], float(at.get("sun_intensity", 0.0)))
            gl.glUniform3f(ua["uSunColor"], *at.get("sun_color_rgb", (1.0, 0.85, 0.6)))
            gl.glUniform1f(ua["uGodrayStrength"], float(at.get("godray_strength", 0.0)))
            gl.glUniform1f(ua["uStarStrength"], float(at.get("star_strength", 0.8)))
            gl.glUniform1f(ua["uMoonKeep"], float(at.get("moon_keep", 1.0)))
            gl.glUniform1f(ua["uMoonHaze"], float(at.get("moon_haze", 0.0)))
            gl.glUniform1f(ua["uCandleStrength"], float(at.get("candle_strength", 1.0)))
            gl.glUniform1f(ua["uCloudDensity"], float(at.get("cloud_density", 0.3)))
            gl.glUniform1f(ua["uCloudDark"], float(at.get("cloud_dark", 0.0)))
            cloud_spd = float(at.get("cloud_speed", 0.010))
            if not animate_atmosphere:
                cloud_phase = self._cloud_phase
            elif self._last_cloud_t is None or eff_t < self._last_cloud_t or (eff_t - self._last_cloud_t) > 1.0:
                cloud_phase = float(eff_t) * cloud_spd
                self._cloud_phase = cloud_phase
                self._last_cloud_t = float(eff_t)
            else:
                dt_c = float(eff_t) - self._last_cloud_t
                self._cloud_phase += dt_c * cloud_spd
                self._last_cloud_t = float(eff_t)
                cloud_phase = self._cloud_phase
            gl.glUniform1f(ua["uCloudPhase"], float(cloud_phase))
            gl.glUniform3f(ua["uCloudBrightRgb"], *at.get("cloud_bright_rgb", (0.5, 0.55, 0.7)))
            gl.glUniform3f(ua["uCloudDarkRgb"], *at.get("cloud_dark_rgb", (0.1, 0.12, 0.22)))
            gl.glUniform1f(ua["uMoonPhase"], float(at.get("moon_phase", 0.15)))
            gl.glUniform1f(ua["uMoonIllum"], float(at.get("moon_illum", 0.25)))
            gl.glUniform1f(ua["uMoonHemi"], float(at.get("moon_hemisphere", 1.0)))
            gl.glUniform1f(ua["uRainAmount"], float(at.get("rain_amount", 0.0)))
            gl.glUniform1f(ua["uLightningFlash"], flash)
            gl.glUniform1f(ua["uLightningSeed"], flash_seed)
            gl.glUniform1f(ua["uWetness"], self._wetness)
            gl.glUniform1f(ua["uSnowCover"], self._snow_cover)
            live = 1.0 if animate_atmosphere else 0.0
            gl.glUniform1f(ua["uWind"], float(at.get("wind", 0.15)) * live)
            gl.glUniform1f(ua["uCold"], float(at.get("cold", 0.0)) * live)
            gl.glUniform1f(ua["uDaylight"], float(at.get("daylight", 0.0)))
            gl.glUniform1f(ua["uSunny"], float(at.get("sunny", 0.0)) * live)
            gl.glUniform1f(ua["uStorm"], float(at.get("lightning_enable", 0.0)) * live)
            gl.glUniform1f(ua["uChime"], chime)
            gl.glUniform1f(ua["uCrisp"], 1.0 if self._px > 1.1 else 0.0)
            gl.glUniform1f(ua["uChimeAge"], min(chime_age, 9.0))
            bush = rabbit_scene.BUSH
            gaze_l, gaze_r, gaze_w = (
                rabbit_scene.guard_gaze(*rabbit) if act
                else rabbit_scene.gaze_at(*herald_scene.gaze_target(rabbit[0])) if trumpeter
                else ((0.0, 0.0), (0.0, 0.0), 0.0)
            )
            # The guards straighten up while the rabbit is on stage
            lids = []
            for side in (0, 1):
                *pose, weight = rabbit_scene.guard_idle(eff_t, side)
                torso, head, jaw, lid = (v * (1.0 - gaze_w) for v in pose)
                weight *= min(1.0, 5.0 * (1.0 - gaze_w))
                lids.append(max(rabbit_scene.guard_blink(eff_t, side), lid))
                moving = self._has_rig and weight > 0.001
                gl.glUniform4f(ua[f"uPose[{side}]"], math.radians(torso), math.radians(head), jaw, weight if moving else 0.0)
                if moving:
                    ex, ey, upper, fore = rabbit_scene.guard_arm(torso)
                    gl.glUniform4f(ua[f"uArm[{side}]"], ex, ey, math.radians(upper), math.radians(fore))
                    gl.glUniform4f(ua[f"uJoint[{side}]"], *rabbit_scene.guard_joint(rabbit_scene.GUARD_NECK, torso),
                                   *rabbit_scene.guard_joint(rabbit_scene.GUARD_SHOULDER, torso))
            gl.glUniform2f(ua["uLids"], *lids)
            for unit, name, tex in ((4, "uRig", "guard_rig"), (5, "uRigDay", "guard_rig_day")):
                gl.glUniform1i(ua[name], unit)
                gl.glActiveTexture(self.GL_TEXTURE0 + unit)
                gl.glBindTexture(self.GL_TEXTURE_2D, self.textures[tex])
            gl.glUniform4f(ua["uGaze"], *gaze_l, *gaze_r)
            gl.glUniform1f(ua["uGazeW"], gaze_w)
            gl.glUniform3f(ua["uRustle"], bush[0] / 2560.0, (bush[1] - 14.0) / 1440.0, act["rustle"] if act else 0.0)

            gl.glUniform1i(ua["uDayTex"], 3)
            gl.glActiveTexture(self.GL_TEXTURE0 + 3)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["scene_day"])
            gl.glUniform1i(ua["uSkyPlate"], 2)
            gl.glActiveTexture(self.GL_TEXTURE2)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["sky_plate"])
            gl.glActiveTexture(self.GL_TEXTURE1)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["sky_mask"])
            gl.glActiveTexture(self.GL_TEXTURE0)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["bg"])
            gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)

        # Standard sprite program for tower parts
        gl.glUseProgram(self.program)
        u = self.u
        gl.glBindVertexArray(self.vao)
        gl.glUniform2f(u["uViewSize"], self._view_w, self._view_h)
        gl.glUniform2f(u["uPivot"], self._pivot[0], self._pivot[1])
        gl.glUniform4f(u["uCropRect"], cx, cy, cw, ch_r)
        gl.glUniform1i(u["uTex"], 0)
        gl.glUniform1i(u["uMask"], 1)
        gl.glUniform1f(u["uAlpha"], 1.0)
        gl.glUniform3f(u["uTint"], 1.0, 1.0, 1.0)
        gl.glUniform4f(u["uEdge"], -9.0, -9.0, 9.0, 9.0)

        gl.glActiveTexture(self.GL_TEXTURE1)
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["mask"])
        gl.glActiveTexture(self.GL_TEXTURE0)

        if not (self._has_sky_mask and at):
            gl.glUniform1i(u["uRotate"], 0)
            gl.glUniform1i(u["uUseMask"], 0)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["bg"])
            gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)

        # Subtle warm/cool tint on tower dial hands/pendulum to blend with day/night
        fg_t = at.get("fg_tint_rgb", (1.0, 1.0, 1.0)) if at else (1.0, 1.0, 1.0)
        fg_b = float(at.get("fg_bright", 1.0)) if at else 1.0
        sprite_tint = (
            min(1.08, 0.45 + 0.55 * fg_t[0] * fg_b),
            min(1.08, 0.45 + 0.55 * fg_t[1] * fg_b),
            min(1.08, 0.45 + 0.55 * fg_t[2] * fg_b),
        )
        gl.glUniform3f(u["uTint"], *sprite_tint)

        # 1b. New Year: midnight fireworks, decorations and light strings
        decorated = bool(holiday and holiday.theme == "newyear")
        if decorated or fireworks is not None:
            self._draw_holiday(decorated, fireworks, at, eff_t)
        self._draw_festival(festival_scene.stage(holiday, eff_t, float(at.get("candle_strength", 1.0)) if at else 1.0), at, sprite_tint)
        self._draw_flag(festival_scene.flag_country(holiday), at, eff_t, sprite_tint)
        gl.glUseProgram(self.program)
        gl.glBindVertexArray(self.vao)

        # 2. Pendulum clipped inside gothic arch
        gl.glUniform1i(u["uRotate"], 1)
        gl.glUniform1i(u["uUseMask"], 1)
        gl.glUniform1f(u["uCosA"], math.cos(angle_rad))
        gl.glUniform1f(u["uSinA"], math.sin(angle_rad))
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["pendulum"])
        gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 4, 4)

        # 2b. Bell rope fixed to the tower; the White Rabbit pulls it on the hour
        self._draw_rope(act, t_sec)
        if act and act["rabbit"] and act["rabbit"]["chamber"]:
            self._draw_rabbit(act["rabbit"], at, t_sec)
            gl.glUseProgram(self.program)
        self._draw_rope_bracket()
        gl.glBindVertexArray(self.vao)

        # 3. Chamber glass sheen
        gl.glUniform1i(u["uRotate"], 0)
        gl.glUniform1i(u["uUseMask"], 0)
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["glass"])
        gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 8, 4)

        # 4. Clock hands
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["hands"])
        gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 12, 4)
        if second_deg is not None:
            d, ang = self._dial, math.radians(second_deg)
            gl.glUniform2f(u["uPivot"], float(d["cx"]), float(d["cy"]))
            gl.glUniform1i(u["uRotate"], 1)
            gl.glUniform1f(u["uCosA"], math.cos(ang))
            gl.glUniform1f(u["uSinA"], math.sin(ang))
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["second"])
            self._draw_quad(float(d["x"]), float(d["y"]), float(d["w"]), float(d["h"]))
            gl.glUniform1i(u["uRotate"], 0)
            gl.glBindVertexArray(self.vao)

        # 5. Date plaque
        gl.glUniform3f(u["uTint"], 1.0, 1.0, 1.0)
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["plaque"])
        gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 16, 4)

        # 5a. Door, gold dust and the rabbit running outside
        if act:
            self._draw_outdoor_act(act, at, t_sec, sprite_tint)

        # 5a2. The Snow Hatter that appears on the path as snow builds up
        self._draw_snow_hatter(sprite_tint)

        # 5b. Animated floating sky lanterns behind foreground silhouettes (evening & night)
        lantern_strength = float(at.get("lantern_strength", 0.0)) if at else 0.0
        if lantern_strength > 0.01:
            gl.glBindVertexArray(self.ff_vao)
            gl.glBindBuffer(self.GL_ARRAY_BUFFER, self.ff_vbo)
            if self._has_sky_mask:
                gl.glActiveTexture(self.GL_TEXTURE1)
                gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["sky_mask"])
                gl.glUniform1i(u["uUseMask"], 2)
            else:
                gl.glUniform1i(u["uUseMask"], 0)
            gl.glActiveTexture(self.GL_TEXTURE0)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["lantern"])
            scale_l = 2.0 * self._px
            lt = eff_t
            for is_rising, bx, by, base_h, ax, ay, spd, ph in _LANTERN_SEEDS:
                if is_rising:
                    cycle = (lt * spd + ph) % 1.0
                    ly = 0.57 - 0.43 * cycle
                    lx = bx + ax * math.sin(lt * 0.35 + ph * 6.283)
                    fade = min(1.0, cycle / 0.14) * min(1.0, (1.0 - cycle) / 0.18)
                else:
                    lx = bx + ax * math.sin(lt * spd + ph)
                    ly = by + ay * math.cos(lt * spd * 1.18 + ph)
                    fade = 1.0
                lx, ly = self._scene_px(lx * 2560.0, ly * 1440.0)
                pulse = 0.86 + 0.14 * math.sin(lt * 2.1 + ph * 3.1)
                ih = base_h * scale_l
                iw = ih * 0.75
                q = (ctypes.c_float * 16)(
                    lx - iw * 0.5, ly - ih * 0.5, 0.0, 0.0,
                    lx + iw * 0.5, ly - ih * 0.5, 1.0, 0.0,
                    lx - iw * 0.5, ly + ih * 0.5, 0.0, 1.0,
                    lx + iw * 0.5, ly + ih * 0.5, 1.0, 1.0,
                )
                gl.glUniform1f(u["uAlpha"], lantern_strength * fade * pulse)
                gl.glBufferSubData(self.GL_ARRAY_BUFFER, 0, ctypes.sizeof(q), q)
                gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)

            gl.glActiveTexture(self.GL_TEXTURE1)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["mask"])
            gl.glActiveTexture(self.GL_TEXTURE0)
            gl.glUniform1i(u["uUseMask"], 0)

        # 5c. The tower's balcony and the trumpeter guard who steps onto it (in front of the sky lanterns).
        # The grinning cat: on the railing, or on the roof when the trumpeter comes; it watches the rabbit go by.
        # When it rains it goes inside across the balcony
        shelter = self._cat_shelter.update(float(at.get("rain_amount", 0.0)) if at else 0.0, eff_t, animate_atmosphere,
                                           bool(rabbit and show_rabbit and herald))
        cat = cat_scene.draw_list(
            eff_t,
            rabbit[0] if rabbit and show_rabbit and herald else None,
            (act["rabbit"]["x"], rabbit_scene.guard_gaze(*rabbit)[2]) if act and act["rabbit"] else None,
            shelter,
        )
        behind = cat_scene.behind_railing(shelter)
        self._draw_balcony(at, trumpeter, sprite_tint, cat if behind else [])
        if not behind:
            self._draw_quads(cat, sprite_tint)

        # 6. Fireflies
        if show_fireflies and float(at.get("candle_strength", 1.0)) > 0.01:
            gl.glBindVertexArray(self.ff_vao)
            gl.glBindBuffer(self.GL_ARRAY_BUFFER, self.ff_vbo)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["firefly"])
            scale_r = 1.92 * self._px
            ff_weight = float(at.get("candle_strength", 1.0))
            for bx, by, ax, ay, spd, ph, base_r in _FIREFLY_SEEDS:
                fx, fy = self._scene_px((bx + ax * math.sin(t_sec * spd + ph)) * 2560.0,
                                        (by + ay * math.cos(t_sec * spd * 1.27 + ph)) * 1440.0)
                pulse = (0.35 + 0.55 * (0.5 + 0.5 * math.sin(t_sec * (spd * 2.3) + ph * 1.7))) * ff_weight
                rad = base_r * scale_r
                q = (ctypes.c_float * 16)(
                    fx - rad, fy - rad, 0.0, 0.0,
                    fx + rad, fy - rad, 1.0, 0.0,
                    fx - rad, fy + rad, 0.0, 1.0,
                    fx + rad, fy + rad, 1.0, 1.0,
                )
                gl.glUniform1f(u["uAlpha"], pulse)
                gl.glBufferSubData(self.GL_ARRAY_BUFFER, 0, ctypes.sizeof(q), q)
                gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)

        # 7. Atmospheric weather overlay pass (rain streaks, snow, rolling mist, lightning)
        rain_amt = float(at.get("rain_amount", 0.0))
        snow_amt = float(at.get("snow_amount", 0.0))
        fog_amt = float(at.get("fog_amount", 0.0))
        sunny = float(at.get("sunny", 0.0))
        cold = float(at.get("cold", 0.0))
        if animate_atmosphere and max(rain_amt, snow_amt, fog_amt, flash, sunny, cold) > 0.01:
            gl.glUseProgram(self.weather_program)
            uw = self.uw
            gl.glBindVertexArray(self.vao)
            gl.glUniform2f(uw["uViewSize"], self._view_w, self._view_h)
            gl.glUniform2f(uw["uPivot"], self._pivot[0], self._pivot[1])
            gl.glUniform1f(uw["uCosA"], 1.0)
            gl.glUniform1f(uw["uSinA"], 0.0)
            gl.glUniform1i(uw["uRotate"], 0)
            gl.glUniform4f(uw["uCropRect"], cx, cy, cw, ch_r)
            gl.glUniform1f(uw["uTime"], float(eff_t))
            gl.glUniform1f(uw["uAspect"], aspect)
            gl.glUniform1f(uw["uRainAmount"], rain_amt)
            gl.glUniform1f(uw["uSnowAmount"], snow_amt)
            gl.glUniform1f(uw["uFogAmount"], fog_amt)
            gl.glUniform1f(uw["uLightningFlash"], flash)
            gl.glUniform1f(uw["uWind"], float(at.get("wind", 0.15)))
            gl.glUniform1f(uw["uCold"], cold)
            gl.glUniform1f(uw["uSunny"], sunny)
            gl.glUniform1f(uw["uDaylight"], float(at.get("daylight", 0.0)))
            gl.glUniform1i(uw["uSkyMask"], 1)
            gl.glUniform1i(uw["uFogMask"], 2)
            gl.glActiveTexture(self.GL_TEXTURE2)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["fog_mask"])
            gl.glActiveTexture(self.GL_TEXTURE1)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["sky_mask"])
            gl.glActiveTexture(self.GL_TEXTURE0)
            fog_col = at.get("sky_horiz_rgb", (0.55, 0.62, 0.78))
            gl.glUniform3f(
                uw["uFogColor"],
                0.35 + 0.55 * fog_col[0],
                0.38 + 0.55 * fog_col[1],
                0.46 + 0.50 * fog_col[2],
            )
            gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)

        self._draw_side_walls()

        # 8. Desktop icons (rendered over atmosphere & weather)
        if icon_quads:
            gl.glUseProgram(self.program)
            gl.glBindVertexArray(self.ff_vao)
            gl.glBindBuffer(self.GL_ARRAY_BUFFER, self.ff_vbo)
            gl.glUniform2f(u["uViewSize"], self._view_w, self._view_h)
            gl.glUniform2f(u["uPivot"], self._pivot[0], self._pivot[1])
            gl.glUniform4f(u["uCropRect"], cx, cy, cw, ch_r)
            gl.glUniform1i(u["uTex"], 0)
            gl.glUniform1i(u["uRotate"], 0)
            gl.glUniform1i(u["uUseMask"], 0)
            gl.glUniform1f(u["uAlpha"], 1.0)
            gl.glUniform3f(u["uTint"], 1.0, 1.0, 1.0)
            gl.glActiveTexture(self.GL_TEXTURE0)
            for key, ix, iy, iw, ih, state in icon_quads:
                q = (ctypes.c_float * 16)(
                    ix, iy, 0.0, 0.0,
                    ix + iw, iy, 1.0, 0.0,
                    ix, iy + ih, 0.0, 1.0,
                    ix + iw, iy + ih, 1.0, 1.0,
                )
                gl.glBufferSubData(self.GL_ARRAY_BUFFER, 0, ctypes.sizeof(q), q)
                if state in ("band", "band_edge"):          # the selection rectangle has no picture of its own
                    gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["icon_" + state])
                    gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)
                    continue
                if state == "selected":
                    gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["icon_selected"])
                    gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)
                elif state == "hover":
                    gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["icon_hover"])
                    gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)
                tid = self._icon_textures.get(key)
                if tid:
                    gl.glBindTexture(self.GL_TEXTURE_2D, tid)
                    gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)

        if sheet:
            self._draw_sheet(*sheet)

        if show_calib:
            gl.glUseProgram(self.program)
            gl.glBindVertexArray(self.vao)
            gl.glUniform1f(u["uAlpha"], 1.0)
            gl.glUniform3f(u["uTint"], 1.0, 1.0, 1.0)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["calib"])
            gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 8, 4)

        gl.glBindVertexArray(0)
        gl.glUseProgram(0)

    def _draw_quad(self, x, y, w, h, span=(0.0, 1.0)):
        """Draw a single quad through ff_vbo (pixel coordinates)."""
        gl = self.gl
        gl.glBindVertexArray(self.ff_vao)
        gl.glBindBuffer(self.GL_ARRAY_BUFFER, self.ff_vbo)
        q = (ctypes.c_float * 16)(
            x, y, span[0], 0.0, x + w, y, span[1], 0.0, x, y + h, span[0], 1.0, x + w, y + h, span[1], 1.0)
        gl.glBufferSubData(self.GL_ARRAY_BUFFER, 0, ctypes.sizeof(q), q)
        gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)

    def _draw_sheet(self, rect, billow, darkness, opacity, brightness):
        """The big parchment (almanac.py) in front of everything; the scene behind it darkens. In flight it billows like paper."""
        gl, u = self.gl, self.u
        x, y, w, h = rect
        gl.glUseProgram(self.program)
        gl.glUniform2f(u["uViewSize"], self._view_w, self._view_h)
        gl.glUniform1i(u["uRotate"], 0)
        gl.glUniform1i(u["uUseMask"], 0)
        gl.glUniform1i(u["uTex"], 0)
        gl.glActiveTexture(self.GL_TEXTURE0)
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["sheet"])
        gl.glBindVertexArray(self.ff_vao)
        gl.glBindBuffer(self.GL_ARRAY_BUFFER, self.ff_vbo)

        def strip(x0, x1, top0, bottom0, top1, bottom1, u0, u1, v0=0.0, v1=1.0):
            q = (ctypes.c_float * 16)(x0, top0, u0, v0, x1, top1, u1, v0, x0, bottom0, u0, v1, x1, bottom1, u1, v1)
            gl.glBufferSubData(self.GL_ARRAY_BUFFER, 0, ctypes.sizeof(q), q)
            gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)

        def paper(dx, dy):
            count = 24 if billow > 0.001 else 1
            for i in range(count):
                a, b = i / count, (i + 1) / count
                ha, hb = (h * (1.0 + billow * math.sin(math.pi * t)) for t in (a, b))
                mid = y + h / 2 + dy
                strip(x + a * w + dx, x + b * w + dx, mid - ha / 2, mid + ha / 2, mid - hb / 2, mid + hb / 2, a, b)

        # Darkness and shadow are the same picture without light: the middle of the paper is opaque
        gl.glUniform3f(u["uTint"], 0.0, 0.0, 0.0)
        gl.glUniform1f(u["uAlpha"], darkness)
        strip(0.0, self._view_w, 0.0, self._view_h, 0.0, self._view_h, 0.5, 0.5, 0.5, 0.5)
        gl.glUniform4f(u["uEdge"], 0.0, 0.0, 1.0, 1.0)
        for step in (1, 2, 3):
            gl.glUniform1f(u["uAlpha"], 0.16 * opacity)
            paper(step * 0.004 * w * darkness, step * 0.008 * w * darkness)
        gl.glUniform3f(u["uTint"], brightness, brightness, brightness)
        gl.glUniform1f(u["uAlpha"], opacity)
        paper(0.0, 0.0)
        gl.glUniform4f(u["uEdge"], -9.0, -9.0, 9.0, 9.0)
        gl.glUniform3f(u["uTint"], 1.0, 1.0, 1.0)
        gl.glUniform1f(u["uAlpha"], 1.0)

    def _scene_px(self, x, y):
        """Convert a 2560x1440 scene pixel to a viewport pixel."""
        cx, cy, cw, ch = self._crop_rect
        return (x / 2560.0 - cx) / cw * self._view_w, (y / 1440.0 - cy) / ch * self._view_h

    def _draw_side_walls(self):
        """On very wide screens the walls at both edges of the picture fade into the dark."""
        if self._crop_rect[2] <= 1.0001:
            return
        gl, u = self.gl, self.u
        gl.glUseProgram(self.program)
        gl.glUniform1i(u["uRotate"], 0)
        gl.glUniform1i(u["uUseMask"], 0)
        gl.glUniform1f(u["uAlpha"], 1.0)
        gl.glUniform3f(u["uTint"], 1.0, 1.0, 1.0)
        gl.glActiveTexture(self.GL_TEXTURE0)
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["wall"])
        soft = 150.0
        for edge, side in ((0.0, 1.0), (2560.0, -1.0)):
            x_edge = self._scene_px(edge, 0.0)[0]
            x_in = self._scene_px(edge + side * soft, 0.0)[0]
            x_out = 0.0 if side > 0 else self._view_w
            self._draw_quad(x_out, 0.0, x_edge - x_out, self._view_h, (0.0, 0.0))
            self._draw_quad(x_edge, 0.0, x_in - x_edge, self._view_h)

    def _draw_rope(self, act, t_sec):
        gl, u = self.gl, self.u
        px, py = self._scene_px(rabbit_scene.ROPE_X, rabbit_scene.ROPE_HUB_Y)
        k = self._px
        pull = act["rope"] * rabbit_scene.ROPE_TRAVEL if act else 0.0
        ang = math.radians((act["rope_sway"] if act else 0.0) + 0.25 * math.sin(t_sec * 0.9))
        gl.glUniform2f(u["uPivot"], px, py)
        gl.glUniform1i(u["uRotate"], 1)
        gl.glUniform1i(u["uUseMask"], 1)
        gl.glUniform1f(u["uCosA"], math.cos(ang))
        gl.glUniform1f(u["uSinA"], math.sin(ang))
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["rope"])
        # The rope runs off the pulley: its top end is fixed and its length grows
        self._draw_quad(px - 10.0 * k, py, 20.0 * k, ((rabbit_scene.ROPE_GRIP - rabbit_scene.ROPE_HUB_Y) * 173.0 / 151.0 + pull) * k)

    def _draw_balcony(self, at, trumpeter, tint, cat):
        gl, u = self.gl, self.u
        left, top, width, height = herald_scene.balcony_rect()
        x0, y0 = self._scene_px(left, top)
        x1, y1 = self._scene_px(left + width, top + height)
        # The stone turns to its daytime look like the tower wall
        day = float(at.get("daylight", 0.0)) if at else 0.0
        fg, bright = (at.get("fg_tint_rgb", (1.0, 1.0, 1.0)), float(at.get("fg_bright", 1.0))) if at else ((1.0, 1.0, 1.0), 1.0)
        stone = tuple(c * bright * s * (1.0 + day * g) for c, s, g in zip(fg, herald_scene.STONE, herald_scene.STONE_DAY))

        def layer(i, color, alpha=1.0):
            gl.glUniform1i(u["uRotate"], 0)
            gl.glUniform3f(u["uTint"], *color)
            gl.glUniform1f(u["uAlpha"], alpha)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["balcony"])
            # Mirrored: the tower is on its left. The snow ends a little early: its empty edge touches the stone in the texture
            cut = 0.025 if i == 2 else 0.0
            self._draw_quad(x0, y0, (x1 - x0) * (1.0 - cut), y1 - y0, ((i + 1) / 3.0, (i + cut) / 3.0))

        # Sky mask: the balcony and the guard stay behind the tower's edge and the halberd on the right
        if self._has_sky_mask:
            gl.glActiveTexture(self.GL_TEXTURE1)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["sky_mask"])
            gl.glActiveTexture(self.GL_TEXTURE0)
        gl.glUniform1i(u["uUseMask"], 2 if self._has_sky_mask else 0)
        layer(0, stone)
        scroll = []
        if trumpeter:
            quads = herald_scene.draw_list(trumpeter, self._scroll_length)
            if self._scroll_length > 1.0:                       # a long parchment hangs down in front of the railing
                scroll = [q for q in quads if q[0] == "scroll"]
                quads = [q for q in quads if q[0] != "scroll"]
            self._draw_quads(quads, tint)
        self._draw_quads(cat, tint)
        layer(1, stone)
        if self._snow_cover > 0.01:
            layer(2, stone, min(1.0, self._snow_cover * 1.2))
        self._draw_quads(scroll, tint)
        gl.glUniform1i(u["uUseMask"], 0)
        gl.glActiveTexture(self.GL_TEXTURE1)
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["mask"])
        gl.glActiveTexture(self.GL_TEXTURE0)
        gl.glUniform1f(u["uAlpha"], 1.0)
        gl.glUniform3f(u["uTint"], 1.0, 1.0, 1.0)

    def _draw_quads(self, quads, tint):
        """Figure parts: (name, four corners, texture area, brightness, opacity)."""
        gl, u = self.gl, self.u
        gl.glActiveTexture(self.GL_TEXTURE0)
        gl.glUniform1i(u["uRotate"], 0)
        bound = None
        for name, corners, uv, shade, alpha in quads:
            tex = name if name in ("scroll", "cat", "festival") else "herald"
            if tex != bound:
                gl.glBindTexture(self.GL_TEXTURE_2D, self.textures[tex])
                bound = tex
            gl.glUniform3f(u["uTint"], *(c * shade for c in tint))
            gl.glUniform1f(u["uAlpha"], alpha)
            # The parchment is made of strips: only its outer border is softened
            u0, v0, u1, v1 = (0.0, 0.0, 1.0, 1.0) if name == "scroll" else uv
            if u0 == u1:                         # a rope repeats one column of its texture: it has no left or right border to soften
                u0, u1 = -9.0, 9.0
            gl.glUniform4f(u["uEdge"], min(u0, u1), min(v0, v1), max(u0, u1), max(v0, v1))
            self._quad(corners, uv)
        gl.glUniform4f(u["uEdge"], -9.0, -9.0, 9.0, 9.0)
        gl.glUniform1f(u["uAlpha"], 1.0)
        gl.glUniform3f(u["uTint"], 1.0, 1.0, 1.0)

    def _draw_snow_hatter(self, tint):
        """Built stage by stage as snow gathers, and undone in reverse as it melts."""
        layers = rabbit_scene.snow_hatter_layers(self._snow_cover)
        if not layers:
            return
        gl, u = self.gl, self.u
        left, top, width, height = rabbit_scene.snow_hatter_rect()
        x0, y0 = self._scene_px(left, top)
        x1, y1 = self._scene_px(left + width, top + height)
        if y1 > self._view_h:           # wide screens do not show the path he stands on
            return
        gl.glUniform1i(u["uRotate"], 0)
        gl.glUniform1i(u["uUseMask"], 0)
        gl.glUniform3f(u["uTint"], *tint)
        for i, alpha in enumerate(layers):
            gl.glUniform1f(u["uAlpha"], alpha)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures[f"snow_hatter_{i}"])
            self._draw_quad(x0, y0, x1 - x0, y1 - y0)
        gl.glUniform1f(u["uAlpha"], 1.0)
        gl.glUniform3f(u["uTint"], 1.0, 1.0, 1.0)

    def _draw_holiday(self, decorated, fireworks, at, t_sec):
        gl, u, uh = self.gl, self.u, self.uh
        rx, ry, rw, rh = holiday_theme.REGION
        x0, y0 = self._scene_px(rx, ry)
        x1, y1 = self._scene_px(rx + rw, ry + rh)
        gl.glUseProgram(self.holiday_program)
        gl.glUniform2f(uh["uViewSize"], self._view_w, self._view_h)
        gl.glUniform2f(uh["uPivot"], 0.0, 0.0)
        gl.glUniform1i(uh["uRotate"], 0)
        gl.glUniform4f(uh["uCropRect"], *self._crop_rect)
        gl.glUniform1f(uh["uAspect"], 16.0 / 9.0)
        gl.glUniform1i(uh["uTex"], 0)
        gl.glUniform1i(uh["uSkyMask"], 1)
        if fireworks is not None:
            gl.glActiveTexture(self.GL_TEXTURE1)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["sky_mask"])
            gl.glActiveTexture(self.GL_TEXTURE0)
            gl.glUniform1f(uh["uGlow"], 0.0)
            gl.glUniform1f(uh["uTime"], fireworks)
            gl.glUniform1f(uh["uAlpha"], 1.0 - 0.7 * float(at.get("daylight", 0.0)) if at else 1.0)
            self._draw_quad(0.0, 0.0, self._view_w, self._view_h)
            gl.glActiveTexture(self.GL_TEXTURE1)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["mask"])
            gl.glActiveTexture(self.GL_TEXTURE0)
        if decorated:
            gl.glUseProgram(self.program)
            gl.glUniform1i(u["uRotate"], 0)
            gl.glUniform1i(u["uUseMask"], 0)
            gl.glUniform1f(u["uAlpha"], 1.0)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["holiday"])
            self._draw_quad(x0, y0, x1 - x0, y1 - y0)
            power = float(at.get("candle_strength", 1.0)) if at else 1.0    # dim by day
            if power > 0.01:
                gl.glUseProgram(self.holiday_program)
                gl.glUniform1f(uh["uGlow"], 1.0)
                gl.glUniform1f(uh["uTime"], t_sec)
                gl.glUniform1f(uh["uAlpha"], power)
                gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["holiday_glow"])
                self._draw_quad(x0, y0, x1 - x0, y1 - y0)

    def _draw_flag(self, country, at, t, tint):
        """The country's flag on the tower, waving in the wind."""
        if not country:
            return
        gl, u = self.gl, self.uf
        length, height = festival_scene.flag_size(country)
        pixels = max(32, min(1024, round(height * self._px * 2)))             # twice the size on screen, for crisp folds
        if self._flag_shown != (country, pixels):
            svg = festival_scene.flag_path(country).read_text(encoding="utf-8")
            self.upload_pixbuf("flag", render_svg_to_pixbuf(svg, pixels * length / height, pixels), mipmap=True)
            self._flag_shown = (country, pixels)
        wind = min(1.0, float(at.get("wind", 0.15))) if at else 0.15
        gust = 0.80 + 0.22 * wind + 0.13 * math.sin(t * 0.37) + 0.07 * math.sin(t * 0.91 + 1.3)
        sun = bool(at) and float(at.get("sun_intensity", 0.0)) > 0.02
        side = (float(at["sun_pos"][0]) - 0.53) * 1.5 if sun else 0.35       # by night the moon stands to the right of the tower
        light = (max(-0.6, min(0.6, side)), -0.42, 0.72)
        size = math.hypot(*light)
        gl.glUseProgram(self.flag_program)
        gl.glUniform2f(u["uViewSize"], self._view_w, self._view_h)
        gl.glUniform2f(u["uOrigin"], *self._scene_px(festival_scene.FLAG_X + 1.0, festival_scene.FLAG_TOP))
        gl.glUniform1f(u["uHeight"], height * self._px)
        gl.glUniform1f(u["uLength"], length / height)
        gl.glUniform3f(u["uPhase"], *((t * speed) % (2.0 * math.pi) for speed in (4.1, 6.3, 9.8)))
        gl.glUniform1f(u["uGust"], gust)
        gl.glUniform3f(u["uTint"], *tint)
        gl.glUniform3f(u["uLight"], *(v / size for v in light))
        gl.glUniform1f(u["uDaylight"], float(at.get("daylight", 0.0)) if at else 0.0)
        gl.glUniform1i(u["uTex"], 0)
        gl.glActiveTexture(self.GL_TEXTURE0)
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["flag"])
        gl.glBindVertexArray(self.flag_vao)
        gl.glDrawArrays(self.GL_TRIANGLES, 0, self._flag_vertices)

    def _draw_festival(self, stage, at, tint):
        """Holiday decorations: things in the sky stay behind the tower, glows fade by day."""
        if stage is None:
            return
        gl, u, uh = self.gl, self.u, self.uh
        gl.glUseProgram(self.program)
        if self._has_sky_mask:
            gl.glActiveTexture(self.GL_TEXTURE1)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["sky_mask"])
            gl.glUniform1i(u["uUseMask"], 2)
            self._draw_quads(stage.sky, tint)
            gl.glActiveTexture(self.GL_TEXTURE1)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["mask"])
            gl.glActiveTexture(self.GL_TEXTURE0)
        gl.glUniform1i(u["uUseMask"], 0)
        self._draw_quads(stage.ground, tint)
        power = float(at.get("candle_strength", 1.0)) if at else 1.0
        if power > 0.01 and stage.glow:
            gl.glUseProgram(self.holiday_program)
            gl.glUniform2f(uh["uViewSize"], self._view_w, self._view_h)
            gl.glUniform2f(uh["uPivot"], 0.0, 0.0)
            gl.glUniform1i(uh["uRotate"], 0)
            gl.glUniform4f(uh["uCropRect"], *self._crop_rect)
            gl.glUniform1i(uh["uTex"], 0)
            gl.glUniform1f(uh["uGlow"], 1.0)
            gl.glUniform1f(uh["uTime"], 0.0)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["festival_glow"])
            for _name, corners, uv, light, _alpha in stage.glow:
                gl.glUniform1f(uh["uAlpha"], power * light)
                self._quad(corners, uv)
            gl.glUseProgram(self.program)

    def _quad(self, corners, uv):
        gl = self.gl
        u0, v0, u1, v1 = uv
        (ax, ay), (bx, by), (cx, cy), (dx, dy) = (self._scene_px(*c) for c in corners)
        q = (ctypes.c_float * 16)(ax, ay, u0, v0, bx, by, u1, v0, cx, cy, u0, v1, dx, dy, u1, v1)
        gl.glBindVertexArray(self.ff_vao)
        gl.glBindBuffer(self.GL_ARRAY_BUFFER, self.ff_vbo)
        gl.glBufferSubData(self.GL_ARRAY_BUFFER, 0, ctypes.sizeof(q), q)
        gl.glDrawArrays(self.GL_TRIANGLE_STRIP, 0, 4)

    def _draw_rope_bracket(self):
        gl, u = self.gl, self.u
        px, py = self._scene_px(rabbit_scene.ROPE_X, rabbit_scene.ROPE_HUB_Y)
        k = self._px
        gl.glUniform1i(u["uRotate"], 0)
        gl.glUniform1i(u["uUseMask"], 0)
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["bracket"])
        self._draw_quad(px - 10.0 * k, py - 10.0 * k, 25.0 * k, 20.0 * k)

    def _draw_rabbit(self, pose, at, t_sec):
        gl, u = self.gl, self.ur
        unit = pose["unit"] * self._px
        sink = pose["sink"]
        x, ground = self._scene_px(pose["x"], pose["ground"])
        ground += sink * unit
        box = (-1.05, -0.30, 1.05, 3.0)
        day = float(at.get("daylight", 0.0))
        candle = float(at.get("candle_strength", 0.0))
        moon = float(at.get("moon_keep", 0.0)) * (1.0 - day)
        gl.glUseProgram(self.rabbit_program)
        gl.glUniform2f(u["uViewSize"], self._view_w, self._view_h)
        gl.glUniform2f(u["uPivot"], 0.0, 0.0)
        gl.glUniform1f(u["uCosA"], 1.0)
        gl.glUniform1f(u["uSinA"], 0.0)
        gl.glUniform1i(u["uRotate"], 0)
        gl.glUniform4f(u["uCropRect"], *self._crop_rect)
        gl.glUniform1i(u["uMask"], 1)
        gl.glUniform1i(u["uUseMask"], 1 if pose["chamber"] else 0)
        gl.glUniform1f(u["uTime"], t_sec % 600.0)
        gl.glUniform4f(u["uBox"], *box)
        gl.glUniform1f(u["uPix"], 1.0 / unit)
        for name, key in (("uYaw", "yaw"), ("uLean", "lean"), ("uRunAmt", "run"), ("uHop", "hop"),
                          ("uSquash", "squash"), ("uEarBack", "ears"), ("uWatch", "watch"), ("uAlpha", "alpha")):
            gl.glUniform1f(u[name], float(pose[key]))
        gl.glUniform1f(u["uStride"], float(pose["stride"]) % (2.0 * math.pi))
        gl.glUniform1f(u["uBound"], pose["bound"])
        gl.glUniform2f(u["uHead"], pose["head_yaw"], pose["head_pitch"])
        gl.glUniform3f(u["uHandR"], *pose["hand_r"])
        gl.glUniform3f(u["uHandL"], *pose["hand_l"])
        gl.glUniform1f(u["uClipY"], sink if sink > 0.001 else -1.0)
        gl.glUniform1f(u["uBlink"], 1.0 if (t_sec % 2.9) < 0.13 else 0.0)
        gl.glUniform1f(u["uSnowCover"], 0.0 if pose["chamber"] else self._snow_cover)
        gl.glUniform1f(u["uWetness"], 0.0 if pose["chamber"] else self._wetness)
        if pose["chamber"]:
            key_dir, key, sky, rim = (0.50, 0.66, 0.56), (1.25, 0.88, 0.50), (0.32, 0.27, 0.40), (0.95, 0.68, 0.36)
        else:
            sun = at.get("sun_color_rgb", (1.0, 0.9, 0.7))
            si = float(at.get("sun_intensity", 0.0))
            key_dir = (-0.52, 0.55, 0.65)
            warm = (0.86 * candle + 0.10, 0.56 * candle + 0.10, 0.34 * candle + 0.14)
            key = tuple(w * (1.0 - day) + day * (0.34 + 0.52 * si * c) for w, c in zip(warm, sun))
            sky = tuple(0.20 + 0.42 * day + 0.34 * c for c in at.get("sky_mid_rgb", (0.2, 0.2, 0.4)))
            rim = (0.46 * moon + 0.42 * day * si, 0.56 * moon + 0.36 * day * si, 0.95 * moon + 0.24 * day * si)
        gl.glUniform3f(u["uKeyDir"], *key_dir)
        gl.glUniform3f(u["uKeyCol"], *key)
        gl.glUniform3f(u["uSkyCol"], *sky)
        gl.glUniform3f(u["uRimCol"], *rim)
        # Fog thickens with distance; in the dark its eyes shine like embers
        far = max(0.0, min(1.0, (1121.0 - pose["ground"]) / 72.0))
        haze = tuple(0.62 * c + 0.05 for c in at.get("sky_horiz_rgb", (0.20, 0.18, 0.42)))
        amount = 0.08 if pose["chamber"] else 0.12 + 0.14 * far
        gl.glUniform4f(u["uHaze"], *haze, amount)
        gl.glUniform1f(u["uEyeGlow"], (0.12 + 0.95 * pose["glow"]) * (1.0 - 0.85 * day))
        self._draw_quad(x + box[0] * unit, ground - box[3] * unit, (box[2] - box[0]) * unit, (box[3] - box[1]) * unit)

    def _draw_outdoor_act(self, act, at, t_sec, tint):
        gl, u = self.gl, self.u
        k = self._px

        def quad(x, y, w, h):
            self._draw_quad(*self._scene_px(x, y), w * k, h * k)

        def glow(x, y, rad, alpha, color=(1.0, 1.0, 1.0)):
            gl.glUniform3f(u["uTint"], *color)
            gl.glUniform1f(u["uAlpha"], max(0.0, min(1.0, alpha)))
            quad(x - rad, y - rad, 2.0 * rad, 2.0 * rad)

        gl.glUniform1i(u["uRotate"], 0)
        gl.glUniform1i(u["uUseMask"], 0)
        dx, dy = rabbit_scene.DOOR
        dw, dh = rabbit_scene.DOOR_SIZE
        vis, opening = act["door"], act["door_open"]
        if vis > 0.003:
            gl.glUniform3f(u["uTint"], *tint)
            gl.glUniform1f(u["uAlpha"], vis)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["door_frame"])
            quad(dx - dw / 2, dy - dh, dw, dh)
        pose = act["rabbit"] if act["rabbit"] and not act["rabbit"]["chamber"] else None
        behind = pose is not None and pose["alpha"] < 0.999
        if behind:
            self._draw_rabbit(pose, at, t_sec)
            gl.glUseProgram(self.program)
        if vis > 0.003:
            lw = dw * 60.0 / 88.0 * math.cos(opening * 1.36)
            shade = 1.0 - 0.45 * opening
            gl.glUniform3f(u["uTint"], *(c * shade for c in tint))
            gl.glUniform1f(u["uAlpha"], vis)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["door_leaf"])
            quad(dx - dw * 30.0 / 88.0, dy - dh * 152.0 / 160.0, lw, dh * 148.0 / 160.0)
            gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["firefly"])
            glow(dx, dy - 34.0, 62.0 + 34.0 * opening, vis * (0.06 + 0.30 * opening))
            # Sparks circling the arch while the door appears or disappears
            magic = 4.0 * vis * (1.0 - vis)
            for i in range(16):
                a = i / 16.0 * math.pi + math.sin(t_sec * 1.7 + i) * 0.12
                tw = 0.5 + 0.5 * math.sin(t_sec * 9.0 + i * 2.3)
                glow(dx - math.cos(a) * dw * 0.62, dy - 6.0 - math.sin(a) * dh * 0.98, 5.0 + 4.0 * tw, (0.18 + magic) * vis * tw)
        gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["firefly"])
        for i, (x, y, rad, alpha) in enumerate(act["trail"]):
            if i % 2:
                glow(x, y, rad * 1.1, alpha * 0.75)
            else:   # purple mist drifting at its feet
                glow(x, y + rad * 2.0, rad * 7.5, alpha * 0.20, (0.55, 0.62, 1.55))
        if act["mist"] > 0.01:
            bx, by = rabbit_scene.BUSH
            for i in range(7):
                a = t_sec * (0.35 + 0.05 * i) + i * 1.9
                glow(bx + 34.0 * math.sin(a), by - 16.0 - 12.0 * math.cos(a * 0.8 + i), 34.0 + 5.0 * i,
                     act["mist"] * 0.15, (0.50, 0.62, 1.60))
        # Leaves flying from the bush
        if act["rustle"] > 0.02:
            bx, by = rabbit_scene.BUSH
            for i in range(9):
                cyc = (t_sec * (0.55 + 0.07 * i) + i * 0.37) % 1.0
                glow(bx + (i - 4) * 7.0 + math.sin(t_sec * 3.0 + i) * 6.0, by - 26.0 - 46.0 * cyc + 40.0 * cyc * cyc,
                     3.6, act["rustle"] * (1.0 - cyc) * 0.85, (0.55, 0.95, 0.45))
        if pose is not None and not behind:
            self._draw_rabbit(pose, at, t_sec)
            gl.glUseProgram(self.program)
            ember = pose["glow"] * (1.0 - float(at.get("daylight", 0.0))) * (0.0 if (t_sec % 2.9) < 0.13 else 1.0)
            if ember > 0.02:   # halo of the eyes shining in the dark
                gl.glBindTexture(self.GL_TEXTURE_2D, self.textures["firefly"])
                unit, c, s = pose["unit"], math.cos(pose["yaw"] + pose["head_yaw"]), math.sin(pose["yaw"] + pose["head_yaw"])
                for side in (-0.115, 0.115):
                    if c * 0.13 - s * side > -0.02:
                        glow(pose["x"] + (c * side + s * 0.13) * unit,
                             pose["ground"] + (pose["sink"] - 1.15) * unit, 0.065 * unit, ember * 0.62, (1.20, 0.72, 0.38))
        gl.glUniform1f(u["uAlpha"], 1.0)
        gl.glUniform3f(u["uTint"], 1.0, 1.0, 1.0)

    def render_to_pixbuf_offscreen(
        self,
        width: int,
        height: int,
        angle_rad: float,
        t_sec: float,
        show_fireflies: bool = True,
        atmos: dict[str, Any] | None = None,
        animate_atmosphere: bool = True,
        rabbit: tuple[float, int] | None = None,
        second_deg: float | None = None,
        holiday: holiday_theme.Festival | None = None,
        fireworks: float | None = None,
        herald: bool = False,
        sheet: tuple | None = None,
    ) -> GdkPixbuf.Pixbuf:
        """Render the full GPU pipeline into an FBO and return an upright RGBA Pixbuf."""
        gl = self.gl
        fbo = self._gen_one(gl.glGenFramebuffers)
        tex = self._gen_one(gl.glGenTextures)
        gl.glBindTexture(self.GL_TEXTURE_2D, tex)
        gl.glTexParameteri(self.GL_TEXTURE_2D, self.GL_TEXTURE_MIN_FILTER, self.GL_LINEAR)
        gl.glTexParameteri(self.GL_TEXTURE_2D, self.GL_TEXTURE_MAG_FILTER, self.GL_LINEAR)
        gl.glTexImage2D(self.GL_TEXTURE_2D, 0, self.GL_RGBA8, width, height, 0, self.GL_RGBA, self.GL_UNSIGNED_BYTE, None)

        gl.glBindFramebuffer(self.GL_FRAMEBUFFER, fbo)
        gl.glFramebufferTexture2D(self.GL_FRAMEBUFFER, self.GL_COLOR_ATTACHMENT0, self.GL_TEXTURE_2D, tex, 0)
        status = gl.glCheckFramebufferStatus(self.GL_FRAMEBUFFER)
        if status != self.GL_FRAMEBUFFER_COMPLETE:
            gl.glBindFramebuffer(self.GL_FRAMEBUFFER, 0)
            gl.glDeleteTextures(1, (ctypes.c_uint * 1)(tex))
            gl.glDeleteFramebuffers(1, (ctypes.c_uint * 1)(fbo))
            raise RuntimeError(f"Offscreen FBO incomplete: 0x{status:x}")

        self.render(
            width,
            height,
            angle_rad,
            t_sec,
            show_fireflies=show_fireflies,
            show_calib=False,
            atmos=atmos,
            animate_atmosphere=animate_atmosphere,
            rabbit=rabbit,
            second_deg=second_deg,
            holiday=holiday,
            fireworks=fireworks,
            herald=herald,
            sheet=sheet,
        )

        raw = (ctypes.c_ubyte * (width * height * 4))()
        gl.glPixelStorei(self.GL_PACK_ALIGNMENT, 4)
        gl.glReadPixels(0, 0, width, height, self.GL_RGBA, self.GL_UNSIGNED_BYTE, raw)

        gl.glBindFramebuffer(self.GL_FRAMEBUFFER, 0)
        gl.glDeleteTextures(1, (ctypes.c_uint * 1)(tex))
        gl.glDeleteFramebuffers(1, (ctypes.c_uint * 1)(fbo))

        # Flip OpenGL bottom-left origin -> top-left image origin
        row_bytes = width * 4
        raw_bytes = bytes(raw)
        flipped = bytearray(width * height * 4)
        for y in range(height):
            src_off = (height - 1 - y) * row_bytes
            dst_off = y * row_bytes
            flipped[dst_off : dst_off + row_bytes] = raw_bytes[src_off : src_off + row_bytes]

        gbytes = GLib.Bytes.new(bytes(flipped))
        return GdkPixbuf.Pixbuf.new_from_bytes(gbytes, GdkPixbuf.Colorspace.RGB, True, 8, width, height, row_bytes)

    def destroy(self):
        gl = self.gl
        if self.textures:
            tids = list(self.textures.values())
            arr = (ctypes.c_uint * len(tids))(*tids)
            gl.glDeleteTextures(len(tids), arr)
            self.textures.clear()
        if self._icon_textures:
            tids = list(self._icon_textures.values())
            arr = (ctypes.c_uint * len(tids))(*tids)
            gl.glDeleteTextures(len(tids), arr)
            self._icon_textures.clear()
        for attr in ("vbo", "ff_vbo", "flag_vbo"):
            val = getattr(self, attr, 0)
            if val:
                gl.glDeleteBuffers(1, (ctypes.c_uint * 1)(val))
                setattr(self, attr, 0)
        for attr in ("vao", "ff_vao", "flag_vao"):
            val = getattr(self, attr, 0)
            if val:
                gl.glDeleteVertexArrays(1, (ctypes.c_uint * 1)(val))
                setattr(self, attr, 0)
        for attr in ("program", "atmos_program", "weather_program", "holiday_program", "rabbit_program", "flag_program"):
            val = getattr(self, attr, 0)
            if val:
                gl.glDeleteProgram(val)
                setattr(self, attr, 0)
