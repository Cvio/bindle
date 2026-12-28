"""Parts of Ubuntu itself that a program needs, such as "libmagic1", which knows kinds of files.

Usually `sudo apt install` gets them. That needs internet and a password. So Bindle takes the
same files from Ubuntu's archive. The other PC unpacks them into Bindle's own folder.
"""

import gzip
import http.client
import re
import struct
import urllib.request
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from bindle import Problem
from bindle.files import Progress, nothing
from bindle.project import SETTINGS, Project
from bindle.wheels import Wheel, fetch

ARCHIVE = "https://archive.ubuntu.com/ubuntu"
RELEASES = {"22.04": "jammy", "24.04": "noble", "26.04": "resolute"}
POCKETS = ("-updates", "")  # What is in the first one is always newer.
PARTS = ("main", "universe")
# The center of Ubuntu. Each one has these, and another version of them would break programs.
NEVER = {"libc6", "libgcc-s1", "libstdc++6", "libc-bin", "libcrypt1"}
# These packages load a part of Ubuntu while they run. It stands in no list.
# So these are known by name: how the package asks for it, the file, and the package of Ubuntu.
# Each one was looked up in the code of the package. Add more when a project needs them.
LOAD = {
    "cairocffi": ("cairo", "libcairo.so.2", "libcairo2"),  # Drawing.
    "hid": ("hidapi-hidraw", "libhidapi-hidraw.so.0", "libhidapi-hidraw0"),  # USB devices.
    "python-magic": ("magic", "libmagic.so.1", "libmagic1"),  # Kinds of files.
    "pyttsx3": ("espeak-ng", "libespeak-ng.so.1", "libespeak-ng1"),  # Reading aloud.
    "pyusb": ("usb-1.0", "libusb-1.0.so.0", "libusb-1.0-0"),  # USB devices.
    "pyzbar": ("zbar", "libzbar.so.0", "libzbar0"),  # Barcodes.
    "sounddevice": ("portaudio", "libportaudio.so.2", "libportaudio2"),  # Sound.
}


@dataclass(frozen=True)
class Libraries:
    files: dict[str, dict[str, str]] = field(default_factory=dict)  # Ubuntu -> package -> place on the drive.
    sources: dict[str, Path] = field(default_factory=dict)  # Place on the drive -> file on this PC.
    room: int = 0  # Unpacked, for the Ubuntu that needs the most.


def get(names: Iterable[str], store: Path, progress: Progress = nothing) -> Libraries:
    """The files for each Ubuntu, with everything that they need themselves."""
    names, files, sources, rooms = list(names), {}, {}, [0]
    for release, word in RELEASES.items() if names else ():
        place = store / "ubuntu" / release
        place.mkdir(parents=True, exist_ok=True)
        chosen = _with_all_needs(names, _packages(word, place), release)
        wheels = [
            Wheel(each["Package"], each["Version"], each["Filename"].split("/")[-1],
                  f"{ARCHIVE}/{each['Filename']}", each["SHA256"], int(each["Size"]))
            for each in chosen
        ]  # fmt: skip
        kept = fetch(wheels, place, progress)
        files[release] = {w.package: f"libraries/{release}/{w.file}" for w in wheels}
        sources |= {f"libraries/{release}/{name}": file for name, file in kept.items()}
        rooms.append(sum(int(each.get("Installed-Size", 0)) * 1024 for each in chosen))
    return Libraries(files, sources, max(rooms))


def _packages(word: str, place: Path) -> dict[str, dict[str, str]]:
    """Ubuntu's own list of all packages, by their names."""
    found: dict[str, dict[str, str]] = {}
    for pocket in POCKETS:
        for part in PARTS:
            for text in _list(word, pocket, part, place).split("\n\n"):
                about = dict(re.findall(r"^([\w-]+): (.*)$", text, re.MULTILINE))
                if {"Package", "Filename", "SHA256", "Size", "Version"} <= set(about):
                    found.setdefault(about["Package"], about)
    return found


def _list(word: str, pocket: str, part: str, place: Path) -> str:
    kept = place / f"Packages{pocket}-{part}.gz"
    address = f"{ARCHIVE}/dists/{word}{pocket}/{part}/binary-amd64/Packages.gz"
    if pocket or not kept.is_file():  # The list of the release itself never changes.
        try:
            with urllib.request.urlopen(address, timeout=60) as answer:
                data = answer.read()
            gzip.decompress(data)  # It has a check of its own.
            kept.write_bytes(data)
        except (OSError, EOFError, http.client.HTTPException) as error:
            if not kept.is_file():
                raise Problem(
                    "The list of Ubuntu's packages could not be downloaded.\n"
                    f"  Why:  there may be no internet right now. It is needed for `libraries` in {SETTINGS}.\n"
                    f"  Next: check it, and pack again. ({error})"
                ) from error
    return gzip.decompress(kept.read_bytes()).decode("utf-8", "replace")


def _with_all_needs(names: list[str], packages: dict[str, dict[str, str]], release: str) -> list[dict[str, str]]:
    others: dict[str, str] = {}  # A name that another package stands in for.
    for name, about in packages.items():
        for each in re.findall(r"[^,\s]+(?=[^,]*)", re.sub(r"\([^)]*\)", "", about.get("Provides", ""))):
            others.setdefault(each, name)

    def real(name: str) -> str | None:
        return name if name in packages else others.get(name)

    found, waiting = {}, []
    for name in names:
        if not real(name):
            raise Problem(
                f'Ubuntu {release} has no package named "{name}".\n'
                f"  Why:  it stands in `libraries` in {SETTINGS}. Perhaps it is written differently.\n"
                "  Next: look for the right name on https://packages.ubuntu.com, and pack again."
            )
        waiting.append(real(name))
    while waiting:
        name = waiting.pop()
        if name in found or name in NEVER:
            continue
        found[name] = packages[name]
        needs = ",".join(packages[name].get(each, "") for each in ("Depends", "Pre-Depends"))
        for need in needs.split(","):
            choices = [re.split(r"[\s(:]", each.strip())[0] for each in need.split("|")]
            better = next((real(each) for each in choices if each and real(each)), None)
            # Only libraries. Programs and settings would not work outside of their place.
            if better and better.startswith("lib"):
                waiting.append(better)
    return [found[name] for name in sorted(found)]


# ---------------------------------------------------------------- What will be missing?


def notes(project: Project, wheels: Iterable[Wheel]) -> list[str]:
    """What is known before anything is downloaded."""
    said = []
    for wheel in wheels:
        package = LOAD.get(wheel.package, ("", "", ""))[2]
        if package and package not in project.libraries:
            said.append(
                f"{wheel.package} needs {package}, which is a part of Ubuntu itself. Many PCs don't have it.\n"
                f"Bindle can bring it. Write this into {SETTINGS}, below the line [ubuntu]:\n"
                f'  libraries = ["{package}"]'
            )
    return said


def loads(wheels: Iterable[Wheel]) -> dict[str, list[str]]:
    """So that the opener can look if these parts are there."""
    return {LOAD[w.package][0]: [LOAD[w.package][1], w.package] for w in wheels if w.package in LOAD}


# Every Ubuntu with a desktop has these. They stand in the lists of 22.04, 24.04, and 26.04.
DESKTOP = re.compile(
    r"(ld-linux-x86-64|lib(c|m|mvec|dl|rt|pthread|util|resolv|gcc_s|stdc\+\+|crypt|z|gomp|GL|EGL|X11|Xext|Xrender|Xi"
    r"|SM|ICE|xcb|g(lib|object|io|thread|module)-2\.0|fontconfig|freetype|asound|dbus-1|expat))\.so[.\d]*"
)
LARGEST = 400_000_000  # Reading more takes long. Those are from NVIDIA, and bring what they need.


def not_brought(wheels: dict[str, Path]) -> dict[str, str]:
    """Libraries that a wheel asks for, but no wheel brings, and a usual Ubuntu doesn't have."""
    asked, brought = {}, set()
    for file in wheels.values():
        with zipfile.ZipFile(file) as wheel:
            for each in wheel.infolist():
                name = each.filename.split("/")[-1]
                if re.search(r"\.so(\.|$)", name):
                    brought.add(name)
                    if each.file_size <= LARGEST:
                        for need in needed_by(wheel.read(each)):
                            asked.setdefault(need, file.name.split("-")[0])
    return {n: asked[n] for n in sorted(asked) if n not in brought and not DESKTOP.fullmatch(n)}


def needed_by(library: bytes) -> list[str]:
    """Which other libraries does this one ask for? It stands in its table named "dynamic"."""
    if library[:6] != b"\x7fELF\x02\x01":  # Only 64 bit, with the usual order of bytes.
        return []
    try:
        table, size, count = (struct.unpack_from("<Q", library, 32)[0], *struct.unpack_from("<HH", library, 54))
        parts = [struct.unpack_from("<IIQQQQ", library, table + number * size) for number in range(count)]
        entries = []
        for kind, _, start, _, _, length in parts:
            if kind == 2:
                entries += struct.iter_unpack("<QQ", library[start : start + length // 16 * 16])
        names = next((value for key, value in entries if key == 5), None)
        for kind, _, start, address, _, length in parts:
            if names is not None and kind == 1 and address <= names < address + length:
                first = start + names - address
                places = [first + value for key, value in entries if key == 1]
                return [library[p : library.index(b"\0", p)].decode("ascii") for p in places]
    except (struct.error, ValueError, OverflowError):
        pass  # Broken, or something strange. The PC itself will say it.
    return []
