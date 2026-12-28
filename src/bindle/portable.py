"""What works on Windows, but not on Ubuntu: big and small letters, slashes, and line ends.

Bindle never changes the project. It only says what it found, and where.
"""

import os
import re
from pathlib import Path

from bindle import Problem
from bindle.files import PART, long
from bindle.project import SETTINGS, Project

SCRIPTS = (".sh", ".bash")
READ = (".py", ".toml", ".json", ".yaml", ".yml", ".cfg", ".ini", *SCRIPTS)  # Where names of files stand.
LARGEST = 500_000  # A larger text is data, not written by a person.
LONGEST_NAME = 255  # Bytes, on Ubuntu.
TEXT = re.compile(r"""(["'])([^"'\n]{3,200}?)\1""")


def differences(project: Project, names: list[str]) -> list[str]:
    """Notes for the person. A Problem, if the program can't start or can't be copied."""
    _check_long_names(names)
    _check_start(project, names)
    notes = [
        f"Windows takes these for one file, but Ubuntu doesn't: {', '.join(same)}"
        for same in _same_for_windows(names)
    ]
    notes += [
        f"Git writes {name}, but on this PC the name has other big and small letters. Ubuntu gets\n"
        "the name from Git."
        for name in _written_differently(project.folder, names)
    ]
    if bad := [name for name in names if _is_script(project.folder, name) and _has_crlf(project.folder, name)]:
        notes.append(
            f"These scripts have the line ends of Windows. Ubuntu can't run them: {', '.join(bad)}\n"
            "Next: write `*.sh text eol=lf` into a file named .gitattributes. Then save the scripts\n"
            "again with the line end LF. Many editors show it at the bottom right."
        )
    return notes + _wrong_names(project.folder, names)


def _check_long_names(names: list[str]) -> None:
    for name in names:
        for part in name.split("/"):
            half = part[:200] + PART  # What it is called while it is copied.
            if max(len(part.encode()), len(half.encode())) > LONGEST_NAME:
                raise Problem(
                    f"This name is too long for Ubuntu: {part}\n"
                    "  Why:  Ubuntu counts bytes, and not letters. Many letters have two or three.\n"
                    "  Next: give the file a shorter name, and pack again."
                )


def _check_start(project: Project, names: list[str]) -> None:
    """If the program starts with a file of the project, that one must work."""
    found = re.match(r"""\./([^\s"']+)""", project.start)
    if not found:
        return
    if found[1] not in names:
        raise Problem(
            f"{found[1]} isn't one of the files that come along.\n"
            f"  Why:  {SETTINGS} says that the program starts with it. Ubuntu also wants the same big\n"
            "        and small letters.\n"
            f"  Next: check the name in {SETTINGS}, and if Git ignores the file."
        )
    if _is_script(project.folder, found[1]) and _has_crlf(project.folder, found[1]):
        raise Problem(
            f"{found[1]} has the line ends of Windows.\n"
            "  Why:  the program starts with it, and Ubuntu can't run it like this.\n"
            "  Next: save it with the line end LF. Many editors show it at the bottom right. Then\n"
            "        write `*.sh text eol=lf` into .gitattributes, so that it stays this way."
        )


def _same_for_windows(names: list[str]) -> list[list[str]]:
    found: dict[str, list[str]] = {}
    for name in names:
        found.setdefault(name.lower(), []).append(name)
    return [same for same in found.values() if len(same) > 1]


def _written_differently(folder: Path, names: list[str]) -> list[str]:
    """Git remembers the first way that a name was written. The disk may have another one."""
    there: dict[str, set[str]] = {}
    found = []
    for name in names:
        above = ""
        for part in name.split("/"):
            if above not in there:
                try:
                    there[above] = set(os.listdir(long(folder / above)))
                except OSError:
                    there[above] = set()
            others = {each.lower() for each in there[above]}
            if part not in there[above] and part.lower() in others:
                found.append(name)
                break
            above = f"{above}/{part}" if above else part
    return found


def _start_of(folder: Path, name: str, size: int = 4096) -> bytes:
    try:
        with (long(folder) / name).open("rb") as file:
            return file.read(size)
    except OSError:
        return b""


def _is_script(folder: Path, name: str) -> bool:
    if name.endswith(SCRIPTS):
        return True
    # Python doesn't mind the line ends, and is mostly started as `python file.py`.
    return not name.endswith(".py") and _start_of(folder, name, 2) == b"#!"


def _has_crlf(folder: Path, name: str) -> bool:
    return b"\r\n" in _start_of(folder, name)


def _wrong_names(folder: Path, names: list[str]) -> list[str]:
    """Texts in the code that name a file of the project, but not exactly as it is written."""
    ends: dict[str, set[str]] = {}  # "models/a.bin" and "a.bin", in small letters, and as written.
    for name in names:
        parts = name.split("/")
        for last in range(len(parts), 0, -1):  # The folders above are names, too.
            for first in range(last):
                end = "/".join(parts[first:last])
                ends.setdefault(end.lower(), set()).add(end)
    notes = []
    for name in names:
        file = long(folder) / name
        if not name.endswith(READ) or not file.is_file() or file.stat().st_size > LARGEST:
            continue
        lines = file.read_text(encoding="utf-8", errors="replace").splitlines()
        for number, line in enumerate(lines, 1):
            for _, text in TEXT.findall(line):
                if note := _wrong(text, ends):
                    notes.append(f"{name}:{number} {note}")
    return notes


def _wrong(text: str, ends: dict[str, set[str]]) -> str:
    plain = text.replace("\\\\", "/").replace("\\", "/")
    short = plain.removeprefix("./").rstrip("/")
    if "/" not in short and not re.search(r"\w\.\w+$", short):
        return ""  # A single word. It could mean anything.
    real = ends.get(short.lower())
    if not real:
        return ""
    if short not in real:
        return f'says "{text}", but the file is named {sorted(real)[0]}'
    if plain != text:
        return f'says "{text}". Ubuntu needs / and not \\ in a path.'
    return ""
