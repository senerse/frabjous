"""Automated unit tests for the Frabjous core modules."""

from datetime import datetime
import os
import re
from pathlib import Path
import sys
import math
import tempfile
import json
import unittest
from unittest import mock
import wave

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from frabjous.app import build_ui_css, extract_bg_pixbuf, render_scene_preview  # noqa: E402
from frabjous.audio import synthesize_chime_wav  # noqa: E402
from frabjous import i18n  # noqa: E402
from frabjous.i18n import format_clock_parts  # noqa: E402
from frabjous.config import (  # noqa: E402
    DEFAULT_CONFIG,
    load_config,
    load_scene,
    resolve_wallpaper_path,
    save_config,
    set_autostart_enabled,
    is_autostart_enabled,
)
from frabjous.layers import (  # noqa: E402
    build_chamber_glass_svg,
    compute_layout,
    build_chamber_mask_svg,
    build_date_plaque_svg,
    build_firefly_glow_svg,
    build_hands_svg,
    build_pendulum_clipped_svg,
    build_pendulum_upright_svg,
    render_svg_to_pixbuf,
)


class TestFrabjousCore(unittest.TestCase):
    def setUp(self):
        i18n.set_language("en")
        self.addCleanup(i18n.set_language, "en")

    def test_calendar_formatting(self):
        when = datetime(2026, 12, 7, 9, 5, 3)
        mon = format_clock_parts(when)
        self.assertEqual((mon["weekday_upper"], mon["date_str"], mon["week_str"]), ("MONDAY", "7 December 2026", "Week 50"))
        i18n.set_language("tr")
        mon = format_clock_parts(when)
        self.assertEqual(mon["weekday_upper"], "PAZARTESİ")
        self.assertEqual(mon["date_str"], "7 Aralık 2026")
        self.assertEqual(mon["time_24"], "09:05")
        self.assertEqual(mon["week_str"], "50. Hafta")

        sat = format_clock_parts(datetime(2026, 12, 5, 21, 45, 0))
        self.assertEqual(sat["weekday_upper"], "CUMARTESİ")

    def test_language_choice(self):
        for env, expected in (({"LANG": "tr_TR.UTF-8"}, "tr"), ({"LANG": "en_GB.UTF-8"}, "en"), ({"LANG": "xx_XX"}, "en"),
                              ({"LANG": "C"}, "en"), ({}, "en"), ({"LANG": "de_AT.UTF-8@euro"}, "de"), ({"LANG": "pt_BR.UTF-8"}, "pt"),
                              ({"LANG": "zh_CN.UTF-8"}, "zh_CN"), ({"LANG": "zh_SG.UTF-8"}, "zh_CN"), ({"LANG": "zh_TW.UTF-8"}, "zh_TW"),
                              ({"LANG": "zh_HK.UTF-8"}, "zh_TW"), ({"LANG": "tr_TR.UTF-8", "LC_ALL": "en_US.UTF-8"}, "en")):
            with mock.patch.dict("os.environ", env, clear=True):
                self.assertEqual(i18n.set_language("auto"), expected, env)
                self.assertEqual(i18n.set_language("tr"), "tr")
        self.assertEqual(i18n.set_language("no-such-language"), "en")
        self.assertEqual(i18n.tr("Text without a translation"), "Text without a translation")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cfg.json"
            for saved, loaded in (("tr", "tr"), ("en", "en"), ("xx", "auto"), (["tr"], "auto")):
                save_config({**DEFAULT_CONFIG, "language": saved}, path)
                self.assertEqual(load_config(path)["language"], loaded)

    def test_dates_follow_the_grammar_of_the_language(self):
        when = datetime(2026, 12, 7)
        for code, date, heading in (("pl", "7 grudnia 2026", "grudzień 2026"), ("ru", "7 декабря 2026", "декабрь 2026"),
                                    ("cs", "7. prosince 2026", "prosinec 2026"), ("hu", "2026. december 7.", "2026. december"),
                                    ("es", "7 de diciembre de 2026", "diciembre de 2026"), ("ja", "2026年12月7日", "2026年12月")):
            i18n.set_language(code)
            self.assertEqual((format_clock_parts(when)["date_str"], i18n.month_heading(2026, 12)), (date, heading), code)
        i18n.set_language("el")
        self.assertEqual(format_clock_parts(when)["weekday_upper"], "ΔΕΥΤΕΡΑ")
        self.assertFalse(i18n.is_rtl())
        i18n.set_language("ar")
        self.assertTrue(i18n.is_rtl())

    def test_menu_entry_in_every_language(self):
        from gi.repository import GLib
        from frabjous.config import desktop_entry
        text = desktop_entry(["--replace"])
        keys = GLib.KeyFile()
        keys.load_from_data(text, len(text.encode()), GLib.KeyFileFlags.KEEP_TRANSLATIONS)
        for code in i18n.available():
            if code != "en":
                for key in ("Comment", "GenericName"):
                    self.assertTrue(keys.get_string("Desktop Entry", f"{key}[{code}]"), (key, code))

    def test_parchment_fits_in_every_language(self):
        """Nothing on the parchment runs over its edge, whatever the language, day, weather or greeting."""
        from frabjous import atmosphere, holiday
        from frabjous.layers import build_date_plaque_svg

        def edges(svg):
            pb = render_svg_to_pixbuf(svg, 560, 344)
            pixels, stride = pb.get_pixels(), pb.get_rowstride()
            columns = [x for x in range(560) if any(pixels[x * 4 + 3::stride])]
            return columns[0] / 2, columns[-1] / 2

        for code in i18n.available():
            i18n.set_language(code)
            dates = [format_clock_parts(datetime(2026, 9, 21 + n)) for n in range(7)]
            dates += [holiday.dress_parts(format_clock_parts(d), d, holiday.Festival("newyear", "TR"))
                      for d in (datetime(2027, 1, 1), datetime(2026, 12, 31, 0, 1))]
            for n, parts in enumerate(dates):
                for label in atmosphere.CONDITION_NAMES.values() if n in (0, 8) else ("Clear",):
                    weather = {"icon": "rain", "temp": "-12°", "label": i18n.tr(label), "city": "Alanya"}
                    left, right = edges(build_date_plaque_svg(parts, weather=weather))
                    self.assertGreater(left, 6, (code, parts, label))
                    self.assertLess(right, 274, (code, parts, label))

    def test_signature_scroll_in_every_language(self):
        """The parchment says whose gift this is, in English by default, and the lines stay on the paper."""
        from frabjous import about
        from frabjous.layers import build_signature_scroll_svg
        self.addCleanup(i18n.set_language, "en")
        for code in i18n.available():
            i18n.set_language(code)
            text = i18n.tr(about.SCROLL)
            self.assertEqual(text == about.SCROLL, code == "en", code)
            self.assertEqual(len(text.split("\n")), 3, code)
            self.assertIn("Şener\nSeymenoğlu", text, code)
            svg, height = build_signature_scroll_svg(text)
            self.assertEqual(height, 324)
            self.assertEqual(svg.count("<text "), 3, code)
            rows = [(float(y), float(size)) for y, size in re.findall(r'<text x="204" y="([\d.]+)".*?font-size="([\d.]+)"', svg)]
            for (y, size), (below, big) in zip(rows, rows[1:]):
                self.assertGreaterEqual(below - 0.68 * big, y + 0.25 * size - 0.2, code)       # no line touches the next one
            self.assertGreater(rows[0][0] - 0.68 * rows[0][1], 14, code)
            self.assertLess(rows[-1][0] + 0.25 * rows[-1][1], 286, code)

    def test_own_parchment_text(self):
        """The user's own words are kept, drawn safely and fit the parchment, whatever they write."""
        from xml.etree import ElementTree

        from frabjous.config import SCROLL_TEXT_LIMIT, clean_scroll_text
        from frabjous.layers import _own_layout, build_signature_scroll_svg
        self.assertEqual(DEFAULT_CONFIG["scroll_text"], "")
        self.assertEqual(clean_scroll_text("  a \t b\n\n \x00\x0b\ud800c\ufffe "), "a b\nc")
        self.assertEqual(clean_scroll_text(" \n "), "")
        self.assertEqual(len(clean_scroll_text("x" * 500)), SCROLL_TEXT_LIMIT)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cfg.json"
            for given, kept in (("İyi ki\ndoğdun!", "İyi ki\ndoğdun!"), (5, ""), (None, "")):
                path.write_text(json.dumps({"scroll_text": given}), encoding="utf-8")
                self.assertEqual(load_config(path)["scroll_text"], kept)
        self.assertEqual(_own_layout("Ayşe & Mehmet\n♥\n12 Haziran")[0], ["Ayşe & Mehmet", "♥", "12 Haziran"])     # their own lines stay
        self.assertEqual(_own_layout("新年快乐，万事如意")[0], ["新年快乐，", "万事如意"])
        for text in ("J", "Merhaba", "a\nb\nc\nd\ne\nf", "<b>&amp;</b> \"{x}\" %s", "Go! 🎉", "عيد ميلاد سعيد يا أليس", "जन्मदिन मुबारक हो",
                     "お誕生日おめでとうございます、アリス！", "x" * 120, "W" * 120, "a " * 60, "\n".join("abcdefghi"), "\n".join("abcdefghijklm"), "お誕生日" * 30, "çok uzun bir yazı " * 6, "- / _ @", "github.com/senerse/frabjous"):
            text = clean_scroll_text(text)
            lines, size, _script, room = _own_layout(text)
            self.assertLessEqual(len(lines), 9, text)
            self.assertLessEqual(room, 580, text)
            self.assertEqual("".join("".join(lines).split()), "".join(text.split()), text)           # nothing is lost
            self.assertGreater(size, 17, text)
            svg, height = build_signature_scroll_svg("original", text)
            self.assertEqual(height, 324 + room - 244, text)
            self.assertNotIn("original", svg)
            rows = [e for e in ElementTree.fromstring(svg).iter() if e.tag.endswith("text")]
            self.assertEqual(len(rows), len(lines), text)
            self.assertGreater(float(rows[0].get("y")) - 0.7 * size, 14, text)
            self.assertLess(float(rows[-1].get("y")) + 0.25 * size, height - 38, text)
        self.assertEqual(_own_layout("Merhaba")[3], 244)                          # a short text leaves the parchment as it is
        self.assertGreater(_own_layout("çok uzun bir yazı " * 6)[3], 400)          # a long one makes it longer

    def test_holiday_greeting(self):
        """On a holiday the parchment greets the day; not while only the decorations are up, and not with the themes off."""
        from frabjous import holiday
        from frabjous.layers import _own_layout
        self.addCleanup(i18n.set_language, "en")
        i18n.set_language("en")
        self.assertEqual(set(holiday.GREETINGS), set(holiday.THEMES))
        for country, day, expected in (
            ("TR", (2026, 12, 30), ""), ("TR", (2026, 12, 31), "Happy New Year!"), ("DE", (2027, 1, 1), "Happy New Year!"), ("TR", (2027, 1, 2), ""),
            ("TR", (2027, 3, 8), "Happy Eid!"), ("TR", (2027, 3, 11), "Happy Eid!"), ("TR", (2027, 3, 12), ""),
            ("TR", (2027, 4, 22), ""), ("TR", (2027, 4, 23), "Happy Children's Day!"), ("TR", (2027, 5, 19), "Happy Youth Day!"),
            ("TR", (2027, 8, 30), "Happy Victory Day!"), ("TR", (2027, 10, 29), "Happy Republic Day!"), ("TR", (2027, 2, 14), "Happy Valentine's Day!"),
            ("US", (2027, 10, 25), ""), ("US", (2027, 10, 31), "Happy Halloween!"), ("US", (2027, 7, 4), "Happy National Day!"),
            ("IE", (2027, 3, 17), "Happy St. Patrick's Day!"), ("GR", (2027, 5, 2), "Happy Easter!"), ("CN", (2027, 2, 6), "Happy Lunar New Year!"),
            ("IN", (2027, 10, 29), "Happy Diwali!"), ("TR", (2027, 6, 1), ""),
        ):
            self.assertEqual(holiday.greeting("auto", datetime(*day, 12), country), expected, (country, day))
            self.assertEqual(holiday.greeting("off", datetime(*day, 12), country), "")
        self.assertEqual(holiday.greeting("halloween", datetime(2027, 6, 1), "TR"), "Happy Halloween!")             # chosen by hand
        for when, comes in (((2026, 12, 30, 23, 29), False), ((2026, 12, 30, 23, 59, 47), True), ((2027, 1, 1, 0, 0, 5), True),
                            ((2027, 1, 1, 23, 0, 11), True), ((2027, 1, 1, 23, 59, 47), False), ((2026, 12, 20, 12), False),
                            ((2027, 10, 29, 12), True), ((2027, 10, 28, 12), False), ((2027, 6, 1, 12), False)):
            self.assertEqual(holiday.trumpeter_comes("auto", datetime(*when), "TR"), comes, when)
            self.assertFalse(holiday.trumpeter_comes("off", datetime(*when), "TR"))
            self.assertFalse(holiday.trumpeter_comes("newyear", datetime(*when), "TR"))                            # the menu's choice counts
        for code in i18n.available():
            i18n.set_language(code)
            for text in (*holiday.GREETINGS.values(), *holiday.DAY_GREETINGS.values()):
                self.assertGreater(_own_layout(i18n.tr(text))[1], 40, (code, text))                                 # large enough to read

    def test_big_parchment(self):
        """The parchment that comes to the front: its picture, buttons, flight and holidays."""
        import xml.etree.ElementTree as ET
        from frabjous import almanac, weather
        from frabjous.layers import render_svg_to_pixbuf
        now = datetime(2027, 3, 9, 14, 20)
        live = weather._checked(weather.WeatherData(
            city="Llanfairpwllgwyngyllgogerychwyrndrobwllllantysilio", temp_c=-12.4, feels_c=-20, humidity=100, wind_kmh=120, wmo_code=95, source="open-meteo",
            sunrise="2027-03-09T07:20", sunset="2027-03-09T19:05", updated_ts=1.0,
            hours=[[f"{datetime.now().year + 1}-03-09T{h:02d}:00", -10 - h, 73, 100, h % 2] for h in range(24)],
            days=[[f"{datetime.now().year + 1}-03-{9 + d:02d}", 61, 5 + d, -30, 100] for d in range(7)]))
        self.assertEqual((len(live.hours), len(live.days)), (24, 7))
        for code in ("en", *sorted(p.stem for p in i18n.LOCALE_DIR.glob("*.json"))):
            i18n.set_language(code)
            for forecast in (live, None, weather.WeatherData(temp_c=3.0, source="wttr.in")):
                ET.fromstring(almanac.build_sheet_svg(now, forecast, 2027, 3, country="TR"))
        i18n.set_language("en")
        picture = render_svg_to_pixbuf(almanac.build_sheet_svg(now, live, 2027, 3), 656, 400)
        self.assertEqual((picture.get_width(), picture.get_height()), (656, 400))
        self.assertEqual(set(almanac.named_days(2027, 3, "auto", "TR").values()), {"Eve of the Feast", "Sugar Feast"})
        self.assertEqual(almanac.named_days(2026, 12, "auto", "TR"), {31: "New Year's Eve"})
        self.assertEqual(almanac.named_days(2026, 12, "off", "TR"), {})
        for screen in ((1280, 720), (1920, 1080), (3440, 1440), (1080, 1920)):
            rest = x, y, w, h = almanac.place(*screen)
            self.assertTrue(x > 0 and y > 0 and x + w < screen[0] and y + h < screen[1], screen)
            for key, (bx, by, bw, bh) in almanac.BUTTONS.items():
                self.assertEqual(almanac.button_at(x + (bx + bw / 2) * w / almanac.WIDTH, y + (by + bh / 2) * h / almanac.HEIGHT, rest), key)
            self.assertEqual((almanac.button_at(x + w * 0.3, y + h * 0.5, rest), almanac.button_at(x - 1, y, rest)), ("sheet", None))
            home = (screen[0] * 0.45, screen[1] * 0.62, 100.0, 61.0)
            self.assertEqual(almanac.flight(1.0, home, rest)[0], tuple(map(float, rest)))
            sizes = [almanac.flight(i / 60, home, rest)[0][2] for i in range(61)]
            self.assertAlmostEqual(sizes[0], 100.0)
            self.assertLess(max(b / a for a, b in zip(sizes, sizes[1:])), 1.15)      # no jumps on the way

    def test_guard_parts_lie_on_the_picture(self):
        """The puppet of each guard must cover the painted one exactly, by night and by day, or he jumps when he starts to move."""
        from gi.repository import GdkPixbuf
        assets = PROJECT_ROOT / "assets"

        def pixels(name):
            pb = GdkPixbuf.Pixbuf.new_from_file(str(assets / name))
            data, stride, n = pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()
            return lambda x, y: data[y * stride + x * n:y * stride + x * n + 3]
        for rig, scene in (("guard_rig.png", "scene_fg.jpg"), ("guard_rig_day.png", "scene_fg_day.jpg")):
            part, picture = pixels(rig), pixels(scene)
            for side in (0, 1):
                off = []
                for x in range(240, 420, 9):
                    for y in range(800, 1040, 9):                                     # the middle of the card, second column of the sheet
                        there = picture(x, y) if side == 0 else picture(2601 - x, y + 1)
                        off += [abs(a - b) for a, b in zip(part(704 + x, y - 396 + 800 * side), there)]
                self.assertLess(sum(off) / len(off), 1.5, (rig, side))

    def test_no_lines_around_a_moving_guard(self):
        """On screens smaller than the picture the borders of the puppet's parts must not show as thin lines."""
        from gi.repository import GdkPixbuf
        from frabjous.app import render_gl_preview

        k = 1366 / 2560
        with tempfile.TemporaryDirectory() as folder:
            for side, t in ((0, 12.4), (1, 229.0)):                                   # moments when that guard moves
                path = Path(folder) / f"{side}.png"
                render_gl_preview(path, 1366, 768, time_mode="noon", weather_mode="clear", t_sec=t,
                                  dt_override=datetime(2026, 6, 1, 12, 10).astimezone())
                pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
                data, stride, n = pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()

                def light(x, y):
                    return sum(data[y * stride + x * n:y * stride + x * n + 3])
                spots = 0
                for px in range(420, 690, 2):                                         # the plain sky above his hat
                    for py in range(385, 412):
                        x, y = round((px if side == 0 else 2601 - px) * k), round(py * k)
                        spots += light(x, y) + 30 < min(light(x, y - 2), light(x, y + 2))
                self.assertLess(spots, 80, side)

    def test_every_text_is_translated(self):
        """Every interface text is in every language file, with the same placeholders and nothing left over."""
        import ast
        import json

        from frabjous import about, atmosphere, audio, config, herald, holiday, weather
        used = {about.TAGLINE, about.MEANING, about.GIFT, about.SCROLL, "Living Wallpaper", *atmosphere.CONDITION_NAMES.values(), *holiday.COUNTRIES.values()}
        used |= {text for pair in about.CREDITS for text in pair}
        for table in (atmosphere.TIME_MODES, weather.WEATHER_MODES, audio.CHIME_STYLES, herald.HOUR_SCENES, holiday.HOLIDAY_MODES):
            used |= {label for _key, label in table}
        used |= {*holiday.GREETINGS.values(), *holiday.DAY_GREETINGS.values()}
        used |= {label for label, _volume in config.VOLUMES} | {title for _theme, title, _fw in holiday.TURKISH_DAYS.values()}
        used |= {"Morning", "Noon", "Evening", "Night", "Partly Cloudy", "Overcast", "Eve of the Feast", "Sugar Feast", "Eid al-Fitr",
                 "St. Patrick's Day", "New Year's Eve", "Happy Easter", "Diwali", "not found"}
        for path in (PROJECT_ROOT / "src" / "frabjous").glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "tr":
                    used |= {c.value for c in ast.walk(node.args[0]) if isinstance(c, ast.Constant)}
        same_everywhere = {"MIT", "Open-Meteo.com (CC BY 4.0)", "Şener Seymenoğlu", "Westminster", "Hong Kong", "Sri Lanka", "Belarus", "Moldova", "Nepal",
                           "Kenya", "Peru", "Pakistan", "Vietnam", "Türkiye", "Diwali"}
        self.assertTrue(list(i18n.LOCALE_DIR.glob("*.json")))
        for path in i18n.LOCALE_DIR.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            strings = data["strings"]
            self.assertEqual(used - set(strings) - same_everywhere, set(), path.name)
            self.assertEqual(set(strings) - used, set(), path.name)
            self.assertEqual([len(data[k]) for k in ("months", "weekdays", "weekdays_short")], [12, 7, 7])
            if not re.search("[a-z]", "".join(data["months"] + data["weekdays"])):     # another alphabet: nothing may stay in Latin letters
                self.assertEqual(used - set(strings) - {"MIT", "Open-Meteo.com (CC BY 4.0)", "Şener Seymenoğlu"}, set(), path.name)
            for key, count in (("months_in_date", 12), ("weekdays_upper", 7)):
                self.assertEqual(len(data.get(key, [0] * count)), count, path.name)
            for english, other in strings.items():
                self.assertTrue(other.strip(), english)
                self.assertEqual(sorted(re.findall(r"{\w+}", english)), sorted(re.findall(r"{\w+}", other)), english)

    def test_config_roundtrip_and_sanitization(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_p = Path(tmp) / "cfg.json"
            self.assertEqual(load_config(cfg_p), DEFAULT_CONFIG)
            save_config({"show_seconds": False, "volume": 0.8, "always_on_top": True}, cfg_p)
            loaded = load_config(cfg_p)
            self.assertFalse(loaded["show_seconds"])
            self.assertEqual(loaded["volume"], 0.8)
            self.assertTrue(loaded["always_on_top"])

            auto_p = Path(tmp) / "autostart" / "frabjous.desktop"
            self.assertFalse(is_autostart_enabled(auto_p))
            set_autostart_enabled(True, exec_path="/opt/bin/frabjous", path=auto_p)
            self.assertTrue(is_autostart_enabled(auto_p))
            auto_txt = auto_p.read_text(encoding="utf-8")
            self.assertIn("Exec=/opt/bin/frabjous --replace --delay 2", auto_txt)
            self.assertIn("X-GNOME-Autostart-enabled=true", auto_txt)
            set_autostart_enabled(False, path=auto_p)
            self.assertFalse(is_autostart_enabled(auto_p))

    def test_svg_layers_render_cleanly(self):
        scene = load_scene()
        crop = scene["tower_crop"]
        dt = datetime(2026, 12, 1, 21, 45, 25)
        parts = format_clock_parts(dt)

        for svg_txt, w, h in (
            (build_chamber_mask_svg(scene, crop, 338, 756), 338, 756),
            (build_chamber_glass_svg(scene, crop, 338, 756), 338, 756),
            (build_pendulum_upright_svg(0.0), 120, 360),
            (build_pendulum_clipped_svg(scene, crop, 338, 756, 6.0), 338, 756),
            (build_hands_svg(dt, scene, show_seconds=True), 196, 196),
            (build_date_plaque_svg(parts, show_subline=True), 215, 81),
            (build_firefly_glow_svg(), 64, 64),
        ):
            pb = render_svg_to_pixbuf(svg_txt, w, h)
            self.assertEqual(pb.get_width(), w)
            self.assertEqual(pb.get_height(), h)
            self.assertTrue(pb.get_has_alpha())

    def test_css_valid(self):
        errors = []
        prov = Gtk.CssProvider()
        prov.connect("parsing-error", lambda _p, _s, err: errors.append(str(err)))
        prov.load_from_data(build_ui_css().encode("utf-8"))
        self.assertEqual(errors, [])

    def test_wav_synthesis(self):
        with tempfile.TemporaryDirectory() as tmp:
            for kind, strikes in (("ding_dong", 1), ("hour_chime", 2), ("tick", 1)):
                p = Path(tmp) / f"{kind}.wav"
                synthesize_chime_wav(kind, p, volume=0.5, strikes=strikes)
                self.assertTrue(p.is_file())
                with wave.open(str(p), "rb") as wf:
                    self.assertEqual(wf.getnchannels(), 1 if kind == "tick" else 2)
                    self.assertEqual(wf.getsampwidth(), 2)
                    self.assertEqual(wf.getframerate(), 44100)
                    self.assertGreater(wf.getnframes(), 500)

    def test_headless_tower_preview(self):
        scene = load_scene()
        pb = render_scene_preview(
            scene,
            out_w=338,
            out_h=756,
            dt=datetime(2026, 12, 1, 21, 45, 25),
            crop=scene["tower_crop"],
            angle_deg=6.0,
        )
        self.assertEqual(pb.get_width(), 338)
        self.assertEqual(pb.get_height(), 756)

    def test_extract_bg_pixbuf_rgba_alignment_non_mult4_widths(self):
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf

        scene = load_scene()
        src_pb = GdkPixbuf.Pixbuf.new_from_file(str(resolve_wallpaper_path(scene)))
        crop = scene["tower_crop"]
        for out_w, out_h in ((338, 756), (337, 755)):
            pb = extract_bg_pixbuf(src_pb, crop, out_w, out_h)
            self.assertEqual(pb.get_n_channels(), 4)
            self.assertEqual(pb.get_rowstride() % 4, 0)
            self.assertEqual(pb.get_width(), out_w)
            self.assertEqual(pb.get_height(), out_h)

    def test_weather_and_atmosphere_modes(self):
        from datetime import timezone, timedelta
        from frabjous.atmosphere import atmosphere_status_label, compute_atmosphere, compute_lunar_phase
        from frabjous.weather import WeatherData, WeatherService, map_wmo_code

        self.assertEqual(map_wmo_code(0), ("clear", "Clear"))
        self.assertEqual(map_wmo_code(61), ("rain", "Rainy"))
        self.assertEqual(map_wmo_code(73), ("snow", "Snowy"))
        self.assertEqual(map_wmo_code(95), ("storm", "Stormy"))
        self.assertEqual(map_wmo_code(45), ("fog", "Foggy"))

        with tempfile.TemporaryDirectory() as tmp:
            cache_p = Path(tmp) / "weather.json"
            ws = WeatherService(cache_file=cache_p)
            sample = WeatherData(city="İstanbul", lat=41.0, lon=29.0, temp_c=14.6, wmo_code=61, condition="rain", label="Rainy")
            ws._save_cache(sample)
            ws2 = WeatherService(cache_file=cache_p)
            cached = ws2.get_cached()
            self.assertIsNotNone(cached)
            self.assertEqual(cached.city, "İstanbul")
            self.assertIn("15°C", cached.summary_text())

        dt = datetime(2026, 12, 2, 13, 0, 0, tzinfo=timezone(timedelta(hours=3)))
        morning = compute_atmosphere(dt, time_mode="morning", weather_mode="clear")
        noon = compute_atmosphere(dt, time_mode="noon", weather_mode="clear")
        evening_rain = compute_atmosphere(dt, time_mode="evening", weather_mode="rain")
        night = compute_atmosphere(dt, time_mode="night", weather_mode="clear")
        storm = compute_atmosphere(dt, time_mode="noon", weather_mode="storm")
        snow = compute_atmosphere(dt, time_mode="night", weather_mode="snow")
        fog = compute_atmosphere(dt, time_mode="morning", weather_mode="fog")

        self.assertGreater(morning["sun_intensity"], 0.8)
        self.assertEqual(morning["candle_strength"], 0.0)
        self.assertEqual(morning["lantern_strength"], 0.0)
        self.assertGreater(noon["sun_intensity"], 0.9)
        self.assertEqual(noon["candle_strength"], 0.0)
        self.assertEqual(noon["lantern_strength"], 0.0)
        self.assertLess(noon["moon_keep"], 0.05)
        self.assertGreater(evening_rain["candle_strength"], 0.8)
        self.assertGreater(evening_rain["lantern_strength"], 0.8)
        self.assertGreater(night["moon_keep"], 0.9)
        self.assertGreater(night["star_strength"], 0.5)
        self.assertGreater(night["lantern_strength"], 0.9)
        self.assertGreater(evening_rain["rain_amount"], 0.7)
        self.assertGreater(storm["lightning_enable"], 0.9)
        self.assertGreater(snow["snow_amount"], 0.8)
        self.assertGreater(fog["fog_amount"], 0.8)
        self.assertIn("Morning", atmosphere_status_label("morning", "clear"))

        # Timezone-aware sunset check: Dec 2 18:32 UTC+3 (Ankara) vs same instant in New York (UTC-5)
        utc_instant = datetime(2026, 12, 2, 15, 32, 0, tzinfo=timezone.utc)
        ankara_w = WeatherData(
            city="Ankara",
            lat=39.93,
            lon=32.86,
            timezone="Europe/Istanbul",
            utc_offset_seconds=10800,
            sunrise="2026-12-02T07:51",
            sunset="2026-12-02T17:34",
            condition="clear",
            source="open-meteo",
        )
        ny_w = WeatherData(
            city="New York",
            lat=40.71,
            lon=-74.01,
            timezone="America/New_York",
            utc_offset_seconds=-18000,
            sunrise="2026-12-02T07:03",
            sunset="2026-12-02T16:28",
            condition="clear",
            source="open-meteo",
        )
        at_ankara = compute_atmosphere(utc_instant, time_mode="auto", weather_mode="clear", live_weather=ankara_w)
        at_ny = compute_atmosphere(utc_instant, time_mode="auto", weather_mode="clear", live_weather=ny_w)
        self.assertEqual(at_ankara["sun_intensity"], 0.0)
        self.assertGreater(at_ankara["candle_strength"], 0.9)
        self.assertGreater(at_ny["sun_intensity"], 0.8)
        self.assertEqual(at_ny["candle_strength"], 0.0)
        self.assertEqual(at_ny["lantern_strength"], 0.0)

        # 24-hour sweep invariant: no candles/lanterns while sun is up, plus rainbow left->top->right sun arc
        base_day = datetime(2026, 12, 2, 0, 0, 0, tzinfo=timezone(timedelta(hours=3)))
        for half_h in range(48):
            st = compute_atmosphere(base_day + timedelta(minutes=30 * half_h), time_mode="auto", weather_mode="clear", live_weather=ankara_w)
            if st["sun_intensity"] > 0.01:
                self.assertEqual(st["candle_strength"], 0.0)
                self.assertEqual(st["lantern_strength"], 0.0)

        at_morn = compute_atmosphere(base_day + timedelta(hours=9), time_mode="auto", weather_mode="clear", live_weather=ankara_w)
        at_noon = compute_atmosphere(base_day + timedelta(hours=12, minutes=42), time_mode="auto", weather_mode="clear", live_weather=ankara_w)
        at_late = compute_atmosphere(base_day + timedelta(hours=16, minutes=30), time_mode="auto", weather_mode="clear", live_weather=ankara_w)
        self.assertLess(at_morn["sun_pos"][0], 0.30)
        self.assertTrue(0.45 <= at_noon["sun_pos"][0] <= 0.55)
        self.assertLess(at_noon["sun_pos"][1], at_morn["sun_pos"][1])
        self.assertLess(at_noon["sun_pos"][1], at_late["sun_pos"][1])
        self.assertGreater(at_late["sun_pos"][0], 0.70)

        # Real lunar phase checks & cloud speed ordering
        p_new, i_new = compute_lunar_phase(947182440.0)
        p_full, i_full = compute_lunar_phase(947182440.0 + 14.765294 * 86400.0)
        p_dec2, i_dec2 = compute_lunar_phase(utc_instant.timestamp())
        self.assertLess(i_new, 0.02)
        self.assertGreater(i_full, 0.98)
        self.assertTrue(0.70 < p_dec2 < 0.85 and 0.30 < i_dec2 < 0.75)

        at_cloudy = compute_atmosphere(dt, time_mode="noon", weather_mode="cloudy")
        at_rain = compute_atmosphere(dt, time_mode="noon", weather_mode="rain")
        self.assertLess(noon["cloud_speed"], at_cloudy["cloud_speed"])
        self.assertLess(at_cloudy["cloud_speed"], at_rain["cloud_speed"])
        self.assertLess(at_rain["cloud_speed"], storm["cloud_speed"])
        self.assertGreater(at_rain["wetness"], 0.7)

        from frabjous.layers import build_floating_lantern_svg

        lantern_pb = render_svg_to_pixbuf(build_floating_lantern_svg(), 96, 128)
        self.assertEqual((lantern_pb.get_width(), lantern_pb.get_height()), (96, 128))
        self.assertTrue(lantern_pb.get_has_alpha())

    def test_moon_phase_matches_the_almanac(self):
        from datetime import timezone
        from frabjous.atmosphere import compute_lunar_phase
        for when, want in (((2024, 4, 8, 18, 21), 0.0), ((2025, 1, 6, 23, 56), 0.25), ((2025, 3, 14, 6, 55), 0.5), ((2025, 1, 21, 20, 31), 0.75)):
            phase, lit = compute_lunar_phase(datetime(*when, tzinfo=timezone.utc).timestamp())
            self.assertLess(abs((phase - want + 0.5) % 1.0 - 0.5), 0.004, when)          # within three hours
            self.assertAlmostEqual(lit, {0.0: 0.0, 0.5: 1.0}.get(want, 0.5), delta=0.02)

    def test_atmosphere_blend_and_plaque_weather(self):
        from datetime import timedelta, timezone
        from frabjous.atmosphere import blend_atmosphere, compute_atmosphere, plaque_weather
        from frabjous.weather import WeatherData

        dt = datetime(2026, 12, 25, 22, 0, tzinfo=timezone(timedelta(hours=3)))
        clear = compute_atmosphere(dt, time_mode="night", weather_mode="clear")
        storm = compute_atmosphere(dt, time_mode="night", weather_mode="storm")
        mid = blend_atmosphere(clear, storm, 1.0)
        self.assertTrue(clear["rain_amount"] < mid["rain_amount"] < storm["rain_amount"])
        self.assertEqual(blend_atmosphere(None, storm, 0.016)["rain_amount"], storm["rain_amount"])
        self.assertEqual(mid["condition"], "storm")

        icy = WeatherData(city="Kars", temp_c=-8.0, condition="clear", utc_offset_seconds=10800, lat=40.6, lon=43.1)
        at = compute_atmosphere(dt, live_weather=icy)
        self.assertEqual(at["cold"], 1.0)
        info = plaque_weather(at, icy)
        self.assertEqual((info["icon"], info["temp"], info["city"]), ("moon", "-8°", "Kars"))
        parts = format_clock_parts(dt)
        for icon in ("clear", "moon", "cloudy", "rain", "storm", "snow", "fog"):
            svg = build_date_plaque_svg(parts, weather=dict(info, icon=icon, city="A&B <x>"))
            pb = render_svg_to_pixbuf(svg, 215, 111)
            self.assertEqual(pb.get_width(), 215)

    def test_chime_styles(self):
        from array import array
        from concurrent.futures import ProcessPoolExecutor
        from frabjous.audio import VALID_CHIME_STYLES

        with tempfile.TemporaryDirectory() as tmp, ProcessPoolExecutor(5) as pool:
            jobs = {st: pool.submit(synthesize_chime_wav, "hour_chime", f"{tmp}/{st}.wav", 0.5, 0, st)
                    for st in (*VALID_CHIME_STYLES, "herald")}
            for style, job in jobs.items():
                job.result()
                with wave.open(f"{tmp}/{style}.wav", "rb") as wf:
                    seconds = wf.getnframes() / wf.getframerate()
                    pcm = array("h", wf.readframes(wf.getnframes()))
                self.assertLess(seconds, 7.5, style)
                self.assertTrue((0.19 if style == "herald" else 0.35) < max(map(abs, pcm)) / 32767 < 0.45, style)
                self.assertLess(max(map(abs, pcm[:20])), 700, style)
                self.assertLess(max(map(abs, pcm[-200:])), 60, style)

    def test_pendulum_sync_and_geometry(self):
        from frabjous import rabbit
        from frabjous.app import pendulum_phase, second_hand_deg

        base = 1_798_000_000
        for sec in range(6):
            self.assertAlmostEqual(pendulum_phase(base + sec), 1.0 if sec % 2 == 0 else -1.0)
            self.assertAlmostEqual(pendulum_phase(base + sec + 0.5), 0.0)
        for sec in range(61):   # on a full second the hand is in place and the pendulum at its end
            self.assertAlmostEqual(second_hand_deg(base - base % 60 + sec) % 360.0, sec * 6.0 % 360.0)
        for i in range(200):    # the hand has moved as far as the pendulum at that moment
            wall = base + i * 0.037
            moved = (second_hand_deg(wall) / 6.0) % 1.0
            swung = abs(pendulum_phase(wall) - pendulum_phase(math.floor(wall))) / 2.0
            self.assertAlmostEqual(moved, swung % 1.0, places=5)
        scene = load_scene()
        ch = compute_layout(scene, {"x": 0, "y": 0, "w": 1, "h": 1}, 2560, 1440)["chamber"]
        k = ch["pend_h"] / 360.0
        self.assertAlmostEqual(ch["pend_w"] / 120.0, k)          # the drawing does not shift within its box
        self.assertAlmostEqual(ch["pend_y"] + 22.0 * k, ch["pivot_y"])
        self.assertAlmostEqual(ch["pend_x"] + 60.0 * k, ch["pivot_x"])
        # The end of the swing never touches the rope
        reach = ch["rod_len"] * math.sin(math.radians(ch["max_angle_deg"])) + 45.0 * k
        self.assertLess(ch["pivot_x"] + reach, rabbit.ROPE_X)
        # The rabbit has the same height at the door and inside
        door = rabbit.scene_state(-4.31, 0)["rabbit"]["unit"]
        self.assertAlmostEqual(rabbit.scene_state(-0.5, 0)["rabbit"]["unit"], door, delta=0.5)

    def test_guards_watch_and_blink(self):
        from frabjous import rabbit

        self.assertEqual(rabbit.guard_gaze(-12.0, 0)[2], 0.0)
        self.assertEqual(rabbit.guard_gaze(rabbit.scene_end(0), 0)[2], 0.0)
        left, right, weight = rabbit.guard_gaze(-6.0, 0)
        self.assertEqual(weight, 1.0)
        self.assertTrue(left[0] > 0.2 and right[0] < -0.2)       # both look at the path
        self.assertTrue(left[1] > 0.2 and right[1] > 0.2)
        for strikes in (0, 12):
            t, prev = rabbit.START, None
            while t < rabbit.scene_end(strikes):
                l, r, w = rabbit.guard_gaze(t, strikes)
                now = [v * w for v in (*l, *r)]
                if prev:
                    self.assertLess(max(abs(a - b) for a, b in zip(now, prev)), 0.08, t)
                prev = now
                t += 1 / 60
        for side in (0, 1):
            lids = [rabbit.guard_blink(i / 60, side) for i in range(60 * 60)]
            blinks = sum(1 for a, b in zip(lids, lids[1:]) if a < 0.5 <= b)
            self.assertTrue(9 <= blinks <= 26, blinks)
            self.assertLess(sum(v > 0.5 for v in lids) / len(lids), 0.08)

    def test_weather_sounds(self):
        from concurrent.futures import ProcessPoolExecutor
        from multiprocessing import get_context
        from frabjous import ambience
        from frabjous.gl_engine import _lightning_state, lightning_strike

        with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
            jobs = [pool.submit(ambience.synthesize_rain)]
            jobs += [pool.submit(ambience.synthesize_thunder, k) for k in range(ambience.THUNDER_KINDS)]
            rain, *claps = [job.result() for job in jobs]
        self.assertEqual(len(rain), 2 * int(ambience.RAIN_SECONDS * ambience.RATE))
        # The loop seam is no larger than the usual difference between neighbouring samples
        usual = max(abs(rain[i] - rain[i - 2]) for i in range(2, len(rain), 2))
        self.assertLessEqual(abs(rain[0] - rain[-2]), usual)
        for clap in claps:
            self.assertGreater(max(map(abs, clap)), 30000)
            self.assertLess(max(map(abs, clap[:10])), 1500)
            self.assertLess(max(map(abs, clap[-200:])), 400)
        # Mixing chunks: the limit is never exceeded, and finished thunder leaves the list
        playing = [[claps[0], len(claps[0]) - 100, 1.0]]
        chunk = ambience.mix_chunk(rain, len(rain) - 50, 1.0, 1.0, playing)
        self.assertEqual(len(chunk), 2 * ambience.CHUNK)
        self.assertEqual(playing, [])
        # The sound trigger and the flash on screen fall on the same moment
        slot, since, _far = lightning_strike(100.0)
        self.assertGreater(_lightning_state(100.0 - since + 0.01, 1.0)[0], 0.5)
        self.assertEqual(lightning_strike(100.0 - since + 0.01)[0], slot)

    def test_guards_idle_rarely(self):
        from frabjous import rabbit

        for side in (0, 1):
            poses = [rabbit.guard_idle(i / 10, side) for i in range(4 * 36000)]      # 4 hours
            jaw = sum(1 for a, b in zip(poses, poses[1:]) if a[2] < 0.5 <= b[2])
            back = sum(1 for a, b in zip(poses, poses[1:]) if a[0] < 5.0 <= b[0])
            self.assertTrue(15 <= jaw <= 80 and 15 <= back <= 80, (side, jaw, back))
            self.assertLess(max(abs(a[0] - b[0]) for a, b in zip(poses, poses[1:])), 0.7)   # no jumps
            self.assertLess(max(abs(a[1] - b[1]) for a, b in zip(poses, poses[1:])), 1.6)
            # The blend with the original picture happens only while still (so shoulder and hair edges do not jump)
            for *pose, weight in poses:
                if weight < 0.999:
                    self.assertLess(max(map(abs, pose)), 0.02)

    def test_guard_arm_keeps_hold_of_spear(self):
        from frabjous import rabbit

        rest = rabbit.guard_arm(0.0)
        for got, want in zip(rest, (*rabbit.GUARD_ELBOW, 0.0, 0.0)):
            self.assertAlmostEqual(got, want, places=6)
        for i in range(-10, 81):     # bone lengths never change: the arm bends but does not grow
            deg = i / 10
            elbow = rabbit.guard_arm(deg)[:2]
            shoulder = rabbit.guard_joint(rabbit.GUARD_SHOULDER, deg)
            self.assertAlmostEqual(math.dist(shoulder, elbow), math.dist(rabbit.GUARD_SHOULDER, rabbit.GUARD_ELBOW), places=5)
            self.assertAlmostEqual(math.dist(elbow, rabbit.GUARD_WRIST), math.dist(rabbit.GUARD_ELBOW, rabbit.GUARD_WRIST), places=5)

    def test_precipitation_random_after_long_uptime(self):
        """Rain and snow do not use the fractional hash that breaks down as the clock grows (the flakes would line up)."""
        from frabjous.shaders import WEATHER_FG_FRAGMENT_SHADER as src

        text = src.decode("utf-8")
        for name in ("float rain_layer(", "float snow_layer("):
            body = text[text.index(name):]
            body = body[:body.index("\n}\n")]
            self.assertIn("cell_rand(", body)
            self.assertNotIn("hash2", body)

    def test_snow_hatter_follows_snow(self):
        from frabjous import rabbit

        self.assertEqual(rabbit.snow_hatter_layers(0.0), [])
        self.assertEqual(rabbit.snow_hatter_layers(1.0), [1.0] * rabbit.HATTER_STAGES)
        half = rabbit.snow_hatter_layers(0.6)
        self.assertTrue(0 < len(half) < rabbit.HATTER_STAGES)
        self.assertTrue(all(v == 1.0 for v in half[:-1]))     # a stage does not start before the one below it is complete
        self.assertGreater(rabbit.snow_hatter_rect()[1], 1035.0)          # does not cover the parchment

    def test_about_matches_readme(self):
        from frabjous import about

        readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
        for text in (about.APP_NAME, *about.MEANING.split("\n"), *(v.replace("\n", " ") for _, v in about.CREDITS), *(u for _, u in about.LINKS)):
            self.assertIn(text, readme)

    def test_herald_scene(self):
        import math

        from frabjous import audio, herald

        self.assertIn(herald.STYLE, audio._MELODIES)
        self.assertEqual(DEFAULT_CONFIG["hour_scene"], "rabbit")
        self.assertIn(DEFAULT_CONFIG["hour_scene"], dict(herald.HOUR_SCENES))
        self.assertIsNone(herald.pose(-12.0))
        self.assertIsNone(herald.pose(11.9))
        self.assertEqual(herald.pose(0.2)["raised"], 1.0)              # the first note comes when the trumpet is at his lips
        self.assertEqual(herald.pose(3.0)["opened"], 1.0)
        self.assertGreater(herald.blowing(2.5), 0.9)
        self.assertEqual(herald.blowing(-1.0), 0.0)
        prev = None
        for i in range(-638, 1180):
            quads = [(n, c) for n, c, *_ in herald.draw_list(herald.pose(i / 100)) if n not in ("scroll", "head_blow")]
            for name, c in quads:                                      # parts are never stretched
                x0, y0, x1, y1 = herald.BOXES[name]
                self.assertAlmostEqual(math.dist(c[0], c[1]), (x1 - x0) * herald.UNIT, places=3)
                self.assertAlmostEqual(math.dist(c[0], c[2]), (y1 - y0) * herald.UNIT, places=3)
            if prev:                                                   # no sudden jumps
                self.assertLess(max(math.dist(a, b) for (_n, p), (_m, q) in zip(prev, quads) for a, b in zip(p, q)), 7.0, i / 100)
            prev = quads
        for edge in (-6.38, 11.78):                                    # off stage he is completely behind the tower
            self.assertLess(max(x for _n, c, *_ in herald.draw_list(herald.pose(edge)) for x, _y in c), 1410.0)
        # The parchment is in the middle of the moon
        from frabjous import shaders
        mx, my = map(float, re.search(rb"MOON_C = vec2\(([\d.]+), ([\d.]+)\)", shaders.ATMOS_BG_FRAGMENT_SHADER).groups())
        pts = [q for n, c, *_ in herald.draw_list(herald.pose(3.0)) if n == "scroll" for q in c]
        xs, ys = zip(*pts)
        self.assertAlmostEqual((min(xs) + max(xs)) / 2, mx * 2560, delta=6)
        self.assertAlmostEqual((min(ys) + max(ys)) / 2, my * 1440, delta=10)
        # A longer one keeps its top and its roll and only hangs lower
        for e in (-1.6, 3.0):
            short, long = ([c for n, c, *_ in herald.draw_list(herald.pose(e), k) if n == "scroll"] for k in (1.0, 2.0))
            self.assertEqual(short[0][:2], long[0][:2])
            self.assertGreater(long[-1][2][1], short[-1][2][1])
        self.assertAlmostEqual(math.dist(short[-1][0], short[-1][2]), math.dist(long[-1][0], long[-1][2]), delta=0.5)

    def test_cat_scene(self):
        import math

        from frabjous import cat, herald, rabbit

        self.assertLessEqual(cat.end_time(), rabbit.STAGE_END)
        self.assertEqual(rabbit.hourly_elapsed(datetime(2026, 12, 25, 15, 0, 15)), (15.0, 0))
        self.assertLess(cat.LEAVE_AT + cat.clip_length("leave"), -5.4)          # on the roof before the trumpeter appears
        self.assertIsNone(herald.pose(cat.RETURN_AT + 0.21))                    # returns when the trumpeter goes in
        self.assertLessEqual(herald.PREVIEW_START, cat.LEAVE_AT - cat.SETTLE)
        rects, (w, h) = cat.sheet()["rects"], cat.sheet()["size"]
        for x, y, rw, rh, *_o in rects.values():
            self.assertTrue(x + rw <= w and y + rh <= h)
        for name, start, stop in (("leave", cat.RAIL, cat.ROOF), ("return", cat.ROOF, cat.RAIL)):
            roots = cat.sheet()["roots"][name]
            self.assertIn(f"{name}_{len(roots) - 1}", rects)
            self.assertLess(math.dist(roots[0], start), 0.1)
            self.assertLess(math.dist(roots[-1], stop), 0.1)
            self.assertLess(max(math.dist(a, b) for a, b in zip(roots, roots[1:])), 14.0)
        for i in range(-1200, 1700):                                            # at least one frame at every moment, all at the same scale
            e = i / 100
            quads = cat.draw_list(1000.0 + e, e)
            self.assertTrue(quads)
            for _n, c, (u0, v0, u1, v1), _s, _a in quads:
                self.assertAlmostEqual(c[1][0] - c[0][0], (u1 - u0) * w * cat.UNIT / cat.TEX_UNIT, places=3)
                self.assertAlmostEqual(c[2][1] - c[0][1], (v1 - v0) * h * cat.UNIT / cat.TEX_UNIT, places=3)
        self.assertEqual(cat.vanish(0.0), 0.0)
        self.assertEqual(cat.vanish(cat.VANISH_EVERY * 0.5 + 4.0), 1.0)

    def test_cat_goes_inside_when_it_rains(self):
        import math

        from frabjous import cat

        self.assertIsNone(cat.Shelter().update(0.0, 5.0))
        self.assertEqual(cat.draw_list(5.0, shelter=cat.Shelter().update(0.85, 5.0)), [])     # already raining at the start
        for name, start, stop in (("hide", cat.RAIL, None), ("emerge", None, cat.RAIL), ("peek", None, None)):
            roots = cat.sheet()["roots"][name]
            for root, end in ((roots[0], start), (roots[-1], stop)):
                if end:
                    self.assertLess(math.dist(root, end), 0.1)
            self.assertLess(max(math.dist(a, b) for a, b in zip(roots, roots[1:])), 14.0)
            for i in range(len(roots)):
                self.assertIn(f"{name}_{i}", cat.sheet()["rects"])
        shelter, clips, last, inside = cat.Shelter(), [], None, 0
        for i in range(30 * 150):                                               # dry, 100 s of rain, dry again
            t = 100.0 + i / 30
            state = shelter.update(0.85 if 100 <= i < 3100 else 0.0, t)
            quads = cat.draw_list(t, shelter=state)
            if state and state[0] and (not clips or clips[-1] != state[0] or state[1] == 0.0):
                clips.append(state[0])
            x = sum(c[0] for c in quads[-1][1]) / 4 if quads else None
            if x is None:
                inside += 1
            elif last is not None:
                self.assertLess(abs(x - last), 45.0)
            if (x is None) != (last is None) and i:                             # appears and disappears behind the tower only
                self.assertLess(x if last is None else last, 1400.0)
                self.assertTrue(cat.behind_railing(state) or x is None)
            last = x
        self.assertEqual((clips[0], clips[-1]), ("hide", "emerge"))
        self.assertGreaterEqual(clips.count("peek"), 2)
        self.assertGreater(inside, 30 * 60)
        self.assertIsNone(state)
        shelter = cat.Shelter()
        shelter.update(0.0, 1.0)
        self.assertIsNone(shelter.update(0.85, 1.1, busy=True))                 # waits for the trumpeter scene to end
        self.assertEqual(shelter.update(0.85, 1.2), ("hide", 0.0))
        self.assertIsNone(shelter.update(0.0, 0.0, animate=False))              # without animation it is simply there

    def test_holiday_dates(self):
        from frabjous import holiday

        def at(*args):
            return datetime(*args)
        for when, on in ((at(2026, 12, 14), False), (at(2026, 12, 15), True), (at(2026, 12, 31, 23, 59), True),
                         (at(2027, 1, 7, 23), True), (at(2027, 1, 8), False), (at(2027, 6, 1), False)):
            fest = holiday.current("auto", when, "TR")
            self.assertEqual(bool(fest and fest.theme == "newyear"), on, when)
        self.assertEqual(holiday.current("newyear", at(2027, 6, 1), "TR").theme, "newyear")
        self.assertIsNone(holiday.current("off", at(2026, 12, 31), "TR"))
        new_year = holiday.Festival("newyear", "TR")
        self.assertIsNone(holiday.fireworks_elapsed(at(2026, 12, 31, 23, 59, 59)))
        self.assertEqual(holiday.fireworks_elapsed(at(2027, 1, 1, 0, 0, 5)), 5.0)
        self.assertIsNone(holiday.fireworks_elapsed(at(2027, 1, 1, 0, 10)))
        parts = {"weekday_upper": "PERŞEMBE"}
        self.assertEqual(holiday.dress_parts(parts, at(2026, 12, 31, 18, 48), new_year)["meta"], "New Year in 5h 12m")
        self.assertEqual(holiday.dress_parts(parts, at(2027, 1, 1), new_year)["weekday_upper"], "HAPPY NEW YEAR")
        i18n.set_language("tr")
        self.assertEqual(holiday.dress_parts(parts, at(2026, 12, 31, 18, 48), new_year)["meta"], "Yeni yıla 5 sa 12 dk")
        self.assertEqual(holiday.dress_parts(parts, at(2026, 12, 31, 23, 59), new_year)["meta"], "Yeni yıla 1 dk")
        self.assertEqual(holiday.dress_parts(parts, at(2027, 1, 1), new_year)["weekday_upper"], "MUTLU YILLAR")
        self.assertEqual(holiday.dress_parts(parts, at(2027, 1, 2), new_year), parts)
        self.assertEqual(holiday.dress_parts(parts, at(2027, 1, 20)), parts)

    def test_festival_calendar(self):
        from datetime import date

        from frabjous import holiday

        def theme(country, *ymd):
            fest = holiday.festival_on(date(*ymd), country)
            return fest and fest.theme

        for country, day, expected in (
            ("TR", (2027, 3, 8), "sugar"), ("TR", (2027, 3, 11), "sugar"), ("TR", (2027, 3, 12), None),
            ("TR", (2027, 5, 16), None),                                    # Eid al-Adha is left out on purpose
            ("TR", (2027, 4, 23), "children"), ("TR", (2027, 5, 19), "national"), ("TR", (2027, 8, 30), "national"),
            ("TR", (2027, 10, 28), "national"), ("TR", (2027, 10, 29), "national"), ("TR", (2027, 10, 31), None),
            ("TR", (2027, 11, 10), None), ("TR", (2027, 3, 28), None),
            ("US", (2027, 10, 31), "halloween"), ("US", (2027, 3, 28), "easter"), ("US", (2027, 7, 4), "national"),
            ("DE", (2027, 3, 28), "easter"), ("GR", (2027, 5, 2), "easter"), ("GR", (2027, 3, 28), None),
            ("CN", (2027, 2, 6), "lunar"), ("IN", (2027, 10, 29), "diwali"), ("JP", (2027, 2, 14), "hearts"),
            ("", (2027, 10, 31), None), ("", (2026, 12, 31), "newyear"),
        ):
            self.assertEqual(theme(country, *day), expected, (country, day))
        self.assertEqual([holiday.easter(y) for y in (2024, 2025, 2038)], [date(2024, 3, 31), date(2025, 4, 20), date(2038, 4, 25)])
        self.assertEqual([holiday.easter(y, True) for y in (2024, 2025)], [date(2024, 5, 5), date(2025, 4, 20)])
        republic = holiday.festival_on(date(2027, 10, 29), "TR")
        self.assertEqual(holiday.dress_parts({}, datetime(2027, 10, 29), republic)["meta"], "Republic Day")
        self.assertEqual(holiday.fireworks_elapsed(datetime(2027, 10, 29, 21, 0, 9), republic), 9.0)
        self.assertIsNone(holiday.fireworks_elapsed(datetime(2027, 10, 29, 20, 0, 9), republic))
        self.assertIsNone(holiday.fireworks_elapsed(datetime(2027, 4, 23, 21, 0, 9), holiday.festival_on(date(2027, 4, 23), "TR")))
        codes = holiday.MUSLIM | holiday.WEST_EASTER | holiday.EAST_EASTER | holiday.HALLOWEEN | holiday.LUNAR | holiday.DIWALI | set(holiday.NATIONAL)
        self.assertEqual(codes - set(holiday.COUNTRIES), set())
        with mock.patch.dict("os.environ", {"TZ": "Europe/Berlin"}):
            holiday.detect_country.cache_clear()
            self.assertEqual(holiday.detect_country(), "DE")
        holiday.detect_country.cache_clear()

    def test_festival_scenes(self):
        import math

        from frabjous import festival, holiday

        self.assertEqual(set(festival.SCENES) | {"newyear"}, set(holiday.THEMES))
        self.assertIsNone(festival.stage(None, 0.0))
        for theme, country in [(t, "TR") for t in festival.SCENES] + [("national", c) for c in holiday.NATIONAL]:
            for t in (0.0, 7.3, 5000.0):
                stage = festival.stage(holiday.Festival(theme, country), t)
                self.assertTrue(stage.ground)
                self.assertLess(len(stage.sky + stage.ground + stage.glow), 420, theme)
                for _n, c, _uv, _s, _a in stage.sky + stage.ground + stage.glow:   # stays a rectangle: no stretching
                    self.assertAlmostEqual(math.dist(c[0], c[3]), math.dist(c[1], c[2]), places=3)

    def test_flag_on_the_tower(self):
        """Every country has its flag; it flies on national days only, clear of the clock and inside the picture."""
        from gi.repository import GdkPixbuf
        from frabjous import festival, holiday
        from frabjous.app import render_gl_preview

        for country in holiday.COUNTRIES:
            fest = holiday.Festival("national", country)
            self.assertEqual(festival.flag_country(fest), country)
            length, height = festival.flag_size(country)
            self.assertLessEqual(height, festival.FLAG_HEIGHT)
            self.assertLessEqual(length, festival.FLAG_LENGTH + 0.01)
            self.assertNotRegex(festival.flag_path(country).read_text(encoding="utf-8"), r"<script|<image|<foreignObject|<!ENTITY")
        self.assertEqual(festival.flag_country(holiday.Festival("children", "TR")), "TR")
        for fest in (None, holiday.Festival("sugar", "TR"), holiday.Festival("national", "../x"), holiday.Festival("national", "")):
            self.assertEqual(festival.flag_country(fest), "")
        with tempfile.TemporaryDirectory() as folder:
            for country, colour in (("TR", (0.75, 0.20)), ("UA", None)):
                path = Path(folder) / f"{country}.png"
                render_gl_preview(path, 1280, 720, time_mode="noon", weather_mode="clear", dt_override=datetime(2026, 6, 1, 12, 10).astimezone(),
                                  holiday_mode="national", holiday_country=country, t_sec=12.4)
                pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
                px, rs, n = pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()
                x = int(festival.FLAG_X + 12) // 2
                top, low = (px[int(festival.FLAG_TOP + dy) // 2 * rs + x * n:][:3] for dy in (24, 82))
                if colour:
                    self.assertGreater(top[0], 255 * colour[0])
                    self.assertLess(top[1], 255 * colour[1])
                else:                                       # blue above yellow: the flag hangs the right way up
                    self.assertGreater(top[2], top[0] + 60)
                    self.assertGreater(low[0], low[2] + 60)

    def test_ropes_are_visible(self):
        """The decorations hang from ropes, so the ropes themselves must reach the screen."""
        from gi.repository import GdkPixbuf
        from frabjous import festival
        from frabjous.app import render_gl_preview

        frames = []
        with tempfile.TemporaryDirectory() as folder:
            for mode in ("off", "newyear"):
                path = Path(folder) / f"{mode}.png"
                render_gl_preview(path, 2560, 1440, time_mode="noon", weather_mode="clear", dt_override=datetime(2026, 6, 1, 12, 10).astimezone(),
                                  holiday_mode=mode, holiday_country="TR", t_sec=12.4)
                pb = GdkPixbuf.Pixbuf.new_from_file(str(path))
                frames.append((pb.get_pixels(), pb.get_rowstride(), pb.get_n_channels()))

        def pixel(frame, x, y):
            data, stride, n = frame
            return data[y * stride + x * n:y * stride + x * n + 3]
        for wire in festival.LONG:
            for i in range(1, 12):
                x, y = festival._along(festival.Stage(12.4).breeze(wire), i / 12)
                plain, dressed = (pixel(f, int(x), int(y)) for f in frames)
                self.assertGreater(sum(abs(a - b) for a, b in zip(plain, dressed)), 40, (round(x), round(y)))

    def test_rabbit_timeline(self):
        from frabjous import rabbit

        self.assertIsNone(rabbit.hourly_elapsed(datetime(2026, 12, 25, 14, 30, 0)))
        elapsed, strikes = rabbit.hourly_elapsed(datetime(2026, 12, 25, 23, 59, 50), count_hours=True)
        self.assertAlmostEqual(elapsed, -10.0)
        self.assertEqual(strikes, 12)
        self.assertEqual(rabbit.hourly_elapsed(datetime(2026, 12, 25, 15, 0, 1), True), (1.0, 3))
        self.assertEqual(rabbit.hourly_elapsed(datetime(2026, 12, 25, 15, 0, 1)), (1.0, 0))

        for strikes in (0, 1, 12):
            end = rabbit.scene_end(strikes)
            self.assertIsNone(rabbit.scene_state(end + 0.01, strikes))
            prev, was_chamber = None, None
            t = rabbit.START
            while t <= end:
                st = rabbit.scene_state(t, strikes)
                pose = st["rabbit"]
                # The rabbit must not teleport while it stays in the same place
                if pose and prev and pose["chamber"] == was_chamber:
                    self.assertLess(abs(pose["x"] - prev["x"]) + abs(pose["ground"] - prev["ground"]), 14.0, t)
                    # Nor may its pose change within a single frame
                    for key, limit in (("yaw", 0.35), ("lean", 0.12), ("hop", 0.12), ("squash", 0.09), ("ears", 0.2),
                                       ("run", 0.25), ("head_yaw", 0.2), ("head_pitch", 0.15), ("sink", 0.12)):
                        self.assertLess(abs(pose[key] - prev[key]), limit, (key, round(t, 2)))
                prev, was_chamber = pose, pose["chamber"] if pose else None
                t += 1 / 60
            # On every strike the rope is all the way down and the rabbit is at its end
            for pull in rabbit.pull_times(strikes):
                self.assertAlmostEqual(rabbit.rope_pull(pull, strikes), 1.0)
                self.assertTrue(rabbit.scene_state(pull, strikes)["rabbit"]["chamber"])

    def test_scene_assets_match(self):
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        from frabjous.config import SCENE_CLEAN_PATH, SCENE_DAY_PATH, SCENE_FG_PATH, SKY_PLATE_PATH

        for path in (SCENE_FG_PATH, SCENE_DAY_PATH, SCENE_CLEAN_PATH, SKY_PLATE_PATH):
            _fmt, w, h = GdkPixbuf.Pixbuf.get_file_info(str(path))
            self.assertEqual((w, h), (2560, 1440), path)

    def test_sky_mask_config_and_plaque_subline(self):
        from frabjous.config import DEFAULT_SKY_MASK_PATH
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf

        self.assertTrue(DEFAULT_SKY_MASK_PATH.is_file())
        pb = GdkPixbuf.Pixbuf.new_from_file(str(DEFAULT_SKY_MASK_PATH))
        self.assertEqual((pb.get_width(), pb.get_height()), (2560, 1440))
        self.assertGreaterEqual(pb.get_n_channels(), 3)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_p = Path(tmp) / "cfg.json"
            save_config(
                {
                    "mode": "tower",
                    "time_mode": "evening",
                    "weather_mode": "rain",
                    "animate_atmosphere": False,
                    "show_desktop_icons": False,
                },
                cfg_p,
            )
            loaded = load_config(cfg_p)
            self.assertEqual(loaded["mode"], "fullscreen")
            self.assertEqual(loaded["time_mode"], "evening")
            self.assertEqual(loaded["weather_mode"], "rain")
            self.assertFalse(loaded["animate_atmosphere"])
            self.assertFalse(loaded["show_desktop_icons"])

        parts = format_clock_parts(datetime(2026, 12, 1, 21, 5, 0))
        svg = build_date_plaque_svg(parts, show_subline=True, subline_override="21:05 • İstanbul • 14°C")
        self.assertIn("İstanbul", svg)

        from frabjous.gl_engine import GLTowerRenderer
        from frabjous.layers import compute_layout

        scene = load_scene()
        layout = compute_layout(scene, {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}, 1280, 720)
        verts = GLTowerRenderer.build_geometry_vertices(1280, 720, layout)
        self.assertEqual(len(verts), 5 * 16)

    def test_desktop_icons_grid_and_rendering(self):
        from frabjous.desktop_icons import (
            assign_grid_positions,
            build_icon_label_svg,
            build_icon_pill_svg,
            compute_grid_metrics,
            load_icon_positions,
            parse_xfce_icon_positions,
            save_icon_positions,
            wrap_icon_label,
        )

        self.assertEqual(wrap_icon_label("Tessera"), ["Tessera"])
        wrapped = wrap_icon_label("Reaper Prism Studio.", max_chars=13, max_lines=2)
        self.assertEqual(len(wrapped), 2)
        trunc = wrap_icon_label("VeryLongApplicationNameWithoutSpaces", max_chars=13, max_lines=2)
        self.assertEqual(len(trunc), 2)
        self.assertTrue(trunc[-1].endswith("…"))

        metrics = compute_grid_metrics((0, 0, 2560, 1440))
        self.assertEqual(metrics["cols"], 24)
        self.assertEqual(metrics["rows"], 13)

        with tempfile.TemporaryDirectory() as tmp:
            yaml_p = Path(tmp) / "icons.screen0.yaml"
            yaml_p.write_text(
                'configs:\n'
                '- level: 0\n'
                '  icons:\n'
                '    "trash:///":\n'
                '      row: 12\n'
                '      col: 23\n'
                '    "/home/user/Desktop/Geli\\u015Ftirme.txt":\n'
                '      row: 3\n'
                '      col: 0\n',
                encoding="utf-8",
            )
            parsed = parse_xfce_icon_positions(yaml_p)
            self.assertEqual(parsed["trash:///"], (12, 23))
            self.assertEqual(parsed["/home/user/Desktop/Geliştirme.txt"], (3, 0))

            pos_p = Path(tmp) / "desktop_icons.json"
            save_icon_positions({"a": (2, 1), "b": (2, 1)}, pos_p)
            loaded_pos = load_icon_positions(pos_p)
            self.assertEqual(loaded_pos["a"], (2, 1))

            assigned = assign_grid_positions(
                ["a", "b", "c", "d"],
                saved={"a": (2, 1), "b": (2, 1)},
                xfce_seed={"c": (12, 23)},
                cols=24,
                rows=13,
            )
            self.assertEqual(assigned["a"], (2, 1))
            self.assertNotEqual(assigned["b"], (2, 1))
            self.assertEqual(assigned["c"], (12, 23))
            self.assertEqual(assigned["d"], (0, 0))
            self.assertEqual(len(set(assigned.values())), 4)

        cw, ch = metrics["cell_w"], metrics["cell_h"]
        lbl_pb = render_svg_to_pixbuf(build_icon_label_svg(["Prism", "Studio"], cw, ch), cw, ch)
        self.assertEqual((lbl_pb.get_width(), lbl_pb.get_height()), (cw, ch))
        self.assertTrue(lbl_pb.get_has_alpha())

        for st in ("hover", "selected"):
            pill_pb = render_svg_to_pixbuf(build_icon_pill_svg(cw, ch, st), cw, ch)
            self.assertEqual((pill_pb.get_width(), pill_pb.get_height()), (cw, ch))
            self.assertTrue(pill_pb.get_has_alpha())

    def test_desktop_file_ops_clipboard_volumes_and_alpha(self):
        from gi.repository import GdkPixbuf, Gio
        from frabjous.desktop_icons import (
            DesktopIconManager,
            compute_grid_metrics,
            load_icon_positions,
            parse_clipboard_uris,
            save_icon_positions,
            unique_dest_path,
        )
        from frabjous.layers import composite_layer

        # composite_layer custom alpha
        dest = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 16, 16)
        dest.fill(0x00000000)
        src = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 8, 8)
        src.fill(0xFFFFFFFF)
        composite_layer(dest, src, 2, 2, alpha=175)
        pixels = dest.get_pixels()
        rs = dest.get_rowstride()
        alpha_val = pixels[2 * rs + 2 * 4 + 3]
        self.assertTrue(160 <= alpha_val <= 185)

        # parse_clipboard_uris
        is_cut, paths = parse_clipboard_uris(
            "copy\nfile:///tmp/Test%20Dosya%20%C3%B6.txt\nfile:///tmp/Dizin\n",
            gnome_format=True,
        )
        self.assertFalse(is_cut)
        self.assertEqual(paths, ["/tmp/Test Dosya ö.txt", "/tmp/Dizin"])

        is_cut2, paths2 = parse_clipboard_uris(
            "cut\nfile:///tmp/Kesilen.txt\n",
            gnome_format=True,
        )
        self.assertTrue(is_cut2)
        self.assertEqual(paths2, ["/tmp/Kesilen.txt"])

        is_cut3, paths3 = parse_clipboard_uris(
            "# comment\nfile:///tmp/Plain%20List.txt\nhttps://example.com/skip\n",
            gnome_format=False,
        )
        self.assertFalse(is_cut3)
        self.assertEqual(paths3, ["/tmp/Plain List.txt"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            desk_dir = tmp_p / "Desktop"
            desk_dir.mkdir()
            pos_p = tmp_p / "desktop_icons.json"

            # unique_dest_path for files & directories
            f1 = unique_dest_path(desk_dir, "not.txt", is_dir=False)
            self.assertEqual(f1.name, "not.txt")
            f1.touch()
            f2 = unique_dest_path(desk_dir, "not.txt", is_dir=False)
            self.assertEqual(f2.name, "not (2).txt")
            f2.touch()
            f3 = unique_dest_path(desk_dir, "not.txt", is_dir=False)
            self.assertEqual(f3.name, "not (3).txt")

            d1 = unique_dest_path(desk_dir, "v1.0", is_dir=True)
            d1.mkdir()
            d2 = unique_dest_path(desk_dir, "v1.0", is_dir=True)
            self.assertEqual(d2.name, "v1.0 (2)")

            # DesktopIconManager with isolated desktop_dir and mocked VolumeMonitor
            class _FakeRoot:
                def __init__(self, uri, path):
                    self._uri = uri
                    self._path = path

                def get_uri(self):
                    return self._uri

                def get_path(self):
                    return self._path

            class _FakeMount:
                def __init__(self, name, uuid, uri, path, vol=None):
                    self._name = name
                    self._uuid = uuid
                    self._root = _FakeRoot(uri, path)
                    self._vol = vol

                def get_name(self):
                    return self._name

                def get_uuid(self):
                    return self._uuid

                def get_root(self):
                    return self._root

                def get_icon(self):
                    return Gio.ThemedIcon.new("drive-harddisk")

                def can_eject(self):
                    return False

                def is_shadowed(self):
                    return False

                def get_volume(self):
                    return self._vol

            class _FakeVol:
                def __init__(self, name, uuid, dev, mount=None, can_mount=True):
                    self._name = name
                    self._uuid = uuid
                    self._dev = dev
                    self._mount = mount
                    self._can_mount = can_mount

                def get_mount(self):
                    return self._mount

                def can_mount(self):
                    return self._can_mount

                def can_eject(self):
                    return False

                def get_identifier(self, kind):
                    return self._dev if kind == "unix-device" else None

                def get_uuid(self):
                    return self._uuid

                def get_name(self):
                    return self._name

                def get_icon(self):
                    return Gio.ThemedIcon.new("drive-harddisk")

            mounted_vol = _FakeVol("MountedVol", "UUID-MNT", "/dev/sdz1")
            mounted_obj = _FakeMount("MountedVol", "UUID-MNT", "file:///mnt/mounted", "/mnt/mounted", vol=mounted_vol)
            mounted_vol._mount = mounted_obj
            unmounted_vol = _FakeVol("Samples", "UUID-SMP", "/dev/sdd3", mount=None, can_mount=True)
            orphan_mount = _FakeMount("NetworkShare", "UUID-NET", "sftp://srv/share", "")

            class _FakeVolMon:
                def get_volumes(self):
                    return [mounted_vol, unmounted_vol]

                def get_mounts(self):
                    return [mounted_obj, orphan_mount]

            mgr = DesktopIconManager.__new__(DesktopIconManager)
            mgr.positions_path = pos_p
            mgr.on_changed = None
            mgr.desktop_dir = desk_dir
            mgr.metrics = compute_grid_metrics((0, 0, 1920, 1080))
            mgr.items = []
            mgr.hover_pill_pb = None
            mgr.selected_pill_pb = None
            mgr._monitors = []
            mgr._vol_monitor = _FakeVolMon()
            mgr._vol_sigs = []
            mgr._debounce_source = None
            mgr._xfconf_flags = {
                "show_home": False,
                "show_trash": False,
                "show_filesystem": False,
                "show_removable": True,
            }
            mgr._query_xfce_desktop_icon_flags = lambda: dict(mgr._xfconf_flags)
            mgr.refresh()

            vol_items = {it.key: it for it in mgr.items if it.kind in ("mount", "volume")}
            self.assertEqual(len(vol_items), 3)
            self.assertEqual(vol_items["UUID-MNT"].kind, "mount")
            self.assertTrue(vol_items["UUID-MNT"].mounted)
            self.assertEqual(vol_items["UUID-SMP"].kind, "volume")
            self.assertFalse(vol_items["UUID-SMP"].mounted)
            self.assertEqual(vol_items["UUID-SMP"].device_path, "/dev/sdd3")
            self.assertEqual(vol_items["UUID-NET"].kind, "mount")

            # create_folder, create_empty_file, create_from_template, rename_item, paste_paths
            folder_p = mgr.create_folder("Projeler")
            self.assertIsNotNone(folder_p)
            self.assertTrue(folder_p.is_dir())

            empty_p = mgr.create_empty_file("deneme.txt")
            self.assertIsNotNone(empty_p)
            self.assertTrue(empty_p.is_file())

            tpl_src = tmp_p / "sablon.md"
            tpl_src.write_text("# Merhaba\n", encoding="utf-8")
            from_tpl = mgr.create_from_template(tpl_src, "yeni.md")
            self.assertIsNotNone(from_tpl)
            self.assertEqual(from_tpl.read_text(encoding="utf-8"), "# Merhaba\n")

            # Save position for empty_p then rename and ensure position key migrates
            item_empty = mgr.get_item(str(empty_p))
            self.assertIsNotNone(item_empty)
            save_icon_positions({str(empty_p): (4, 5)}, pos_p)
            renamed_p = mgr.rename_item(item_empty, "yeniden.txt")
            self.assertIsNotNone(renamed_p)
            self.assertFalse(empty_p.exists())
            self.assertTrue(renamed_p.is_file())
            migrated = load_icon_positions(pos_p)
            self.assertNotIn(str(empty_p), migrated)
            self.assertEqual(migrated[str(renamed_p)], (4, 5))

            # paste_paths copy and cut
            ext_src = tmp_p / "external.txt"
            ext_src.write_text("copy-me", encoding="utf-8")
            self.assertEqual(mgr.paste_paths([str(ext_src)], is_cut=False), 1)
            self.assertTrue(ext_src.exists())
            self.assertTrue((desk_dir / "external.txt").is_file())

            cut_src = tmp_p / "move_me.txt"
            cut_src.write_text("move", encoding="utf-8")
            self.assertEqual(mgr.paste_paths([str(cut_src)], is_cut=True), 1)
            self.assertFalse(cut_src.exists())
            self.assertTrue((desk_dir / "move_me.txt").is_file())

    def test_several_icons_at_once(self):
        from types import SimpleNamespace
        from frabjous.desktop_icons import DesktopIconManager, build_clipboard_text, compute_grid_metrics, load_icon_positions, parse_clipboard_uris
        with tempfile.TemporaryDirectory() as tmp:
            mgr = DesktopIconManager.__new__(DesktopIconManager)
            mgr.positions_path = Path(tmp) / "icons.json"
            mgr.metrics = compute_grid_metrics((0, 0, 1920, 1080))
            w, h = mgr.metrics["cell_w"], mgr.metrics["cell_h"]

            def lay(**cells):
                mgr.items = []
                for key, (row, col) in cells.items():
                    x, y = mgr._cell_xy(row, col)
                    mgr.items.append(SimpleNamespace(key=key, row=row, col=col, x=x, y=y, w=w, h=h))

            def drag(lead, keys, rows, cols):
                origins = {it.key: (it.x, it.y) for it in mgr.items if it.key in keys}
                mgr.move_items(origins, cols * w + 9, rows * h - 9, 1920, 1080)
                mgr.snap_items_to_grid(lead, set(keys))
                cells = {it.key: (it.row, it.col) for it in mgr.items}
                self.assertEqual(len(set(cells.values())), len(cells))              # never two icons in one cell
                self.assertEqual({k: load_icon_positions(mgr.positions_path)[k] for k in cells}, cells)
                self.assertTrue(all((it.x, it.y) == mgr._cell_xy(it.row, it.col) for it in mgr.items))
                return cells

            lay(a=(0, 0), b=(1, 0), c=(2, 0), d=(0, 3))
            x, y = mgr._cell_xy(1, 0)
            for rect in ((x + 50, y + 50, 0, 0), (0, 0, x + 50, y + 50)):              # in either direction
                self.assertEqual({it.key for it in mgr.items_in_rect(*rect)}, {"a", "b"})
            self.assertEqual(mgr.items_in_rect(x + 5 * w, y, x + 6 * w, y + h), [])
            self.assertEqual(drag("a", "ab", 0, 3), {"a": (0, 3), "b": (1, 3), "c": (2, 0), "d": (0, 0)})
            lay(a=(0, 0), b=(1, 0), c=(2, 0), d=(0, 3))
            self.assertEqual(drag("b", "ab", 1, 0), {"a": (1, 0), "b": (2, 0), "c": (0, 0), "d": (0, 3)})
            lay(a=(0, 0), b=(1, 0), c=(2, 0), d=(0, 3))
            self.assertEqual(drag("a", "a", 1, 0), {"a": (1, 0), "b": (0, 0), "c": (2, 0), "d": (0, 3)})
            lay(a=(0, 0), b=(1, 0), c=(2, 0), d=(0, 3))
            self.assertEqual(drag("d", "ad", 0, -9), {"a": (0, 0), "b": (1, 0), "c": (2, 0), "d": (0, 3)})  # stops at the edge

            paths = [f"{tmp}/a b.txt", f"{tmp}/ş%#.txt"]
            for is_cut in (False, True):
                self.assertEqual(parse_clipboard_uris(build_clipboard_text(paths, is_cut, True), True), (is_cut, paths))
            self.assertEqual(parse_clipboard_uris(build_clipboard_text(paths)), (False, paths))

            files = [SimpleNamespace(kind="file", path=p) for p in paths]
            for path in paths:
                Path(path).write_text("text", encoding="utf-8")
            folder = SimpleNamespace(kind="dir", path=tmp)
            self.assertEqual(DesktopIconManager.common_content_type(files), "text/plain")
            self.assertEqual(DesktopIconManager.common_content_type([folder]), "inode/directory")
            self.assertIsNone(DesktopIconManager.common_content_type([*files, folder]))
            self.assertIsNone(DesktopIconManager.common_content_type([SimpleNamespace(kind="trash", path="")]))

    def test_scene_fits_every_screen_shape_without_stretching(self):
        from frabjous.layers import scene_crop
        scene = load_scene()
        for w, h in ((1024, 768), (1280, 1024), (1366, 768), (1920, 1080), (1920, 1200), (2560, 1080), (2560, 1440),
                     (3440, 1440), (3840, 1600), (3840, 2160), (5120, 1440), (1080, 1920), (1440, 2560), (5120, 2880)):
            crop = scene_crop(w, h)
            lay = compute_layout(scene, crop, w, h)
            self.assertAlmostEqual(lay["full_w"] / lay["full_h"], 16 / 9, places=6, msg=(w, h))
            for part in ("dial", "plaque"):         # the clock and the date are always complete and on whole pixels
                box = lay[part]
                self.assertGreaterEqual(box["x"], 0, (w, h, part))
                self.assertGreaterEqual(box["y"], 0, (w, h, part))
                self.assertLessEqual(box["x"] + box["w"], w, (w, h, part))
                self.assertLessEqual(box["y"] + box["h"], h, (w, h, part))
                self.assertEqual([v % 1 for v in (box["x"], box["y"], box["w"], box["h"])], [0, 0, 0, 0])
            self.assertAlmostEqual(lay["dial"]["cx"] / w, 0.5, delta=0.07)
        self.assertEqual(scene_crop(2560, 1440), {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0})

    def test_background_and_masks_agree_on_any_shape(self):
        """The same scene point must land on the same pixel in the cut picture and in the layout."""
        from gi.repository import GdkPixbuf
        from frabjous.layers import scene_crop
        src = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 1600, 900)
        src.fill(0x000000FF)
        src.new_subpixbuf(780, 260, 40, 40).fill(0xFFFFFFFF)       # centre at (0.5, 0.3111)
        for w, h in ((1280, 1024), (1720, 720), (2560, 720), (540, 960)):
            crop = scene_crop(w, h)
            pb = extract_bg_pixbuf(src, crop, w, h)
            self.assertEqual((pb.get_width(), pb.get_height()), (w, h))
            x, y = int((0.5 - crop["x"]) / crop["w"] * w), int((280 / 900 - crop["y"]) / crop["h"] * h)
            self.assertGreater(pb.get_pixels()[y * pb.get_rowstride() + x * 4], 200, (w, h))

    def test_weather_replies_are_not_trusted_blindly(self):
        from frabjous import weather
        bad = weather.WeatherData(city="A\x1b[31m\n" + "x" * 500, lat=float("nan"), lon=9999, temp_c=float("inf"), wmo_code=10 ** 9,
                                  condition="<b>", cloud_cover=-4, wind_kmh="fast", utc_offset_seconds=1e30, updated_ts=1e18)
        good = weather._checked(bad)
        self.assertLessEqual(len(good.city), 48)
        self.assertTrue(good.city.isprintable())
        self.assertEqual((good.lat, good.lon, good.temp_c, good.wind_kmh, good.wmo_code), (0.0, 0.0, None, None, 0))
        self.assertEqual((good.condition, good.cloud_cover, good.utc_offset_seconds, good.updated_ts), ("clear", 0.2, None, 0.0))
        rows = [["2026-12-29T02:00", 5.3, 3, None, 0], ["<b>", 5, 3, 0, 0], ["2026-12-29T03:00", "nan", 3, 0, 0], ["2026-12-29T04:00", 5], 7, None]
        self.assertEqual(weather._checked(weather.WeatherData(hours=rows, days="x")).hours, [["2026-12-29T02:00", 5.3, 3.0, None, 0.0]])
        self.assertEqual(weather._table({"time": ["a"], "x": None}, "time", "x"), [])
        with self.assertRaises(Exception):
            weather._OnlyHttps().redirect_request(None, None, 302, "", {}, "http://example.com/")
        with mock.patch("urllib.request.OpenerDirector.open") as opened:
            opened.return_value.__enter__.return_value.read.return_value = b"x" * (weather._MAX_REPLY + 1)
            with self.assertRaises(ValueError):
                weather._fetch_json("https://example.com/")

    def test_config_refuses_impossible_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            path.write_text('{"weather_lat": 1e9, "weather_lon": NaN, "volume": Infinity}', encoding="utf-8")
            cfg = load_config(path)
            self.assertEqual((cfg["weather_lat"], cfg["weather_lon"], cfg["volume"]), (None, None, DEFAULT_CONFIG["volume"]))

    def test_nothing_is_kept_in_shared_folders(self):
        for path in (PROJECT_ROOT / "src").rglob("*.py"):
            self.assertNotIn('"/tmp', path.read_text(encoding="utf-8"), path.name)
        from frabjous import paths
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CACHE_HOME": tmp}):
            folder = paths.cache_dir("audio")
            self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
            for name, size in (("v5_a", 60), ("v5_b", 60), ("v4_old", 1), ("v5_c.part", 1)):
                (folder / name).write_bytes(b"x" * size)
            os.utime(folder / "v5_a", (1, 1))
            paths.prune(folder, ("v5_",), 100)
            self.assertEqual([p.name for p in folder.iterdir()], ["v5_b"])

    def test_desktop_entry_with_awkward_folder_names(self):
        from gi.repository import GLib
        from frabjous.config import desktop_entry
        for folder in ("/opt/frabjous", "/home/a b/My $Apps/100% `x`/q\"uote\\s"):
            keys = GLib.KeyFile()
            text = desktop_entry(["--replace"], folder + "/bin/frabjous")
            keys.load_from_data(text, len(text.encode()), GLib.KeyFileFlags.NONE)
            command = keys.get_string("Desktop Entry", "Exec")
            self.assertEqual(GLib.shell_parse_argv(command)[1], [folder.replace("%", "%%") + "/bin/frabjous", "--replace"])

    def test_launchers_from_elsewhere_are_not_trusted(self):
        from types import SimpleNamespace
        from frabjous.desktop_icons import DesktopIconManager as Manager
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.desktop"
            path.write_text("[Desktop Entry]\nType=Application\nName=Photo\nExec=sh -c 'echo hi'\n", encoding="utf-8")
            path.chmod(0o644)
            item = SimpleNamespace(kind="desktop_app", path=str(path))
            self.assertFalse(Manager.is_trusted(item))
            self.assertEqual(Manager.launcher_command(item), "sh -c 'echo hi'")
            Manager.trust(item)
            self.assertTrue(Manager.is_trusted(item))
            self.assertTrue(Manager.is_trusted(SimpleNamespace(kind="file", path=str(path))))

    def test_other_desktops(self):
        from frabjous import desktop_env as env
        for value, want in (("XFCE", "xfce"), ("ubuntu:GNOME", "gnome"), ("X-Cinnamon", "cinnamon"), ("KDE", "kde"),
                            ("Budgie:GNOME", "gnome"), ("sway", ""), ("", "")):
            with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": value}):
                self.assertEqual(env.current(), want, value)
        have = {"konsole": "/usr/bin/konsole", "xterm": "/usr/bin/xterm"}
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "KDE"}), mock.patch.object(env.shutil, "which", have.get):
            self.assertEqual(env.terminal_command("/home/a b"), ["konsole", "--workdir", "/home/a b"])
            self.assertIsNone(env.settings_command())
            self.assertIsNone(env.applications_command())
        calls = []
        with mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "GNOME"}), \
                mock.patch.object(env, "_run", lambda cmd: calls.append(cmd) or ""):
            self.assertTrue(env.set_wallpaper(PROJECT_ROOT / "assets" / "icon.png"))
        self.assertIn("picture-uri-dark", [c[3] for c in calls])
        self.assertTrue(all(c[:2] == ["gsettings", "set"] for c in calls))

    def test_slow_graphics_cards_draw_fewer_frames(self):
        from frabjous.app import frame_step
        self.assertEqual([frame_step(ms / 1000.0) for ms in (2, 12, 25, 90)], [1, 2, 4, 8])

    def test_battery(self):
        from frabjous.visibility import on_battery
        with tempfile.TemporaryDirectory() as tmp:
            def supply(name, **values):
                folder = Path(tmp) / name
                folder.mkdir(exist_ok=True)
                for key, value in values.items():
                    (folder / key).write_text(value + "\n", encoding="ascii")
            self.assertFalse(on_battery(tmp + "/none"))
            supply("mouse", type="Battery", scope="Device", status="Discharging")
            self.assertFalse(on_battery(tmp))
            supply("BAT0", type="Battery", status="Discharging")
            self.assertTrue(on_battery(tmp))
            supply("AC", type="Mains", online="1")
            self.assertFalse(on_battery(tmp))


if __name__ == "__main__":
    unittest.main()
