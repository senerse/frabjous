"""Holiday themes: which theme opens on which day for the computer's country, plus countdown and firework times.

The country is read from the time zone setting; the internet is not asked. Decorations are placed in festival.py.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import lru_cache
import os
from pathlib import Path
import unicodedata
from typing import NamedTuple

from .i18n import tr


class Festival(NamedTuple):
    theme: str                            # a key of THEMES
    country: str
    title: str = ""                       # name shown on the parchment; only on the day itself
    fireworks: bool = False               # fireworks at 21:00


THEMES = {
    "newyear": "New Year",
    "sugar": "Sugar Feast (Eid al-Fitr)",
    "children": "Children's Day",
    "national": "National Day",
    "halloween": "Halloween",
    "easter": "Easter",
    "lunar": "Lunar New Year",
    "diwali": "Diwali (Festival of Lights)",
    "hearts": "Valentine's Day",
}
HOLIDAY_MODES = (("auto", "Automatic (by date and country)"), ("off", "Off"), *THEMES.items())
# What the trumpeter's parchment says on the day, by theme; days with a name of their own come first
GREETINGS = {
    "newyear": "Happy New Year!",
    "sugar": "Happy Eid!",
    "children": "Happy Children's Day!",
    "national": "Happy National Day!",
    "halloween": "Happy Halloween!",
    "easter": "Happy Easter!",
    "lunar": "Happy Lunar New Year!",
    "diwali": "Happy Diwali!",
    "hearts": "Happy Valentine's Day!",
}
DAY_GREETINGS = {
    "Youth Day": "Happy Youth Day!",
    "Victory Day": "Happy Victory Day!",
    "Republic Day": "Happy Republic Day!",
    "St. Patrick's Day": "Happy St. Patrick's Day!",
}
REGION = (730.0, 520.0, 1100.0, 570.0)   # place of the New Year decoration texture in the 2560x1440 scene
FIREWORKS_SECONDS = 600.0
PREVIEW_SECONDS = 45.0

# National days: country → (name, month, day, pennant colours). Türkiye's holidays are in TURKISH_DAYS.
NATIONAL = {
    "AE": ("United Arab Emirates", 12, 2, "green white black red"), "AR": ("Argentina", 7, 9, "sky white gold"),
    "AT": ("Austria", 10, 26, "red white"), "AZ": ("Azerbaijan", 5, 28, "sky red green"), "BD": ("Bangladesh", 3, 26, "green red"),
    "BE": ("Belgium", 7, 21, "black gold red"), "BG": ("Bulgaria", 3, 3, "white green red"), "BR": ("Brazil", 9, 7, "green gold blue"),
    "CA": ("Canada", 7, 1, "red white"), "CH": ("Switzerland", 8, 1, "red white"), "CL": ("Chile", 9, 18, "blue white red"),
    "CN": ("China", 10, 1, "red gold"), "CO": ("Colombia", 7, 20, "gold blue red"), "CZ": ("Czechia", 10, 28, "white red blue"),
    "DE": ("Germany", 10, 3, "black red gold"), "DK": ("Denmark", 6, 5, "red white"), "DZ": ("Algeria", 7, 5, "green white red"),
    "EG": ("Egypt", 7, 23, "red white black"), "FI": ("Finland", 12, 6, "white blue"), "FR": ("France", 7, 14, "blue white red"),
    "GE": ("Georgia", 5, 26, "white red"), "GR": ("Greece", 3, 25, "blue white"), "HU": ("Hungary", 8, 20, "red white green"),
    "ID": ("Indonesia", 8, 17, "red white"), "IE": ("Ireland", 3, 17, "green white orange"), "IN": ("India", 8, 15, "orange white green"),
    "IT": ("Italy", 6, 2, "green white red"), "KE": ("Kenya", 12, 12, "black red green"), "KR": ("South Korea", 8, 15, "white red blue"),
    "KZ": ("Kazakhstan", 10, 25, "sky gold"), "MA": ("Morocco", 11, 18, "red green"), "MX": ("Mexico", 9, 16, "green white red"),
    "MY": ("Malaysia", 8, 31, "red white blue gold"), "NG": ("Nigeria", 10, 1, "green white"), "NL": ("Netherlands", 4, 27, "orange red white blue"),
    "NO": ("Norway", 5, 17, "red white blue"), "PE": ("Peru", 7, 28, "red white"), "PH": ("Philippines", 6, 12, "blue red gold"),
    "PK": ("Pakistan", 8, 14, "green white"), "PL": ("Poland", 11, 11, "white red"), "PT": ("Portugal", 6, 10, "green red gold"),
    "RO": ("Romania", 12, 1, "blue gold red"), "SA": ("Saudi Arabia", 9, 23, "green white"), "SE": ("Sweden", 6, 6, "blue gold"),
    "TN": ("Tunisia", 3, 20, "red white"), "UA": ("Ukraine", 8, 24, "sky gold"), "US": ("United States", 7, 4, "red white blue"),
    "UZ": ("Uzbekistan", 9, 1, "sky white green"), "VN": ("Vietnam", 9, 2, "red gold"), "ZA": ("South Africa", 4, 27, "green gold red blue"),
}
OTHER_NAMES = {
    "AU": "Australia", "BA": "Bosnia and Herzegovina", "BY": "Belarus", "CY": "Cyprus", "ES": "Spain", "GB": "United Kingdom", "HK": "Hong Kong",
    "HR": "Croatia", "IQ": "Iraq", "JO": "Jordan", "JP": "Japan", "KG": "Kyrgyzstan", "KW": "Kuwait", "LB": "Lebanon", "LK": "Sri Lanka",
    "MD": "Moldova", "MK": "North Macedonia", "NP": "Nepal", "NZ": "New Zealand", "QA": "Qatar", "RS": "Serbia", "RU": "Russia",
    "SG": "Singapore", "SI": "Slovenia", "SK": "Slovakia", "TW": "Taiwan", "TR": "Türkiye", "XK": "Kosovo", "AL": "Albania",
}
COUNTRIES = {**{k: v[0] for k, v in NATIONAL.items()}, **OTHER_NAMES}

TURKISH_DAYS = {
    (4, 23): ("children", "Children's Day", False),
    (5, 19): ("national", "Youth Day", False),
    (8, 30): ("national", "Victory Day", True),
    (10, 29): ("national", "Republic Day", True),
}
MUSLIM = frozenset("TR AE AL AZ BA BD DZ EG ID IQ JO KG KW KZ LB MA MY PK QA SA TN UZ XK".split())
WEST_EASTER = frozenset("AR AT AU BE BR CA CH CL CO CZ DE DK ES FI FR GB HR HU IE IT MX NL NO NZ PE PH PL PT SE SI SK US ZA KE".split())
EAST_EASTER = frozenset("BG BY CY GE GR MD MK RO RS RU UA".split())
HALLOWEEN = frozenset("US CA GB IE AU NZ JP".split())
LUNAR = frozenset("CN HK TW SG MY VN KR".split())
DIWALI = frozenset("IN NP LK SG MY".split())
HEARTS = (WEST_EASTER | EAST_EASTER | LUNAR | frozenset(("TR", "JP", "IN"))) - {"MY"}

# First days of moon-based holidays. The official date may differ by a day, so the theme starts on the eve.
FITR = ("2026-03-20", "2027-03-09", "2028-02-26", "2029-02-14", "2030-02-04", "2031-01-24", "2032-01-14", "2033-01-02",
        "2033-12-23", "2034-12-12", "2035-12-01")
LUNAR_NEW_YEAR = ("2026-02-17", "2027-02-06", "2028-01-26", "2029-02-13", "2030-02-03", "2031-01-23", "2032-02-11",
                  "2033-01-31", "2034-02-19", "2035-02-08")
DIWALI_DAYS = ("2026-11-08", "2027-10-29", "2028-10-17", "2029-11-05", "2030-10-26", "2031-11-14", "2032-11-02",
               "2033-10-22", "2034-11-10", "2035-10-30")


@lru_cache(maxsize=1)
def detect_country() -> str:
    """Country code from the time zone setting (Europe/Istanbul → TR); failing that, from the language setting, otherwise empty."""
    zone = os.environ.get("TZ", "").lstrip(":")
    if "/" not in zone:
        try:
            zone = str(Path("/etc/localtime").resolve()).split("zoneinfo/", 1)[1]
        except (OSError, IndexError):
            try:
                zone = Path("/etc/timezone").read_text().strip()
            except OSError:
                zone = ""
    try:
        for line in Path("/usr/share/zoneinfo/zone.tab").read_text().splitlines():
            cells = line.split("\t")
            if not line.startswith("#") and len(cells) > 2 and cells[2] == zone:
                return cells[0]
    except OSError:
        pass
    lang = (os.environ.get("LC_ALL") or os.environ.get("LC_TIME") or os.environ.get("LANG") or "").split(".")[0]
    return lang.split("_")[1][:2].upper() if "_" in lang else ""


def country_names() -> list[tuple[str, str]]:
    """Country codes with their names in the chosen language, in alphabetical order."""
    def plain(kv):
        return "".join(c for c in unicodedata.normalize("NFD", kv[1].replace("ı", "i")) if not unicodedata.combining(c)).lower()
    return sorted(((code, tr(name)) for code, name in COUNTRIES.items()), key=plain)


def easter(year: int, orthodox: bool = False) -> date:
    """Easter Sunday (in the Gregorian calendar)."""
    if orthodox:
        d = (19 * (year % 19) + 15) % 30
        e = (2 * (year % 4) + 4 * (year % 7) - d + 34) % 7
        return date(year, (d + e + 114) // 31, (d + e + 114) % 31 + 1) + timedelta(days=year // 100 - year // 400 - 2)
    a, b, c = year % 19, year // 100, year % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    k = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * k) // 451
    return date(year, (h + k - 7 * m + 114) // 31, (h + k - 7 * m + 114) % 31 + 1)


def _near(day: date, starts, before: int, after: int) -> int | None:
    """Which day it is counted from one of the first days (0 = first day); None if out of range."""
    for s in starts:
        n = (day - (s if isinstance(s, date) else date.fromisoformat(s))).days
        if -before <= n <= after:
            return n
    return None


def festival_on(day: date, country: str) -> Festival | None:
    """The theme for that day in that country."""
    md = (day.month, day.day)
    if md in ((12, 31), (1, 1)):
        return Festival("newyear", country)
    if country in MUSLIM:
        turk = country == "TR"
        n = _near(day, FITR, 1, 2)
        if n is not None:
            return Festival("sugar", country, ("Eve of the Feast" if n < 0 else "Sugar Feast" if turk else "Eid al-Fitr"))
    if country == "TR":
        for ahead in (0, 1):                                # decorations go up a day early
            later = day + timedelta(days=ahead)
            hit = TURKISH_DAYS.get((later.month, later.day))
            if hit:
                return Festival(hit[0], country, "" if ahead else hit[1], hit[2] and not ahead)
    if country in NATIONAL:
        _name, m, d, _colors = NATIONAL[country]
        if md == (m, d):
            return Festival("national", country, "National Day" if country != "IE" else "St. Patrick's Day", True)
    if country in LUNAR:
        n = _near(day, LUNAR_NEW_YEAR, 1, 6)
        if n is not None:
            return Festival("lunar", country, "New Year's Eve" if n < 0 else "Lunar New Year", n == 0)
    if country in DIWALI:
        n = _near(day, DIWALI_DAYS, 2, 2)
        if n is not None:
            return Festival("diwali", country, "Diwali" if n == 0 else "", n == 0)
    if country in WEST_EASTER or country in EAST_EASTER:
        n = _near(day, (easter(day.year, country in EAST_EASTER),), 7, 1)
        if n is not None:
            return Festival("easter", country, "Happy Easter" if n >= 0 else "")
    if country in HALLOWEEN and day.month == 10 and day.day >= 24:
        return Festival("halloween", country, "Halloween" if day.day == 31 else "")
    if country in HEARTS and md in ((2, 13), (2, 14)):
        return Festival("hearts", country, "Valentine's Day" if md == (2, 14) else "")
    if (day.month == 12 and day.day >= 15) or (day.month == 1 and day.day <= 7):
        return Festival("newyear", country)
    return None


def current(mode: str, now: datetime, country: str = "auto") -> Festival | None:
    """The theme showing now according to the settings. mode: auto, off or a theme chosen by hand."""
    code = detect_country() if country == "auto" else country
    if mode == "off":
        return None
    if mode in THEMES:
        return Festival(mode, code)
    return festival_on(now.date(), code)


def is_the_day(fest: Festival | None, now: datetime) -> bool:
    """Is it the holiday itself or its eve? Not while only the decorations are up."""
    return fest is not None and bool(fest.title or (fest.theme == "newyear" and (now.month, now.day) in ((12, 31), (1, 1))))


def trumpeter_comes(mode: str, now: datetime, country: str = "auto") -> bool:
    """On a holiday the trumpeter takes the rabbit's place, to bring the greeting. The scene belongs to the nearest hour, so the
    one at midnight goes by the new day. A theme chosen by hand may stay for months: there the user's choice of scene counts."""
    hour = now + timedelta(minutes=30)
    return mode == "auto" and is_the_day(current(mode, hour, country), hour)


def greeting(mode: str, now: datetime, country: str = "auto") -> str:
    """The trumpeter's greeting: on the day itself and its eve, not while only the decorations are up. Always for a theme chosen by hand."""
    fest = current(mode, now, country)
    if fest is None or (mode not in THEMES and not is_the_day(fest, now)):
        return ""
    return tr(DAY_GREETINGS.get(fest.title) or GREETINGS[fest.theme])


def fireworks_elapsed(now: datetime, fest: Festival | None = None) -> float | None:
    """Seconds since New Year's midnight (first ten minutes) or since 21:00 on a holiday evening, otherwise None."""
    new_year = (now.month, now.day, now.hour) == (1, 1, 0)
    if not new_year and not (fest and fest.fireworks and now.hour == 21):
        return None
    t = now.minute * 60 + now.second + now.microsecond / 1e6
    return t if t < FIREWORKS_SECONDS else None


def dress_parts(parts: dict, now: datetime, fest: Festival | None = None) -> dict:
    """Parchment: countdown on 31 December, a greeting on 1 January, the name of the day on other holidays."""
    if fest is None or fest.theme != "newyear":
        return {**parts, "meta": tr(fest.title)} if fest and fest.title else parts
    if (now.month, now.day) == (1, 1):
        return {**parts, "weekday_upper": tr("HAPPY NEW YEAR")}
    if (now.month, now.day) == (12, 31):
        left = 24 * 60 - now.hour * 60 - now.minute
        text = (tr("New Year in {h}h {m}m", h=left // 60, m=left % 60) if left >= 60
                else tr("New Year in {m} min", m=left))
        return {**parts, "meta": text}
    return parts
