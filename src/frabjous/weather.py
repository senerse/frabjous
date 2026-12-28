"""Live local weather & geolocation service (Open-Meteo + IP geolocation, cached)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .paths import cache_dir

WEATHER_MODES = (
    ("auto", "Automatic (Local Weather)"),
    ("clear", "Clear / Sunny"),
    ("cloudy", "Cloudy"),
    ("rain", "Rainy"),
    ("storm", "Storm / Lightning"),
    ("snow", "Snowy"),
    ("fog", "Foggy"),
)

VALID_WEATHER_MODES = tuple(k for k, _ in WEATHER_MODES)
REFRESH_INTERVAL_SEC = 20 * 60


def weather_cache_path() -> Path:
    return cache_dir() / "weather.json"


def map_wmo_code(code: int) -> tuple[str, str]:
    """Map an Open-Meteo WMO weather code to (condition_key, English_label)."""
    try:
        c = int(code)
    except (TypeError, ValueError):
        return "clear", "Clear"
    if c in (0, 1):
        return "clear", "Clear"
    if c == 2:
        return "cloudy", "Partly Cloudy"
    if c == 3:
        return "cloudy", "Overcast"
    if c in (45, 48):
        return "fog", "Foggy"
    if c in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rain", "Rainy"
    if c in (71, 73, 75, 77, 85, 86):
        return "snow", "Snowy"
    if c in (95, 96, 99):
        return "storm", "Stormy"
    return "clear", "Clear"


def _map_wttr_desc(desc: str) -> tuple[str, str]:
    d = (desc or "").lower()
    if "thunder" in d or "storm" in d:
        return "storm", "Stormy"
    if "snow" in d or "sleet" in d or "ice" in d or "blizzard" in d:
        return "snow", "Snowy"
    if "rain" in d or "drizzle" in d or "shower" in d:
        return "rain", "Rainy"
    if "fog" in d or "mist" in d or "haze" in d:
        return "fog", "Foggy"
    if "cloud" in d or "overcast" in d:
        return "cloudy", "Cloudy"
    return "clear", "Clear"


@dataclass
class WeatherData:
    city: str = ""
    lat: float = 0.0
    lon: float = 0.0
    temp_c: float | None = None
    wmo_code: int = 0
    condition: str = "clear"
    label: str = "Clear"
    cloud_cover: float = 0.2
    wind_kmh: float | None = None
    is_day: bool = False
    timezone: str = ""
    utc_offset_seconds: int | None = None
    sunrise: str = ""
    sunset: str = ""
    updated_ts: float = 0.0
    source: str = "fallback"
    feels_c: float | None = None
    humidity: float | None = None
    hours: list = field(default_factory=list)     # the next day: [local time, °C, WMO code, chance of rain %, is it day]
    days: list = field(default_factory=list)      # the next week: [date, WMO code, highest °C, lowest °C, chance of rain %]

    def local_now(self) -> datetime:
        """The time at the place of the weather, which may not be the computer's."""
        if self.utc_offset_seconds is None:
            return datetime.now()
        return (datetime.now(timezone.utc) + timedelta(seconds=self.utc_offset_seconds)).replace(tzinfo=None)

    def summary_text(self) -> str:
        parts = []
        if self.city:
            parts.append(self.city)
        if self.temp_c is not None:
            parts.append(f"{round(self.temp_c)}°C")
        if self.label:
            parts.append(self.label)
        return " • ".join(parts)


def _number(value, low: float, high: float) -> float | None:
    """A finite number within the range, or None: what a server or an old file says is not trusted blindly."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and low <= number <= high else None


def _text(value, limit: int = 48) -> str:
    return "".join(ch for ch in str(value or "") if ch.isprintable())[:limit].strip()


def _rows(rows, limit: int, *ranges) -> list:
    """Forecast rows with a real date or time in front and only plausible numbers after it; a row without a temperature is left out."""
    good = []
    for row in rows[:limit] if isinstance(rows, list) else ():
        try:
            when, *values = row
            datetime.fromisoformat(when)
        except (TypeError, ValueError):
            continue
        values = [_number(v, *span) for v, span in zip(values, ranges)]
        if len(values) == len(ranges) and all(v is not None for v, span in zip(values, ranges) if span == _TEMP):
            good.append([when, *values])
    return good


def _table(block, *names) -> list:
    """Open-Meteo sends one list per quantity; here they become rows."""
    columns = [block.get(name) for name in names] if isinstance(block, dict) else []
    return [list(row) for row in zip(*columns)] if columns and all(isinstance(c, list) for c in columns) else []


_TEMP, _CODE, _PERCENT, _FLAG = (-95.0, 65.0), (0, 99), (0.0, 100.0), (0, 1)


def _checked(data: WeatherData) -> WeatherData:
    """Keep only plausible values, whatever the source."""
    data.city, data.timezone = _text(data.city), _text(data.timezone, 64)
    data.lat = _number(data.lat, -90.0, 90.0) or 0.0
    data.lon = _number(data.lon, -180.0, 180.0) or 0.0
    data.temp_c, data.feels_c = _number(data.temp_c, *_TEMP), _number(data.feels_c, -120.0, 80.0)
    data.humidity = _number(data.humidity, *_PERCENT)
    data.hours = _rows(data.hours, 48, _TEMP, _CODE, _PERCENT, _FLAG)
    data.days = _rows(data.days, 7, _CODE, _TEMP, _TEMP, _PERCENT)
    data.wind_kmh = _number(data.wind_kmh, 0.0, 450.0)
    cloud = _number(data.cloud_cover, 0.0, 1.0)
    data.cloud_cover = 0.2 if cloud is None else cloud
    data.wmo_code = int(_number(data.wmo_code, 0, 99) or 0)
    if data.condition not in VALID_WEATHER_MODES or data.condition == "auto":
        data.condition, data.label = "clear", "Clear"
    data.label = _text(data.label, 32)
    offset = _number(data.utc_offset_seconds, -54000, 54000)
    data.utc_offset_seconds = None if offset is None else int(offset)
    data.sunrise, data.sunset, data.source = _text(data.sunrise, 32), _text(data.sunset, 32), _text(data.source, 16)
    data.is_day = bool(data.is_day)
    updated = _number(data.updated_ts, 0.0, time.time() + 60.0)
    data.updated_ts = updated or 0.0
    return data


class _OnlyHttps(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise urllib.error.HTTPError(newurl, code, "Refusing to leave https", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_MAX_REPLY = 512 * 1024


def _fetch_json(url: str, timeout: float = 6.0) -> dict:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Frabjous/2.0"},
    )
    with urllib.request.build_opener(_OnlyHttps).open(req, timeout=timeout) as resp:
        body = resp.read(_MAX_REPLY + 1)
    if len(body) > _MAX_REPLY:
        raise ValueError("The reply is far too large")
    reply = json.loads(body.decode("utf-8", errors="replace"))
    if not isinstance(reply, dict):
        raise ValueError("Unexpected reply")
    return reply


class WeatherService:
    """Asynchronous, cached local weather fetcher with no API key required."""

    def __init__(self, cache_file: Path | None = None):
        self.cache_file = cache_file or weather_cache_path()
        self._lock = threading.Lock()
        self._data: WeatherData | None = self._load_cache()
        self._fetching = False

    def get_cached(self) -> WeatherData | None:
        with self._lock:
            return self._data

    def _load_cache(self) -> WeatherData | None:
        try:
            raw = json.loads(self.cache_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return _checked(WeatherData(**{k: raw[k] for k in WeatherData.__dataclass_fields__ if k in raw}))
        except Exception:
            pass
        return None

    def _save_cache(self, data: WeatherData) -> None:
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(data), ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.cache_file)
        except Exception:
            pass

    @staticmethod
    def _resolve_location(city_override: str = "", lat_override: float | None = None, lon_override: float | None = None) -> tuple[str, float, float]:
        if lat_override is not None and lon_override is not None:
            return city_override, float(lat_override), float(lon_override)

        try:
            geo = _fetch_json("https://ipwho.is/", timeout=6.0)
            if geo.get("success") and "latitude" in geo and "longitude" in geo:
                return (
                    str(geo.get("city") or geo.get("region") or ""),
                    float(geo["latitude"]),
                    float(geo["longitude"]),
                )
        except Exception:
            pass

        raise RuntimeError("The location service is unreachable")

    @classmethod
    def fetch_now(
        cls,
        city_override: str = "",
        lat_override: float | None = None,
        lon_override: float | None = None,
    ) -> WeatherData:
        try:
            city, lat, lon = cls._resolve_location(city_override, lat_override, lon_override)
            params = urllib.parse.urlencode(
                {
                    "latitude": f"{lat:.2f}",
                    "longitude": f"{lon:.2f}",
                    "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,cloud_cover,is_day,wind_speed_10m",
                    "hourly": "temperature_2m,weather_code,precipitation_probability,is_day",
                    "daily": "sunrise,sunset,weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "forecast_days": 7,
                    "forecast_hours": 30,
                    "timezone": "auto",
                }
            )
            payload = _fetch_json(f"https://api.open-meteo.com/v1/forecast?{params}", timeout=7.0)
            cur = payload.get("current") or {}
            daily = payload.get("daily") or {}
            sunrises = daily.get("sunrise") or []
            sunsets = daily.get("sunset") or []
            utc_off_raw = payload.get("utc_offset_seconds")
            wmo = int(cur.get("weather_code", 0))
            cond, label = map_wmo_code(wmo)
            cloud = max(0.0, min(1.0, float(cur.get("cloud_cover", 25.0)) / 100.0))
            temp_val = cur.get("temperature_2m")
            wind_val = cur.get("wind_speed_10m")
            return _checked(WeatherData(
                city=city,
                lat=lat,
                lon=lon,
                temp_c=float(temp_val) if temp_val is not None else None,
                wmo_code=wmo,
                condition=cond,
                label=label,
                cloud_cover=cloud,
                wind_kmh=float(wind_val) if wind_val is not None else None,
                is_day=bool(cur.get("is_day", 1)),
                timezone=str(payload.get("timezone") or ""),
                utc_offset_seconds=int(utc_off_raw) if utc_off_raw is not None else None,
                sunrise=str(sunrises[0]) if sunrises else "",
                sunset=str(sunsets[0]) if sunsets else "",
                updated_ts=time.time(),
                source="open-meteo",
                feels_c=cur.get("apparent_temperature"),
                humidity=cur.get("relative_humidity_2m"),
                hours=_table(payload.get("hourly"), "time", "temperature_2m", "weather_code", "precipitation_probability", "is_day"),
                days=_table(daily, "time", "weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_probability_max"),
            ))
        except Exception:
            # Secondary no-key fallback via wttr.in
            payload = _fetch_json("https://wttr.in/?format=j1", timeout=7.0)
            cur = (payload.get("current_condition") or [{}])[0]
            area = (payload.get("nearest_area") or [{}])[0]
            city_name = ((area.get("areaName") or [{}])[0]).get("value") or city_override
            desc = ((cur.get("weatherDesc") or [{}])[0]).get("value") or ""
            cond, label = _map_wttr_desc(desc)
            temp_str = cur.get("temp_C")
            cloud_str = cur.get("cloudcover")
            return _checked(WeatherData(
                city=str(city_name),
                lat=float(lat_override or 0.0),
                lon=float(lon_override or 0.0),
                temp_c=float(temp_str) if temp_str is not None else None,
                wmo_code=0,
                condition=cond,
                label=label,
                cloud_cover=max(0.0, min(1.0, float(cloud_str or 25.0) / 100.0)),
                is_day=True,
                updated_ts=time.time(),
                source="wttr.in",
            ))

    def refresh_sync(
        self,
        city_override: str = "",
        lat_override: float | None = None,
        lon_override: float | None = None,
    ) -> WeatherData | None:
        data = self.fetch_now(city_override, lat_override, lon_override)
        with self._lock:
            self._data = data
        self._save_cache(data)
        return data

    def refresh_async(
        self,
        city_override: str = "",
        lat_override: float | None = None,
        lon_override: float | None = None,
        force: bool = False,
        on_done=None,
    ) -> None:
        with self._lock:
            if self._fetching:
                return
            needs_upgrade = (                          # a file kept by an older version
                self._data is not None
                and self._data.source == "open-meteo"
                and (not self._data.sunrise or not self._data.days or self._data.utc_offset_seconds is None)
            )
            if (
                not force
                and not needs_upgrade
                and self._data is not None
                and (time.time() - self._data.updated_ts) < REFRESH_INTERVAL_SEC
            ):
                if on_done is not None:
                    on_done(self._data)
                return
            self._fetching = True

        def _worker() -> None:
            result = None
            try:
                result = self.fetch_now(city_override, lat_override, lon_override)
                with self._lock:
                    self._data = result
                self._save_cache(result)
            except Exception:
                with self._lock:
                    result = self._data
            finally:
                with self._lock:
                    self._fetching = False
            if on_done is not None:
                on_done(result)

        t = threading.Thread(target=_worker, name="weather-fetch", daemon=True)
        t.start()
