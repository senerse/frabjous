"""Time-of-day solar astronomy, lunar phase, and weather state for GPU shaders."""

from __future__ import annotations

import datetime
import math
from typing import Any

from .i18n import tr
from .weather import VALID_WEATHER_MODES, WeatherData

TIME_MODES = (
    ("auto", "Automatic (Real Time)"),
    ("morning", "Morning (Sunrise)"),
    ("noon", "Noon (Sunny)"),
    ("evening", "Evening (Sunset)"),
    ("night", "Night (Moonlight)"),
)

VALID_TIME_MODES = tuple(k for k, _ in TIME_MODES)


# Solar-elevation keyframes:
# (elev_deg, sky_top, sky_mid, sky_horiz, sky_replace, fg_tint, fg_bright, sun_int, sun_col, stars, moon_vis, candle)
_ELEV_KEYFRAMES = (
    (-14.0, (0.05, 0.06, 0.20), (0.12, 0.12, 0.34), (0.20, 0.18, 0.42), 0.06, (0.94, 0.96, 1.06), 0.96, 0.00, (1.00, 0.70, 0.40), 0.92, 1.00, 1.00),
    (-6.0,  (0.08, 0.09, 0.28), (0.22, 0.16, 0.40), (0.42, 0.24, 0.44), 0.58, (0.97, 0.96, 1.03), 0.99, 0.00, (0.95, 0.48, 0.28), 0.52, 0.88, 0.96),
    (-3.2,  (0.17, 0.14, 0.38), (0.58, 0.26, 0.42), (0.95, 0.44, 0.24), 0.86, (1.06, 0.95, 0.88), 1.02, 0.00, (1.00, 0.50, 0.24), 0.18, 0.48, 0.90),
    (-0.6,  (0.20, 0.24, 0.50), (0.58, 0.38, 0.52), (0.98, 0.56, 0.32), 0.90, (1.08, 0.98, 0.90), 1.05, 0.00, (1.00, 0.68, 0.34), 0.04, 0.12, 0.12),
    (0.5,   (0.18, 0.34, 0.66), (0.52, 0.52, 0.68), (0.96, 0.72, 0.50), 0.91, (1.08, 1.02, 0.94), 1.07, 0.65, (1.00, 0.76, 0.44), 0.00, 0.00, 0.00),
    (7.0,   (0.16, 0.42, 0.78), (0.42, 0.62, 0.88), (0.84, 0.84, 0.90), 0.92, (1.08, 1.05, 0.98), 1.08, 0.88, (1.00, 0.86, 0.60), 0.00, 0.00, 0.00),
    (18.0,  (0.14, 0.43, 0.82), (0.36, 0.65, 0.92), (0.76, 0.87, 0.96), 0.93, (1.08, 1.06, 1.01), 1.13, 0.96, (1.00, 0.92, 0.72), 0.00, 0.00, 0.00),
    (38.0,  (0.12, 0.44, 0.84), (0.34, 0.66, 0.94), (0.72, 0.88, 0.98), 0.94, (1.08, 1.08, 1.04), 1.18, 1.00, (1.00, 0.96, 0.82), 0.00, 0.00, 0.00),
)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp3(a: tuple[float, float, float], b: tuple[float, float, float], t: float) -> tuple[float, float, float]:
    return (_lerp(a[0], b[0], t), _lerp(a[1], b[1], t), _lerp(a[2], b[2], t))


def _smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def resolve_effective_weather(weather_mode: str, live_weather: WeatherData | None) -> str:
    if weather_mode in VALID_WEATHER_MODES and weather_mode != "auto":
        return weather_mode
    if live_weather is not None and live_weather.condition in VALID_WEATHER_MODES:
        return live_weather.condition
    return "clear"


def _resolve_local_datetime_and_tz(
    dt: datetime.datetime,
    live_weather: WeatherData | None,
) -> tuple[datetime.datetime, float, float]:
    """Resolve target location's local datetime, UTC offset (hours), and UTC timestamp."""
    if dt.tzinfo is not None:
        utc_ts = dt.timestamp()
        if live_weather is not None and live_weather.utc_offset_seconds is not None:
            tz = datetime.timezone(datetime.timedelta(seconds=int(live_weather.utc_offset_seconds)))
            local_dt = dt.astimezone(tz)
            tz_hours = live_weather.utc_offset_seconds / 3600.0
        else:
            local_dt = dt
            off = dt.utcoffset()
            tz_hours = (off.total_seconds() / 3600.0) if off is not None else 0.0
        return local_dt, tz_hours, utc_ts

    local_dt = dt
    if live_weather is not None and live_weather.utc_offset_seconds is not None:
        tz_hours = live_weather.utc_offset_seconds / 3600.0
    else:
        off = dt.astimezone().utcoffset()
        tz_hours = (off.total_seconds() / 3600.0) if off is not None else 0.0
    tz = datetime.timezone(datetime.timedelta(seconds=round(tz_hours * 3600.0)))
    utc_ts = dt.replace(tzinfo=tz).timestamp()
    return local_dt, tz_hours, utc_ts


def _solar_decl_and_eqtime(doy: int, hour: float = 12.0) -> tuple[float, float]:
    gamma = (2.0 * math.pi / 365.0) * (doy - 1 + (hour - 12.0) / 24.0)
    eqtime = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2.0 * gamma)
        - 0.040849 * math.sin(2.0 * gamma)
    )
    decl = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2.0 * gamma)
        + 0.000907 * math.sin(2.0 * gamma)
        - 0.002697 * math.cos(3.0 * gamma)
        + 0.00148 * math.sin(3.0 * gamma)
    )
    return decl, eqtime


def _parse_iso_hour(iso_str: str, expected_date: str) -> float | None:
    if not iso_str or not iso_str.startswith(expected_date) or "T" not in iso_str:
        return None
    try:
        t_part = iso_str.split("T", 1)[1]
        hh, mm = t_part.split(":", 2)[:2]
        return int(hh) + int(mm) / 60.0
    except (ValueError, IndexError):
        return None


def compute_solar_times(
    local_dt: datetime.datetime,
    lat: float,
    lon: float,
    tz_hours: float,
    live_weather: WeatherData | None = None,
) -> tuple[float, float, float]:
    """Return (sunrise_hour, solar_noon_hour, sunset_hour) in local fractional hours."""
    doy = local_dt.timetuple().tm_yday
    decl, eqtime = _solar_decl_and_eqtime(doy, 12.0)
    solar_noon = (720.0 - 4.0 * lon - eqtime + 60.0 * tz_hours) / 60.0
    lat_clamped = max(-89.5, min(89.5, lat))
    lat_r = math.radians(lat_clamped)
    denom = max(1e-6, math.cos(lat_r) * math.cos(decl))
    cos_ha = (math.cos(math.radians(90.833)) / denom) - math.tan(lat_r) * math.tan(decl)
    cos_ha = max(-0.99, min(0.99, cos_ha))
    half_day = math.degrees(math.acos(cos_ha)) / 15.0
    sunrise_h = solar_noon - half_day
    sunset_h = solar_noon + half_day

    if live_weather is not None and live_weather.sunrise and live_weather.sunset:
        date_str = local_dt.strftime("%Y-%m-%d")
        sr = _parse_iso_hour(live_weather.sunrise, date_str)
        ss = _parse_iso_hour(live_weather.sunset, date_str)
        if sr is not None and ss is not None and ss > sr:
            sunrise_h = sr
            sunset_h = ss
            solar_noon = 0.5 * (sr + ss)

    return sunrise_h, solar_noon, sunset_h


def compute_solar_elevation(
    local_dt: datetime.datetime,
    hour: float,
    lat: float,
    lon: float,
    tz_hours: float,
) -> float:
    """Return NOAA solar elevation angle in degrees."""
    doy = local_dt.timetuple().tm_yday
    decl, eqtime = _solar_decl_and_eqtime(doy, hour)
    lat_r = math.radians(max(-89.5, min(89.5, lat)))
    true_solar_min = (hour * 60.0 + eqtime + 4.0 * lon - 60.0 * tz_hours) % 1440.0
    ha = math.radians((true_solar_min / 4.0) - 180.0)
    cos_zen = math.sin(lat_r) * math.sin(decl) + math.cos(lat_r) * math.cos(decl) * math.cos(ha)
    cos_zen = max(-1.0, min(1.0, cos_zen))
    return 90.0 - math.degrees(math.acos(cos_zen))


def compute_lunar_phase(utc_ts: float) -> tuple[float, float]:
    """Return (phase 0..1 where 0=New/0.5=Full, illuminated fraction 0..1)."""
    # The Moon speeds up and slows down on its orbit: the mean angle from the Sun plus the largest corrections (Meeus, ch. 48)
    centuries = (utc_ts / 86400.0 + 2440587.5 - 2451545.0) / 36525.0
    d = 297.8501921 + 445267.1114034 * centuries
    sun = math.radians(357.5291092 + 35999.0502909 * centuries)
    moon = math.radians(134.9633964 + 477198.8675055 * centuries)
    d2 = math.radians(2.0 * d)
    angle = (d + 6.289 * math.sin(moon) - 2.100 * math.sin(sun) + 1.274 * math.sin(d2 - moon)
             + 0.658 * math.sin(d2) + 0.214 * math.sin(2.0 * moon) + 0.110 * math.sin(math.radians(d)))
    phase = (angle / 360.0) % 1.0
    illum = 0.5 * (1.0 - math.cos(2.0 * math.pi * phase))
    return phase, illum


def _interp_elev_keyframes(elev_deg: float) -> tuple:
    if elev_deg <= _ELEV_KEYFRAMES[0][0]:
        return _ELEV_KEYFRAMES[0][1:]
    if elev_deg >= _ELEV_KEYFRAMES[-1][0]:
        return _ELEV_KEYFRAMES[-1][1:]

    k0 = _ELEV_KEYFRAMES[0]
    k1 = _ELEV_KEYFRAMES[-1]
    for i in range(len(_ELEV_KEYFRAMES) - 1):
        if _ELEV_KEYFRAMES[i][0] <= elev_deg <= _ELEV_KEYFRAMES[i + 1][0]:
            k0 = _ELEV_KEYFRAMES[i]
            k1 = _ELEV_KEYFRAMES[i + 1]
            break

    span = max(1e-5, k1[0] - k0[0])
    t = _smoothstep((elev_deg - k0[0]) / span)
    return (
        _lerp3(k0[1], k1[1], t),
        _lerp3(k0[2], k1[2], t),
        _lerp3(k0[3], k1[3], t),
        _lerp(k0[4], k1[4], t),
        _lerp3(k0[5], k1[5], t),
        _lerp(k0[6], k1[6], t),
        _lerp(k0[7], k1[7], t),
        _lerp3(k0[8], k1[8], t),
        _lerp(k0[9], k1[9], t),
        _lerp(k0[10], k1[10], t),
        _lerp(k0[11], k1[11], t),
    )


def compute_atmosphere(
    dt: datetime.datetime,
    time_mode: str = "auto",
    weather_mode: str = "auto",
    live_weather: WeatherData | None = None,
) -> dict[str, Any]:
    """Compute timezone-accurate atmospheric parameters for GPU shaders."""
    local_dt, tz_hours, utc_ts = _resolve_local_datetime_and_tz(dt, live_weather)

    if live_weather is not None and (abs(live_weather.lat) > 0.01 or abs(live_weather.lon) > 0.01):
        lat = float(live_weather.lat)
        lon = float(live_weather.lon)
    else:
        lat = 39.0
        lon = tz_hours * 15.0

    sunrise_h, solar_noon_h, sunset_h = compute_solar_times(local_dt, lat, lon, tz_hours, live_weather)
    day_span = max(1.0, sunset_h - sunrise_h)

    if time_mode in ("morning", "noon", "evening", "night"):
        resolved_time = time_mode
        if time_mode == "morning":
            hour = (sunrise_h + 0.14 * day_span) % 24.0
            elev_deg = compute_solar_elevation(local_dt, hour, lat, lon, tz_hours)
            elev_deg = max(elev_deg, 10.0)
        elif time_mode == "noon":
            hour = solar_noon_h % 24.0
            elev_deg = compute_solar_elevation(local_dt, hour, lat, lon, tz_hours)
            elev_deg = max(elev_deg, 24.0)
        elif time_mode == "evening":
            hour = (sunset_h + 0.30) % 24.0
            elev_deg = -3.5
        else:
            hour = (sunset_h + 3.2) % 24.0
            elev_deg = min(compute_solar_elevation(local_dt, hour, lat, lon, tz_hours), -18.0)
    else:
        hour = local_dt.hour + local_dt.minute / 60.0 + local_dt.second / 3600.0
        elev_deg = compute_solar_elevation(local_dt, hour, lat, lon, tz_hours)
        day_progress_cls = (hour - sunrise_h) / day_span
        if elev_deg >= 0.0:
            if day_progress_cls < 0.28:
                resolved_time = "morning"
            elif day_progress_cls <= 0.78:
                resolved_time = "noon"
            else:
                resolved_time = "evening"
        elif -8.0 <= elev_deg and hour >= solar_noon_h:
            resolved_time = "evening"
        elif -6.0 <= elev_deg and hour < solar_noon_h:
            resolved_time = "morning"
        else:
            resolved_time = "night"

    (
        sky_top,
        sky_mid,
        sky_horiz,
        sky_replace,
        fg_tint,
        fg_bright,
        sun_intensity,
        sun_color,
        star_strength,
        moon_vis,
        candle_strength,
    ) = _interp_elev_keyframes(elev_deg)

    # Rainbow-arc sun path: left horizon -> upper sky apex -> right horizon
    day_progress = (hour - sunrise_h) / day_span
    u_arc = max(-0.08, min(1.08, day_progress))
    sun_x = 0.12 + 0.76 * u_arc
    if 0.0 <= day_progress <= 1.0:
        arc = math.sin(math.pi * day_progress)
        sun_y = 0.56 - 0.44 * (arc ** 0.85)
    else:
        dist_below = day_progress - (0.0 if day_progress < 0.0 else 1.0)
        sun_y = 0.56 + 0.12 * min(1.0, abs(dist_below) * 4.0)
    sun_pos = (sun_x, sun_y)

    # Strict rule: while the sun is visible above the horizon, candles & lanterns stay off
    raw_sun_intensity = sun_intensity
    if raw_sun_intensity > 0.01:
        candle_strength = 0.0

    cond = resolve_effective_weather(weather_mode, live_weather)

    cloud_density = 0.34
    if weather_mode == "auto" and live_weather is not None and cond in ("clear", "cloudy"):
        cloud_density = max(0.30, min(0.82, 0.28 + 0.52 * live_weather.cloud_cover))
    cloud_speed = 0.010
    moon_haze = 0.0               # 1: light behind thick cloud, with no visible disc
    cloud_dark = 0.0
    rain_amount = 0.0
    snow_amount = 0.0
    fog_amount = 0.06
    lightning_enable = 0.0

    if cond == "cloudy":
        cloud_density = 0.74
        cloud_dark = 0.34
        cloud_speed = 0.018
        sun_intensity *= 0.42
        star_strength *= 0.15
        moon_vis *= 0.94          # the moon shines through between the clouds
        fog_amount = 0.18
        sky_replace = max(sky_replace, 0.30)
    elif cond == "rain":
        cloud_density = 0.88
        cloud_dark = 0.58
        cloud_speed = 0.038
        sun_intensity *= 0.20
        star_strength = 0.0
        moon_vis *= 0.42
        moon_haze = 1.0
        rain_amount = 0.85
        fog_amount = 0.34
        fg_tint = _lerp3(fg_tint, (0.82, 0.90, 1.04), 0.45)
        fg_bright *= 0.92
        sky_replace = max(sky_replace, 0.50)
    elif cond == "storm":
        cloud_density = 0.96
        cloud_dark = 0.76
        cloud_speed = 0.062
        sun_intensity *= 0.08
        star_strength = 0.0
        moon_vis *= 0.22
        moon_haze = 1.0
        rain_amount = 1.0
        fog_amount = 0.42
        lightning_enable = 1.0
        fg_tint = _lerp3(fg_tint, (0.76, 0.84, 1.02), 0.58)
        fg_bright *= 0.86
        sky_replace = max(sky_replace, 0.65)
    elif cond == "snow":
        cloud_density = 0.78
        cloud_dark = 0.28
        cloud_speed = 0.018
        sun_intensity *= 0.32
        star_strength = 0.0
        moon_vis *= 0.55
        moon_haze = 1.0
        snow_amount = 0.90
        fog_amount = 0.36
        fg_tint = _lerp3(fg_tint, (0.90, 0.98, 1.12), 0.52)
        sky_replace = max(sky_replace, 0.48)
    elif cond == "fog":
        cloud_density = 0.64
        cloud_dark = 0.22
        cloud_speed = 0.018
        sun_intensity *= 0.28
        star_strength *= 0.10
        moon_vis *= 0.55
        moon_haze = 1.0
        fog_amount = 0.86
        fg_bright *= 0.95
        sky_replace = max(sky_replace, 0.35)

    wind = {"clear": 0.15, "cloudy": 0.40, "rain": 0.65, "storm": 1.25, "snow": 0.50, "fog": 0.05}.get(cond, 0.15)
    temp_c = live_weather.temp_c if (live_weather is not None and weather_mode == "auto") else None
    if live_weather is not None and weather_mode == "auto" and live_weather.wind_kmh is not None:
        wind = max(0.05, min(1.4, live_weather.wind_kmh / 38.0))
    cold = 1.0 if cond == "snow" else 0.0
    if temp_c is not None:
        cold = max(cold, min(1.0, max(0.0, (6.0 - temp_c) / 6.0)))
    daylight = _smoothstep((elev_deg + 3.0) / 9.0)
    sunny = sun_intensity * _smoothstep((0.80 - cloud_density) / 0.40) if cond == "clear" else 0.0

    # Darken sky colors softly when storm / rain cloud cover is heavy
    if cloud_dark > 0.0:
        d = 1.0 - 0.55 * cloud_dark
        sky_top = (sky_top[0] * d, sky_top[1] * d, sky_top[2] * d + 0.04 * cloud_dark)
        sky_mid = (sky_mid[0] * d, sky_mid[1] * d, sky_mid[2] * d + 0.05 * cloud_dark)
        sky_horiz = (sky_horiz[0] * d, sky_horiz[1] * d, sky_horiz[2] * d + 0.05 * cloud_dark)

    cloud_bright_rgb = (
        min(1.0, sky_horiz[0] * 0.75 + 0.38 * (1.0 - cloud_dark)),
        min(1.0, sky_horiz[1] * 0.75 + 0.38 * (1.0 - cloud_dark)),
        min(1.0, sky_horiz[2] * 0.80 + 0.42 * (1.0 - 0.7 * cloud_dark)),
    )
    cloud_dark_rgb = (
        sky_top[0] * 0.55 + 0.04,
        sky_top[1] * 0.55 + 0.05,
        sky_top[2] * 0.65 + 0.09,
    )

    godray_strength = sun_intensity * (1.0 - 0.65 * cloud_dark) * (1.0 - 0.55 * fog_amount)
    lantern_strength = max(0.0, min(1.0, (candle_strength - 0.12) / 0.78))
    if raw_sun_intensity > 0.01:
        candle_strength = 0.0
        lantern_strength = 0.0

    moon_phase, moon_illum = compute_lunar_phase(utc_ts)
    moon_hemisphere = -1.0 if lat < 0.0 else 1.0

    return {
        "hour": hour,
        "resolved_time": resolved_time,
        "condition": cond,
        "sky_top_rgb": sky_top,
        "sky_mid_rgb": sky_mid,
        "sky_horiz_rgb": sky_horiz,
        "sky_replace": sky_replace,
        "fg_tint_rgb": fg_tint,
        "fg_bright": fg_bright,
        "sun_pos": sun_pos,
        "sun_intensity": sun_intensity,
        "sun_color_rgb": sun_color,
        "godray_strength": max(0.0, godray_strength),
        "star_strength": star_strength,
        "moon_keep": moon_vis,
        "moon_haze": moon_haze,
        "moon_phase": moon_phase,
        "moon_illum": moon_illum,
        "moon_hemisphere": moon_hemisphere,
        "candle_strength": candle_strength,
        "lantern_strength": lantern_strength,
        "cloud_density": cloud_density,
        "cloud_dark": cloud_dark,
        "cloud_speed": cloud_speed,
        "cloud_bright_rgb": cloud_bright_rgb,
        "cloud_dark_rgb": cloud_dark_rgb,
        "rain_amount": rain_amount,
        "wetness": rain_amount,
        "wind": wind,
        "cold": cold,
        "daylight": daylight,
        "sunny": sunny,
        "snow_amount": snow_amount,
        "fog_amount": fog_amount,
        "lightning_enable": lightning_enable,
        "solar_elevation_deg": elev_deg,
        "sunrise_hour": sunrise_h,
        "sunset_hour": sunset_h,
    }


def blend_atmosphere(shown: dict[str, Any] | None, target: dict[str, Any], dt: float, tau: float = 2.6) -> dict[str, Any]:
    """Eases the values on screen towards their target, so weather and time changes never jump."""
    if shown is None or dt < 0.0 or dt > 5.0:
        return dict(target)
    k = 1.0 - math.exp(-dt / tau)
    out = dict(target)
    for key, goal in target.items():
        cur = shown.get(key)
        if key in ("moon_phase", "moon_hemisphere", "hour") or cur is None:
            continue
        if isinstance(goal, tuple) and isinstance(cur, tuple):
            out[key] = tuple(c + (g - c) * k for c, g in zip(cur, goal))
        elif isinstance(goal, float) and isinstance(cur, (int, float)):
            out[key] = cur + (goal - cur) * k
    return out


CONDITION_NAMES = {
    "clear": "Clear",
    "cloudy": "Cloudy",
    "rain": "Rainy",
    "storm": "Stormy",
    "snow": "Snowy",
    "fog": "Foggy",
}


def plaque_weather(atmos: dict[str, Any], live_weather: WeatherData | None = None) -> dict[str, Any]:
    """Icon, temperature, condition and city for the weather line on the parchment."""
    cond = atmos["condition"]
    icon = "moon" if cond == "clear" and atmos["daylight"] < 0.35 else cond
    return {
        "icon": icon,
        "temp": f"{round(live_weather.temp_c)}°" if live_weather is not None and live_weather.temp_c is not None else "",
        "label": tr(CONDITION_NAMES.get(cond, "Clear")),
        "city": live_weather.city if live_weather is not None else "",
    }


def atmosphere_status_label(resolved_time: str, condition: str, live_weather: WeatherData | None = None) -> str:
    """Short status string suitable for plaque subline or menu."""
    time_names = {
        "morning": "Morning",
        "noon": "Noon",
        "evening": "Evening",
        "night": "Night",
    }
    cond_names = CONDITION_NAMES
    if live_weather is not None and (live_weather.city or live_weather.temp_c is not None):
        parts = []
        if live_weather.city:
            parts.append(live_weather.city)
        if live_weather.temp_c is not None:
            parts.append(f"{round(live_weather.temp_c)}°C")
        parts.append(tr(cond_names.get(condition, live_weather.label or "Clear")))
        return " • ".join(parts)
    return f"{tr(time_names.get(resolved_time, 'Night'))} • {tr(cond_names.get(condition, 'Clear'))}"
