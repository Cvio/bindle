"""Open a bindle on an Ubuntu PC. `open-me.sh` starts it, with the Python from the drive.

The careful parts are the same as on Windows: the checked copying, and the book of what
Bindle wrote. They come from `open_bindle.py`. Here is only what Ubuntu does differently.

Like that one, it uses only what comes with Python, and works with Python 3.9.
"""

from __future__ import annotations

import argparse
import ctypes.util
import errno
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import open_bindle as base
from open_bindle import MARK, TOLD, Book, Opened, Problem, bring, fingerprint, free_name, inside, words

OLDEST_GLIBC = (2, 35)  # The one of Ubuntu 22.04.
FILES = ".bindle-files"  # In the folder of Python: the names of all files that belong to it.
LIBRARIES = ".bindle/libraries"
LIBRARY_FOLDERS = ("usr/lib/x86_64-linux-gnu", "lib/x86_64-linux-gnu", "usr/lib")
SOUND_SETTINGS = "usr/share/alsa"  # Without them, the parts for sound crash.
ELSEWHERE = """choose another place. Type this, with a folder that you like:

        sh open-me.sh --to ~/Programs"""
base.ELSEWHERE = ELSEWHERE  # Some of the common messages name it.


# ---------------------------------------------------------------- Before anything is written


def about_ubuntu() -> dict[str, str]:
    """What Ubuntu says about itself, such as the version."""
    try:
        text = Path("/etc/os-release").read_text(encoding="utf-8")
    except OSError:
        return {}
    return {name: value.strip().strip('"') for name, _, value in (x.partition("=") for x in text.splitlines())}


def check_pc(manifest: dict, target: Path, ask: dict | None = None) -> list[str]:
    """Look at this PC before anything is written. Return warnings. Raise for real blocks."""
    ask = ask or {}
    system, machine = ask.get("system", platform.system()), ask.get("machine", platform.machine())
    if manifest.get("system") != "ubuntu" or system != "Linux" or machine not in ("x86_64", "AMD64"):
        raise Problem(
            f"This bindle doesn't fit this PC. This is {system} {machine}.\n"
            f"  Why:  its programs are made for {str(manifest.get('system')).title()} with an Intel or AMD"
            " processor.\n"
            "  Next: use such a PC."
        )
    glibc = ask["glibc"] if "glibc" in ask else _glibc()
    if glibc < OLDEST_GLIBC:
        raise Problem(
            "This Ubuntu is too old.\n"
            "  Why:  the program needs parts that came with Ubuntu 22.04.\n"
            "  Next: use a PC with Ubuntu 22.04 or newer."
        )
    warnings = []
    about = ask["about"] if "about" in ask else about_ubuntu()
    if about.get("ID") != "ubuntu":
        warnings.append(
            f"This isn't Ubuntu, but {about.get('PRETTY_NAME') or 'another Linux'}.\n"
            "  Is it bad?  Perhaps not. But nobody tested it here.\n"
            "  Next: you can go on. Nothing outside of the new folder is changed."
        )
    near = target
    while not near.exists():
        near = near.parent
    needed = max(manifest["room"] - here_already(manifest, target), 0)
    free = ask.get("free", shutil.disk_usage(near).free)
    if free < needed:
        raise Problem(
            f"This PC is too full. This needs about {words(needed)}, and {words(free)} are free.\n"
            f"  Next: make room, or {ELSEWHERE}"
        )
    return warnings + check_card(manifest, ask)


def _glibc() -> tuple[int, ...]:
    """glibc is the part of Linux that nearly every program uses."""
    try:
        return tuple(int(part) for part in os.confstr("CS_GNU_LIBC_VERSION").split()[1].split("."))
    except (AttributeError, OSError, ValueError, IndexError):
        return (0,)


def here_already(manifest: dict, target: Path) -> int:
    """How much was copied before the last opening was stopped?"""
    if not (target / MARK).is_file():
        return 0
    places = {"wheels/": target / ".bindle" / "wheels", "project/": target / ".bindle" / "new"}
    found = 0
    for name, (size, _) in manifest["files"].items():
        for start, place in places.items():
            if name.startswith(start):
                file = place / name[len(start) :]
                found += size if file.is_file() and file.stat().st_size == size else 0
    return found


def check_card(manifest: dict, ask: dict) -> list[str]:
    needs, made_for = manifest.get("needs", {}), manifest.get("nvidia", [])
    wanted = str(needs.get("nvidia_driver", ""))
    if not wanted and not made_for:
        return []
    have = ask["driver"] if "driver" in ask else base.nvidia_driver()
    what = needs.get("nvidia_why") or "A part of the program"
    get_it = (
        '  Next: if this PC has such a card, open the app "Additional Drivers". It needs internet once.\n'
        "        You can go on without it. The rest works."
    )
    if have is None:
        return [
            "No NVIDIA driver was found.\n"
            f"  Is it bad?  {what} needs an NVIDIA card"
            + (f", with driver {wanted} or newer.\n" if wanted else ", or it may be very slow.\n")
            + get_it
        ]
    if wanted and base._number(have) < base._number(wanted):
        return [
            f"The NVIDIA driver is too old: {have}.\n"
            f"  Is it bad?  {what} needs {wanted} or newer.\n{get_it}"
        ]
    return []


# ---------------------------------------------------------------- Python and uv


def _python_folder(manifest: dict) -> str:
    # With the version in its name. So an older one stays until the new one works.
    return f".bindle/python-{manifest['python']}"


def python_is_whole(folder: Path) -> bool:
    try:
        names = (folder / FILES).read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return bool(names) and all(os.path.lexists(folder / name) for name in names)


def bring_python(manifest: dict, target: Path, text: str) -> None:
    folder = target / _python_folder(manifest)
    if python_is_whole(folder):
        return
    corner = target / ".bindle" / "unpacking"
    shutil.rmtree(corner, ignore_errors=True)
    bring(manifest, "tools/python.tar.gz", corner / "python.tar.gz", text)
    _unpack(corner / "python.tar.gz", corner)
    names = [path.relative_to(corner / "python").as_posix() for path in (corner / "python").rglob("*")]
    (corner / "python" / FILES).write_text("\n".join(sorted(names)), encoding="utf-8")
    shutil.rmtree(folder, ignore_errors=True)  # A half one, or one with missing files.
    os.replace(corner / "python", folder)
    shutil.rmtree(corner)


def bring_uv(manifest: dict, target: Path) -> None:
    corner = target / ".bindle" / "unpacking"
    shutil.rmtree(corner, ignore_errors=True)
    bring(manifest, "tools/uv.tar.gz", corner / "uv.tar.gz", "")
    _unpack(corner / "uv.tar.gz", corner)
    found = next(path for path in corner.rglob("uv") if path.is_file())
    found.chmod(0o755)
    os.replace(found, target / ".bindle" / "uv")
    shutil.rmtree(corner)


def _unpack(file: Path, folder: Path) -> None:
    """Its fingerprint was checked. So it is exactly the file that was packed."""
    with tarfile.open(file) as archive:
        if hasattr(tarfile, "data_filter"):  # Not every Python 3.9 to 3.11 has it.
            archive.extractall(folder, filter="data")
        else:
            archive.extractall(folder)


# ---------------------------------------------------------------- Parts of Ubuntu itself


def bring_libraries(manifest: dict, target: Path, result: Opened, release: str) -> None:
    """Unpack the parts of Ubuntu that this PC doesn't have, into Bindle's own folder.

    Nothing is installed, so no password is needed. Parts that Ubuntu has already are left out.
    """
    wanted, carried = manifest.get("libraries", {}), manifest.get("library_files", {})
    folder, corner = target / LIBRARIES, target / ".bindle" / "libraries.new"
    shutil.rmtree(corner, ignore_errors=True)
    if wanted and release not in carried:
        result.notes.append(
            f"The program needs parts that this bindle only has for Ubuntu {', '.join(sorted(carried))}: "
            f"{', '.join(wanted)}\n"
            "  Is it bad?  Yes, if this PC doesn't have them already.\n"
            "  Next: if something doesn't work, connect this PC to the internet once, and type:\n\n"
            f"        sudo apt install {' '.join(wanted)}"
        )
    needed = {name: file for name, file in carried.get(release, {}).items() if not is_installed(name)}
    if needed:
        corner.mkdir(parents=True)
        for file in needed.values():
            bring(manifest, file, corner / "one.deb", "")
            done = subprocess.run(
                ["dpkg-deb", "-x", str(corner / "one.deb"), str(corner)], capture_output=True, text=True
            )
            (corner / "one.deb").unlink()
            if done.returncode:
                if "No space" in done.stderr:
                    raise OSError(errno.ENOSPC, "No space left", str(corner))
                raise Problem(
                    f"{file} could not be unpacked.\n"
                    f"  Next: pack the bindle again. If it stays, show this to a developer:\n\n{done.stderr}"
                )
    shutil.rmtree(folder, ignore_errors=True)
    if needed:
        os.replace(corner, folder)


def is_installed(package: str) -> bool:
    try:
        done = subprocess.run(
            ["dpkg-query", "-W", "-f=${Status}", package], capture_output=True, text=True
        )
    except OSError:
        return False
    return "install ok installed" in done.stdout


def library_folders(target: Path) -> list[str]:
    """Where the unpacked parts are, seen from the target folder. Some are in a folder below."""
    found = []
    for each in LIBRARY_FOLDERS:
        top = target / LIBRARIES / each
        below = sorted({file.parent.name for file in top.glob("*/lib*.so*")} - set(LIBRARY_FOLDERS[0].split("/")))
        found += [f"{LIBRARIES}/{each}"] if top.is_dir() else []
        found += [f"{LIBRARIES}/{each}/{name}" for name in below]
    return found


# Python looks for such parts only where Ubuntu keeps its own. So tell it about ours, too.
FINDER = '''"""Made by Bindle. It lets Python find the parts of Ubuntu that came on the drive."""

import ctypes.util
import glob
import os

_top = os.path.abspath(os.path.join(os.path.dirname(__file__), *[os.pardir] * 4))
_before = ctypes.util.find_library


def find_library(name):
    found = _before(name)
    for folder in () if found else {folders!r}:
        for file in sorted(glob.glob(os.path.join(glob.escape(os.path.join(_top, folder)), f"lib{{name}}.so*"))):
            return file
    return found


ctypes.util.find_library = find_library
'''


def tell_python(target: Path) -> None:
    folders = library_folders(target)
    if folders:
        for place in (target / ".venv" / "lib").glob("python*/site-packages"):
            (place / "_bindle_libraries.py").write_text(FINDER.format(folders=folders), encoding="utf-8")
            (place / "_bindle_libraries.pth").write_text("import _bindle_libraries\n", encoding="utf-8")


def missing_parts(manifest: dict, target: Path) -> dict[str, str]:
    """Libraries that a package needs, and nobody has. With one package that asks for each.

    `ldd` is a program of Ubuntu. It says for a library which others it needs, and where they are.
    Some packages load a part first, and the next one then finds it. So whatever is anywhere in
    the installed packages doesn't count as missing.
    """
    venv = target / ".venv"
    files = [
        path
        for top in (venv, target / LIBRARIES)
        for path in top.rglob("*")
        if ".so" in path.suffixes and path.is_file()
    ]
    there = {path.name for path in files}
    settings = {**base.clean(), "LC_ALL": "C", "LD_LIBRARY_PATH": ":".join(
        str(target / each) for each in library_folders(target))}  # fmt: skip

    def ask(file: Path) -> tuple[Path, list[str]]:
        done = subprocess.run(["ldd", str(file)], env=settings, capture_output=True, encoding="utf-8",
                              errors="replace")  # fmt: skip
        return file, re.findall(r"^\s*(\S+) => not found", done.stdout, re.MULTILINE)

    found: dict[str, str] = {}
    try:
        with ThreadPoolExecutor(8) as workers:
            for file, names in workers.map(ask, files):
                parts = file.relative_to(target).parts
                package = "the parts of Ubuntu on the drive"
                if "site-packages" in parts:
                    package = parts[parts.index("site-packages") + 1]
                for name in names:
                    if name not in there:
                        found.setdefault(name, package)
    except OSError:  # No ldd. Then nothing can be said.
        return {}
    for name, (library, package) in manifest.get("loads", {}).items():
        ours = [f for each in library_folders(target) for f in (target / each).glob(f"lib{name}.so*")]
        if not ours and not ctypes.util.find_library(name):
            found.setdefault(library, package)
    return found


# Which package of Ubuntu brings which library? From the lists of files that Ubuntu publishes for
# 22.04, 24.04, and 26.04. A guess would be bad: with one wrong name, apt installs nothing at all.
PACKAGES = """
    libasound2=libasound.so.2 libatk1.0-0=libatk-1.0.so.0 libbrotli1=libbrotlidec.so.1
    libbz2-1.0=libbz2.so.1 libcairo-gobject2=libcairo-gobject.so.2 libcairo2=libcairo.so.2
    libcups2=libcups.so.2 libdbus-1-3=libdbus-1.so.3 libdrm2=libdrm.so.2 libegl1=libEGL.so.1
    libespeak-ng1=libespeak-ng.so.1 libexpat1=libexpat.so.1 libfbclient2=libfbclient.so.2
    libfontconfig1=libfontconfig.so.1 libfreetype6=libfreetype.so.6 libgbm1=libgbm.so.1
    libgdk-pixbuf-2.0-0=libgdk_pixbuf-2.0.so.0 libgl1=libGL.so.1 libgles2=libGLESv2.so.2
    libglib2.0-0=libgio-2.0.so.0,libglib-2.0.so.0,libgobject-2.0.so.0,libgthread-2.0.so.0
    libglu1-mesa=libGLU.so.1 libglx0=libGLX.so.0 libgomp1=libgomp.so.1
    libgssapi-krb5-2=libgssapi_krb5.so.2 libgtk-3-0=libgdk-3.so.0,libgtk-3.so.0
    libharfbuzz0b=libharfbuzz.so.0 libhidapi-hidraw0=libhidapi-hidraw.so.0 libice6=libICE.so.6
    libmagic1=libmagic.so.1 libnspr4=libnspr4.so libnss3=libnss3.so,libnssutil3.so,libsmime3.so
    libodbc2=libodbc.so.2 libopengl0=libOpenGL.so.0 libopus0=libopus.so.0
    libpango-1.0-0=libpango-1.0.so.0 libpangocairo-1.0-0=libpangocairo-1.0.so.0
    libpcsclite1=libpcsclite.so.1 libportaudio2=libportaudio.so.2 libpq5=libpq.so.5
    libpulse0=libpulse.so.0,libpulse-simple.so.0 libsm6=libSM.so.6 libsndfile1=libsndfile.so.1
    libspeechd2=libspeechd.so.2 libtbb12=libtbb.so.12 libudev1=libudev.so.1 libusb-1.0-0=libusb-1.0.so.0
    libv4l-0=libv4l2.so.0 libva2=libva.so.2 libvulkan1=libvulkan.so.1
    libwayland-client0=libwayland-client.so.0 libwayland-cursor0=libwayland-cursor.so.0
    libwayland-egl1=libwayland-egl.so.1 libwayland-server0=libwayland-server.so.0 libx11-6=libX11.so.6
    libx11-xcb1=libX11-xcb.so.1 libxcb-cursor0=libxcb-cursor.so.0 libxcb-dri3-0=libxcb-dri3.so.0
    libxcb-glx0=libxcb-glx.so.0 libxcb-icccm4=libxcb-icccm.so.4 libxcb-image0=libxcb-image.so.0
    libxcb-keysyms1=libxcb-keysyms.so.1 libxcb-randr0=libxcb-randr.so.0
    libxcb-render-util0=libxcb-render-util.so.0 libxcb-render0=libxcb-render.so.0
    libxcb-shape0=libxcb-shape.so.0 libxcb-shm0=libxcb-shm.so.0 libxcb-sync1=libxcb-sync.so.1
    libxcb-util1=libxcb-util.so.1 libxcb-xfixes0=libxcb-xfixes.so.0 libxcb-xkb1=libxcb-xkb.so.1
    libxcb1=libxcb.so.1 libxcomposite1=libXcomposite.so.1 libxcursor1=libXcursor.so.1
    libxdamage1=libXdamage.so.1 libxext6=libXext.so.6 libxfixes3=libXfixes.so.3 libxi6=libXi.so.6
    libxinerama1=libXinerama.so.1 libxkbcommon-x11-0=libxkbcommon-x11.so.0
    libxkbcommon0=libxkbcommon.so.0 libxkbfile1=libxkbfile.so.1 libxrandr2=libXrandr.so.2
    libxrender1=libXrender.so.1 libxss1=libXss.so.1 libxtst6=libXtst.so.6 libzbar0=libzbar.so.0
    libzstd1=libzstd.so.1 zlib1g=libz.so.1
"""
BY_LIBRARY = {
    library: package
    for package, _, libraries in (word.partition("=") for word in PACKAGES.split())
    for library in libraries.split(",")
}
RENAMED = {  # Since Ubuntu 24.04, their names end in t64.
    "libasound2", "libatk1.0-0", "libcups2", "libglib2.0-0", "libgtk-3-0", "libmagic1", "libv4l-0", "libzbar0"
}  # fmt: skip


def package_of(library: str, release: str) -> str:
    """The name of the package in this Ubuntu, or nothing. "libGL.so.1" is in "libgl1"."""
    if ".so" not in library:
        return library  # It is the name of a package already.
    package = BY_LIBRARY.get(library, "")
    newer = release and tuple(map(int, re.findall(r"\d+", release)[:2])) >= (24, 4)
    return package + "t64" if newer and package in RENAMED else package


def tell_missing(missing: dict[str, str], release: str) -> str:
    known = {name: package for name, package in missing.items() if package_of(name, release)}
    others = {name: package for name, package in missing.items() if name not in known}

    def named(some: dict[str, str]) -> str:
        lines = [f"    {name}, for {package}\n" for name, package in sorted(some.items())]
        return "".join(lines[:20]) + (f"    and {len(lines) - 20} more\n" if len(lines) > 20 else "")

    text = (
        f"Some parts of Ubuntu are missing on this PC:\n{named(known or others)}"
        "  Is it bad?  Only if you use what needs them. Try the program first.\n"
    )
    if known:
        packages = sorted({package_of(each, release) for each in known})
        old = json.dumps(sorted({package_of(each, "") for each in known}))
        text += (
            "  Next: if something doesn't work, there are two ways.\n"
            "        1. Connect this PC to the internet once, and type:\n\n"
            f"           sudo apt install {' '.join(packages)}\n\n"
            "        2. Or bring them on the drive. Write this below [ubuntu] in bindle.toml, on the PC\n"
            "           where the bindle was packed, and pack it again:\n\n"
            f"           libraries = {old}"
        )
        if others:
            text += f"\n\n  These are missing too, but I don't know their packages:\n{named(others)}"
    if others:
        text += (
            "  Such parts often belong to extras that few programs use. If the program complains\n"
            "  about one, search for its name on https://packages.ubuntu.com, on a PC with internet."
        )
    return text


# ---------------------------------------------------------------- Installing


def run(uv: Path, arguments: list[str], folder: Path, settings: dict[str, str]) -> None:
    done = subprocess.run(
        [str(uv), *arguments], cwd=folder, env={**base.clean(), **settings},
        capture_output=True, encoding="utf-8", errors="replace",
    )  # fmt: skip
    if done.returncode:
        if "os error 28" in done.stderr:
            raise OSError(errno.ENOSPC, "No space left", str(folder))
        raise Problem(
            "Installing the packages didn't work.\n"
            "  Next: open it again. If it stays, pack it again, and show this to a developer:\n\n"
            + done.stderr.strip()
        )


START = """#!/bin/sh
# Made by Bindle. It starts {name}, with everything that it needs.
here=$(cd "$(dirname "$(readlink -f "$0")")" && pwd) || exit 1
cd "$here" || exit 1
export PATH="$here/.bindle:$here/.venv/bin:$PATH"
export VIRTUAL_ENV="$here/.venv"
export UV_OFFLINE=1 UV_NO_SYNC=1 UV_FROZEN=1 UV_PYTHON_DOWNLOADS=never
unset UV_PROJECT_ENVIRONMENT PYTHONPATH PYTHONHOME
{libraries}{start}
"""
# The settings of the person may change the PATH. So it is set once more after them.
WINDOW = """[ -f ~/.bashrc ] && . ~/.bashrc
PATH="$VIRTUAL_ENV/../.bindle:$VIRTUAL_ENV/bin:$PATH"
echo "Everything is ready. Type a command of the program, or type exit to leave."
"""
MENU = """# Made by Bindle. The menu of Ubuntu starts this.
here=$(cd "$(dirname "$0")/.." && pwd) || exit 1
"$here/{start}"
code=$?
[ $code = 0 ] || printf '\\nThe program ended with a problem (number %s).\\n' "$code"
printf '\\nPress Enter to close this window. '
read -r _
"""


def start_name(manifest: dict) -> str:
    return f"Start {manifest['name']}.sh"


def start_text(manifest: dict, target: Path) -> str:
    command = manifest.get("start") or 'exec bash --rcfile "$here/.bindle/window.sh" -i'
    folders = library_folders(target)
    libraries = ""
    if folders:
        places = ":".join(f"$here/{each}" for each in folders)
        libraries = f'export LD_LIBRARY_PATH="{places}${{LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}}"\n'
        if (target / LIBRARIES / SOUND_SETTINGS / "alsa.conf").is_file():
            libraries += f'export ALSA_CONFIG_DIR="$here/{LIBRARIES}/{SOUND_SETTINGS}"\n'
    return START.format(name=manifest["name"], start=command, libraries=libraries)


def is_complete(manifest: dict, target: Path) -> bool:
    """Was exactly this bindle opened here, and is all of it still in place?"""
    book = Book(target)
    if book.opened != base.identity(manifest) or book.building or not book.venv:
        return False
    needed = [n[len("project/") :] for n in manifest["files"] if n.startswith("project/")]
    needed += [f".venv/{name}" for name in book.venv]
    needed += [".bindle/uv", ".bindle/window.sh", ".bindle/menu.sh", start_name(manifest)]
    return python_is_whole(target / _python_folder(manifest)) and all((target / n).exists() for n in needed)


def open_here(manifest: dict, target: Path, release: str = "") -> Opened:
    """Put everything into the target folder. The steps are the same as on Windows.

    1. Copy Python, the packages, and the project into a corner, and check them.
    2. Install the packages. The older ones stay until that has worked.
    3. Only then replace the files of the program. Those that a person changed stay.
    """
    base.refuse_foreign(target)
    result = Opened(target / start_name(manifest))
    if is_complete(manifest, target):
        result.already = True
        return result
    target.mkdir(parents=True, exist_ok=True)
    (target / MARK).write_text(manifest["packed"], encoding="utf-8")
    tools, book = target / ".bindle", Book(target)
    book.opened = ""
    book.save()

    bring_python(manifest, target, "1 of 4: Python")
    bring_uv(manifest, target)
    bring(manifest, "requirements.txt", tools / "requirements.txt", "")
    (tools / "wheels").mkdir(exist_ok=True)
    bring(manifest, "wheels/", tools / "wheels", "2 of 4: Packages")

    def have(name: str, wanted: str) -> bool:
        path = target / name
        return path.is_file() and fingerprint(path) == wanted

    bring(manifest, "project/", tools / "new", "3 of 4: The program itself", have)

    print("4 of 4: Installing the packages. This can take some minutes.", flush=True)
    settings = {"UV_CACHE_DIR": str(tools / "cache"), "UV_NO_CONFIG": "1", "UV_OFFLINE": "1"}
    _install_packages(manifest, target, book, settings, result)
    bring_libraries(manifest, target, result, release)
    _place_files(manifest, target, book, result)
    install = base._install_command(target)
    for own in manifest["own"]:
        run(tools / "uv", [*install, "--editable", str(inside(target, own))], target, settings)
    tell_python(target)
    if missing := missing_parts(manifest, target):
        result.notes.append(tell_missing(missing, release))

    # Everything works now. So what was only needed on the way can go.
    book.venv = base.inventory(target / ".venv")
    book.building = False
    book.opened = base.identity(manifest)
    book.save()
    for name in ("cache", "old-venv", "new", "wheels", "unpacking"):
        shutil.rmtree(tools / name, ignore_errors=True)
    for old in tools.glob("python-*"):
        if old.is_dir() and old != target / _python_folder(manifest):
            shutil.rmtree(old, ignore_errors=True)
    return result


def _install_packages(manifest: dict, target: Path, book: Book, settings: dict, result: Opened) -> None:
    """Into a fresh `.venv`. If it fails, the older one comes back."""
    tools, venv = target / ".bindle", target / ".venv"
    old = tools / "old-venv"
    if book.building:  # The last time was stopped here. So this one is only half done.
        if venv.exists():
            shutil.rmtree(venv)
        if old.exists():
            os.replace(old, venv)
        book.building = False
    if venv.exists():
        if book.venv is None or base.inventory(venv) != book.venv:
            safe = free_name(target / f".venv of {time.strftime('%Y-%m-%d')}")
            os.replace(venv, safe)
            result.notes.append(
                f"You changed the installed packages. Yours are kept here:\n    {safe}\n"
                "  Names that begin with a dot are hidden. In the app Files, press Ctrl+H to see them."
            )
        else:
            if old.exists():
                shutil.rmtree(old)
            book.building = True
            book.save()
            os.replace(venv, old)
    book.building = True
    book.save()
    uv, python = tools / "uv", target / _python_folder(manifest) / "bin" / "python3"
    try:
        run(uv, ["venv", "--quiet", "--python", str(python), str(venv)], target, settings)
        if (tools / "requirements.txt").stat().st_size:
            wanted = ["--requirement", str(tools / "requirements.txt")]
            run(uv, [*base._install_command(target), *wanted], target, settings)
    except (Problem, OSError):
        if venv.exists():
            shutil.rmtree(venv, ignore_errors=True)
        if old.exists() and not venv.exists():
            os.replace(old, venv)
            book.building = False
            book.save()
        raise


def is_program(file: Path) -> bool:
    """Scripts begin with #!, and programs with these four letters. Windows can't mark them."""
    with file.open("rb") as read:
        begin = read.read(4)
    return begin[:2] == b"#!" or begin == b"\x7fELF"


def _place_files(manifest: dict, target: Path, book: Book, result: Opened) -> None:
    """Move the new files of the program to their place. What a person changed stays."""
    tools, new, start = target / ".bindle", target / ".bindle" / "new", start_name(manifest)
    new.mkdir(parents=True, exist_ok=True)
    (new / start).write_bytes(start_text(manifest, target).encode())
    (tools / "window.sh").write_bytes(WINDOW.encode())
    (tools / "menu.sh").write_bytes(MENU.format(start=start).encode())
    coming = {
        name[len("project/") :]: print_
        for name, (_, print_) in manifest["files"].items()
        if name.startswith("project/")
    }
    coming[start] = fingerprint(new / start)
    # Which of the files here are ours? Find out before the book learns the new ones.
    ours = {name for name in {*book.files, *coming} if book.is_ours(name)}
    for name, print_ in coming.items():
        book.files.setdefault(name, [])
        if print_ not in book.files[name]:
            book.files[name].append(print_)
    book.save()

    packed = str(manifest["packed"]).replace(":", ".")
    aside, kept = target / f"Newer files, packed {packed}", []
    for name, print_ in coming.items():
        source, end = new / name, target / name
        if not source.exists():
            continue  # The same one is here already.
        if is_program(source):
            source.chmod(source.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        if end.is_file() and fingerprint(end) == print_:
            continue
        blocked = any(p.is_file() for p in end.parents if len(str(p)) > len(str(target)))
        if (end.exists() and name not in ours) or blocked:
            kept.append(name)
            end = aside / name
            if end.exists() and fingerprint(end) != print_:
                end = free_name(end)
        end.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, end)
    if kept:
        result.notes.append(
            "You changed these files, so yours stay:\n"
            + base._short(kept)
            + f"\n  The newer ones are here, if you want them:\n    {aside}"
        )
    gone, stay = [name for name in book.files if name not in coming], []
    for name in gone:
        path = target / name
        if name in ours:
            path.unlink()
            base._remove_empty(path.parent, target)
        elif path.exists():
            stay.append(name)
        del book.files[name]
    if stay:
        result.notes.append(
            "The newer version doesn't have these files any more. You changed them, so they stay:\n"
            + base._short(stay)
        )
    book.save()


# ---------------------------------------------------------------- The menu


def menu_file(manifest: dict, target: Path) -> Path:
    data = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    name = re.sub(r"[^A-Za-z0-9]+", "-", manifest["name"]).strip("-") or "app"
    number = hashlib.sha256(str(target).encode()).hexdigest()[:8]  # Two places, two entries.
    return Path(data) / "applications" / f"bindle-{name}-{number}.desktop"


def menu_text(manifest: dict, target: Path) -> str:
    # These letters mean something special there. The first round is for the quotes, and the
    # second one for the file itself.
    path = re.sub(r'(["`$\\])', r"\\\1", str(target / ".bindle" / "menu.sh")).replace("%", "%%")
    return (
        "[Desktop Entry]\nType=Application\n"
        f"Name={manifest['name']}\nComment=Brought to this PC by Bindle\n"
        "Exec=sh " + f'"{path}"'.replace("\\", "\\\\") + "\nTerminal=true\nCategories=Utility;\n"
    )


def add_to_menu(manifest: dict, target: Path) -> str:
    file, text = menu_file(manifest, target), menu_text(manifest, target)
    if file.exists() and file.read_text(encoding="utf-8", errors="replace") != text:
        return f"There is an entry in the menu already, and you changed it. So it stays:\n    {file}"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return f"It is in the menu now. To take it out again, delete this file:\n    {file}"


# ---------------------------------------------------------------- Talking to the person


def explain(error: OSError, target: Path) -> str:
    """Why could a file not be written on this PC?"""
    if error.errno in (errno.ENOSPC, errno.EDQUOT):
        return (
            "This PC is full.\n"
            "  Why:  something else used the room in the meantime.\n"
            "  Next: make room, and open it again. Your own files are all there."
        )
    if error.errno == errno.EROFS:
        return f"{target} can't be written to. The place is protected.\n  Next: {ELSEWHERE}"
    if isinstance(error, PermissionError):
        return (
            f"Ubuntu doesn't allow it: {error.filename}\n"
            "  Why:  the file or its folder belongs to somebody else.\n"
            f"  Next: {ELSEWHERE}"
        )
    return (
        f"Ubuntu says: {error}\n"
        "  Next: check if the drive is still plugged in, and open it again. Nothing is lost."
    )


def ask_for_the_menu(manifest: dict, target: Path, options: argparse.Namespace) -> None:
    if not options.menu:
        if options.yes or menu_file(manifest, target).exists():
            return
        print("\n  Shall the program also be in the menu of Ubuntu? You then find it by its name.")
        print("  This writes one small file outside of the folder.")
        try:
            answer = input("  Type y for yes, or only press Enter for no: ")
        except EOFError:
            return
        if answer.strip().lower() not in ("y", "yes"):
            return
    try:
        print(f"\n  {add_to_menu(manifest, target)}")
    except OSError as error:
        print(f"\n  The menu can't be changed: {error}\n  Is it bad?  No. The program works without it.")


def main(arguments: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="sh open-me.sh", description="Open this bindle on this PC.")
    parser.add_argument("--to", type=Path, metavar="FOLDER", help="the folder to put it into")
    parser.add_argument("--menu", action="store_true", help="put the program into the menu of Ubuntu")
    parser.add_argument("--yes", action="store_true", help="don't ask")
    try:
        options = parser.parse_args(arguments)
    except SystemExit as stop:
        return TOLD if stop.code else 0
    target = None
    try:
        manifest = base.read_manifest(base.HERE)
        name = manifest["name"]
        target = inside(Path(os.path.abspath(options.to or Path.home() / "Bindle")), name)
        print(f"\n  {name}, packed {manifest['packed']}\n")
        print(f"  It goes to:  {target}")
        base.refuse_foreign(target)
        warnings = []
        if is_complete(manifest, target):
            print("  It is there already, so there is nothing to do.")
        else:
            print(f"  It needs:    about {words(manifest['room'])}")
            print("  Internet:    not needed")
            print("  Password:    not needed\n")
            before = target / MARK
            if before.is_file():
                there = before.read_text(encoding="utf-8")
                if there > manifest["packed"]:  # The year stands first, so the texts can be compared.
                    print(f"  There is a NEWER one here, from {there}. If you go on, the older one replaces it.")
                else:
                    print(f"  There is one from {there}. It is brought up to date.")
                print("  Files that you made or changed stay as they are.\n")
            warnings = check_pc(manifest, target)
        for warning in warnings:
            print(f"  Please note: {warning}\n")
        if not options.yes:
            input("  Press Enter to go on. To stop, hold Ctrl and press C. ")
            print()
        opened = open_here(manifest, target, about_ubuntu().get("VERSION_ID", ""))
    except Problem as problem:
        print(f"\nThat didn't work.\n\n{problem}")
        return TOLD
    except OSError as error:
        print(f"\nThat didn't work.\n\n{explain(error, target or base.HERE)}")
        return TOLD
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Type the same line again to go on.")
        return TOLD
    for note in opened.notes:
        print(f"\n  Please note: {note}")
    print("\nDone! The PC has its own copy now.")
    print("\n  To start the program, copy this line into a terminal, and press Enter:\n")
    print(f"  {shlex.quote(str(opened.file))}")
    try:
        ask_for_the_menu(manifest, target, options)
    except KeyboardInterrupt:
        print()
    print("\n  To take the drive out, first type cd and press Enter, so that this window lets go of it.")
    print("  Then click the small arrow next to the drive in the app Files, and pull it out.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
