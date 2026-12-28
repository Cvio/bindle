"""Pack a project onto a drive, so that a PC without internet can use it.

First everything is fetched and tried out on this PC. Only then is the drive touched. So a
project that can't work is refused early, and lost internet can't damage an older bindle.
"""

import ctypes
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from bindle import FORMAT, MANIFEST, Problem, ubuntu, ubuntu_libraries
from bindle import project as projects
from bindle.files import PART, copy, explain, files_in, fingerprint, long, words
from bindle.portable import differences
from bindle.wheels import Packages, Target, Wheel, building_tools, check_age, choose, fetch

CARRY = Path(__file__).with_name("carry")  # What the other PC sees first.
CARRY_UBUNTU = Path(__file__).with_name("carry_ubuntu")
FOLDER = {"windows": "Bindle {}", "ubuntu": "Bindle {} for Ubuntu"}
STORE = Path(
    os.environ.get("BINDLE_STORE")
    or Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache") / "Bindle" / "store"
)
JOURNAL = "UNFINISHED"  # While it is there, the bindle can't be opened.
LARGEST_ON_FAT32 = 4 * 1024**3 - 1
SPARE = 200 * 10**6  # Always leave a little room on the drive.
PYTHON_SIZE, PYTHON_FILES = 135 * 10**6, 3500  # About, with uv. Only for the first look.
PYTHON_FOR_UBUNTU = 65 * 10**6, 8  # The same. There, both stay in their archives.
OLDEST_UV = (0, 11)  # Older ones were never tried.

Say = Callable[[str, float], None]  # What happens now, and how far it is, from 0 to 1.


def quiet(_words: str, _share: float) -> None:
    pass


@dataclass(frozen=True)
class Plan:
    """What would be packed. The user can look at this before anything is written."""

    project: projects.Project
    files: projects.Files
    packages: Packages
    tools: list[Wheel]  # They install the project's own packages.
    python: str  # The complete version.
    size: int
    notes: list[str] = field(default_factory=list)  # What the person should know.


@dataclass(frozen=True)
class Packed:
    folder: Path
    kept: list[str] = field(default_factory=list)  # Changed on the drive by somebody, and moved.
    foreign: list[str] = field(default_factory=list)  # Not from Bindle, and left alone.
    tried: bool = False  # Were the project's own packages installed once, as a test?
    missing: dict[str, str] = field(default_factory=dict)  # Parts of Ubuntu -> which package asks.


def plan(folder: Path, uv: str | None = None, system: str = "windows") -> Plan:
    uv = uv or find_uv()
    project = projects.read(folder, system)
    chosen = projects.files(project)
    notes = [*project.notes]
    if system == "ubuntu":
        notes += differences(project, chosen.names)
    check_lock(project, chosen, uv)
    python = exact_python(uv, project)
    target = Target(python, system)
    packages = choose(project, uv, target)
    tools = building_tools(project, packages.own, uv, target, STORE)
    if system == "ubuntu":
        notes += ubuntu_libraries.notes(project, packages.wheels)
    own = sum((project.folder / name).stat().st_size for name in chosen.names)
    wheels = sum(wheel.size for wheel in [*packages.wheels, *tools])
    size = PYTHON_SIZE if system == "windows" else PYTHON_FOR_UBUNTU[0]
    return Plan(project, chosen, packages, tools, python, own + wheels + size, notes)


def find_uv() -> str:
    uv = shutil.which("uv")
    if uv is None:
        raise Problem("uv isn't on this PC. Get it from https://docs.astral.sh/uv/, then try again.")
    said = projects.run_uv(uv, ["--version"], Path.cwd())
    number = re.search(r"(\d+)\.(\d+)", said)
    if not number or (int(number[1]), int(number[2])) < OLDEST_UV:
        raise Problem(
            f"This uv is too old: {said.strip()}\n"
            f"  Why:  Bindle was only tried with uv {OLDEST_UV[0]}.{OLDEST_UV[1]} and newer.\n"
            "  Next: run `uv self update`, or get the new one from https://docs.astral.sh/uv/"
        )
    return uv


def check_lock(project: projects.Project, chosen: projects.Files, uv: str) -> None:
    """Does uv.lock still fit pyproject.toml? This never changes the project."""
    lock = tomllib.loads((project.folder / "uv.lock").read_text(encoding="utf-8-sig"))
    sources = [package.get("source", {}) for package in lock.get("package", [])]
    parts = [s.get("editable") or s.get("directory") or s.get("virtual") for s in sources]
    parts = [part for part in parts if part]
    if not all(_only_reads(project.folder / part) for part in parts):
        # uv would build this package to learn its version, and that leaves files behind. So
        # it gets a copy.
        if any(not (project.folder / p).resolve().is_relative_to(project.folder) for p in parts):
            return  # It is refused anyway, a little later.
        wheels = [source["path"] for source in sources if source.get("path")]
        with tempfile.TemporaryDirectory(prefix="bindle_") as place:
            _copy_small(project.folder, chosen.names, Path(place), always=wheels)
            return _check_lock_in(Path(place), project.folder, uv)
    _check_lock_in(project.folder, project.folder, uv)


def _only_reads(folder: Path) -> bool:
    """Is everything that uv wants to know written in the pyproject.toml of this package?"""
    file = folder / "pyproject.toml"
    if not file.is_file():
        return False
    pyproject = tomllib.loads(file.read_text(encoding="utf-8-sig"))
    about = pyproject.get("project")
    if about is None:  # The top of a workspace doesn't have to be a package.
        return "workspace" in pyproject.get("tool", {}).get("uv", {})
    return not about.get("dynamic")


def _check_lock_in(where: Path, folder: Path, uv: str) -> None:
    try:
        projects.run_uv(uv, ["lock", "--check"], where)
    except Problem as problem:
        if "needs to be updated" in str(problem):
            raise Problem(
                "uv.lock doesn't fit pyproject.toml any more.\n"
                "  Why:  pyproject.toml was changed after uv.lock was made. The other PC would get\n"
                "        the old packages.\n"
                f"  Next: open a window in {folder}, with internet, and run these commands:\n\n"
                "    uv lock\n"
                "    uv sync\n\n"
                "  Try the program once. Then put uv.lock into Git, and pack again."
            ) from problem
        raise Problem(
            "I can't find out if uv.lock still fits pyproject.toml.\n"
            "  Why:  often there is no internet right now. Below is what uv says.\n"
            f"  Next: do what it says, and try again.\n\n{problem}"
        ) from problem


def exact_python(uv: str, project: projects.Project) -> str:
    """3.12 becomes 3.12.13, the one that will be on the drive. Some packages need to know."""
    said = projects.run_uv(
        uv,
        ["python", "list", project.python, "--only-downloads", "--output-format", "json",
         "--all-platforms", "--all-arches"],
        project.folder,
    )  # fmt: skip
    ending = "windows-x86_64-none" if project.system == "windows" else "linux-x86_64-gnu"
    found = [
        each["version"]
        for each in json.loads(said)
        if each["key"] == f"cpython-{each['version']}-{ending}"
    ]
    if not found:
        raise Problem(
            f"uv has no Python {project.python} for {project.system.title()}.\n"
            "  Next: choose another version in .python-version, or run `uv self update`."
        )
    return max(found, key=lambda version: [int(part) for part in version.split(".")])


def pack(plan: Plan, drive: Path, uv: str | None = None, say: Say = quiet, try_in: str = "") -> Packed:
    """Write everything to a new folder on the drive, or bring an older one up to date.

    While it works, the bindle has no `bindle.json`, so a half one can't be opened by mistake.

    try_in: the name of a WSL, where a bindle for Ubuntu is tried out.
    """
    uv = uv or find_uv()
    if re.fullmatch(r"[A-Za-z]:", str(drive)):  # "E:" alone means something else to Windows.
        drive = Path(f"{drive}\\")
    project = plan.project
    folder = drive / FOLDER[project.system].format(project.name)
    guess = {f"project/{name}": (project.folder / name).stat().st_size for name in plan.files.names}
    guess |= {f"wheels/{wheel.file}": wheel.size for wheel in [*plan.packages.wheels, *plan.tools]}
    for_ubuntu = project.system == "ubuntu"
    if for_ubuntu:
        _check_drive(drive, folder, project, guess, *PYTHON_FOR_UBUNTU)
        _check_system(folder)
    else:
        _check_drive(drive, folder, project, guess, PYTHON_SIZE, PYTHON_FILES)

    done, expected = 0, max(2 * plan.size, 1)

    def step(text: str) -> Callable[[int], None]:
        say(text, min(done / expected, 0.99))

        def more(count: int) -> None:
            nonlocal done
            done += count
            say(text, min(done / expected, 0.99))

        return more

    # First part: only on this PC.
    try:
        more = step(f"Getting {len(plan.packages.wheels)} packages")
        wheels = fetch(plan.packages.wheels, STORE, more)
        tools = fetch(plan.tools, STORE, more)
        step("Getting Python")
        if for_ubuntu:
            carried = {
                "tools/python.tar.gz": ubuntu.get_python(uv, plan.python, STORE),
                "tools/uv.tar.gz": ubuntu.get_uv(uv, STORE),
            }
            check_age(wheels)
            if project.libraries:
                step("Getting parts of Ubuntu")
            parts = ubuntu_libraries.get(project.libraries, STORE)
            if try_in and plan.packages.own:
                step("Trying it out, without internet")
                ubuntu.try_out(
                    lambda place: _copy_small(project.folder, plan.files.names, place),
                    plan.packages.own, *carried.values(), tools, try_in,
                )  # fmt: skip
        else:
            python = _python(uv, plan.python)
            carried_uv = _uv_to_carry(uv)
            step("Trying it out, without internet")
            try_out(project.folder, plan.files.names, plan.packages.own, carried_uv, python, tools)
    except OSError as error:
        raise explain(error, STORE, "This PC") from error

    sources = {f"wheels/{name}": file for name, file in {**wheels, **tools}.items()}
    sources |= {f"project/{name}": long(project.folder) / name for name in plan.files.names}
    sources |= {**carried, **parts.sources} if for_ubuntu else {
        f"tools/python/{file.relative_to(python).as_posix()}": file
        for file in files_in(python)
        if "__pycache__" not in file.parts
    }
    if for_ubuntu:
        sources["tools/open_bindle.py"] = CARRY / "tools" / "open_bindle.py"  # The common part.
    else:
        sources["tools/uv.exe"] = carried_uv
    carry = CARRY_UBUNTU if for_ubuntu else CARRY
    for file in files_in(carry):
        if "__pycache__" not in file.parts:
            sources[file.relative_to(carry).as_posix()] = file
    sizes = {name: file.stat().st_size for name, file in sources.items()}
    _check_drive(drive, folder, project, sizes)
    listed = "".join(f"{w.package}=={w.version}\n" for w in plan.packages.wheels)
    room, longest = needs_on_the_pc(wheels, sizes, plan.python)
    if for_ubuntu:
        room += ubuntu.more_room(*carried.values()) + parts.room

    # Second part: the drive.
    done, expected = sum(sizes.values()), max(2 * sum(sizes.values()), 1)
    try:
        writer = _Writer(folder, sources)
        for start, text in (
            ("wheels/", "Copying the packages"),
            ("project/", f"Copying {len(plan.files.names)} files of the project"),
            ("", "Copying Python, for the other PC"),
        ):
            writer.bring(start, step(text))
        writer.text("requirements.txt", listed)
        writer.clear_old()
        say("Finishing", 0.99)
        manifest = {
            "format": FORMAT,
            "name": project.name,
            "python": plan.python,
            "system": project.system,
            "packed": time.strftime("%Y-%m-%d %H:%M:%S"),
            "start": project.start,
            "needs": project.needs,
            "nvidia": plan.packages.nvidia,
            "own": plan.packages.own,
            "size": sum(sizes.values()),
            "room": room,
            "longest": longest,
            "files": writer.manifest(),
        }
        if for_ubuntu:
            manifest["libraries"], manifest["library_files"] = project.libraries, parts.files
            manifest["loads"] = ubuntu_libraries.loads(plan.packages.wheels)
        writer.finish(manifest)
    except OSError as error:
        name = str(error.filename or "").removeprefix("\\\\?\\")
        if name and Path(name).is_relative_to(project.folder) and drive.exists():
            raise Problem(
                f"I can't read {name}.\n"
                "  Why:  another program uses it, or it was just moved.\n"
                f"  Next: close that program, and pack again. ({error.strerror})"
            ) from error
        raise explain(error, folder, "The drive") from error
    say("Done", 1.0)
    tried = bool(try_in) or not plan.packages.own if for_ubuntu else True
    missing = ubuntu_libraries.not_brought(wheels) if for_ubuntu else {}
    return Packed(folder, writer.kept, writer.foreign(), tried, missing)


class _Writer:
    """Writes a bindle to the drive. It knows which files are from Bindle, and which aren't.

    That stands in `bindle.json`, or in the journal if the last packing was stopped.
    """

    def __init__(self, folder: Path, sources: dict[str, Path]) -> None:
        self.folder, self.sources = long(folder), sources
        self.prints: dict[str, str] = {}
        self.kept: list[str] = []
        self.aside = f"Changed by somebody, {time.strftime('%Y-%m-%d %H.%M.%S')}"
        self.ours = _ours(self.folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        # The journal is there before anything else changes. An empty print means "any".
        journal = {**dict.fromkeys([*sources, "requirements.txt"], ""), **self.ours}
        self._replace(JOURNAL, json.dumps({
            "what": "Bindle is still packing, or was stopped. Pack it again.", "files": journal,
        }, indent=1))  # fmt: skip
        (self.folder / MANIFEST).unlink(missing_ok=True)
        for half in list(self.folder.rglob("*" + PART)):  # From a packing that was stopped.
            half.unlink()

    def bring(self, start: str, progress: Callable[[int], None]) -> None:
        """Copy each file, unless the same one is there already."""
        for name, source in self.sources.items():
            if name.startswith(start) and name not in self.prints:
                target = self.folder / name
                if not self._make_way(name, source, progress):
                    self.prints[name] = copy(source, target, progress)

    def text(self, name: str, text: str) -> None:
        with tempfile.TemporaryDirectory(prefix="bindle_") as place:
            source = Path(place) / "text"
            source.write_text(text, encoding="utf-8", newline="\n")
            if not self._make_way(name, source, lambda _: None):
                self.prints[name] = copy(source, self.folder / name)

    def _make_way(self, name: str, source: Path, progress: Callable[[int], None]) -> bool:
        """True if the same file is there. A file that somebody changed is moved, never lost."""
        target = self.folder / name
        if not target.exists():
            return False
        if target.is_file():
            there = fingerprint(target)
            if target.stat().st_size == source.stat().st_size and there == fingerprint(source):
                progress(source.stat().st_size)
                self.prints[name] = there
                return True
            if self.ours.get(name) in ("", there):
                return False
        safe = self.folder / self.aside / name
        safe.parent.mkdir(parents=True, exist_ok=True)
        os.replace(target, safe)
        self.kept.append(f"{self.aside}/{name}")
        return False

    def clear_old(self) -> None:
        """Take away what an older packing made, and this one doesn't have any more."""
        for name, print_ in self.ours.items():
            path = self.folder / name
            if name not in self.prints and path.is_file() and print_ in ("", fingerprint(path)):
                path.unlink()
                _remove_empty(path.parent, self.folder)

    def manifest(self) -> dict[str, list]:
        return {
            name: [(self.folder / name).stat().st_size, self.prints[name]]
            for name in sorted(self.prints)
        }

    def finish(self, manifest: dict) -> None:
        self._replace(MANIFEST, json.dumps(manifest, indent=1))
        (self.folder / JOURNAL).unlink()

    def foreign(self) -> list[str]:
        there = (path.relative_to(self.folder).as_posix() for path in files_in(self.folder))
        return [
            name for name in there if name not in self.prints and name != MANIFEST and name not in self.kept
        ]

    def _replace(self, name: str, text: str) -> None:
        half = self.folder / (name + PART)
        with half.open("w", encoding="utf-8") as write:
            write.write(text)
            write.flush()
            os.fsync(write.fileno())
        os.replace(half, self.folder / name)


def _ours(folder: Path) -> dict[str, str]:
    """The files that Bindle made in this folder, with their fingerprints."""
    found: dict[str, str] = {}
    for name in (MANIFEST, JOURNAL):
        try:
            files = json.loads((folder / name).read_text(encoding="utf-8"))["files"]
            for each, value in files.items():
                if projects.inside(folder, each):
                    found[each] = value if isinstance(value, str) else value[1]
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, Problem):
            continue  # There is none, or it is broken. Then nothing is taken away.
    return found


def _remove_empty(folder: Path, top: Path) -> None:
    while folder != top and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def needs_on_the_pc(wheels: dict[str, Path], sizes: dict[str, int], python: str) -> tuple[int, int]:
    """The space at the fullest moment, and the length of the longest path.

    A wheel is packed tightly. PyTorch grows from 0.6 to 3 GB. So look inside of each one.
    """
    needed = sum(sizes.values())  # The wheels themselves stay until all is installed.
    count = len(sizes)
    inside = [name.removeprefix("project/") for name in sizes if name.startswith("project/")]
    inside += [
        f".bindle/python-{python}/{name.removeprefix('tools/python/')}"
        for name in sizes
        if name.startswith("tools/python/")
    ]
    for file in wheels.values():
        try:
            with zipfile.ZipFile(file) as wheel:
                for each in wheel.infolist():
                    needed += each.file_size
                    count += 1
                    name = re.sub(r"^[^/]+\.data/(purelib|platlib)/", "", each.filename)
                    inside.append(f".venv/Lib/site-packages/{name}")
        except zipfile.BadZipFile as error:
            raise Problem(f"{file.name} is broken. Next: delete {file}, and pack again.") from error
    # Windows gives each file whole blocks of 4 KB. So half a block is lost for each one.
    # The rest is for what uv writes on the way.
    return int(1.03 * needed) + count * 2048 + 20 * 10**6, max(map(len, inside), default=0)


def try_out(
    folder: Path, names: list[str], own: list[str], uv: Path, python: Path, tools: dict[str, Path]
) -> None:
    """Install the project's own packages, with only what will be on the drive.

    Other packages are ready-made, and need nothing. But these are built on the other PC. If
    a tool for that is missing, it is better to know it while there is internet.
    """
    if os.name != "nt" or not own:
        return
    with tempfile.TemporaryDirectory(prefix="bindle_", ignore_cleanup_errors=True) as place:
        copied, venv, there = Path(place) / "project", Path(place) / "venv", Path(place) / "wheels"
        _copy_small(folder, names, copied)
        there.mkdir()
        for name, file in tools.items():
            shutil.copyfile(file, there / name)
        settings = {
            name: value for name, value in os.environ.items()
            if not name.upper().startswith(("UV_", "PIP_", "PYTHON", "VIRTUAL_ENV", "CONDA"))
        } | {"UV_OFFLINE": "1", "UV_NO_CONFIG": "1", "UV_CACHE_DIR": str(Path(place) / "cache")}  # fmt: skip
        before = {*copied.rglob("*.pyd")}
        steps = [["venv", "--quiet", "--python", str(python / "python.exe"), str(venv)]]
        steps += [
            ["pip", "install", "--quiet", "--python", str(venv), "--no-index", "--find-links",
             str(there), "--no-deps", "--editable", str(copied / name)]
            for name in own
        ]  # fmt: skip
        for step in steps:
            done = subprocess.run(
                [str(uv), *step], env=settings, capture_output=True, encoding="utf-8", errors="replace"
            )
            if done.returncode:
                raise Problem(
                    "The try-out failed, so this bindle would not work on the other PC.\n"
                    "  Why:  a package of the project can't be installed without internet.\n"
                    f"  Next: show this to a developer:\n\n{done.stderr.strip()}"
                )
        if built := sorted({*copied.rglob("*.pyd"), *venv.rglob("*.pyd")} - before):
            raise Problem(
                f"The project must be compiled: {', '.join(file.name for file in built)}\n"
                "  Why:  this PC has a compiler, a program that makes programs. The other PC has none.\n"
                "  Next: build the package once, with `uv build --wheel`. Name the file in\n"
                "        [tool.uv.sources] in pyproject.toml, and run `uv lock`."
            )


def _copy_small(folder: Path, names: Iterable[str], target: Path, always: Iterable[str] = ()) -> None:
    """Large files are models and such. No package is built from them."""
    always = {name.replace("\\", "/") for name in always}
    for name in sorted({*names, *always}):
        source = long(folder) / name
        if source.is_file() and (name in always or source.stat().st_size < 5_000_000):
            copy(source, long(target) / name)


def file_system(drive: Path) -> str:
    """Such as "NTFS", "exFAT", or "FAT32". Empty if it can't be found out."""
    if os.name != "nt":
        return ""
    name = ctypes.create_unicode_buffer(64)
    root = Path(drive).resolve().anchor
    ok = ctypes.windll.kernel32.GetVolumeInformationW(root, None, 0, None, None, None, name, 64)
    return name.value if ok else ""


def block(drive: Path) -> int:
    """The smallest piece that a drive gives to a file. On a large stick it can be 128 KB."""
    if os.name != "nt":
        return 4096
    sectors, size, free, whole = (ctypes.c_ulong() for _ in range(4))
    root = Path(drive).resolve().anchor
    ok = ctypes.windll.kernel32.GetDiskFreeSpaceW(
        root, *(ctypes.byref(each) for each in (sectors, size, free, whole))
    )
    return sectors.value * size.value if ok else 4096


def _check_drive(
    drive: Path,
    folder: Path,
    project: projects.Project,
    sizes: dict[str, int],
    more: int = 0,
    more_files: int = 0,
) -> None:
    """Everything that can be known before a byte is written."""
    if not drive.is_dir():
        raise Problem(
            f"{drive} isn't there.\n"
            "  Next: plug in the drive, and check its letter. Then try again."
        )
    if folder.resolve().is_relative_to(project.folder):
        raise Problem(
            f"{drive} is inside of the project.\n"
            "  Why:  the bindle would be packed into itself the next time.\n"
            "  Next: choose a drive, or a folder outside of the project."
        )
    if folder.exists() and (not folder.is_dir() or (any(folder.iterdir()) and not _is_ours(folder))):
        raise Problem(
            f"{folder} is there already, and it isn't a bindle.\n"
            "  Next: move it away, or set another name in bindle.toml."
        )
    if file_system(drive) in ("FAT32", "FAT"):
        size, name = max(((size, name) for name, size in sizes.items()), default=(0, ""))
        if size > LARGEST_ON_FAT32:
            raise Problem(
                f"This drive can't hold {name.partition('/')[2]}, which has {words(size)}.\n"
                "  Why:  the drive uses FAT32, an old format with a limit of 4 GB for each file.\n"
                "  Next: save what is on it, format it as exFAT, and try again."
            )
    piece = block(drive)
    needed = sum(-(-size // piece) * piece for size in sizes.values())
    needed += more + more_files * piece // 2 + SPARE
    ours = _ours(folder) if folder.is_dir() else {}
    free = shutil.disk_usage(drive).free
    for name in ours:
        if (folder / name).is_file():
            free += -(-(folder / name).stat().st_size // piece) * piece
    if free < needed:
        raise Problem(
            f"The drive is too full. This needs {words(needed)}, and {words(free)} are free.\n"
            "  Next: make room, or take a larger drive."
        )


def _check_system(folder: Path) -> None:
    """A project named "x for Ubuntu" has the same folder on Windows as "x" on Ubuntu."""
    try:
        system = json.loads((folder / MANIFEST).read_text(encoding="utf-8")).get("system", "ubuntu")
    except (OSError, ValueError, AttributeError):
        return
    if system != "ubuntu":
        raise Problem(
            f"{folder} is a bindle for Windows.\n"
            "  Why:  another project has a name that leads to the same folder.\n"
            "  Next: set another `name` in bindle.toml of one of them."
        )


def _is_ours(folder: Path) -> bool:
    return (folder / MANIFEST).is_file() or (folder / JOURNAL).is_file()


def _uv_to_carry(uv: str) -> Path:
    """A copy of uv.exe that works by itself. Some installers only put a small helper there."""
    real = Path(uv).resolve()
    kept = STORE / "uv" / "uv.exe"
    if not kept.is_file() or fingerprint(kept) != fingerprint(real):
        copy(real, kept)
    if os.name == "nt":
        try:
            said = projects.run_uv(str(kept), ["--version"], STORE)
        except (Problem, OSError) as error:
            raise Problem(
                f"{uv} doesn't work when it is copied.\n"
                "  Why:  it is only a small helper that starts the real uv.\n"
                "  Next: get uv from https://docs.astral.sh/uv/, and try again."
            ) from error
        if "(" in said and "windows" in said and "x86_64" not in said:
            raise Problem(
                f"This uv is for another kind of processor: {said.strip()}\n"
                "  Next: pack on a PC with a usual (x64) processor."
            )
    return kept


def _python(uv: str, version: str) -> Path:
    """A complete Python that runs from any folder. It stays on this PC, for the next time."""
    where = STORE / "python"
    found = where / f"cpython-{version}-windows-x86_64-none"
    if not (found / "python.exe").is_file():
        try:
            projects.run_uv(
                uv, ["python", "install", f"cpython-{version}-windows-x86_64-none", "--install-dir",
                     str(where), "--no-bin", "--no-registry"], Path.cwd(),
            )  # fmt: skip
        except Problem as problem:
            # Some apps give the programs that they start another AppData folder. uv then
            # complains, although Python is there. So look before giving up.
            if not (found / "python.exe").is_file():
                raise Problem(
                    f"Python {version} could not be downloaded.\n"
                    "  Why:  there may be no internet right now.\n"
                    f"  Next: check it, and pack again. What is there already is kept.\n\n{problem}"
                ) from problem
        if not (found / "python.exe").is_file():
            raise Problem(f"Python {version} was downloaded, but I can't find it in {where}.")
    return found
