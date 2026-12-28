"""Read a project: which Python, which packages, and which files must come along."""

import os
import re
import subprocess
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from packaging.specifiers import InvalidSpecifier, SpecifierSet

from bindle import Problem

SETTINGS = "bindle.toml"
# These are never packed. They often hold passwords and keys. Add new kinds here.
SECRET = re.compile(
    r"""(^|/)(
        \.env(\..+)? | \.envrc
        | .*\.(pem|key|pfx|p12|ppk|kdbx|jks|keystore)
        | id_(rsa|dsa|ecdsa|ed25519)(_sk)?
        | (keys?|secrets?|credentials?|passwords?|tokens?)\.(toml|json|ya?ml|ini|txt|cfg)
        | client_secret.*\.json | service[_-]account.*\.json
        | [._]netrc | \.pypirc | \.npmrc | \.git-credentials | \.htpasswd
        | \.(aws|ssh|gnupg)/.*
    )$""",
    re.IGNORECASE | re.VERBOSE,
)
# The last two are what the opener makes. A project that was opened can be packed again.
SKIP = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache", ".bindle"}
MARK = ".opened_by_bindle"
LOCK_FORMAT = 1  # The `version` at the top of uv.lock.
OLDEST, NEWEST = 9, 15  # Python 3.9 to 3.15. The opener can't run with an older one.


@dataclass(frozen=True)
class Project:
    """What `bindle.toml` in the project says, or good guesses if there is none."""

    folder: Path
    name: str
    python: str  # Such as "3.12", or "3.12.10" if the project wants exactly that.
    groups: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()  # Optional dependencies, such as "cuda".
    extras: tuple[str, ...] = ()  # Files and folders that Git ignores, such as models.
    start: str = ""  # What to run after opening.
    needs: dict = field(default_factory=dict)  # What the other PC must have.
    not_chosen: tuple[str, ...] = ()  # Groups and optional parts that stay home.
    system: str = "windows"  # What the other PC runs. Or "ubuntu".
    libraries: tuple[str, ...] = ()  # Parts of Ubuntu that the program needs, such as "libmagic1".
    notes: tuple[str, ...] = ()  # What the person should know before packing.


@dataclass(frozen=True)
class Files:
    names: list[str]
    secret: list[str]  # Left out, because they may hold passwords.
    skipped: list[str]  # Left out for another reason, which stands behind the name.


LISTS = ("groups", "optional", "extras")
TEXTS = ("name", "python", "start")
NEEDS = {"nvidia_driver", "nvidia_why"}
UBUNTU = {"groups", "optional", "extras", "python", "start", "needs", "libraries"}
START_FILE = {"windows": "Start {}.cmd", "ubuntu": "Start {}.sh"}
ONLY_WINDOWS = re.compile(r"\\|\.(cmd|bat|exe|ps1)\b|^(cmd|powershell|pwsh)\b", re.IGNORECASE)
DEVICES = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)


def read(folder: Path, system: str = "windows") -> Project:
    folder = folder.resolve()
    _check_uv_project(folder)
    pyproject = _toml(folder / "pyproject.toml")
    about = pyproject.get("project", {})
    settings = _toml(folder / SETTINGS) if (folder / SETTINGS).is_file() else {}
    ubuntu = settings.pop("ubuntu", {})
    _check_settings(settings)
    _check_ubuntu(ubuntu)
    notes = []
    if system == "ubuntu":
        settings, notes = _for_ubuntu(settings, ubuntu)
    name = str(settings.get("name") or about.get("name") or folder.name)
    if not re.fullmatch(r"\w[\w .\-]{0,49}", name) or name[-1] in ". " or DEVICES.fullmatch(name):
        raise Problem(f'"{name}" can\'t be a folder name. Set another `name` in {SETTINGS}.')
    for extra in settings.get("extras", []):
        inside(folder, extra)
        if not (folder / extra).exists():
            raise Problem(
                f"{extra} isn't there.\n"
                f"  Why:  {SETTINGS} says that it must come along.\n"
                "  Next: put it there, or take it out of the list."
            )
    groups, optional = settings.get("groups", []), settings.get("optional", [])
    not_chosen = [f"group {g}" for g in pyproject.get("dependency-groups", {}) if g not in groups]
    not_chosen += [
        f"optional {o}" for o in about.get("optional-dependencies", {}) if o not in optional
    ]
    return Project(
        folder=folder,
        name=name,
        python=_which_python(folder, settings.get("python", "")),
        groups=tuple(groups),
        optional=tuple(optional),
        extras=tuple(settings.get("extras", ())),
        start=settings.get("start", ""),
        needs=dict(settings.get("needs", {})),
        not_chosen=tuple(not_chosen),
        system=system,
        libraries=tuple(settings.get("libraries", ())),
        notes=tuple(notes),
    )


def _for_ubuntu(settings: dict, ubuntu: dict) -> tuple[dict, list[str]]:
    """What stands under [ubuntu] wins there. All the rest is the same for both systems."""
    both, notes = {**settings, **ubuntu}, []
    if "start" not in ubuntu and ONLY_WINDOWS.search(settings.get("start", "")):
        both["start"] = ""
        notes.append(
            f'`start` in {SETTINGS} is "{settings["start"]}". That only works on Windows, so the Start file\n'
            "will open a window for commands. For something better, add this to the end of the file:\n"
            "  [ubuntu]\n"
            '  start = "python -m my_app"'
        )
    if "needs" not in ubuntu and "nvidia_driver" in settings.get("needs", {}):
        # Drivers for Linux have other numbers. Only the first part is the same.
        number = str(settings["needs"]["nvidia_driver"]).split(".")[0]
        both["needs"] = {**settings["needs"], "nvidia_driver": number}
    return both, notes


def _check_uv_project(folder: Path) -> None:
    """Bindle packs only uv projects. It says how to make one, and never does it by itself."""
    if not folder.is_dir():
        raise Problem(f"{folder} isn't there. Check how it is written.")
    if not (folder / "pyproject.toml").is_file():
        if (folder / "requirements.txt").is_file():
            raise Problem(
                f"{folder.name} has a requirements.txt, but no pyproject.toml and no uv.lock.\n"
                "  Why:  a requirements.txt often leaves the exact versions open. Bindle needs\n"
                "        uv.lock, the list with the exact version of every package.\n"
                "  Next: open a window in that folder, with internet, and run these commands:\n\n"
                "    uv init --bare\n"
                "    uv add -r requirements.txt\n\n"
                "  They make both files. Try the program once with `uv run`. Then pack it."
            )
        raise Problem(
            f"{folder} has no pyproject.toml.\n"
            "  Why:  Bindle packs Python projects that uv takes care of.\n"
            "  Next: check the folder. For a project without uv, run `uv init --bare` in it, and\n"
            "        `uv add` with the names of its packages."
        )
    if (folder / "uv.lock").is_file():
        _check_lock(folder / "uv.lock")
        return
    for above in folder.parents:
        if (above / "uv.lock").is_file() and (above / "pyproject.toml").is_file():
            if "workspace" in _toml(above / "pyproject.toml").get("tool", {}).get("uv", {}):
                raise Problem(
                    f"{folder.name} is a part of {above}.\n"
                    "  Why:  the list of the exact packages is there, for all parts together.\n"
                    f"  Next: pack the whole project: {above}"
                )
    raise Problem(
        f"{folder.name} has no uv.lock.\n"
        "  Why:  uv.lock is the list with the exact version of every package. Without it, the\n"
        "        other PC could get other versions than yours.\n"
        "  Next: open a window in that folder, with internet, and run this command:\n\n"
        "    uv lock\n\n"
        "  It makes the file. Put it into Git, and then pack the project."
    )


def _check_lock(file: Path) -> None:
    """uv raises `version` if older programs can't read the file any more. `revision` is harmless."""
    number = _toml(file).get("version")
    if number != LOCK_FORMAT:
        raise Problem(
            f"uv.lock has the format {number!r}, and I only know {LOCK_FORMAT}.\n"
            "  Why:  another version of uv made it. If I guessed, a package could be missing.\n"
            "  Next: get a newer Bindle. If there is none, docs/UPDATES.md in Bindle shows how to\n"
            "        teach it the new format. The project itself is fine."
        )


def _check_ubuntu(ubuntu: object) -> None:
    if not isinstance(ubuntu, dict):
        raise Problem(f"In {SETTINGS}, [ubuntu] must be a part of its own.")
    _check_settings(ubuntu, UBUNTU, f"[ubuntu] in {SETTINGS}")
    for name in ubuntu.get("libraries", []):
        if not re.fullmatch(r"[a-z0-9][a-z0-9+.\-]+", name):
            raise Problem(
                f'"{name}" can\'t be one of the `libraries` in {SETTINGS}.\n'
                '  Next: write the name that Ubuntu uses, such as "libmagic1".'
            )


def _check_settings(settings: dict, known: Iterable[str] = (), where: str = SETTINGS) -> None:
    known = known or {*LISTS, *TEXTS, "needs", "ubuntu"}
    if unknown := set(settings) - set(known):
        raise Problem(
            f"{where} has words that I don't know: {', '.join(sorted(unknown))}.\n"
            f"  Next: check how they are written. I know: {', '.join(sorted(known))}."
        )
    for name in (*LISTS, "libraries"):
        value = settings.get(name, [])
        if not isinstance(value, list) or not all(isinstance(each, str) for each in value):
            raise Problem(f'In {SETTINGS}, "{name}" must be a list, such as ["one", "two"].')
    for name in TEXTS:
        if not isinstance(settings.get(name, ""), str):
            raise Problem(f'In {SETTINGS}, "{name}" must be a text, with " around it.')
    needs = settings.get("needs", {})
    if not isinstance(needs, dict):
        raise Problem(f"In {SETTINGS}, [needs] must be a part of its own.")
    if unknown := set(needs) - NEEDS:
        raise Problem(
            f"[needs] in {SETTINGS} has words that I don't know: {', '.join(sorted(unknown))}.\n"
            f"  Next: check how they are written. I know: {', '.join(sorted(NEEDS))}."
        )


def _toml(file: Path) -> dict:
    try:
        return tomllib.loads(file.read_text(encoding="utf-8-sig"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise Problem(f"{file.name} has a mistake in it: {error}") from error


def _which_python(folder: Path, wanted: str) -> str:
    """The settings win. Then the pinned version, then the one in use, then the lowest one."""
    about = _toml(folder / "pyproject.toml").get("project", {})
    text = str(_toml(folder / "uv.lock").get("requires-python") or about.get("requires-python", ""))
    try:
        fits = SpecifierSet(text)
    except InvalidSpecifier as error:
        raise Problem(f"uv.lock has a mistake in it: {error}") from error
    pin = folder / ".python-version"
    source = SETTINGS
    if not wanted and pin.is_file():
        lines = pin.read_text(encoding="utf-8-sig").splitlines()
        lines = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
        wanted, source = (lines or [""])[0], pin.name
    if wanted:
        if re.search(r"pypy|graalpy|pyodide", wanted, re.I) or re.search(r"\dt\b|freethreaded", wanted):
            raise Problem(
                f"{source} asks for {wanted}.\n"
                "  Why:  Bindle can only carry the usual Python, which is named CPython.\n"
                f'  Next: set `python = "3.12"` in {SETTINGS}, if the project works with that.'
            )
        found = re.fullmatch(r"(?:cpython-|python)?(3\.\d+(?:\.\d+)?)(?:-.*)?", wanted)
        if not found:
            raise Problem(f'"{wanted}" in {source} isn\'t a version, such as "3.12".')
        version = found[1]
        if int(version.split(".")[1]) < OLDEST:
            raise Problem(f"Python {version} is too old. Bindle can carry Python 3.{OLDEST} and newer.")
        if not _fits(version, fits):
            raise Problem(
                f"Python {version} in {source} doesn't fit the project.\n"
                f"  Why:  pyproject.toml says that it needs Python {text}.\n"
                f"  Next: change one of them, and run `uv lock`."
            )
        return version
    settings = folder / ".venv" / "pyvenv.cfg"
    used = settings.read_text(encoding="utf-8", errors="replace") if settings.is_file() else ""
    in_use = re.search(r"^version(?:_info)?\s*=\s*3\.(\d+)", used, re.MULTILINE)
    choices = [int(in_use[1])] if in_use else []
    for minor in [*choices, *range(OLDEST, NEWEST + 1)]:
        if text and minor >= OLDEST and _fits(f"3.{minor}", fits):
            return f"3.{minor}"
    raise Problem(
        f"Which Python? Bindle can carry Python 3.{OLDEST} and newer"
        + (f", but the project needs {text}.\n" if text else ".\n")
        + f'  Next: add `python = "3.12"` to {SETTINGS} in the project.'
    )


def _fits(version: str, wanted: SpecifierSet) -> bool:
    """ "3.12" fits if any of 3.12.0, 3.12.1, and so on does."""
    if version.count(".") == 2:
        return wanted.contains(version)
    return any(wanted.contains(f"{version}.{patch}") for patch in range(40))


def inside(folder: Path, name: str) -> Path:
    """A path inside of the folder. Refuses "../" and "C:\\", which would lead outside."""
    path = (folder / name).resolve()
    if not path.is_relative_to(folder.resolve()) or path == folder.resolve():
        raise Problem(f"{name} isn't inside of {folder}.")
    return path


def files(project: Project) -> Files:
    """The project's own files, and what was left out.

    With Git, it takes what Git knows, and new files that Git doesn't ignore. The extras
    come on top.
    """
    folder = project.folder
    skipped = []
    listed = _run_git(folder)
    if listed is None:
        listed = _below(folder, folder)
    elif listed == []:
        raise Problem(
            f"Git ignores all of {folder.name}.\n"
            "  Why:  the folder is inside of another Git project, which doesn't want it.\n"
            "  Next: run `git init` in it, so that it is a Git project of its own."
        )
    for name in listed:
        if (folder / name).is_dir():
            skipped.append(f"{name.rstrip('/')} (a Git project of its own)")
    found = {name for name in listed if (folder / name).is_file()}
    for extra in project.extras:
        path = inside(folder, extra)
        found |= {path.relative_to(folder).as_posix()} if path.is_file() else {*_below(folder, path)}
    # uv needs the first two, even if somebody told Git to ignore them.
    found |= {n for n in ("pyproject.toml", "uv.lock", ".python-version") if (folder / n).is_file()}
    opened = (folder / MARK).is_file()
    start = START_FILE[project.system].format(project.name).lower()
    made = {name.format(project.name).lower() for name in START_FILE.values()}
    kept = set()
    for name in found:
        if not (folder / name).resolve().is_relative_to(folder):
            skipped.append(f"{name} (a link that leads out of the project)")
        elif name == MARK or name.startswith(".bindle/") or (opened and name.lower() in made):
            continue
        elif name.lower() == start:
            raise Problem(
                f"The project has a file with the name {name}.\n"
                "  Why:  Bindle makes a file with that name on the other PC.\n"
                f"  Next: rename it, or set another `name` in {SETTINGS}."
            )
        else:
            kept.add(name)
    secret = {name for name in kept if SECRET.search(name)}
    return Files(sorted(kept - secret), sorted(secret), sorted(skipped))


def _below(folder: Path, start: Path) -> list[str]:
    """All files below `start`, without following links."""
    found = []
    for where, folders, names in os.walk(start):
        folders[:] = [
            each for each in folders if each not in SKIP and not _is_link(Path(where) / each)
        ]
        found += [(Path(where) / each).relative_to(folder).as_posix() for each in names]
    return found


def _is_link(path: Path) -> bool:
    """A link, or a junction, which is how Windows links folders."""
    try:
        return path.is_symlink() or bool(os.lstat(path).st_reparse_tag == 0xA0000003)
    except (OSError, AttributeError):  # Only Windows has that tag.
        return path.is_symlink()


def _run_git(folder: Path) -> list[str] | None:
    """What Git lists, or None if this isn't a Git project."""
    if not any((above / ".git").exists() for above in (folder, *folder.parents)):
        return None
    # Without the first setting, Git leaves out very long paths, and only whispers about it.
    command = ["git", "-c", "core.longpaths=true", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]  # fmt: skip
    try:
        english = {**os.environ, "LC_ALL": "C"}  # So that its warnings can be read below.
        done = subprocess.run(command, cwd=folder, env=english, capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError) as error:
        why = getattr(error, "stderr", b"") or str(error).encode()
        raise Problem(
            "Git can't say which files belong to the project.\n"
            "  Why:  without Git, private files could be packed by mistake. So I stop here.\n"
            f"  Next: run `git status` in {folder}, and do what it says.\n\n"
            + why.decode("utf-8", "replace").strip()
        ) from error
    said = done.stderr.decode("utf-8", "replace")
    if "could not open" in said:
        raise Problem(
            "Git can't read a part of the project, so some files would be missing.\n"
            f"  Next: check if you may open this folder. Git says:\n\n{said.strip()}"
        )
    return sorted({name for name in done.stdout.decode("utf-8").split("\0") if name})


# These would change what uv answers.
CONFUSING = ("VIRTUAL_ENV", "UV_FROZEN", "UV_LOCKED", "UV_NO_SYNC", "UV_PROJECT", "UV_PYTHON",
             "UV_PROJECT_ENVIRONMENT", "UV_WORKING_DIR", "UV_NO_DEV", "UV_PREVIEW")  # fmt: skip


def run_uv(uv: str, arguments: Sequence[str], folder: Path) -> str:
    settings = {name: value for name, value in os.environ.items() if name not in CONFUSING}
    # A project can name a place for uv's cache inside of itself. Bindle writes nothing there.
    home = os.environ.get("LOCALAPPDATA")
    if home and "UV_CACHE_DIR" not in settings:
        settings["UV_CACHE_DIR"] = str(Path(home) / "uv" / "cache")
    done = subprocess.run(
        [uv, *arguments], cwd=folder, env=settings, capture_output=True, encoding="utf-8",
        errors="replace",
    )  # fmt: skip
    if done.returncode:
        raise Problem(f"uv couldn't do this: uv {' '.join(arguments)}\n{done.stderr.strip()}")
    return done.stdout
