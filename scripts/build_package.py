"""Makes the files to share, from the last commit: dist/frabjous_VERSION_all.deb and dist/frabjous-VERSION.tar.gz.

Needs git and dpkg-deb. The archive holds the source without its git history.
"""

import gzip
import hashlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import tomllib

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from frabjous import config  # noqa: E402

# Only what the running program needs; the rest is in the source archive
PROGRAM = ("bin/", "src/", "assets/")
SOURCE_ONLY = {"assets/sky_seed.png"}

CONTROL = """\
Package: frabjous
Version: {version}
Architecture: all
Maintainer: Şener Seymenoğlu
Installed-Size: {size}
Depends: python3 (>= 3.11), python3-gi, python3-gi-cairo, gir1.2-gtk-3.0, gir1.2-wnck-3.0, librsvg2-common, libgl1, libx11-6
Recommends: pipewire-bin | pulseaudio-utils | alsa-utils, fonts-noto-core | fonts-dejavu-core, fonts-urw-base35, gir1.2-rsvg-2.0, xdg-utils
Suggests: fonts-noto-cjk
Section: x11
Priority: optional
Description: living desktop wallpaper from Wonderland
 A moonlit clock tower that tells the real time, follows the weather outside
 and the time of day, and has visitors on the hour. Desktop icons stay usable.
 .
 Start Frabjous from the applications menu. Nothing starts by itself until
 "Start Automatically at Login" is chosen in its menu.
"""


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True).stdout


def write(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
    path.chmod(mode)


def build_deb(files, version, target):
    with tempfile.TemporaryDirectory() as tmp:
        top = Path(tmp) / "frabjous"
        share = top / "usr/share"
        for name, (data, mode) in files.items():
            if name.startswith(PROGRAM) and name not in SOURCE_ONLY:
                write(share / "frabjous" / name, data, mode)
        write(share / "icons/hicolor/256x256/apps/frabjous.png", files["assets/icon.png"][0])
        write(share / "applications/frabjous.desktop",
              config.desktop_entry(["--replace"], "/usr/bin/frabjous", icon="frabjous"))
        write(share / "doc/frabjous/copyright", files["LICENSE"][0])
        write(share / "doc/frabjous/README.md", files["README.md"][0])
        (top / "usr/bin").mkdir(parents=True)
        (top / "usr/bin/frabjous").symlink_to("../share/frabjous/bin/frabjous")
        installed = sorted(p for p in top.rglob("*") if p.is_file() and not p.is_symlink())
        write(top / "DEBIAN/md5sums", "".join(
            f"{hashlib.md5(p.read_bytes()).hexdigest()}  {p.relative_to(top)}\n" for p in installed))
        size = sum(p.stat().st_size for p in installed) // 1024 + 1
        write(top / "DEBIAN/control", CONTROL.format(version=version, size=size))
        for folder in (top, *(p for p in top.rglob("*") if p.is_dir())):
            folder.chmod(0o755)
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(top), str(target)],
                       check=True, stdout=subprocess.DEVNULL)


def main():
    if git("status", "--porcelain"):
        print("Note: uncommitted changes are left out.")
    when = git("log", "-1", "--format=%ct").decode().strip()
    os.environ["SOURCE_DATE_EPOCH"] = when          # the same commit always gives the same files
    # The tree, not the commit, so that nothing about the history goes in
    version = tomllib.loads(git("show", "HEAD:pyproject.toml").decode())["project"]["version"]
    archive = git("archive", "--format=tar", f"--mtime=@{when}", f"--prefix=frabjous-{version}/", "HEAD^{tree}")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for item in tar:
            if item.isfile():
                files[item.name.split("/", 1)[1]] = (tar.extractfile(item).read(), 0o755 if item.mode & 0o100 else 0o644)
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    source, deb = dist / f"frabjous-{version}.tar.gz", dist / f"frabjous_{version}_all.deb"
    source.write_bytes(gzip.compress(archive, mtime=int(when)))
    build_deb(files, version, deb)
    for path in (source, deb):
        print(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path}  {path.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
