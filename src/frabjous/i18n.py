"""Interface language. English is the source language; every other language is one file in locales/.

To add a language, copy locales/tr.json to locales/<code>.json (for example de.json) and translate the values.
It then shows up in the menu by itself. Texts missing from a file fall back to English.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

LOCALE_DIR = Path(__file__).resolve().parent / "locales"
ENGLISH = {
    "name": "English",
    "months": ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"],
    "weekdays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "weekdays_short": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "date": "{day} {month} {year}",
    "week": "Week {week}",
    "strings": {},
}

_code = None
_data = ENGLISH


def available() -> dict[str, str]:
    """Language code -> its own name, English first."""
    found = {}
    for path in sorted(LOCALE_DIR.glob("*.json")):
        try:
            found[path.stem] = json.loads(path.read_text(encoding="utf-8"))["name"]
        except (OSError, ValueError, KeyError):
            continue
    return {"en": ENGLISH["name"], **found}


def system_language() -> str:
    """The desktop's language if we have it, otherwise English."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var)
        if value:
            code = value.split(".")[0].split("_")[0].lower()
            return code if code in available() else "en"
    return "en"


def set_language(choice: str = "auto") -> str:
    """choice: 'auto' or a language code. Returns the code in use."""
    global _code, _data
    code = system_language() if choice == "auto" else choice
    _code, _data = "en", ENGLISH
    if code != "en":
        try:
            _data = {**ENGLISH, **json.loads((LOCALE_DIR / f"{code}.json").read_text(encoding="utf-8"))}
            _code = code
        except (OSError, ValueError):
            pass
    return _code


def _active() -> dict:
    if _code is None:
        set_language()
    return _data


def language() -> str:
    _active()
    return _code


def month_names() -> list[str]:
    return _active()["months"]


def weekday_names_short() -> list[str]:
    return _active()["weekdays_short"]


def tr(text: str, **values) -> str:
    """Translate an English interface text; keyword arguments fill its {placeholders}."""
    text = _active()["strings"].get(text) or text
    return text.format(**values) if values else text


def format_clock_parts(dt) -> dict[str, str]:
    """Time, weekday, date and week number of a datetime in the current language."""
    data = _active()
    day = data["weekdays"][dt.weekday()]
    upper = data.get("weekdays_upper")
    return {
        "time_24": f"{dt.hour:02d}:{dt.minute:02d}",
        "seconds": f"{dt.second:02d}",
        "weekday": day,
        "weekday_upper": upper[dt.weekday()] if upper else day.upper(),
        "date_str": data["date"].format(day=dt.day, month=data["months"][dt.month - 1], year=dt.year),
        "week_str": data["week"].format(week=dt.isocalendar().week),
    }
