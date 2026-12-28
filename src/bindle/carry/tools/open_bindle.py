"""Open a bindle on this PC. It runs with the Python from the drive, and needs no internet.

It uses only what comes with Python, because nothing else is there yet. It must also work
with Python 3.9, the oldest one that Bindle carries.

It never overwrites or deletes what a person made. For that it keeps a book, `files.json`:
the fingerprint of every file that it ever wrote. A file with another fingerprint was changed
by somebody, so it stays.
"""

from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

try:
    import winreg
except ImportError:  # Only Windows has it.
    winreg = None

HERE = Path(__file__).resolve().parents[1]
FORMAT = 1
PIECE = 4 * 1024 * 1024
PART = ".bindle-part"  # A file that isn't complete yet.
MARK = ".opened_by_bindle"
LONGEST = 259  # Letters in a path, on a usual Windows.
TOLD = 3  # The exit code after a message. OPEN ME.cmd then says nothing more.
ELSEWHERE = """choose another place. In the folder on the drive, click into the line with
        the address, type cmd, and press Enter. Then type this, with a place that you like:

        ".\\OPEN ME.cmd" --to D:\\Programs"""


class Problem(Exception):
    pass


def words(size: float) -> str:
    for unit, amount in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if size >= amount:
            number = size / amount
            return f"{number:.1f} {unit}" if number < 10 and unit == "GB" else f"{number:.0f} {unit}"
    return f"{size:.0f} bytes"


def long(path: Path) -> Path:
    """The same path in a form that Windows accepts with more than 260 letters."""
    text = os.path.abspath(path)
    if os.name != "nt" or text.startswith("\\\\?\\"):
        return Path(path)
    return Path("\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text)


def fingerprint(file: Path) -> str:
    found = hashlib.sha256()
    with file.open("rb") as source:
        while piece := source.read(PIECE):
            found.update(piece)
    return found.hexdigest()


# ---------------------------------------------------------------- Before anything is written


def read_manifest(folder: Path) -> dict:
    if (folder / "UNFINISHED").exists() or not (folder / "bindle.json").is_file():
        raise Problem(
            "This bindle isn't finished.\n"
            "  Why:  the packing was stopped, or not everything was copied.\n"
            "  Next: pack it again on the PC with internet."
        )
    broken = (
        "bindle.json is broken.\n"
        "  Why:  the drive has a problem, or it was pulled out too early.\n"
        "  Next: pack this bindle again."
    )
    try:
        manifest = json.loads((folder / "bindle.json").read_text(encoding="utf-8"))
        manifest["files"], manifest["name"], manifest["room"], manifest["packed"], manifest["own"]
        whole = all(isinstance(size, int) and print_ for size, print_ in manifest["files"].values())
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise Problem(broken) from error
    if manifest.get("format") != FORMAT:
        raise Problem("This bindle comes from another version of Bindle.\n  Next: pack it again.")
    if not whole:
        raise Problem(broken)
    return manifest


def processor() -> str:
    """The real one. A usual Python on an ARM PC is told that the processor is a usual one."""
    if hasattr(ctypes, "windll"):
        kernel = ctypes.windll.kernel32
        seen, real = ctypes.c_ushort(), ctypes.c_ushort()
        try:
            kernel.GetCurrentProcess.restype = ctypes.c_void_p
            asked = kernel.IsWow64Process2(
                ctypes.c_void_p(kernel.GetCurrentProcess()), ctypes.byref(seen), ctypes.byref(real)
            )
            if asked and real.value == 0xAA64:
                return "ARM64"
        except AttributeError:  # An old Windows, and those are never ARM.
            pass
    return platform.machine()


def long_paths_allowed() -> bool:
    if winreg is None:
        return True
    try:
        place = r"SYSTEM\CurrentControlSet\Control\FileSystem"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, place) as key:
            return winreg.QueryValueEx(key, "LongPathsEnabled")[0] == 1
    except OSError:
        return False


def check_pc(manifest: dict, target: Path, ask: dict | None = None) -> list[str]:
    """Look at this PC before anything is written. Return warnings. Raise for real blocks."""
    ask = ask or {}
    system = ask.get("system", platform.system())
    machine = ask["machine"] if "machine" in ask else processor()
    if system != "Windows" or machine.upper() not in ("AMD64", "X86_64"):
        raise Problem(
            f"This bindle doesn't fit this PC. This is {system} {machine}.\n"
            "  Why:  its programs are made for Windows with a usual (x64) processor.\n"
            "  Next: use a PC with an Intel or AMD processor."
        )
    longest = len(str(target)) + 1 + manifest.get("longest", 0)
    allowed = ask["long_paths"] if "long_paths" in ask else long_paths_allowed()
    if longest > LONGEST and not allowed:
        most = LONGEST - 1 - manifest["longest"] - len(manifest["name"]) - 1
        raise Problem(
            f"A path would be too long: {longest} letters. This Windows allows {LONGEST}.\n"
            f"  Why:  the folder {target} is long, and the program has long names inside.\n"
            + (
                "  Next: " + ELSEWHERE.replace("with a place that you like", "with a short place")
                .replace("D:\\Programs", "C:\\B")
                if most >= len("C:\\B")
                else "  Next: give the folders in the project shorter names, and pack it again."
            )
        )
    near = target
    while not near.exists():
        if near == near.parent:
            raise Problem(f"{near} isn't there.\n  Next: {ELSEWHERE}")
        near = near.parent
    needed = max(manifest["room"] - here_already(manifest, target), 0)
    free = ask.get("free", shutil.disk_usage(near).free)
    if free < needed:
        raise Problem(
            f"{near.anchor} is too full. This needs about {words(needed)}, "
            f"and {words(free)} are free.\n"
            f"  Next: make room, or {ELSEWHERE}"
        )
    return check_card(manifest, ask)


def here_already(manifest: dict, target: Path) -> int:
    """How much was copied before the last opening was stopped?"""
    if not (target / MARK).is_file():
        return 0
    places = {"tools/python/": target / _python_folder(manifest), "wheels/": target / ".bindle" / "wheels",
              "project/": target / ".bindle" / "new"}  # fmt: skip
    found = 0
    for name, (size, _) in manifest["files"].items():
        for start, place in places.items():
            if name.startswith(start):
                file = long(place / name[len(start) :])
                found += size if file.is_file() and file.stat().st_size == size else 0
    return found


def check_card(manifest: dict, ask: dict) -> list[str]:
    needs, made_for = manifest.get("needs", {}), manifest.get("nvidia", [])
    wanted = str(needs.get("nvidia_driver", ""))
    if not wanted and not made_for:
        return []
    have = ask["driver"] if "driver" in ask else nvidia_driver()
    what = needs.get("nvidia_why") or "A part of the program"
    if have is None:
        return [
            f"No NVIDIA driver was found.\n"
            f"  Why it matters: {what} needs an NVIDIA card"
            + (f", with driver {wanted} or newer.\n" if wanted else ", or it may be very slow.\n")
            + "  Next: if this PC has such a card, get the driver from nvidia.com.\n"
            "        You can go on without it. The rest works."
        ]
    if wanted and _number(have) < _number(wanted):
        return [
            f"The NVIDIA driver is too old: {have}.\n"
            f"  Why it matters: {what} needs {wanted} or newer.\n"
            "  Next: get a newer driver from nvidia.com. You can go on without it. The rest works."
        ]
    return []


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def nvidia_driver() -> str | None:
    tool = shutil.which("nvidia-smi")
    if tool is None:
        return None
    try:
        done = subprocess.run(
            [tool, "--query-gpu=driver_version", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=20,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.splitlines()[0].strip() if done.returncode == 0 and done.stdout else None


# ---------------------------------------------------------------- Copying


class Bar:
    """One line that fills up. Without a real window, it only prints the steps."""

    def __init__(self, text: str, whole: int) -> None:
        self.text, self.whole, self.done, self.shown = text, max(whole, 1), 0, -1
        self.live = bool(text) and sys.stdout.isatty()
        if text and not self.live:
            print(text, flush=True)

    def __call__(self, count: int) -> None:
        self.done += count
        share = min(int(100 * self.done / self.whole), 100)
        if self.live and share != self.shown:
            self.shown = share
            print(f"\r{self.text:<34} [{'#' * (share // 5):<20}] {share:3}%", end="", flush=True)

    def end(self) -> None:
        if self.live:
            self.done = self.whole
            self(0)
            print()


def inside(folder: Path, name: str) -> Path:
    path = Path(os.path.abspath(folder / name))
    if not path.is_relative_to(os.path.abspath(folder)) or ":" in name:
        raise Problem("bindle.json is broken.\n  Next: pack this bindle again.")
    return path


class DriveError(Exception):
    """A problem with reading the drive, not with writing to this PC."""


def bring(manifest: dict, start: str, target: Path, text: str, have=None) -> None:
    """Copy one part of the bindle to this PC, and check every file on the way.

    have(name, fingerprint): is this file on this PC already?
    """
    chosen = {n: v for n, v in manifest["files"].items() if n.startswith(start)}
    bar = Bar(text, sum(size for size, _ in chosen.values()))
    for name, (size, wanted) in chosen.items():
        source, end = inside(HERE, name), inside(target, name[len(start) :])
        if (have and have(name[len(start) :], wanted)) or (end.is_file() and fingerprint(end) == wanted):
            bar(size)
            continue
        source, end = long(source), long(end)
        found = hashlib.sha256()
        end.parent.mkdir(parents=True, exist_ok=True)
        half = end.with_name(end.name[:200] + PART)
        try:
            with half.open("wb") as write:
                for piece in _pieces(source):
                    found.update(piece)
                    write.write(piece)
                    bar(len(piece))
            if found.hexdigest() != wanted:
                raise Problem(
                    f"{name} is broken on the drive.\n"
                    "  Why:  the copy was cut off, or the drive has a problem.\n"
                    "  Next: pack it again, best on another drive."
                )
        except DriveError as error:
            if not (HERE / "bindle.json").is_file():
                raise Problem(
                    "The drive is gone.\n"
                    "  Why:  it was pulled out, or it has a loose contact.\n"
                    "  Next: plug it in, and open it again. It goes on from there."
                ) from error
            if isinstance(error.args[0], FileNotFoundError):
                raise Problem(
                    f"{name} is missing on the drive.\n"
                    "  Why:  somebody deleted it, or not everything was copied.\n"
                    "  Next: pack it again."
                ) from error
            raise Problem(
                f"{name} can't be read from the drive. ({error.args[0]})\n"
                "  Next: plug it in again. If it stays, pack it again on another drive."
            ) from error
        finally:
            if half.exists() and found.hexdigest() != wanted:
                half.unlink()
        os.replace(half, end)
    bar.end()


def _pieces(source: Path):
    try:
        with source.open("rb") as read:
            while piece := read.read(PIECE):
                yield piece
    except OSError as error:
        raise DriveError(error) from error


# ---------------------------------------------------------------- What is from Bindle?


class Book:
    """Remembers the fingerprint of every file that Bindle ever wrote into this folder."""

    def __init__(self, target: Path) -> None:
        self.target, self.file = target, target / ".bindle" / "files.json"
        try:
            found = json.loads(self.file.read_text(encoding="utf-8"))
            self.files: dict[str, list[str]] = dict(found["files"])
            self.venv: dict[str, list[int]] | None = found["venv"]
            self.building, self.opened = bool(found["building"]), str(found["opened"])
        except (OSError, ValueError, KeyError, TypeError):
            # Without a book, nothing is known to be from Bindle. So nothing is replaced.
            self.files, self.venv, self.building, self.opened = {}, None, False, ""

    def save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        half = self.file.with_name(self.file.name + PART)
        with half.open("w", encoding="utf-8") as write:
            json.dump({"what": "Bindle remembers here which files it made.", "opened": self.opened,
                       "building": self.building, "files": self.files, "venv": self.venv}, write)  # fmt: skip
            write.flush()
            os.fsync(write.fileno())
        os.replace(half, self.file)

    def is_ours(self, name: str) -> bool:
        """Is there a file, and is it exactly as Bindle wrote it?"""
        path = long(self.target / name)
        return name in self.files and path.is_file() and fingerprint(path) in self.files[name]


def inventory(venv: Path) -> dict[str, list[int]]:
    """Every file of the installed packages. Not what Python makes by itself while it runs."""
    found = {}
    top = long(venv)
    for where, folders, names in os.walk(top):
        folders[:] = [each for each in folders if each != "__pycache__"]
        for name in names:
            if not name.endswith(".pyc"):
                path = Path(where) / name
                about = path.stat()
                found[path.relative_to(top).as_posix()] = [about.st_size, about.st_mtime_ns]
    return found


def free_name(path: Path) -> Path:
    """The same name, or with a number behind it if that is taken."""
    found, number = path, 2
    while found.exists():
        found, number = path.with_name(f"{path.name} {number}"), number + 1
    return found


# ---------------------------------------------------------------- Installing


def run(uv: Path, arguments: list[str], folder: Path, settings: dict[str, str]) -> None:
    done = subprocess.run(
        [str(uv), *arguments], cwd=folder, env={**clean(), **settings},
        capture_output=True, encoding="utf-8", errors="replace",
    )  # fmt: skip
    if done.returncode:
        if "os error 112" in done.stderr or "os error 39" in done.stderr:
            raise OSError(errno.ENOSPC, "No space left", str(folder))
        raise Problem(
            "Installing the packages didn't work.\n"
            "  Next: open it again. If it stays, pack it again, and show this to a developer:\n\n"
            + done.stderr.strip()
        )


def clean() -> dict[str, str]:
    """This PC's settings, without those that would change what Python or uv does."""
    return {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith(("UV_", "PIP_", "PYTHON", "VIRTUAL_ENV", "CONDA"))
    }


# "chcp 65001" lets names with umlauts or Japanese letters work.
START = """@echo off
chcp 65001 >nul
title {name}
setlocal
cd /d "%~dp0"
set "PATH=%~dp0.bindle;%~dp0.venv\\Scripts;%PATH%"
set "VIRTUAL_ENV=%~dp0.venv"
set UV_OFFLINE=1
set UV_NO_SYNC=1
set UV_FROZEN=1
set UV_PYTHON_DOWNLOADS=never
set UV_PROJECT_ENVIRONMENT=
set PYTHONPATH=
set PYTHONHOME=
{start}
"""


class Opened:
    def __init__(self, file: Path) -> None:
        self.file = file  # What starts the program.
        self.already = False  # Everything was here.
        self.notes: list[str] = []


def identity(manifest: dict) -> str:
    return hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()


def is_complete(manifest: dict, target: Path) -> bool:
    """Was exactly this bindle opened here, and is all of it still in place?"""
    book = Book(target)
    if book.opened != identity(manifest) or book.building or not book.venv:
        return False
    files = manifest["files"]
    needed = [n[len("project/") :] for n in files if n.startswith("project/")]
    needed += [f"{_python_folder(manifest)}/{n[len('tools/python/'):]}" for n in files
               if n.startswith("tools/python/")]  # fmt: skip
    needed += [f".venv/{name}" for name in book.venv]
    needed += [".bindle/uv.exe", f"Start {manifest['name']}.cmd"]
    return all(long(target / name).exists() for name in needed)


def _python_folder(manifest: dict) -> str:
    # With the version in its name. So an older one stays until the new one works.
    return f".bindle/python-{manifest.get('python', '3')}"


def refuse_foreign(target: Path) -> None:
    if target.exists() and not target.is_dir():
        raise Problem(f"{target} is a file.\n  Next: {ELSEWHERE}")
    if target.exists() and any(target.iterdir()) and not (target / MARK).is_file():
        raise Problem(
            f"{target} is there already, and it isn't from Bindle.\n"
            "  Why:  Bindle never changes a folder of somebody else.\n"
            f"  Next: {ELSEWHERE}"
        )


def open_here(manifest: dict, target: Path) -> Opened:
    """Put everything into the target folder.

    1. Copy Python, the packages, and the project into a corner, and check them.
    2. Install the packages. The older ones stay until that has worked.
    3. Only then replace the files of the program. Those that a person changed stay.
    """
    refuse_foreign(target)
    result = Opened(target / f"Start {manifest['name']}.cmd")
    if is_complete(manifest, target):
        result.already = True
        return result
    target.mkdir(parents=True, exist_ok=True)
    (target / MARK).write_text(manifest["packed"], encoding="utf-8")
    tools, book = target / ".bindle", Book(target)
    book.opened = ""
    book.save()
    python_folder = _python_folder(manifest)
    files = manifest["files"]

    bring(manifest, "tools/python/", target / python_folder, "1 of 4: Python")
    bring(manifest, "tools/uv.exe", tools / "uv.exe", "")
    bring(manifest, "requirements.txt", tools / "requirements.txt", "")
    (tools / "wheels").mkdir(exist_ok=True)
    bring(manifest, "wheels/", tools / "wheels", "2 of 4: Packages")
    new = tools / "new"

    def have(name: str, wanted: str) -> bool:
        path = long(target / name)
        return path.is_file() and fingerprint(path) == wanted

    bring(manifest, "project/", new, "3 of 4: The program itself", have)

    print("4 of 4: Installing the packages. This can take some minutes.", flush=True)
    settings = {"UV_CACHE_DIR": str(tools / "cache"), "UV_NO_CONFIG": "1", "UV_OFFLINE": "1"}
    _install_packages(manifest, target, book, settings, result)
    _place_files(manifest, target, book, result)
    install = _install_command(target)
    for own in manifest["own"]:
        run(tools / "uv.exe", [*install, "--editable", str(inside(target, own))], target, settings)

    # Everything works now. So what was only needed on the way can go.
    book.venv = inventory(target / ".venv")
    book.building = False
    book.opened = identity(manifest)
    book.save()
    for name in ("cache", "old-venv", "new"):
        shutil.rmtree(long(tools / name), ignore_errors=True)
    for name in files:
        if name.startswith("wheels/"):
            (tools / name).unlink(missing_ok=True)
    shutil.rmtree(tools / "wheels", ignore_errors=True)
    for old in [*tools.glob("python-*"), tools / "python"]:
        if old.is_dir() and old != target / python_folder:
            shutil.rmtree(long(old), ignore_errors=True)
    return result


def _install_command(target: Path) -> list[str]:
    return ["pip", "install", "--quiet", "--python", str(target / ".venv"), "--no-index",
            "--find-links", str(target / ".bindle" / "wheels"), "--no-deps"]  # fmt: skip


def _install_packages(manifest: dict, target: Path, book: Book, settings: dict, result: Opened) -> None:
    """Into a fresh `.venv`. If it fails, the older one comes back."""
    tools, venv = target / ".bindle", target / ".venv"
    old = tools / "old-venv"
    if book.building:  # The last time was stopped here. So this one is only half done.
        if venv.exists():
            shutil.rmtree(long(venv))
        if old.exists():
            os.replace(old, venv)
        book.building = False
    if venv.exists():
        if book.venv is None or inventory(venv) != book.venv:
            safe = free_name(target / f".venv of {time.strftime('%Y-%m-%d')}")
            os.replace(venv, safe)
            result.notes.append(f"You changed the installed packages. Yours are kept here:\n    {safe}")
        else:
            if old.exists():
                shutil.rmtree(long(old))
            book.building = True
            book.save()
            os.replace(venv, old)
    book.building = True
    book.save()
    uv, python = tools / "uv.exe", target / _python_folder(manifest) / "python.exe"
    try:
        run(uv, ["venv", "--quiet", "--python", str(python), str(venv)], target, settings)
        if (tools / "requirements.txt").stat().st_size:
            wanted = ["--requirement", str(tools / "requirements.txt")]
            run(uv, [*_install_command(target), *wanted], target, settings)
    except (Problem, OSError):
        if venv.exists():
            shutil.rmtree(long(venv), ignore_errors=True)
        if old.exists() and not venv.exists():
            os.replace(old, venv)
            book.building = False
            book.save()
        raise


def _place_files(manifest: dict, target: Path, book: Book, result: Opened) -> None:
    """Move the new files of the program to their place. What a person changed stays."""
    new = target / ".bindle" / "new"
    start = f"Start {manifest['name']}.cmd"
    command = manifest.get("start") or "cmd /k"
    if command.lower().endswith((".cmd", ".bat")):
        inside_it = "" if re.match(r"[A-Za-z]:|[\\/%]", command) else "%~dp0"
        command = f'call "{inside_it}{command}"'
    new.mkdir(parents=True, exist_ok=True)
    text = START.format(name=manifest["name"], start=command).replace("\n", "\r\n")
    (new / start).write_bytes(text.encode("utf-8"))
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
        source, end = long(new / name), long(target / name)
        if not source.exists():
            continue  # The same one is here already.
        if end.is_file() and fingerprint(end) == print_:
            continue
        blocked = any(p.is_file() for p in end.parents if len(str(p)) > len(str(long(target))))
        if (end.exists() and name not in ours) or blocked:
            kept.append(name)
            end = long(aside / name)
            if end.exists() and fingerprint(end) != print_:
                end = free_name(end)
        end.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, end)
    if kept:
        result.notes.append(
            "You changed these files, so yours stay:\n"
            + _short(kept)
            + f"\n  The newer ones are here, if you want them:\n    {aside}"
        )
    gone, stay = [name for name in book.files if name not in coming], []
    for name in gone:
        if name in ours:
            path = long(target / name)
            path.unlink()
            _remove_empty(path.parent, long(target))
        elif long(target / name).exists():
            stay.append(name)
        del book.files[name]
    if stay:
        result.notes.append(
            "The newer version doesn't have these files any more. You changed them, so they stay:\n"
            + _short(stay)
        )
    book.save()


def _short(names: list[str]) -> str:
    more = [f"    and {len(names) - 20} more"] if len(names) > 20 else []
    return "\n".join([f"    {name}" for name in names[:20]] + more)


def _remove_empty(folder: Path, top: Path) -> None:
    """Take away a folder that has nothing in it, or only what Python makes by itself."""
    while folder != top:
        inside_it = list(folder.iterdir())
        if any(each.name != "__pycache__" for each in inside_it):
            return
        for each in inside_it:
            shutil.rmtree(each, ignore_errors=True)
        folder.rmdir()
        folder = folder.parent


# ---------------------------------------------------------------- Talking to the person


def explain(error: OSError, target: Path) -> str:
    """Why could a file not be written on this PC?"""
    code = getattr(error, "winerror", None)
    if error.errno == errno.ENOSPC or code in (39, 112):
        return (
            f"{Path(target).anchor} is full.\n"
            "  Why:  something else used the room in the meantime.\n"
            "  Next: make room, and open it again. Your own files are all there."
        )
    if error.errno == errno.EROFS or code == 19:
        return f"{Path(target).anchor} is protected.\n  Next: {ELSEWHERE}"
    if isinstance(error, PermissionError):
        return (
            f"Windows doesn't allow it: {error.filename}\n"
            "  Why:  the program is still running, or the folder is protected.\n"
            f"  Next: close the program, and open it again. Or {ELSEWHERE}"
        )
    return (
        f"Windows says: {error}\n"
        "  Next: check if the drive is still plugged in, and open it again. Nothing is lost."
    )


def main(arguments: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(prog="OPEN ME", description="Open this bindle on this PC.")
    parser.add_argument("--to", type=lambda text: Path(text.strip().strip('"')), metavar="FOLDER",
                        help="the folder to put it into")  # fmt: skip
    parser.add_argument("--yes", action="store_true", help="don't ask")
    try:
        options = parser.parse_args(arguments)
    except SystemExit as stop:
        return TOLD if stop.code else 0
    target = None
    try:
        manifest = read_manifest(HERE)
        name = manifest["name"]
        # Not in "Documents": OneDrive often watches that folder, and would copy everything.
        target = inside(Path(os.path.abspath(options.to or Path.home() / "Bindle")), name)
        print(f"\n  {name}, packed {manifest['packed']}\n")
        print(f"  It goes to:  {target}")
        refuse_foreign(target)
        warnings = []
        if is_complete(manifest, target):
            print("  It is there already, so there is nothing to do.")
        else:
            print(f"  It needs:    about {words(manifest['room'])}")
            print("  Internet:    not needed\n")
            before = target / MARK
            if before.is_file():
                print(f"  There is one from {before.read_text(encoding='utf-8')}. It is brought up to date.")
                print("  Files that you made or changed stay as they are.\n")
            warnings = check_pc(manifest, target)
        for warning in warnings:
            print(f"  Please note: {warning}\n")
        if not options.yes:
            input("  Press Enter to go on, or close this window to stop. ")
            print()
        opened = open_here(manifest, target)
    except Problem as problem:
        print(f"\nThat didn't work.\n\n{problem}")
        return TOLD
    except OSError as error:
        print(f"\nThat didn't work.\n\n{explain(error, target or HERE)}")
        return TOLD
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Open it again to go on.")
        return TOLD
    for note in opened.notes:
        print(f"\n  Please note: {note}")
    print("\nDone! You can take the drive out now.\n\n  To start it, double-click:")
    print(f"  {opened.file}")
    if sys.stdout.isatty() and hasattr(ctypes, "windll"):
        subprocess.Popen(["explorer", "/select,", str(opened.file)])
    return 0


if __name__ == "__main__":
    sys.exit(main())
