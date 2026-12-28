"""Find the ready-made package files ("wheels") that fit the other PC, and fetch them.

uv has already chosen the exact version of everything, in `uv.lock`. It can list the address
and the fingerprint of every wheel, for every system. So Bindle only has to pick the right
one for each package. It doesn't have to run on the same system as the other PC.
"""

import hashlib
import http.client
import re
import shutil
import tempfile
import tomllib
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path

from packaging.markers import Marker
from packaging.requirements import InvalidRequirement, Requirement
from packaging.tags import Tag, compatible_tags, cpython_tags
from packaging.utils import InvalidWheelFilename, canonicalize_name, parse_wheel_filename

from bindle import Problem
from bindle.files import PIECE, Progress, explain, fingerprint, nothing
from bindle.project import SETTINGS, Project, run_uv

# The oldest glibc that we support. That is the part of Linux that nearly every program uses.
# 2.35 is the one of Ubuntu 22.04. A wheel for a newer one would not run there.
GLIBC = (2, 35)
OLD_NAMES = {17: "manylinux2014", 12: "manylinux2010", 5: "manylinux1"}
UBUNTU = {
    "os_name": "posix",
    "platform_machine": "x86_64",
    "platform_release": "5.15.0-generic",
    "platform_system": "Linux",
    "platform_version": "#1-Ubuntu SMP",
    "sys_platform": "linux",
}


def _linux() -> list[str]:
    """The kinds of Linux that a wheel may name, the newest one first."""
    found = []
    for minor in range(GLIBC[1], 4, -1):
        found.append(f"manylinux_{GLIBC[0]}_{minor}_x86_64")
        if minor in OLD_NAMES:
            found.append(f"{OLD_NAMES[minor]}_x86_64")
    return [*found, "linux_x86_64"]  # The last one promises nothing, but is better than none.


@dataclass(frozen=True)
class Target:
    """The other PC. It has a usual (64 bit) processor, and Windows or Ubuntu."""

    python: str  # The complete version, such as "3.12.10". Some packages ask for all of it.
    system: str = "windows"  # Or "ubuntu".

    def tags(self) -> list[Tag]:
        """All kinds of wheels that fit, the best ones first."""
        version = tuple(int(part) for part in self.python.split(".")[:2])
        system = ["win_amd64"] if self.system == "windows" else _linux()
        interpreter = "cp" + "".join(map(str, version))
        return [
            *cpython_tags(version, platforms=system),
            *compatible_tags(version, interpreter=interpreter, platforms=system),
        ]

    def environment(self) -> dict[str, str]:
        """What a package may ask about the PC, such as "only on Windows"."""
        return self._windows() | (UBUNTU if self.system == "ubuntu" else {})

    def _windows(self) -> dict[str, str]:
        return {
            "implementation_name": "cpython",
            "implementation_version": self.python,
            "os_name": "nt",
            "platform_machine": "AMD64",
            "platform_python_implementation": "CPython",
            "platform_release": "10",
            "platform_system": "Windows",
            "platform_version": "10.0",
            "python_full_version": self.python,
            "python_version": ".".join(self.python.split(".")[:2]),
            "sys_platform": "win32",
            "extra": "",
        }


@dataclass(frozen=True)
class Wheel:
    package: str
    version: str
    file: str
    place: str  # An address, or a file on this PC.
    sha256: str  # Empty if the list doesn't say.
    size: int  # 0 if the list doesn't say.


@dataclass(frozen=True)
class Packages:
    wheels: list[Wheel]
    own: list[str]  # The project's own packages, as folders inside of the project.
    nvidia: list[str] = field(default_factory=list)  # Those that are made for NVIDIA cards.


def choose(project: Project, uv: str, target: Target) -> Packages:
    """Which wheels does this project need on the other PC?"""
    _check_systems(project, target)
    parts = [word for group in project.groups for word in ("--group", group)]
    parts += [word for name in project.optional for word in ("--extra", name)]
    try:
        text = run_uv(
            uv,
            ["export", "--quiet", "--frozen", "--no-default-groups", *parts, "--all-packages",
             "--no-header", "--format", "pylock.toml"],
            project.folder,
        )  # fmt: skip
    except Problem as problem:
        raise Problem(
            "uv can't list the packages of this project.\n"
            f"  Next: read what it says. If it names a group or an extra, check {SETTINGS}.\n\n"
            f"{problem}"
        ) from problem
    return _sort(tomllib.loads(text), project, target)


def _check_systems(project: Project, target: Target) -> None:
    """A project can tell uv to look only at some systems. The others are then missing in uv.lock."""
    lock = tomllib.loads((project.folder / "uv.lock").read_text(encoding="utf-8-sig"))
    markers = lock.get("supported-markers", [])
    if target.system == "ubuntu" and markers:
        if not any(Marker(each).evaluate(target.environment()) for each in markers):
            raise Problem(
                "uv.lock is only for other systems, and not for Linux.\n"
                "  Why:  pyproject.toml has a list named `environments`, and Linux isn't in it.\n"
                "  Next: add \"sys_platform == 'linux'\" to that list, and run `uv lock`."
            )


def _sort(listed: dict, project: Project, target: Target) -> Packages:
    if str(listed.get("lock-version", "1.0")).split(".")[0] != "1":
        raise Problem(
            "uv wrote its list of packages in a newer format than I know.\n"
            "  Why:  your uv is newer than this Bindle.\n"
            "  Next: get a newer Bindle. docs/UPDATES.md in Bindle says what else you can do."
        )
    tags = {tag: number for number, tag in enumerate(target.tags())}
    environment = target.environment()
    wheels, own, missing = [], [], []
    versions: dict[str, set[str]] = {}
    for entry in listed.get("packages", []):
        if "marker" in entry and not Marker(entry["marker"]).evaluate(environment):
            continue
        name = f"{entry['name']} {entry.get('version', '')}".strip()
        versions.setdefault(canonicalize_name(entry["name"]), set()).add(entry.get("version", ""))
        if "directory" in entry:
            own.append(_own(project, entry["directory"]["path"]))
        elif "vcs" in entry:
            missing.append(f"{name} (it comes from Git, as source code)")
        elif best := _best(entry, tags, project.folder):
            wheels.append(best)
        elif entry.get("wheels") or _is_wheel(entry.get("archive")):
            missing.append(f"{name} (it only has files for other systems, or another Python)")
        else:
            place = (entry.get("sdist") or entry.get("archive") or {}).get("url", "")
            missing.append(
                f"{name} (it only has source code for this Python)" + (f"\n        {place}" if place else "")
            )
    if twice := {name: found for name, found in versions.items() if len(found) > 1}:
        raise Problem(
            "Some packages would come in two versions at once:\n"
            + "".join(f"    {name}: {', '.join(sorted(twice[name]))}\n" for name in sorted(twice))
            + "  Why:  the chosen optional parts don't go together.\n"
            f"  Next: choose only one of them, with `optional` in {SETTINGS}."
        )
    if missing:
        where = " on an Ubuntu PC" if target.system == "ubuntu" else ""
        raise Problem(
            f"These packages have no ready-made file for {target.system.title()} with Python {target.python}:\n"
            + "".join(f"    {each}\n" for each in missing)
            + "  Why:  the other PC would have to build them. It has no tools for that.\n"
            "  Next: try another version of the package, or of Python. Or build its file once"
            f"{where},\n"
            "        with `uv build --wheel`, and put it into the project. The page\n"
            "        docs/USE_UV.md in Bindle shows how."
        )
    with ThreadPoolExecutor(6) as workers:
        wheels = list(workers.map(_with_size, wheels))
    nvidia = [
        f"{w.package} {w.version}"
        for w in wheels
        if re.search(r"\+cu\d+", w.version) or (target.system == "ubuntu" and _for_nvidia(w.package))
    ]
    return Packages(sorted(wheels, key=lambda each: each.file), own, nvidia)


def _for_nvidia(package: str) -> bool:
    """For Linux, the usual PyTorch brings NVIDIA's own packages. This one only asks for the driver."""
    return package.startswith("nvidia-") and package != "nvidia-ml-py"


def _is_wheel(archive: dict | None) -> bool:
    return bool(archive) and str(archive.get("url") or archive.get("path")).endswith(".whl")


def check_age(wheels: dict[str, Path]) -> None:
    """A wheel that somebody built by hand is only named "linux". Does it run on Ubuntu 22.04?"""
    for name, file in wheels.items():
        if not name.endswith("-linux_x86_64.whl"):
            continue
        with zipfile.ZipFile(file) as wheel:
            for each in wheel.infolist():
                if ".so" not in each.filename:
                    continue
                asked = re.findall(rb"GLIBC_(\d+)\.(\d+)", wheel.read(each))
                newest = max(((int(a), int(b)) for a, b in asked), default=(0, 0))
                if newest > GLIBC:
                    raise Problem(
                        f"{name} was built on a newer Ubuntu.\n"
                        f"  Why:  it needs glibc {newest[0]}.{newest[1]}, a part of Linux. Ubuntu 22.04 has "
                        f"{GLIBC[0]}.{GLIBC[1]}.\n"
                        "  Next: build it once more, on a PC with Ubuntu 22.04. Then it runs on newer ones, too."
                    )


def _with_size(wheel: Wheel) -> Wheel:
    """Ask for the size if the list doesn't say it. PyTorch's list doesn't, and it is large."""
    if wheel.size:
        return wheel
    if "://" not in wheel.place:
        return replace(wheel, size=Path(wheel.place).stat().st_size)
    try:
        question = urllib.request.Request(wheel.place, method="HEAD")
        with urllib.request.urlopen(question, timeout=20) as answer:
            return replace(wheel, size=int(answer.headers.get("Content-Length") or 0))
    except (OSError, ValueError, http.client.HTTPException):
        return wheel  # The download itself will say what is wrong.


def _own(project: Project, name: str) -> str:
    path = (project.folder / name).resolve()
    if not path.is_relative_to(project.folder):
        raise Problem(
            f"The project uses {name}, which is outside of its folder.\n"
            "  Why:  Bindle would leave it behind.\n"
            "  Next: move it into the project, or pack the folder that holds both."
        )
    return path.relative_to(project.folder).as_posix()


def _best(entry: dict, tags: dict[Tag, int], folder: Path) -> Wheel | None:
    """The wheel that fits best. None if there is none that fits."""
    found = []
    # "archive" is a single file that the project names by itself.
    for wheel in [*entry.get("wheels", []), *([entry["archive"]] if "archive" in entry else [])]:
        place = wheel.get("url") or wheel["path"]
        name = wheel.get("name") or urllib.parse.unquote(place.replace("\\", "/").split("/")[-1])
        try:
            ranks = [tags[tag] for tag in parse_wheel_filename(name)[3] if tag in tags]
        except InvalidWheelFilename:  # Source code, such as "a-1.0.tar.gz".
            continue
        if not ranks:
            continue
        if "://" not in place:
            place = str((folder / place).resolve())
            if not Path(place).is_file():
                raise Problem(
                    f"{name} isn't there.\n"
                    f"  Why:  pyproject.toml says that it is here: {place}\n"
                    "  Next: put it there again, or change pyproject.toml, and run `uv lock`."
                )
        sha256 = wheel.get("hashes", {}).get("sha256", "")
        found.append((min(ranks), name, place, sha256, wheel.get("size", 0)))
    if not found:
        return None
    _, name, place, sha256, size = min(found)
    return Wheel(entry["name"], entry["version"], name, place, sha256, size)


# Some tools ask for more only while they work, so it stands in no list.
ALSO_NEEDS = {"hatchling": {"editables"}, "setuptools": {"wheel"}}
COMPILES = {"cffi", "cython", "maturin", "meson-python", "mypy", "nanobind", "numpy", "pybind11",
            "scikit-build", "scikit-build-core", "setuptools-rust"}  # fmt: skip
ASKS_GIT = {"dunamai", "hatch-vcs", "poetry-dynamic-versioning", "setuptools-scm", "uv-dynamic-versioning",
            "versioneer", "versioningit"}  # fmt: skip


def building_tools(
    project: Project, own: Iterable[str], uv: str, target: Target, store: Path
) -> list[Wheel]:
    """What is needed to install the project's own packages, and isn't in uv's list.

    uv can do the work of `uv_build` by itself, if the version fits.
    """
    wanted = {name: _tools_of(project, name) for name in own}
    version = run_uv(uv, ["--version"], project.folder).split()[1]
    lists = set()
    for tools in wanted.values():
        needed = {
            str(tool)
            for tool in tools
            if canonicalize_name(tool.name) != "uv-build" or version not in tool.specifier
        }
        for tool in tools:
            needed |= ALSO_NEEDS.get(canonicalize_name(tool.name), set())
        if needed:
            lists.add(tuple(sorted(needed)))
    # One list for each package, because two of them may want different versions of a tool.
    found = {}
    for each in sorted(lists):
        for wheel in _sort(_compile(each, project, uv, target, store), project, target).wheels:
            found[wheel.file] = wheel
    return [found[name] for name in sorted(found)]


def _tools_of(project: Project, name: str) -> list[Requirement]:
    where = "pyproject.toml" if name == "." else f"{name}/pyproject.toml"
    file = project.folder / name / "pyproject.toml"
    try:
        about = tomllib.loads(file.read_text("utf-8-sig")) if file.is_file() else {}
        # Without this part, Python's rule is to use setuptools.
        listed = about.get("build-system", {}).get("requires", ["setuptools>=40.8"])
        tools = [Requirement(each) for each in listed]
    except (InvalidRequirement, tomllib.TOMLDecodeError) as error:
        raise Problem(f"{where} has a mistake in it: {error}") from error
    names = {str(canonicalize_name(tool.name)) for tool in tools}
    if found := sorted(names & COMPILES):
        raise Problem(
            f"{where} uses {', '.join(found)}. So this package needs a compiler.\n"
            "  Why:  a compiler makes programs from source code. The other PC has none.\n"
            "  Next: build the package once, with `uv build --wheel`. Name the file in\n"
            "        [tool.uv.sources] in pyproject.toml, and run `uv lock`."
        )
    if found := sorted(names & ASKS_GIT) if "version" in about.get("project", {}).get("dynamic", []) else []:
        raise Problem(
            f"{where} uses {', '.join(found)}, which asks Git for the version.\n"
            "  Why:  the history of Git stays home, so the other PC can't ask.\n"
            '  Next: write `version = "1.0"` into pyproject.toml, and run `uv lock`.'
        )
    return tools


def _compile(tools: tuple[str, ...], project: Project, uv: str, target: Target, store: Path) -> dict:
    """The exact versions of the tools. The last answer is kept, for a day without internet."""
    windows = target.system == "windows"
    named = [target.python, *tools] if windows else [target.system, target.python, *tools]
    key = hashlib.sha256("\n".join(named).encode()).hexdigest()[:16]
    platform = "x86_64-pc-windows-msvc" if windows else f"x86_64-manylinux_{GLIBC[0]}_{GLIBC[1]}"
    kept = store / f"tools-{key}.toml"
    with tempfile.TemporaryDirectory(prefix="bindle_") as place:
        wanted = Path(place) / "tools.in"
        wanted.write_text("\n".join(tools) + "\n", encoding="utf-8")
        try:
            text = run_uv(
                uv,
                ["pip", "compile", "--quiet", "--no-header", "--format", "pylock.toml",
                 "--python-platform", platform, "--python-version", target.python,
                 "--only-binary", ":all:", str(wanted)],
                project.folder,
            )  # fmt: skip
        except Problem as problem:
            if kept.is_file():
                return tomllib.loads(kept.read_text(encoding="utf-8"))
            raise Problem(
                f"These tools could not be found: {', '.join(tools)}\n"
                "  Why:  they install the project's own packages. There may be no internet now.\n"
                f"  Next: check it, and try again.\n\n{problem}"
            ) from problem
    store.mkdir(parents=True, exist_ok=True)
    kept.write_text(text, encoding="utf-8")
    return tomllib.loads(text)


def fetch(wheels: Iterable[Wheel], store: Path, progress: Progress = nothing) -> dict[str, Path]:
    """Get every wheel onto this PC. Return where each one is.

    store: a folder on this PC that keeps what was downloaded, for the next time.
    """
    store.mkdir(parents=True, exist_ok=True)

    def one(wheel: Wheel) -> tuple[str, Path]:
        kept = store / wheel.file if "://" in wheel.place else Path(wheel.place)
        if kept.is_file() and _is_whole(wheel, kept):
            progress(wheel.size)
        elif "://" in wheel.place:
            _download(wheel, kept, progress)
        else:
            raise _broken(wheel)
        return wheel.file, kept

    with ThreadPoolExecutor(6) as workers:
        return dict(workers.map(one, wheels))


def _is_whole(wheel: Wheel, file: Path) -> bool:
    if wheel.size and file.stat().st_size != wheel.size:
        return False
    return not wheel.sha256 or fingerprint(file) == wheel.sha256


def _broken(wheel: Wheel) -> Problem:
    return Problem(
        f"{wheel.file} came out broken.\n"
        "  Why:  the download was cut off, or the file was changed.\n"
        "  Next: try again. If it happens again, run `uv lock`, or check the internet."
    )


def _download(wheel: Wheel, target: Path, progress: Progress = nothing) -> None:
    half = target.with_name(target.name + ".part")
    try:
        with urllib.request.urlopen(wheel.place, timeout=60) as answer:
            try:
                with half.open("wb") as write:
                    shutil.copyfileobj(_Counted(answer, progress), write, PIECE)
            except _Net as error:
                raise error.args[0] from error
            except OSError as error:
                half.unlink(missing_ok=True)
                raise explain(error, target, "This PC") from error
        if not _is_whole(wheel, half):
            half.unlink()
            raise _broken(wheel)
    except (OSError, http.client.HTTPException) as error:
        half.unlink(missing_ok=True)
        code = getattr(error, "code", None)
        why, then = "there may be no internet right now, or a firewall is in the way.", "check it"
        if code in (401, 403):
            why, then = "the place asks for a password, and Bindle has none.", "get the file by hand"
        elif code in (404, 410):
            why, then = "the file isn't there any more.", "run `uv lock --upgrade`"
        raise Problem(
            f"{wheel.file} could not be downloaded.\n"
            f"  Why:  {why}\n"
            f"  Next: {then}, and pack again. What is there already is kept. ({error})"
        ) from error
    half.replace(target)


class _Net(Exception):
    """A problem of the internet, while a file on this PC is written."""


class _Counted:
    """Reads an answer from the internet, and says how far it is."""

    def __init__(self, answer, progress: Progress) -> None:
        self.answer, self.progress = answer, progress

    def read(self, count: int) -> bytes:
        try:
            piece = self.answer.read(count)
        except (OSError, http.client.HTTPException) as error:
            raise _Net(error) from error
        self.progress(len(piece))
        return piece
