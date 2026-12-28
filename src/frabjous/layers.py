"""Vector SVG layers for the clock tower (dial with hands, pendulum, arch mask, date plaque)."""

import math
import re
import unicodedata
from xml.sax.saxutils import escape as xml_escape

import gi

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import GdkPixbuf, GLib, Pango, PangoCairo  # noqa: E402

from .rabbit import ROPE_HUB_Y, ROPE_TOP, ROPE_X



def render_svg_to_pixbuf(svg_text, width, height):
    """Render SVG text to an RGBA GdkPixbuf at the given pixel size."""
    width, height = max(1, int(round(width))), max(1, int(round(height)))
    data = svg_text.encode("utf-8")
    try:
        loader = GdkPixbuf.PixbufLoader.new_with_mime_type("image/svg+xml")
        loader.set_size(width, height)
        loader.write(data)
        loader.close()
        pixbuf = loader.get_pixbuf()
        if (pixbuf.get_width(), pixbuf.get_height(), pixbuf.get_has_alpha()) == (width, height, True):
            return pixbuf
    except (GLib.Error, AttributeError):
        pass
    return _render_svg_with_rsvg(data, width, height)


def _render_svg_with_rsvg(data, width, height):
    """For distributions whose image loader has no SVG support, or does not scale it: ask librsvg directly."""
    import cairo
    import gi
    gi.require_version("Rsvg", "2.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, Rsvg
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    area = Rsvg.Rectangle()
    area.x, area.y, area.width, area.height = 0.0, 0.0, float(width), float(height)
    Rsvg.Handle.new_from_data(data).render_document(cairo.Context(surface), area)
    return Gdk.pixbuf_get_from_surface(surface, 0, 0, width, height)


def composite_layer(dest, src, dest_x, dest_y, alpha=255):
    """Safely composite an RGBA layer onto a target Pixbuf."""
    if dest is None or src is None:
        return
    dx = max(0, int(round(dest_x)))
    dy = max(0, int(round(dest_y)))
    dw = min(src.get_width(), dest.get_width() - dx)
    dh = min(src.get_height(), dest.get_height() - dy)
    if dw <= 0 or dh <= 0:
        return
    overall_alpha = max(0, min(255, int(alpha)))
    src.composite(
        dest,
        dx,
        dy,
        dw,
        dh,
        float(dest_x),
        float(dest_y),
        1.0,
        1.0,
        GdkPixbuf.InterpType.BILINEAR,
        overall_alpha,
    )


SCENE_ASPECT = 16.0 / 9.0
SCENE_TOP = 0.004          # the spire starts just below this
SCENE_MIN_H = 0.735        # from the spire down to the foot of the date parchment


def scene_crop(out_w, out_h):
    """The part of the 16:9 scene shown on a screen of this shape; the scene is never stretched.

    Narrow screens lose the sides evenly (the tower stays in the middle). Wide screens lose the foreground stones,
    never the clock or the parchment. Even wider ones see past the side walls: there x < 0 and w > 1.
    """
    ratio = max(1.0, float(out_w)) / max(1.0, float(out_h)) / SCENE_ASPECT
    if ratio <= 1.0:
        room = min(0.02, max(0.0, 0.675 - (0.5 + ratio / 2.0)))      # upright screens: keep the whole moon in view
        return {"x": 0.5 - ratio / 2.0 + room, "y": 0.0, "w": ratio, "h": 1.0}
    h = max(SCENE_MIN_H, 1.0 / ratio)
    w = h * ratio
    return {"x": 0.5 - w / 2.0, "y": min(SCENE_TOP, 1.0 - h), "w": w, "h": h}


def compute_layout(scene, crop, out_w, out_h):
    """Convert scene coordinates to the given crop and output pixel size."""
    cx0 = crop["x"]
    cy0 = crop["y"]
    cw = crop["w"]
    ch = crop["h"]
    full_w = out_w / cw
    full_h = out_h / ch

    dial = scene["dial"]
    # The dial and the parchment sit on whole pixels, so their fine lines and letters stay crisp
    dial_size = max(2, int(round(2.0 * dial["box_r"] * full_h)))
    box_r = dial_size / 2.0
    dial_cx = round(((dial["cx"] - cx0) / cw) * out_w - box_r) + box_r
    dial_cy = round(((dial["cy"] - cy0) / ch) * out_h - box_r) + box_r

    ch_cfg = scene["chamber"]
    ch_cx = ((ch_cfg["cx"] - cx0) / cw) * out_w
    ch_top_y = ((ch_cfg["top_y"] - cy0) / ch) * out_h
    ch_bot_y = ((ch_cfg["bot_y"] - cy0) / ch) * out_h
    hw_top = ch_cfg["half_w_top"] * full_w
    hw_bot = ch_cfg["half_w_bot"] * full_w
    pivot_y = ((ch_cfg["pivot_y"] - cy0) / ch) * out_h
    bob_y = ((ch_cfg["bob_y"] - cy0) / ch) * out_h
    bob_r = ch_cfg["bob_r"] * full_h
    rod_len = max(12.0, bob_y - pivot_y)
    # The pendulum SVG is 120x360 with its pivot at (60, 22) and bob at (60, 290); the box must match it exactly
    pend_k = rod_len / 268.0
    pend_w = 120.0 * pend_k
    pend_h = 360.0 * pend_k
    pend_x = ch_cx - 60.0 * pend_k
    pend_y = pivot_y - 22.0 * pend_k

    pl = scene["plaque"]
    pl_w = max(1, int(round((pl["w"] / cw) * out_w)))
    pl_h = max(1, int(round((pl["h"] / ch) * out_h)))
    pl_x = float(round(((pl["cx"] - pl["w"] * 0.5 - cx0) / cw) * out_w))
    pl_y = float(round(((pl["cy"] - pl["h"] * 0.5 - cy0) / ch) * out_h))

    return {
        "full_w": full_w,
        "full_h": full_h,
        "dial": {
            "cx": dial_cx,
            "cy": dial_cy,
            "x": dial_cx - box_r,
            "y": dial_cy - box_r,
            "w": 2.0 * box_r,
            "h": 2.0 * box_r,
        },
        "chamber": {
            "cx": ch_cx,
            "top_y": ch_top_y,
            "bot_y": ch_bot_y,
            "hw_top": hw_top,
            "hw_bot": hw_bot,
            "pivot_x": ch_cx,
            "pivot_y": pivot_y,
            "bob_y": bob_y,
            "bob_r": bob_r,
            "rod_len": rod_len,
            "pend_x": pend_x,
            "pend_y": pend_y,
            "pend_w": pend_w,
            "pend_h": pend_h,
            "max_angle_deg": ch_cfg["max_angle_deg"],
        },
        "plaque": {
            "x": pl_x,
            "y": pl_y,
            "w": pl_w,
            "h": pl_h,
        },
    }


def _chamber_arch_path(ch_px):
    cx = ch_px["cx"]
    top_y = ch_px["top_y"]
    bot_y = ch_px["bot_y"]
    hw_top = ch_px["hw_top"]
    hw_bot = ch_px["hw_bot"]
    shoulder_y = top_y + (bot_y - top_y) * 0.24
    return (
        f"M {cx - hw_bot:.2f} {bot_y:.2f} "
        f"L {cx - hw_top:.2f} {shoulder_y:.2f} "
        f"Q {cx - hw_top * 0.72:.2f} {top_y + 4.0:.2f} {cx:.2f} {top_y:.2f} "
        f"Q {cx + hw_top * 0.72:.2f} {top_y + 4.0:.2f} {cx + hw_top:.2f} {shoulder_y:.2f} "
        f"L {cx + hw_bot:.2f} {bot_y:.2f} Z"
    )


def build_chamber_mask_svg(scene, crop, out_w, out_h):
    """SVG of the alpha mask for the gothic-arched pendulum chamber."""
    layout = compute_layout(scene, crop, out_w, out_h)
    arch = _chamber_arch_path(layout["chamber"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {out_w:.2f} {out_h:.2f}">'
        f'<path d="{arch}" fill="#ffffff"/>'
        f"</svg>"
    )


def build_chamber_glass_svg(scene, crop, out_w, out_h):
    """SVG of the thin reflection and inner glow on the chamber glass."""
    layout = compute_layout(scene, crop, out_w, out_h)
    ch = layout["chamber"]
    arch = _chamber_arch_path(ch)
    cx = ch["cx"]
    top_y = ch["top_y"]
    bot_y = ch["bot_y"]
    hw = max(ch["hw_top"], ch["hw_bot"])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {out_w:.2f} {out_h:.2f}">
<defs>
  <clipPath id="archClip">
    <path d="{arch}"/>
  </clipPath>
  <linearGradient id="glassReflection" x1="0%" y1="0%" x2="100%" y2="100%">
    <stop offset="0%" stop-color="#e8e2ff" stop-opacity="0.16"/>
    <stop offset="42%" stop-color="#ffffff" stop-opacity="0.03"/>
    <stop offset="100%" stop-color="#ffdca8" stop-opacity="0.09"/>
  </linearGradient>
  <radialGradient id="chamberGlow" cx="50%" cy="68%" r="52%">
    <stop offset="0%" stop-color="#a855f7" stop-opacity="0.16"/>
    <stop offset="65%" stop-color="#3b0764" stop-opacity="0.05"/>
    <stop offset="100%" stop-color="#000000" stop-opacity="0"/>
  </radialGradient>
</defs>
<g clip-path="url(#archClip)">
  <rect x="{cx - hw:.2f}" y="{top_y:.2f}" width="{2 * hw:.2f}" height="{bot_y - top_y:.2f}" fill="url(#chamberGlow)"/>
  <polygon points="{cx - hw:.2f},{top_y:.2f} {cx + hw * 0.15:.2f},{top_y:.2f} {cx - hw * 0.35:.2f},{bot_y:.2f} {cx - hw:.2f},{bot_y:.2f}"
           fill="url(#glassReflection)"/>
</g>
</svg>"""


def build_pendulum_upright_svg(angle_deg=0.0):
    """SVG of the upright tower pendulum with its golden sun-and-crescent medallion."""
    # Fixed viewBox: (0..120) x (0..360); pivot=(60, 22), bob=(60, 290)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 360">
<defs>
  <radialGradient id="pBob" cx="38%" cy="32%" r="64%">
    <stop offset="0%" stop-color="#fff4cc"/>
    <stop offset="52%" stop-color="#dcae52"/>
    <stop offset="100%" stop-color="#6b4614"/>
  </radialGradient>
  <radialGradient id="pAura" cx="50%" cy="50%" r="50%">
    <stop offset="0%" stop-color="#fbbf24" stop-opacity="0.34"/>
    <stop offset="100%" stop-color="#fbbf24" stop-opacity="0"/>
  </radialGradient>
</defs>
<g transform="rotate({angle_deg:.2f} 60 22)">
  <circle cx="60" cy="290" r="54" fill="url(#pAura)"/>
  <path d="M 59.99 22 L 60.01 258" fill="none" stroke="#e2b862" stroke-width="5.2" stroke-linecap="round"/>
  <circle cx="60" cy="145" r="7.5" fill="url(#pBob)" stroke="#2c1b09" stroke-width="1.8"/>
  <g transform="translate(60, 290)">
    <polygon points="0,-45 8,-22 31,-31 22,-8 45,0 22,8 31,31 8,22 0,45 -8,22 -31,31 -22,8 -45,0 -22,-8 -31,-31 -8,-22"
             fill="#dcae52" stroke="#533710" stroke-width="1.5"/>
    <circle cx="0" cy="0" r="30" fill="url(#pBob)" stroke="#2a1908" stroke-width="3"/>
    <circle cx="0" cy="0" r="20" fill="none" stroke="#5a3b12" stroke-width="1.8" opacity="0.72"/>
    <path d="M -8 -11 A 13 13 0 1 0 11 8 A 10 10 0 1 1 -8 -11 Z" fill="#2d190b" opacity="0.78"/>
    <circle cx="-8" cy="-10" r="4.5" fill="#ffffff" opacity="0.5"/>
  </g>
</g>
</svg>"""


def build_hands_svg(dt, scene, show_seconds=True):
    """SVG of the gothic hour, minute and second hands at the centre of the tower dial."""
    dial = scene["dial"]
    box_r = max(0.001, dial["box_r"])
    r_hour = 100.0 * (dial["r_hour"] / box_r)
    r_min = 100.0 * (dial["r_min"] / box_r)
    r_sec = 100.0 * (dial["r_sec"] / box_r)

    sec = dt.second + dt.microsecond / 1_000_000.0
    minute = dt.minute + sec / 60.0
    hour = (dt.hour % 12) + minute / 60.0

    hour_deg = hour * 30.0
    min_deg = minute * 6.0
    sec_deg = dt.second * 6.0

    sec_svg = ""
    if show_seconds:
        sec_svg = f"""
  <g transform="rotate({sec_deg:.2f} 0 0)">
    <line x1="0" y1="{r_sec * 0.25:.1f}" x2="0" y2="-{r_sec:.1f}"
          stroke="#8c162b" stroke-width="2.2" stroke-linecap="round"/>
    <circle cx="0" cy="{r_sec * 0.21:.1f}" r="4.2" fill="#8c162b"/>
    <circle cx="0" cy="-{r_sec * 0.78:.1f}" r="2.8" fill="#d9a64e"/>
  </g>"""

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="-100 -100 200 200">
<defs>
  <filter id="hShadow" x="-25%" y="-25%" width="150%" height="150%">
    <feDropShadow dx="1.5" dy="2.2" stdDeviation="1.8" flood-color="#000000" flood-opacity="0.45"/>
  </filter>
  <linearGradient id="goldEdge" x1="0%" y1="0%" x2="100%" y2="100%">
    <stop offset="0%" stop-color="#fff0be"/>
    <stop offset="50%" stop-color="#d4a64a"/>
    <stop offset="100%" stop-color="#6e4b16"/>
  </linearGradient>
</defs>
<g filter="url(#hShadow)">
  <!-- Hour hand -->
  <g transform="rotate({hour_deg:.2f} 0 0)">
    <path d="M 0 {r_hour * 0.24:.1f} L -5.0 -{r_hour * 0.22:.1f} Q -8.5 -{r_hour * 0.62:.1f} 0 -{r_hour:.1f} Q 8.5 -{r_hour * 0.62:.1f} 5.0 -{r_hour * 0.22:.1f} Z"
          fill="#1b121c" stroke="url(#goldEdge)" stroke-width="1.6"/>
    <circle cx="0" cy="-{r_hour * 0.56:.1f}" r="3.2" fill="#e2ba64"/>
  </g>
  <!-- Minute hand -->
  <g transform="rotate({min_deg:.2f} 0 0)">
    <path d="M 0 {r_min * 0.22:.1f} L -3.8 -{r_min * 0.24:.1f} L -2.0 -{r_min * 0.88:.1f} L 0 -{r_min:.1f} L 2.0 -{r_min * 0.88:.1f} L 3.8 -{r_min * 0.24:.1f} Z"
          fill="#1b121c" stroke="url(#goldEdge)" stroke-width="1.3"/>
  </g>
  {sec_svg}
  <!-- Centre hub -->
  <circle cx="0" cy="0" r="8.2" fill="#1b121c" stroke="url(#goldEdge)" stroke-width="2.6"/>
  <circle cx="0" cy="0" r="3.2" fill="#fff0be"/>
</g>
</svg>"""


def build_second_hand_svg(scene):
    """Upright second hand; GL rotates it around the dial centre together with the pendulum."""
    r_sec = 100.0 * scene["dial"]["r_sec"] / max(0.001, scene["dial"]["box_r"])
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="-100 -100 200 200">
<line x1="0" y1="{r_sec * 0.25:.1f}" x2="0" y2="-{r_sec:.1f}" stroke="#000000" stroke-opacity="0.28" stroke-width="4.6" stroke-linecap="round"/>
<line x1="0" y1="{r_sec * 0.25:.1f}" x2="0" y2="-{r_sec:.1f}" stroke="#8c162b" stroke-width="2.4" stroke-linecap="round"/>
<circle cx="0" cy="{r_sec * 0.21:.1f}" r="4.2" fill="#8c162b"/>
<circle cx="0" cy="-{r_sec * 0.78:.1f}" r="2.8" fill="#d9a64e"/>
<circle cx="0" cy="0" r="8.2" fill="#1b121c" stroke="#d4a64a" stroke-width="2.6"/>
<circle cx="0" cy="0" r="3.2" fill="#fff0be"/>
</svg>"""


_INK = "#4a2c17"


def _weather_icon_svg(kind):
    """40x40 weather icon drawn in parchment ink (centre 0,0)."""
    cloud = (
        '<path d="M -15 9 Q -21 8 -19 1 Q -17 -5 -11 -4 Q -9 -13 0 -13 Q 8 -13 10 -5 Q 18 -6 18 2 Q 18 9 12 9 Z" '
        'fill="{fill}" stroke="' + _INK + '" stroke-width="2.2" stroke-linejoin="round"/>'
    )
    sun_rays = "".join(
        f'<line x1="0" y1="-14" x2="0" y2="-19.5" transform="rotate({a})"/>' for a in range(0, 360, 45)
    )
    icons = {
        "clear": f'<g stroke="#9a5410" stroke-width="2.8" stroke-linecap="round">{sun_rays}</g>'
                 '<circle r="10.5" fill="#e9a02c" stroke="#7a420e" stroke-width="2.2"/>',
        "moon": '<path d="M 6 -16 A 16.5 16.5 0 1 0 15 9 A 13 13 0 0 1 6 -16 Z" fill="#6d6fa8" '
                f'stroke="{_INK}" stroke-width="2.2" stroke-linejoin="round"/>'
                '<path d="M 13 -12 l 1.4 3.6 3.6 1.4 -3.6 1.4 -1.4 3.6 -1.4 -3.6 -3.6 -1.4 3.6 -1.4 Z" fill="#9a5410"/>',
        "cloudy": '<circle cx="8" cy="-9" r="8" fill="#e9a02c" stroke="#7a420e" stroke-width="1.8"/>'
                  + cloud.format(fill="#d9cdb8"),
        "overcast": f'<g transform="translate(0,2)">{cloud.format(fill="#bdb6ae")}</g>',
        "rain": f'<g transform="translate(0,-5)">{cloud.format(fill="#a9b3bf")}</g>'
                '<g stroke="#2f5f91" stroke-width="3" stroke-linecap="round">'
                '<path d="M -9 9 l -3 8 M 1 9 l -3 8 M 11 9 l -3 8"/></g>',
        "storm": f'<g transform="translate(0,-5)">{cloud.format(fill="#8b8799")}</g>'
                 '<path d="M 3 1 L -6 12 L 0 12 L -3 21 L 9 8 L 2 8 L 6 1 Z" fill="#e9a02c" stroke="#7a420e" stroke-width="1.4"/>',
        "snow": '<g stroke="#2f5f91" stroke-width="2.6" stroke-linecap="round">'
                + "".join(f'<path d="M 0 0 V -16 M -4.5 -14 L 0 -9.5 L 4.5 -14" fill="none" transform="rotate({a})"/>'
                          for a in range(0, 360, 60)) + "</g>",
        "fog": '<g stroke="#5d6675" stroke-width="3.2" stroke-linecap="round" fill="none">'
               '<path d="M -15 -9 q 7 -5 15 0 t 15 0 M -17 0 q 8 -5 17 0 t 17 0 M -13 9 q 7 -5 14 0 t 13 0"/></g>',
    }
    return icons.get(kind, icons["clear"])


_SCRIPT = "Z003, URW Chancery L, P052, Noto Serif Display, Noto Serif, DejaVu Serif, serif"
_UPRIGHT = "Noto Serif Display, Noto Serif, Noto Serif CJK SC, DejaVu Serif, serif"
_SCROLL_TOP, _SCROLL_BOTTOM, _SCROLL_ROOM = 30, 274, 324
_OWN_LINES, _OWN_ROOM = 9, 580            # most lines and height of the user's own text; the parchment then ends at the moon's lower edge


def _in_script(text):
    """The calligraphic font has no Arabic, Asian or Vietnamese letters; such a text is upright serif as a whole."""
    return all(c < "\u0590" for c in text if c.isalpha())


def _scroll_row(line, y, size, script, ink):
    family, style = (_SCRIPT, "italic") if script else (_UPRIGHT, "normal")
    return (f'<text x="204" y="{y:.1f}" text-anchor="middle" font-family="{family}" font-style="{style}" '
            f'font-weight="500" font-size="{size}" fill="{ink}" stroke="{ink}" stroke-width="1.6">{_plaque_text(line)}</text>\n')


def _signature_lines(text):
    """The three lines of the parchment, centred: the name large and dark, the rest smaller and red."""
    rows = []
    for line in text.split("\n"):
        named = any(name in line for name in ("Şener", "Seymenoğlu"))
        script = _in_script(line)
        size = _fit(line, 94 if named else 60 if script else 50, _SCROLL_ROOM, _SCRIPT if script else _UPRIGHT, 500, italic=script)
        rows.append((line, size, script, "#3a1d14" if named else "#9a2a26"))
    # Capitals rise about 0.68 and tails hang about 0.25 of the font size; what is left of the height goes between the lines
    top, bottom, out = _SCROLL_TOP, _SCROLL_BOTTOM, ""
    gap = min(22.0, (bottom - top - sum(0.93 * size for _l, size, *_ in rows)) / max(1, len(rows) - 1))
    y = (top + bottom - sum(0.93 * size for _l, size, *_ in rows) - gap * (len(rows) - 1)) / 2
    for line, size, script, ink in rows:
        out += _scroll_row(line, y + 0.68 * size, size, script, ink)
        y += 0.93 * size + gap
    return out


def _words(text):
    """[(word, what stands before it)]: "", " " or a new line. Chinese and Japanese may break between any two letters."""
    words, before = [], "\n"
    for c in text:
        if c in " \n":
            before = c if before != "\n" else before
            continue
        wide = unicodedata.east_asian_width(c) in "WF" and unicodedata.category(c) == "Lo" and not "\uac00" <= c <= "\ud7a3"
        if before or not words or wide:
            words.append([c, before])
        else:
            words[-1][0] += c
        before = ""
    parts = []
    for word, before in words:                      # an address or a very long word: in pieces, after a sign if it has one
        pieces = re.findall(r"[^/@_-]*[/@_-]+|[^/@_-]+", word) if len(word) > 18 else [word]
        for piece in pieces:
            step = math.ceil(len(piece) / math.ceil(len(piece) / 14)) if len(piece) > 18 else len(piece)
            for i in range(0, len(piece), step):
                parts.append((piece[i:i + step], before))
                before = ""
    return parts


def _split(words, widths, fixed, count):
    """Where to break the words into this many lines, so that the widest line is as narrow as it can be. fixed: breaks that must stay."""
    total = [0.0]
    for w in widths:
        total.append(total[-1] + w)
    best = {0: (0.0, [0])}
    for _ in range(count):
        after = {}
        for start, (cost, cuts) in best.items():
            wall = min((f for f in fixed if f > start), default=len(words))
            for end in range(start + 1, wall + 1):
                # The high power lets the widest line decide and still prefers lines of like length
                new = cost + ((total[end] - total[start]) / 1000.0) ** 8
                if end not in after or new < after[end][0]:
                    after[end] = new, [*cuts, end]
        best = after
    return best[len(words)][1] if len(words) in best else None


def _own_layout(text):
    """The user's own words: (lines, font size, in script?, height for the text). A long text makes the parchment longer instead of its letters tiny."""
    script, words = _in_script(text), _words(text)
    if sum(before == "\n" for _w, before in words) > _OWN_LINES:                # too many lines of their own
        words = [(w, " " if before == "\n" else before) for w, before in words]
    fixed = [i for i, (_w, before) in enumerate(words) if i and before == "\n"]
    family = _SCRIPT if script else _UPRIGHT

    def fit(line):
        return _fit(line, 999, _SCROLL_ROOM, family, 500, italic=script)

    widths = [1000.0 * _SCROLL_ROOM / fit((before if before == " " else "") + w) for w, before in words]
    layouts = []
    for count in range(len(fixed) + 1, min(_OWN_LINES, len(words)) + 1):
        cuts = _split(words, widths, fixed, count)
        if cuts:
            lines = ["".join((before if i else "") + w for i, (w, before) in enumerate(words[a:b])) for a, b in zip(cuts, cuts[1:])]
            layouts.append((lines, min(map(fit, lines))))

    def largest(cap, room, pitch, cost):
        """Fewer lines unless more make the letters clearly larger."""
        sized = [(lines, min(cap, wide, room / len(lines) / pitch)) for lines, wide in layouts]
        return max(sized, key=lambda row: round(row[1] * cost ** len(row[0]), 1))

    short = _SCROLL_BOTTOM - _SCROLL_TOP
    lines, size = largest(94 if script else 74, short, 1.0 if script else 1.2, 0.65 if fixed else 0.92)
    room, good, pitch = short, *((58, 1.1) if script else (48, 1.3))
    if size < good:
        long_lines, long_size = largest(good, _OWN_ROOM, pitch, 0.85 if fixed else 0.97)
        if long_size > size * 1.05:
            lines, size = long_lines, long_size
            room = max(short, len(lines) * pitch * size)
    return lines, math.floor(size * 10) / 10, script, round(room)


def _own_text(lines, size, script, room):
    rise, height = (0.68, 0.93) if script else (0.86, 1.14)
    gap = min(0.2 * size, (room - height * size * len(lines)) / max(1, len(lines) - 1))
    y = _SCROLL_TOP + (room - height * size * len(lines) - gap * (len(lines) - 1)) / 2
    return "".join(_scroll_row(line, y + rise * size + i * (height * size + gap), size, script, "#3a1d14") for i, line in enumerate(lines))


def build_signature_scroll_svg(text, own=""):
    """The parchment with the signature, or with the user's own words, hanging from the trumpet: (svg, height). It is 408 wide; the roll at
    the bottom takes 38 of the height, which is 324 unless the user's text is long (herald.py unrolls it by this ratio)."""
    layout = _own_layout(own) if own else None
    more = layout[3] - (_SCROLL_BOTTOM - _SCROLL_TOP) if layout else 0
    paper = 286 + more
    edge = " ".join(f"{x} {round(y * paper / 286)}" for x, y in ((390, 60), (395, 118), (389, 190), (394, 286), (14, 286), (19, 214), (13, 150), (18, 80)))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 408 {324 + more}">
<defs>
<linearGradient id="p" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#b99a68"/><stop offset=".10" stop-color="#ecd9b0"/><stop offset=".75" stop-color="#e8d2a4"/><stop offset="1" stop-color="#bd9c67"/></linearGradient>
<linearGradient id="r" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8d6b3d"/><stop offset=".35" stop-color="#f4e4bf"/><stop offset="1" stop-color="#7a5a32"/></linearGradient>
<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#8a5a16"/><stop offset=".4" stop-color="#ffe19a"/><stop offset="1" stop-color="#6d430d"/></linearGradient>
</defs>
<path d="M14 0 H394 L{edge} Z" fill="url(#p)"/>
<path d="M26 14 H382 V{paper} H26 Z" fill="none" stroke="#9a2a26" stroke-width="3" opacity=".75"/>
{_own_text(*layout) if layout else _signature_lines(text)}<rect x="10" y="{paper + 1}" width="388" height="35" rx="15" fill="url(#r)"/>
<rect x="0" y="{paper + 5}" width="20" height="27" rx="6" fill="url(#g)"/><rect x="388" y="{paper + 5}" width="20" height="27" rx="6" fill="url(#g)"/>
</svg>''', 324 + more


def _text_width(text):
    """Length of a text in average Latin letters: Chinese, Japanese and Korean ones are about twice as wide, vowel marks have no width."""
    return sum(0 if unicodedata.category(c) == "Mn" else 1.8 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def _fit(text, size, room, family, weight, spacing=0.0, italic=False):
    """The font size, made smaller if the text would be wider than the room it has. Measured with the fonts of this computer."""
    layout = Pango.Layout.new(PangoCairo.FontMap.get_default().create_context())
    font = Pango.FontDescription()
    font.set_family(family)
    font.set_weight(Pango.Weight(weight))
    if italic:
        font.set_style(Pango.Style.ITALIC)
    font.set_absolute_size(100 * Pango.SCALE)
    layout.set_font_description(font)
    layout.set_text(text, -1)
    width = layout.get_size()[0] / Pango.SCALE * size / 100 + spacing * len(text)
    return round(size * min(1.0, room / max(1.0, width)), 1)


def _plaque_text(text):
    """Escaped for SVG; Arabic and Hebrew are marked so that numbers and words keep their right-to-left order."""
    rtl = any(unicodedata.bidirectional(c) in ("R", "AL") for c in text)
    return xml_escape(f"\u202b{text}\u202c" if rtl else text)


def build_date_plaque_svg(parts, show_subline=True, subline_override=None, weather=None):
    """Writes the day, the date and a clear weather section on the lengthened parchment."""
    weekday_txt = _plaque_text(parts["weekday_upper"])
    date_txt = _plaque_text(parts["date_str"])
    sans, serif = "Inter, Noto Sans, sans-serif", "Noto Serif Display, URW Bookman, DejaVu Serif, serif"
    date_len = _text_width(parts["date_str"])
    date_size = 34 if date_len <= 14 else round(min(29.0, 448 / date_len), 1)
    date_size = _fit(parts["date_str"], date_size, 256, serif, 700)
    # Letters that join up (Arabic, Devanagari) must not be spaced out
    joined = any("\u0590" <= c <= "\u0dff" for c in parts["weekday_upper"])
    weekday_size = _fit(parts["weekday_upper"], 17, 240, sans, 800, 0 if joined else 3.2)
    spacing = 0 if joined else round(3.2 * weekday_size / 17, 2)

    sub_svg = ""
    if show_subline and weather is not None:
        temp = xml_escape(weather.get("temp") or "")
        label = weather.get("label") or ""
        meta = parts.get("meta") or " · ".join(t for t in (weather.get("city") or "", parts["time_24"]) if t)
        meta_size = max(8.5, min(15.5, 214 / max(1, _text_width(meta))))
        label_size = min(19.5, 180 / max(1, _text_width(label)))
        text_x = 160 if temp else 116
        label_size = _fit(label, label_size, 270 - text_x, "DejaVu Serif, URW Bookman, Noto Serif, serif", 700)
        meta_size = _fit(meta, meta_size, 270 - text_x, sans, 700)
        temp_svg = (
            f'<text x="88" y="144" font-family="Noto Serif Display, URW Bookman, DejaVu Serif, serif" '
            f'font-size="38" font-weight="700" fill="#1d110a">{temp}</text>' if temp else ""
        )
        sub_svg = f"""
  <path d="M 44 93 H 126 M 154 93 H 236" stroke="#6c4d2d" stroke-width="1.4" opacity="0.55"/>
  <path d="M 140 87 l 6 6 -6 6 -6 -6 Z" fill="#8a2a1c" opacity="0.85"/>
  <g transform="translate(63, 130) scale(1.02)">{_weather_icon_svg(weather.get("icon"))}</g>
  {temp_svg}
  <text x="{text_x}" y="127" font-family="DejaVu Serif, URW Bookman, Noto Serif, serif"
        font-size="{label_size:.1f}" font-weight="700" fill="#682018">{_plaque_text(label)}</text>
  <text x="{text_x}" y="147" font-family="Inter, Noto Sans, sans-serif" font-size="{meta_size:.1f}"
        font-weight="700" fill="#4a2c17">{_plaque_text(meta)}</text>"""
    elif show_subline:
        sub_source = subline_override if subline_override else f"{parts['time_24']}  •  {parts['week_str']}"
        sub_size = _fit(sub_source, 15 if _text_width(sub_source) > 24 else 18, 250, sans, 700)
        sub_svg = (
            f'<text x="140" y="130" text-anchor="middle" font-family="Inter, Noto Sans, sans-serif" '
            f'font-size="{sub_size}" font-weight="700" fill="#4a2c17">{_plaque_text(sub_source)}</text>'
        )

    shift = 0 if show_subline else 26
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 280 172">
  <text x="140" y="{28 + shift}" text-anchor="middle"
        font-family="Inter, Noto Sans, sans-serif" font-size="{weekday_size}"
        font-weight="800" letter-spacing="{spacing}" fill="#682018">{weekday_txt}</text>
  <line x1="48" y1="{37 + shift}" x2="232" y2="{37 + shift}" stroke="#6c4d2d" stroke-width="1.4" opacity="0.48"/>
  <text x="140" y="{72 + shift}" text-anchor="middle"
        font-family="Noto Serif Display, URW Bookman, DejaVu Serif, serif"
        font-size="{date_size}" font-weight="700" fill="#1d110a">{date_txt}</text>
  {sub_svg}
</svg>"""


def build_door_svg(part):
    """The small door that appears at the foot of the tower: 'frame' (stone arch + warm inner light) or 'leaf' (wooden door)."""
    arch = "M 14 156 V 58 Q 14 14 44 8 Q 74 14 74 58 V 156 Z"
    if part == "leaf":
        planks = "".join(f'<path d="M {x} 12 V 156" stroke="#2a1208" stroke-width="1.6" opacity="0.7"/>' for x in (29, 44, 59))
        return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="14 8 60 148">
<defs>
  <linearGradient id="wd" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#8d4f26"/><stop offset="0.5" stop-color="#6a3517"/><stop offset="1" stop-color="#3f1d0c"/>
  </linearGradient>
  <clipPath id="ac"><path d="{arch}"/></clipPath>
</defs>
<path d="{arch}" fill="url(#wd)"/>
<g clip-path="url(#ac)">{planks}
  <path d="M 14 62 H 56 M 14 126 H 56" stroke="#c79643" stroke-width="5" stroke-linecap="round"/>
  <path d="M 44 30 c -4 -7 -13 -2 -9 5 l 9 9 l 9 -9 c 4 -7 -5 -12 -9 -5 Z" fill="#a81c28" stroke="#e2b45a" stroke-width="1.6"/>
</g>
<circle cx="65" cy="96" r="4.2" fill="#f3cf77" stroke="#5a3b12" stroke-width="1.2"/>
<path d="{arch}" fill="none" stroke="#2a1208" stroke-width="2.4"/>
</svg>"""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 88 160">
<defs>
  <radialGradient id="in" cx="50%" cy="68%" r="70%">
    <stop offset="0" stop-color="#fff0b8"/><stop offset="0.4" stop-color="#f4a93f"/><stop offset="1" stop-color="#5b230a"/>
  </radialGradient>
  <linearGradient id="st" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="#7b7896"/><stop offset="0.5" stop-color="#5a5774"/><stop offset="1" stop-color="#37354e"/>
  </linearGradient>
</defs>
<path d="M 4 158 V 56 Q 4 6 44 0 Q 84 6 84 56 V 158 Z" fill="url(#st)" stroke="#1d1b2c" stroke-width="1.5"/>
<path d="M 4 96 H 14 M 4 126 H 14 M 74 96 H 84 M 74 126 H 84 M 8 44 L 18 48 M 80 44 L 70 48 M 24 14 L 30 22 M 64 14 L 58 22"
      stroke="#1d1b2c" stroke-width="1.8" opacity="0.8"/>
<path d="{arch}" fill="url(#in)"/>
<path d="{arch}" fill="none" stroke="#e2b45a" stroke-width="2.2"/>
</svg>"""


# Bell rope: 4 units per scene pixel; rope at (40, y), handle at y=700..776
_ROPE_BODY = """<defs>
  <linearGradient id="rope" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="#5c1420"/><stop offset="0.4" stop-color="#e2525c"/><stop offset="1" stop-color="#4a0d18"/>
  </linearGradient>
  <linearGradient id="grip" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="#7a5418"/><stop offset="0.38" stop-color="#fff0bc"/><stop offset="1" stop-color="#6a4513"/>
  </linearGradient>
</defs>
<rect x="33" y="108" width="14" height="598" fill="url(#rope)" stroke="#2b0810" stroke-width="2"/>
<path d="{twist}" stroke="#c79a4a" stroke-width="4" fill="none"/>
<path d="M 28 722 L 20 790 Q 40 800 60 790 L 52 722 Z" fill="url(#rope)" stroke="#2b0810" stroke-width="2"/>
<path d="M 30 740 V 790 M 40 740 V 794 M 50 740 V 790" stroke="#f0c25e" stroke-width="3"/>
<rect x="25" y="700" width="30" height="24" rx="8" fill="url(#grip)" stroke="#33200a" stroke-width="3"/>
""".replace("{twist}", " ".join(f"M 34 {y + 12} L 46 {y}" for y in range(110, 690, 22)))

_BRACKET_BODY = """<defs><radialGradient id="hub" cx="38%" cy="32%" r="70%">
  <stop offset="0" stop-color="#fff4cc"/><stop offset="0.5" stop-color="#dcae52"/><stop offset="1" stop-color="#6b4614"/>
</radialGradient></defs>
<path d="M 48 40 L 84 22 L 84 58 Z" fill="#b98a3a" stroke="#33200a" stroke-width="3"/>
<rect x="78" y="8" width="16" height="64" rx="5" fill="url(#hub)" stroke="#33200a" stroke-width="3"/>
<circle cx="86" cy="19" r="3.5" fill="#33200a"/><circle cx="86" cy="61" r="3.5" fill="#33200a"/>
<circle cx="40" cy="40" r="24" fill="url(#hub)" stroke="#33200a" stroke-width="4"/>
<circle cx="40" cy="40" r="7" fill="#33200a"/>
"""


def build_rope_svg():
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 108 80 692" preserveAspectRatio="none">{_ROPE_BODY}</svg>'


def build_bracket_svg():
    """The brass pulley that holds the rope to the tower; pulley centre (40, 40)."""
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 80">{_BRACKET_BODY}</svg>'


def build_firefly_glow_svg():
    """SVG of a soft golden radial light texture for the firefly glow."""
    return """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<defs>
  <radialGradient id="ff" cx="50%" cy="50%" r="50%">
    <stop offset="0%" stop-color="#fff8d6" stop-opacity="1.0"/>
    <stop offset="28%" stop-color="#fbbf24" stop-opacity="0.72"/>
    <stop offset="70%" stop-color="#f59e0b" stop-opacity="0.18"/>
    <stop offset="100%" stop-color="#f59e0b" stop-opacity="0"/>
  </radialGradient>
</defs>
<circle cx="32" cy="32" r="31" fill="url(#ff)"/>
</svg>"""


def build_pendulum_clipped_svg(scene, crop, out_w, out_h, angle_deg):
    """SVG of the tilted pendulum clipped to the arch, for CPU mode and headless PNG previews."""
    layout = compute_layout(scene, crop, out_w, out_h)
    ch = layout["chamber"]
    arch = _chamber_arch_path(ch)
    px = ch["pivot_x"]
    py = ch["pivot_y"]
    rod_len = ch["rod_len"]
    bob_r = ch["bob_r"]
    bob_y = py + rod_len
    scale_r = bob_r / 30.0
    sw = max(1.5, 4.2 * scale_r)
    mid_y = py + rod_len * 0.45
    kx, ky = layout["full_w"] / 2560.0, layout["full_h"] / 1440.0
    rope_x = ROPE_X * kx - crop["x"] * layout["full_w"]
    rope_y = ROPE_TOP * ky - crop["y"] * layout["full_h"]
    hub_y = ROPE_HUB_Y * ky - crop["y"] * layout["full_h"]
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {out_w:.2f} {out_h:.2f}">
<defs>
  <clipPath id="cpuArchClip">
    <path d="{arch}"/>
  </clipPath>
  <radialGradient id="pBobC" cx="38%" cy="32%" r="64%">
    <stop offset="0%" stop-color="#fff4cc"/>
    <stop offset="52%" stop-color="#dcae52"/>
    <stop offset="100%" stop-color="#6b4614"/>
  </radialGradient>
</defs>
<g clip-path="url(#cpuArchClip)">
  <g transform="rotate({angle_deg:.2f} {px:.2f} {py:.2f})">
    <path d="M {px:.2f} {py:.2f} L {px:.2f} {bob_y - bob_r * 0.85:.2f}"
          fill="none" stroke="#e2b862" stroke-width="{sw:.2f}" stroke-linecap="round"/>
    <circle cx="{px:.2f}" cy="{mid_y:.2f}" r="{4.5 * scale_r:.2f}" fill="url(#pBobC)" stroke="#2c1b09" stroke-width="1.2"/>
    <g transform="translate({px:.2f}, {bob_y:.2f}) scale({scale_r:.4f})">
      <polygon points="0,-45 8,-22 31,-31 22,-8 45,0 22,8 31,31 8,22 0,45 -8,22 -31,31 -22,8 -45,0 -22,-8 -31,-31 -8,-22"
               fill="#dcae52" stroke="#533710" stroke-width="1.5"/>
      <circle cx="0" cy="0" r="30" fill="url(#pBobC)" stroke="#2a1908" stroke-width="3"/>
      <circle cx="0" cy="0" r="20" fill="none" stroke="#5a3b12" stroke-width="1.8" opacity="0.72"/>
      <path d="M -8 -11 A 13 13 0 1 0 11 8 A 10 10 0 1 1 -8 -11 Z" fill="#2d190b" opacity="0.78"/>
      <circle cx="-8" cy="-10" r="4.5" fill="#ffffff" opacity="0.5"/>
    </g>
  </g>
  <g transform="translate({rope_x - 10.0 * kx:.2f} {rope_y:.2f}) scale({kx / 4.0:.4f} {ky / 4.0:.4f})">{_ROPE_BODY}</g>
</g>
<g transform="translate({rope_x - 10.0 * kx:.2f} {hub_y - 10.0 * ky:.2f}) scale({kx / 4.0:.4f} {ky / 4.0:.4f})">{_BRACKET_BODY}</g>
</svg>"""


def build_calibration_overlay_svg(scene, crop, out_w, out_h, selected="dial"):
    """Draw the dial, chamber and plaque alignment lines in --calibrate mode."""
    layout = compute_layout(scene, crop, out_w, out_h)
    d = layout["dial"]
    ch = layout["chamber"]
    pl = layout["plaque"]
    arch = _chamber_arch_path(ch)

    c_dial = "#22d3ee" if selected == "dial" else "#94a3b8"
    c_cham = "#22d3ee" if selected == "chamber" else "#94a3b8"
    c_plaq = "#22d3ee" if selected == "plaque" else "#94a3b8"

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {out_w:.2f} {out_h:.2f}">
  <circle cx="{d['cx']:.1f}" cy="{d['cy']:.1f}" r="{d['w']*0.35:.1f}" fill="none" stroke="{c_dial}" stroke-width="1.5" stroke-dasharray="4,3"/>
  <line x1="{d['cx']-14:.1f}" y1="{d['cy']:.1f}" x2="{d['cx']+14:.1f}" y2="{d['cy']:.1f}" stroke="{c_dial}" stroke-width="1.5"/>
  <line x1="{d['cx']:.1f}" y1="{d['cy']-14:.1f}" x2="{d['cx']:.1f}" y2="{d['cy']+14:.1f}" stroke="{c_dial}" stroke-width="1.5"/>

  <path d="{arch}" fill="none" stroke="{c_cham}" stroke-width="1.5" stroke-dasharray="4,3"/>
  <circle cx="{ch['pivot_x']:.1f}" cy="{ch['pivot_y']:.1f}" r="4" fill="{c_cham}"/>

  <rect x="{pl['x']:.1f}" y="{pl['y']:.1f}" width="{pl['w']:.1f}" height="{pl['h']:.1f}" fill="none" stroke="{c_plaq}" stroke-width="1.5" stroke-dasharray="4,3"/>
</svg>"""


def build_floating_lantern_svg():
    """SVG of a warmly lit sky lantern for the evening and night sky (96x128 aspect)."""
    return """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 128">
<defs>
  <radialGradient id="lanternAura" cx="50%" cy="52%" r="48%">
    <stop offset="0%" stop-color="#ffd27d" stop-opacity="0.58"/>
    <stop offset="42%" stop-color="#ff9933" stop-opacity="0.24"/>
    <stop offset="100%" stop-color="#ff7700" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="lanternBody" x1="0%" y1="0%" x2="0%" y2="100%">
    <stop offset="0%" stop-color="#d96b1f"/>
    <stop offset="35%" stop-color="#ffb84d"/>
    <stop offset="68%" stop-color="#ffe799"/>
    <stop offset="100%" stop-color="#e07b24"/>
  </linearGradient>
  <radialGradient id="lanternCore" cx="50%" cy="66%" r="36%">
    <stop offset="0%" stop-color="#ffffff" stop-opacity="0.96"/>
    <stop offset="50%" stop-color="#ffe38c" stop-opacity="0.72"/>
    <stop offset="100%" stop-color="#ff9c2a" stop-opacity="0"/>
  </radialGradient>
</defs>
  <circle cx="48" cy="66" r="46" fill="url(#lanternAura)"/>
  <!-- Lantern body (paper/glass silhouette, slightly wider at the top) -->
  <path d="M 33 40 Q 48 35 63 40 L 60 84 Q 48 88 36 84 Z"
        fill="url(#lanternBody)" stroke="#5c2d10" stroke-width="1.4" opacity="0.95"/>
  <!-- Warm glow of the flame inside -->
  <ellipse cx="48" cy="68" rx="12" ry="15" fill="url(#lanternCore)"/>
  <!-- Dark bronze frame, top and bottom -->
  <ellipse cx="48" cy="39.5" rx="15" ry="3.2" fill="#3a1c0c" stroke="#8c4d1e" stroke-width="1"/>
  <ellipse cx="48" cy="84.5" rx="12" ry="2.8" fill="#32170a" stroke="#8c4d1e" stroke-width="1"/>
  <path d="M 43 84 L 53 84" stroke="#ffd27d" stroke-width="1.2" opacity="0.8"/>
</svg>"""
