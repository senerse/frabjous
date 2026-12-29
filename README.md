# Frabjous

**A living desktop from Wonderland.** A clock tower, playing-card guards and the White Rabbit, under a sky that follows the time and weather where you are.

[Available in 24 languages.](#languages)

**[Download the latest release](https://github.com/senerse/frabjous/releases/latest)**

![Frabjous on a clear night](docs/night.jpg)

Frabjous is a gift from Şener Seymenoğlu to Linux users. It is **completely free and open source**: use it, change it and build on it as you like. See [CONTRIBUTING.md](CONTRIBUTING.md).

- **Created by:** Şener Seymenoğlu ([YouTube](https://www.youtube.com/@sener.seymenoglu) · [Instagram](https://www.instagram.com/sener.se/))
- **Weather data:** Open-Meteo.com (CC BY 4.0)
- **License:** [MIT](LICENSE)

### What does Frabjous mean?
Frabjous: wonderful, delightful and full of joy. A word Lewis Carroll made up for his poem "Jabberwocky". It comes from the happy cry "O frabjous day! Callooh! Callay!"

| | |
|---|---|
| ![The trumpeter on the balcony](docs/trumpeter.jpg)<br>The trumpeter on the balcony | ![Snow, and the Snow Hatter](docs/snow.jpg)<br>Snow, and the Snow Hatter |
| ![A storm at dusk](docs/storm.jpg)<br>A storm at dusk | ![Morning](docs/morning.jpg)<br>Morning |
| ![New Year](docs/newyear.jpg)<br>New Year | ![Halloween](docs/halloween.jpg)<br>Halloween |
| ![The parchment up close, with the forecast and the calendar](docs/parchment.jpg)<br>Click the parchment: the forecast and the calendar | |

## What you need
- Python 3.11 or newer, GTK 3 with PyGObject, librsvg and libwnck 3. If something is missing, Frabjous says so and shows the install command for your distribution.
- A graphics driver with OpenGL 3.2. Without one, a simpler scene is drawn: clock, pendulum and icons, but no weather or visitors.
- Any screen shape. The scene is never stretched: upright and narrow screens show the tower and less of the sides, wide screens show less of the path. It follows changes of resolution, scale and panels. With several monitors it covers the main one.

| Desktop | State |
|---|---|
| XFCE on X11 | Developed and used here every day |
| Openbox and other simple X11 window managers | Starts and draws correctly in a virtual screen |
| GNOME, KDE Plasma, Cinnamon, MATE, LXQt, LXDE | Written for, but **not tested yet**; reports are welcome |
| Wayland sessions of the above | Runs through XWayland, **not tested yet**; may look soft with fractional scaling |
| Sway, Hyprland and other tiling Wayland desktops | Not supported: they cannot keep it behind other windows |

## Install
**Debian, Ubuntu, Linux Mint** and relatives (Python 3.11 or newer): `sudo apt install ./frabjous_2.7.0_all.deb`, then start Frabjous from the applications menu. *Start Automatically at Login* is in its own menu, under a right click. To remove it: `sudo apt remove frabjous`.

**Any distribution**, from the source folder:
```bash
git clone https://github.com/senerse/frabjous.git
cd frabjous
./scripts/install.sh              # menu entry, start at login, still wallpaper
bin/frabjous --replace            # start it now
./scripts/install.sh --uninstall  # remove those and put your old wallpaper back
```
Add `--no-autostart` or `--no-wallpaper` to leave a part out. This way needs no administrator rights, and nothing is written outside your home folder.

## The scene
- **Day and night:** Real sun and moon positions and moon phase; a cratered moon and stars that fade in at dusk.
- **Local weather, no key needed:** Clear, cloudy, rain, storm, snow and fog, with soft transitions.
- **Guards who feel the weather:** Snow settles on their hats and shoulders and their breath steams; they get wet in the rain; sparks jump from their spears in a storm. They blink, follow the rabbit with their eyes, and now and then yawn or stretch.
- **Pendulum and second hand** move together.
- **The White Rabbit** comes out of the grass shortly before every hour, enters the tower and pulls the bell rope.
- **The Trumpeter Guard** can take the rabbit's place. The White Rabbit is the default; choose the trumpeter in the right-click menu, under *Frabjous > Hourly Scene*. On holidays he comes by himself. He steps onto the balcony and plays a fanfare, and a signed parchment unrolls in front of the moon. *Change Parchment Text...* in the same menu lets you write your own words on it, up to 120 characters; the *Original Text* button brings the first text back. On holidays it carries the day's greeting, such as "Happy New Year!", unless you have written your own. The grinning cat on the railing flees to the roof until he is gone. When it rains it slips inside the tower, puts its head out now and then to look at the sky, and comes back to the balcony when it is dry.
- **Snow Hatter:** As snow builds up, a Mad Hatter made of snow rises on the path; he melts when the weather clears.
- **Holiday themes:** The country is worked out from your computer's time zone, without asking the internet, and the scene dresses itself for that country's holidays: New Year, Halloween, Easter, Lunar New Year, Diwali, Valentine's Day, the Sugar Feast (Eid al-Fitr), Children's Day and national days. On national days the country's own flag waves from the top of the tower. Pennants, lanterns, baubles, paper hearts or painted eggs hang on ropes that rock in the wind; kites fly, petals fall and a spider lets itself down on its thread. You can pick a theme or country yourself, or turn themes off. Dates of moon-based holidays are stored up to 2035 and may differ from the official announcement by a day.
- **Sounds:** Nine clock chimes, quiet rain and distant thunder.
- **Parchment:** Date, weather, city and time. Click it and it flies to the front and grows, with the weather of the next 24 hours and seven days, and a calendar with your country's holidays.
- **Desktop icons:** Your desktop folder, home, trash and drives. Drag over an empty spot to select several, or add them one by one with Ctrl; they move, open, copy and go to the trash together. Launchers that are not marked as trusted ask before they run.
- **Light on your computer:** Drawing drops to one frame a second while a window hides the scene or the screen is locked, runs at half speed on battery, and slows down by itself on a weak graphics card.

Everything is set from the right-click menu, under **Frabjous**.

### Languages
Arabic, Chinese (Simplified and Traditional), Czech, Dutch, English, French, German, Greek, Hindi, Hungarian, Indonesian, Italian, Japanese, Korean, Polish, Portuguese, Romanian, Russian, Spanish, Swedish, Turkish, Ukrainian and Vietnamese.

Frabjous follows your computer's language and uses English when it has no translation for it. You can change it in the menu. Except for English and Turkish, the translations were written with the help of Claude and have not been read by native speakers yet: corrections are very welcome. [Correcting or adding a language](CONTRIBUTING.md#add-a-language) takes one file. Chinese, Japanese and Korean need a font that has their letters, such as `fonts-noto-cjk`.

## Privacy
To show local weather, Frabjous asks `ipwho.is` for the approximate location of your internet address, then asks `open-meteo.com` for the weather there, rounded to about a kilometre. If that fails it asks `wttr.in`. Those services see your internet address, as any website does. The last weather is kept in `~/.cache/frabjous`. Frabjous sends nothing else and has no tracking.

## Commands
```bash
bin/frabjous --replace            # start or restart
bin/frabjous --replace --rabbit   # play the hourly scene at startup
bin/frabjous --render-gl-preview out.png --time-mode night --weather-mode snow
bin/frabjous --help
```

## Credits and legal
- **How it was made:** Frabjous was imagined, directed and tested on a real desktop by Şener Seymenoğlu. The main artwork was made with Gemini, and the code was written with the help of Claude.
- **Weather data:** [Open-Meteo.com (CC BY 4.0)](https://open-meteo.com/). Its free service is for non-commercial use. The code is MIT, but if you use Frabjous or your own version commercially, you need your own arrangement with the weather and location services.
- **Characters:** Inspired by Lewis Carroll's Alice books and John Tenniel's 1865 drawings, which are in the public domain. Frabjous is an independent work. It is not connected with or endorsed by any film studio, publisher or company; product and service names are mentioned only to say what was used.
- **Images and sounds:** The main artwork was made with an AI image tool. The decorations and most figures are drawn by the scripts in this repository, and all sounds are synthesized by its code. The country flags in `assets/flags` are public-domain drawings from Wikimedia Commons, collected by [country-flags](https://github.com/hampusborgos/country-flags). No other outside pictures, recordings or fonts are included.
- **No warranty:** The software is provided "as is", as set out in the [license](LICENSE).
