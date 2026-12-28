"""Copy files with a fingerprint, so that a broken copy is noticed. No other packages."""

import errno
import hashlib
import os
import shutil
from collections.abc import Callable
from pathlib import Path

from bindle import Problem

PIECE = 4 * 1024 * 1024
PART = ".bindle-part"  # A file that isn't complete yet.
Progress = Callable[[int], None]  # Called with the number of bytes that were just done.


def nothing(_: int) -> None:
    pass


def long(path: Path) -> Path:
    """The same path in a form that Windows accepts with more than 260 letters."""
    text = os.path.abspath(path)
    if os.name != "nt" or text.startswith("\\\\?\\"):
        return Path(path)
    return Path("\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text)


def fingerprint(file: Path, progress: Progress = nothing) -> str:
    """The SHA-256 of a file: a short text that changes if anything in the file changes."""
    found = hashlib.sha256()
    with file.open("rb") as source:
        while piece := source.read(PIECE):
            found.update(piece)
            progress(len(piece))
    return found.hexdigest()


def copy(source: Path, target: Path, progress: Progress = nothing) -> str:
    """Copy one file, and return its fingerprint. A half copy never has the final name."""
    target.parent.mkdir(parents=True, exist_ok=True)
    half = target.with_name(target.name[:200] + PART)  # Windows allows 255 letters in a name.
    found = hashlib.sha256()
    try:
        with source.open("rb") as read, half.open("wb") as write:
            while piece := read.read(PIECE):
                found.update(piece)
                write.write(piece)
                progress(len(piece))
        shutil.copystat(source, half)
        os.replace(half, target)
    except BaseException:
        try:
            half.unlink(missing_ok=True)
        except OSError:
            pass  # The drive may be gone. The first problem is the one to talk about.
        raise
    return found.hexdigest()


def files_in(folder: Path) -> list[Path]:
    """All files in a folder and below, always in the same order."""
    return sorted(path for path in folder.rglob("*") if path.is_file())


def words(size: float) -> str:
    """12345678 becomes "12 MB"."""
    for unit, amount in (("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if size >= amount:
            number = size / amount
            return f"{number:.1f} {unit}" if number < 10 and unit == "GB" else f"{number:.0f} {unit}"
    return f"{size:.0f} bytes"


def explain(error: OSError, place: Path, what: str) -> Problem:
    """Say in plain words why a file could not be written or read.

    what: how to name the place, such as "The drive".
    """
    code = getattr(error, "winerror", None)
    if error.errno == errno.ENOSPC or code in (39, 112):
        why, then = "is full.", "make room, or take a larger one"
    elif error.errno == errno.EROFS or code == 19:
        why = "doesn't allow writing.\n  Why:  it is protected. Some sticks and cards have a small switch"
        why += " for that."
        then = "move the switch, or take another drive"
    elif not Path(Path(place).resolve().anchor).exists() or not _near(place) or code in (21, 55, 433, 1167):
        why = "is gone.\n  Why:  it was pulled out, or it has a loose contact."
        then = "plug it in"
    elif isinstance(error, PermissionError):
        why = f"doesn't allow it: {error.filename}\n"
        why += "  Why:  the file is open in another program, or the folder is protected."
        then = "close the other program, or take another folder"
    else:
        why, then = f"has a problem: {error}", "check it, or take another drive"
    return Problem(
        f"{what} {why}\n  Next: {then}, and start again. Nothing is lost, and it goes on from there."
    )


def _near(place: Path) -> bool:
    return Path(place).exists() or Path(place).parent.exists()
