"""The big parchment: a click on the one under the clock brings it to the front, with the detailed weather and a calendar.

Here are its picture (SVG), its buttons and its flight; app.py keeps its state and gl_engine.py draws it.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
import math
import random

from . import holiday, i18n
from .i18n import tr
from .layers import _fit, _plaque_text, _weather_icon_svg
from .weather import map_wmo_code

WIDTH, HEIGHT = 1312, 800                     # the picture's own units
HOME = (1161.0, 889.0, 243.0, 148.0)          # the painted parchment in the 2560x1440 scene: x, y, width, height
OPEN_SECONDS, CLOSE_SECONDS = 0.85, 0.50
BUTTONS = {                                   # name: x, y, width, height
    "year-": (712, 66, 42, 44), "month-": (758, 66, 42, 44), "month+": (1098, 66, 42, 44), "year+": (1144, 66, 42, 44),
    "today": (712, 694, 160, 42), "close": (1026, 694, 160, 42),
}
_SERIF = "Noto Serif Display, URW Bookman, DejaVu Serif, serif"
_SANS = "Inter, Noto Sans, sans-serif"
_INK, _DARK, _RED, _BLUE = "#4a2c17", "#1d110a", "#7a2018", "#2f5f91"


def _text(x, y, text, size, room, ink=_INK, family=_SANS, weight=700, anchor="middle"):
    size = _fit(text, size, room, family, weight)
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
            f'fill="{ink}">{_plaque_text(text)}</text>\n')


def _icon(x, y, scale, code, by_day=True):
    kind, label = map_wmo_code(code)
    if kind == "clear" and not by_day:
        kind = "moon"
    elif label == "Overcast" or (kind == "cloudy" and not by_day):
        kind = "overcast"
    return f'<g transform="translate({x},{y}) scale({scale})">{_weather_icon_svg(kind)}</g>\n'


def _drop(x, y, percent):
    """A raindrop and the chance of rain; nothing when it will stay dry."""
    if not percent or percent < 5:
        return ""
    return (f'<path d="M {x - 21} {y - 13} q 5.5 7 5.5 10 a 5.5 5.5 0 0 1 -11 0 q 0 -3 5.5 -10 Z" fill="{_BLUE}"/>'
            + _text(x - 11, y, f"{round(percent)}%", 15, 42, _BLUE, anchor="start"))


def _rule(x0, x1, y):
    return f'<path d="M {x0} {y} H {x1}" stroke="#6c4d2d" stroke-width="1.6" opacity="0.45"/>\n'


def _paper():
    """The same parchment as the painted one: worn edges between two wooden rolls."""
    rnd = random.Random(7)
    top = [(x, 44 + rnd.uniform(-3.5, 3.5) + (7 if rnd.random() < 0.12 else 0)) for x in range(70, 1250, 17)]
    bottom = [(x, 756 + rnd.uniform(-3.5, 3.5) - (8 if rnd.random() < 0.12 else 0)) for x in range(1242, 60, -17)]
    edge = "M " + " L ".join(f"{x} {y:.1f}" for x, y in top + bottom) + " Z"
    stains = "".join(
        f'<ellipse cx="{rnd.randint(120, 1190)}" cy="{rnd.randint(80, 720)}" rx="{rnd.randint(50, 170)}" ry="{rnd.randint(30, 100)}" '
        f'fill="url(#stain)" opacity="{rnd.uniform(0.10, 0.24):.3f}"/>' for _ in range(16))
    roll = "".join(f'''<g transform="translate({x},0)">
<rect x="-14" y="8" width="28" height="22" rx="8" fill="url(#brass)"/><rect x="-14" y="770" width="28" height="22" rx="8" fill="url(#brass)"/>
<rect x="-36" y="36" width="72" height="728" rx="13" fill="url(#roll)"/>
<rect x="-41" y="26" width="82" height="24" rx="9" fill="url(#brass)"/><rect x="-41" y="750" width="82" height="24" rx="9" fill="url(#brass)"/>
<path d="M -36 58 H 36 M -36 742 H 36" stroke="#4d2d12" stroke-width="3" opacity=".55"/></g>''' for x in (58, 1254))
    return f'''<defs>
<radialGradient id="sheet" cx=".5" cy=".48" r=".72"><stop offset="0" stop-color="#efdfb9"/><stop offset=".62" stop-color="#e5cfa0"/><stop offset=".88" stop-color="#cba871"/><stop offset="1" stop-color="#a67a45"/></radialGradient>
<radialGradient id="stain"><stop offset="0" stop-color="#a87b42"/><stop offset=".7" stop-color="#a87b42" stop-opacity=".6"/><stop offset="1" stop-color="#a87b42" stop-opacity="0"/></radialGradient>
<clipPath id="cut"><path d="{edge}"/></clipPath>
<linearGradient id="roll" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#6b4722"/><stop offset=".16" stop-color="#b98f58"/><stop offset=".45" stop-color="#f0ddb2"/><stop offset=".78" stop-color="#b48a54"/><stop offset="1" stop-color="#54351a"/></linearGradient>
<linearGradient id="brass" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#3f2410"/><stop offset=".35" stop-color="#c08a45"/><stop offset=".5" stop-color="#e9bf78"/><stop offset="1" stop-color="#3a200d"/></linearGradient>
<linearGradient id="fall" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#4d2f12" stop-opacity=".55"/><stop offset="1" stop-color="#4d2f12" stop-opacity="0"/></linearGradient>
<linearGradient id="heat" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#4c7fae"/><stop offset=".55" stop-color="#d9a441"/><stop offset="1" stop-color="#b8492c"/></linearGradient>
</defs>
<path d="{edge}" fill="url(#sheet)" stroke="#7c5529" stroke-width="3"/><g clip-path="url(#cut)">{stains}</g>
<rect x="92" y="48" width="34" height="704" fill="url(#fall)"/><rect x="-1220" y="48" width="34" height="704" fill="url(#fall)" transform="scale(-1,1)"/>
{roll}
'''


def _weather(weather, now):
    """Left half: now, the next 24 hours and the week."""
    parts = i18n.format_clock_parts(now)
    out = _text(135, 88, parts["weekday_upper"], 21, 530, _RED, weight=800, anchor="start")
    out += _text(135, 134, parts["date_str"], 42, 530, _DARK, _SERIF, anchor="start") + _rule(135, 668, 154)
    if weather is None or weather.temp_c is None:
        return out + _text(400, 420, tr("The forecast has not arrived yet"), 26, 500, _INK, _SERIF)
    here = weather.local_now()
    out += _icon(188, 222, 2.3, weather.wmo_code, weather.is_day) if weather.source == "open-meteo" else ""
    out += _text(250, 248, f"{round(weather.temp_c)}°", 78, 150, _DARK, _SERIF, anchor="start")
    out += _text(412, 200, tr(weather.label), 29, 256, _RED, _SERIF, anchor="start")
    out += _text(412, 228, weather.city, 20, 256, anchor="start") if weather.city else ""
    if weather.feels_c is not None:
        out += _text(412, 255, tr("Feels like {temp}", temp=f"{round(weather.feels_c)}°"), 18, 256, weight=500, anchor="start")
    facts = [(tr("Humidity"), f"{round(weather.humidity)}%" if weather.humidity is not None else ""),
             (tr("Wind"), tr("{speed} km/h", speed=round(weather.wind_kmh)) if weather.wind_kmh is not None else ""),
             (tr("Sunrise"), weather.sunrise[11:16]), (tr("Sunset"), weather.sunset[11:16])]
    for i, (name, value) in enumerate(facts):
        if value:
            out += _text(201 + i * 133, 300, name, 15, 126, weight=500) + _text(201 + i * 133, 325, value, 21, 126, _DARK)
    out += _rule(135, 668, 346)

    hour = here.replace(minute=0, second=0, microsecond=0)
    hours = [row for row in weather.hours if datetime.fromisoformat(row[0]) >= hour][::3][:8]
    for i, (when, temp, code, rain, by_day) in enumerate(hours):
        x = 168 + i * 66.7
        out += _text(x, 374, when[11:16], 16, 62, weight=500) + _icon(x, 407, 0.92, code, by_day != 0)
        out += _text(x + 2, 454, f"{round(temp)}°", 21, 62, _DARK) + _drop(x + 4, 475, rain)
    out += _rule(135, 668, 490) if hours else ""

    days = [row for row in weather.days if date.fromisoformat(row[0][:10]) >= here.date()]
    if days:
        low, high = min(row[3] for row in days), max(row[2] for row in days)
        span, names = max(1.0, high - low), i18n.weekday_names_short()
        for i, (when, code, warm, cold, rain) in enumerate(days):
            y, day = 518 + i * 32, date.fromisoformat(when[:10])
            out += _text(135, y, tr("Today") if day == here.date() else names[day.weekday()], 18, 84, anchor="start")
            out += _icon(243, y - 6, 0.68, code) + _drop(306, y, rain)
            x0, x1 = 408 + 200 * (cold - low) / span, 408 + 200 * (warm - low) / span
            out += _text(396, y, f"{round(cold)}°", 18, 50, anchor="end", weight=500) + _text(664, y, f"{round(warm)}°", 18, 50, _DARK, anchor="end")
            out += (f'<rect x="408" y="{y - 10}" width="200" height="8" rx="4" fill="#6c4d2d" opacity=".18"/>'
                    f'<svg x="{x0:.1f}" y="{y - 10}" width="{max(8.0, x1 - x0):.1f}" height="8" viewBox="{x0:.1f} 0 {max(8.0, x1 - x0):.1f} 8">'
                    f'<rect x="408" y="0" width="200" height="8" fill="url(#heat)"/></svg>')
    else:
        out += _text(400, 560, tr("The forecast has not arrived yet"), 22, 500, _INK, _SERIF)
    if weather.updated_ts:
        out += _text(400, 738, tr("Updated {time}", time=datetime.fromtimestamp(weather.updated_ts).strftime("%H:%M")), 14, 400, weight=500)
    return out


def named_days(year, month, mode, country):
    """The holidays of a month: {day number: name}."""
    if mode == "off":
        return {}
    code, found = holiday.detect_country() if country == "auto" else country, {}
    day = date(year, month, 1)
    while day.month == month:
        fest = holiday.festival_on(day, code)
        name = fest.title if fest else ""
        if fest and fest.theme == "newyear":
            name = {(1, 1): "New Year", (12, 31): "New Year's Eve"}.get((day.month, day.day), "")
        if name:
            found[day.day] = tr(name)
        day += timedelta(days=1)
    return found


def _calendar(year, month, today, named):
    """Right half: a month with week numbers and its holidays."""
    out = _text(949, 100, i18n.month_heading(year, month), 31, 284, _DARK, _SERIF)
    for key, sign in (("year-", "«"), ("month-", "‹"), ("month+", "›"), ("year+", "»")):
        x, _y, w, _h = BUTTONS[key]
        out += _text(x + w / 2, 99, sign, 34, 40, _RED, _SERIF)
    out += _rule(712, 1186, 118)

    def column(i):                                     # 0 is the week number; Arabic reads the week from the right
        return 742 + 59.2 * (7 - i if i18n.is_rtl() else i)
    for i, name in enumerate(i18n.weekday_names_short(), 1):
        out += _text(column(i), 148, name, 17, 56, _RED)
    first = date(year, month, 1)
    first -= timedelta(days=first.weekday())
    for row in range(6):
        y = 192 + row * 59
        week = first + timedelta(weeks=row)
        out += _text(column(0), y, str(week.isocalendar()[1]), 14, 40, "#8a6a42", weight=500)
        for i in range(7):
            day, x = week + timedelta(days=i), column(i + 1)
            here = day.month == month
            if day == today:
                out += f'<circle cx="{x}" cy="{y - 8}" r="22" fill="{_RED}"/>'
            elif here and day.day in named:
                out += f'<circle cx="{x}" cy="{y - 8}" r="21" fill="none" stroke="#b3541e" stroke-width="2.4"/>'
            ink = "#fbeecb" if day == today else "#b2925f" if not here else _RED if i == 6 else _DARK
            out += _text(x, y, str(day.day), 23, 50, ink, weight=700 if here else 500)
    out += _rule(712, 1186, 518)

    rows = []                                          # days in a row with the same name share a line
    for day, name in named.items():
        if rows and rows[-1][2] == name and rows[-1][1] == day - 1:
            rows[-1][1] = day
        else:
            rows.append([day, day, name])
    for i, (start, end, name) in enumerate(rows[:5]):
        y = 549 + i * 29
        out += _text(748, y, str(start) if start == end else f"{start}–{end}", 20, 70, "#b3541e") + _text(796, y, name, 20, 388, anchor="start")

    for key, label in (("today", tr("Today")), ("close", tr("Close"))):
        x, y, w, h = BUTTONS[key]
        out += (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="#f3e4c0" fill-opacity=".55" stroke="{_RED}" stroke-width="2"/>'
                + _text(x + w / 2, y + 28, label, 19, w - 16, _RED))
    return out


def build_sheet_svg(now, weather, year, month, holiday_mode="auto", country="auto"):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}">{_paper()}{_weather(weather, now)}'
            '<path d="M 690 74 V 726" stroke="#6c4d2d" stroke-width="1.6" opacity=".4"/>'
            f'<path d="M 690 392 l 7 8 -7 8 -7 -8 Z" fill="{_RED}" opacity=".85"/>'
            f'{_calendar(year, month, now.date(), named_days(year, month, holiday_mode, country))}</svg>')


def place(out_w, out_h):
    """Where the open parchment rests on a screen of this size: x, y, width, height in whole pixels."""
    w = min(out_w * 0.92, out_h * 0.84 * WIDTH / HEIGHT)
    w, h = round(w), round(w * HEIGHT / WIDTH)
    return round((out_w - w) / 2), round((out_h - h) / 2), w, h


def button_at(x, y, rest):
    """The button under a point of the screen; "sheet" for the rest of the parchment, None outside it."""
    left, top, w, h = rest
    x, y = (x - left) * WIDTH / w, (y - top) * HEIGHT / h
    for key, (bx, by, bw, bh) in BUTTONS.items():
        if bx <= x < bx + bw and by <= y < by + bh:
            return key
    return "sheet" if 0 <= x < WIDTH and 0 <= y < HEIGHT else None


def flight(p, home, rest):
    """Between the tower (p = 0) and the front (p = 1): (x, y, width, height), billow, darkness behind it, opacity, brightness."""
    k = p * p * (3.0 - 2.0 * p)
    size = home[2] * (rest[2] / home[2]) ** k                             # by ratio: it seems to come closer at an even speed
    size *= 1.0 + 0.045 * math.sin(math.pi * min(1.0, max(0.0, (p - 0.55) / 0.45))) * k
    near = (size - home[2]) / max(1.0, rest[2] - home[2])
    cx = home[0] + home[2] / 2 + (rest[0] + rest[2] / 2 - home[0] - home[2] / 2) * near
    cy = home[1] + home[3] / 2 + (rest[1] + rest[3] / 2 - home[1] - home[3] / 2) * near
    if p >= 1.0:
        return tuple(map(float, rest)), 0.0, 0.55, 1.0, 1.0
    h = size * rest[3] / rest[2]
    return (cx - size / 2, cy - h / 2, size, h), 0.13 * math.sin(math.pi * p), 0.55 * k, min(1.0, p / 0.12), 0.72 + 0.28 * k
