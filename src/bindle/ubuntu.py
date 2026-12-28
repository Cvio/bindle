"""What is different when the other PC runs Ubuntu.

Python and uv come as the official archives, and stay packed on the drive. A USB drive can't
store links, and it forgets which files are programs. The archives remember both.
"""

import http.client
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path

from bindle import Problem
from bindle.files import Progress, nothing
from bindle.project import run_uv
from bindle.wheels import Wheel, fetch

UV_RELEASES = "https://github.com/astral-sh/uv/releases/download"
UV_FILE = "uv-x86_64-unknown-linux-gnu.tar.gz"
# uv names a copy that refuses Python's own way to download. The original doesn't.
MIRROR = ("https://releases.astral.sh/github/", "https://github.com/astral-sh/")
COMPILED = 9  # The exit code of the try-out if something had to be compiled.


def get_python(uv: str, version: str, store: Path, progress: Progress = nothing) -> Path:
    """The official Python for Linux. uv knows the address, and the sums are next to the file."""
    key = f"cpython-{version}-linux-x86_64-gnu"
    listed = json.loads(
        run_uv(uv, ["python", "list", version, "--only-downloads", "--output-format", "json",
                    "--all-platforms", "--all-arches"], Path.cwd())
    )  # fmt: skip
    address = next((each["url"] for each in listed if each["key"] == key and each.get("url")), None)
    if address is None:
        raise Problem(f"uv has no Python {version} for Ubuntu.\n  Next: run `uv self update`, and try again.")
    address = address.replace(*MIRROR)
    name = urllib.parse.unquote(address.split("/")[-1])
    sums = address.rsplit("/", 1)[0] + "/SHA256SUMS"
    return _official(f"Python {version}", name, address, sums, store, progress)


def get_uv(uv: str, store: Path, progress: Progress = nothing) -> Path:
    """uv for Linux, with the same version as the uv on this PC."""
    version = run_uv(uv, ["--version"], Path.cwd()).split()[1]
    address = f"{UV_RELEASES}/{version}/{UV_FILE}"
    name = UV_FILE.replace("uv-", f"uv-{version}-", 1)
    return _official(f"uv {version}", name, address, address + ".sha256", store, progress)


def _official(what: str, name: str, address: str, sums: str, store: Path, progress: Progress) -> Path:
    """Fetch a file whose fingerprint stands in a list next to it. Both stay on this PC."""
    store = store / "ubuntu"
    store.mkdir(parents=True, exist_ok=True)
    kept, note = store / name, store / f"{name}.sha256"
    if not note.is_file():
        try:
            with urllib.request.urlopen(sums, timeout=60) as answer:
                text = answer.read().decode("utf-8", "replace")
        except (OSError, http.client.HTTPException) as error:
            raise Problem(
                f"{what} for Linux could not be downloaded.\n"
                "  Why:  there may be no internet right now, or this version has no official file.\n"
                f"  Next: check it, run `uv self update`, and pack again. ({error})"
            ) from error
        wanted = urllib.parse.unquote(address.split("/")[-1])
        found = re.search(rf"^([0-9a-f]{{64}}) [ *]{re.escape(wanted)}\s*$", text, re.MULTILINE)
        if not found:
            raise Problem(
                f"I can't find the fingerprint of {wanted}.\n"
                f"  Why:  {sums}\n"
                "        doesn't have it. A login page of a hotel or a company could be in the way.\n"
                "  Next: open that address in a browser, and look. Then pack again."
            )
        note.write_text(found[1], encoding="utf-8")
    wheel = Wheel(what, "", name, address, note.read_text(encoding="utf-8").strip(), 0)
    fetch([wheel], store, progress)
    return kept


def unpacked(file: Path) -> tuple[int, int]:
    """How much an archive holds, and in how many files."""
    try:
        with tarfile.open(file) as archive:
            sizes = [each.size for each in archive]
    except (tarfile.TarError, OSError, EOFError) as error:
        raise Problem(f"{file.name} is broken. Next: delete {file}, and pack again.") from error
    return sum(sizes), len(sizes)


def more_room(python: Path, uv: Path) -> int:
    """The opener unpacks Python twice: once to run by itself, and once for the program."""
    room = 0
    for file, times in ((python, 2), (uv, 1)):
        size, count = unpacked(file)
        room += times * (size + count * 2048)
    return room


# It runs in the WSL that the person named, in a folder that goes away afterwards.
TRY = """set -e
cd "$(dirname "$0")"
here=$PWD
mkdir home uv
tar -xzf python.tar.gz
tar -xzf uv.tar.gz --strip-components 1 -C uv
run() {
  env -i HOME="$here/home" PATH=/usr/bin:/bin LANG=C.UTF-8 UV_OFFLINE=1 UV_NO_CONFIG=1 \\
    UV_CACHE_DIR="$here/cache" uv/uv "$@"
}
find project -name '*.so' | sort > before
run venv --quiet --python python/bin/python3 venv
while IFS= read -r own; do
  run pip install --quiet --python venv --no-index --find-links wheels --no-deps --editable "project/$own"
done < own.txt
find project venv -name '*.so' | sort > after
if ! cmp -s before after; then
  comm -13 before after
  exit 9
fi
"""
# The folder is deleted in every case. The name of it has no spaces.
START_TRY = "d=$(mktemp -d) && tar -xf - -C $d && sh $d/try.sh; c=$?; rm -rf $d; exit $c"


def try_out(
    copied: Callable[[Path], None], own: Iterable[str], python: Path, uv: Path, tools: dict[str, Path], place: str
) -> None:
    """Install the project's own packages in a WSL, with only what will be on the drive."""
    with tempfile.TemporaryDirectory(prefix="bindle_", ignore_cleanup_errors=True) as here:
        folder = Path(here) / "send"
        copied(folder / "project")
        (folder / "project").mkdir(parents=True, exist_ok=True)
        (folder / "wheels").mkdir()
        for name, file in {**{f"wheels/{n}": f for n, f in tools.items()}, "python.tar.gz": python,
                           "uv.tar.gz": uv}.items():  # fmt: skip
            shutil.copyfile(file, folder / name)
        (folder / "own.txt").write_text("".join(f"{name}\n" for name in own), encoding="utf-8", newline="\n")
        (folder / "try.sh").write_text(TRY, encoding="utf-8", newline="\n")
        packed = Path(here) / "send.tar"
        with tarfile.open(packed, "w") as put:
            for each in sorted(folder.iterdir()):
                put.add(each, each.name)
        try:
            with packed.open("rb") as stdin:
                done = subprocess.run(
                    ["wsl.exe", "-d", place, "--cd", "/", "-e", "sh", "-c", START_TRY],
                    stdin=stdin, capture_output=True, env={**os.environ, "WSL_UTF8": "1"},
                )  # fmt: skip
        except OSError as error:
            raise Problem(
                "I can't find WSL, the part of Windows that runs Ubuntu.\n"
                "  Next: leave out --try-in. The bindle is then packed, but not tried out."
            ) from error
    said = (done.stdout + done.stderr).decode("utf-8", "replace").strip()
    if done.returncode == COMPILED:
        raise Problem(
            f"The project must be compiled: {said}\n"
            "  Why:  this Ubuntu has a compiler, a program that makes programs. The other PC may have none.\n"
            "  Next: build the package once on Ubuntu, with `uv build --wheel`. Name the file in\n"
            "        [tool.uv.sources] in pyproject.toml, and run `uv lock`."
        )
    if done.returncode:
        raise Problem(
            "The try-out failed, so this bindle would not work on the other PC.\n"
            f"  Why:  a package of the project can't be installed in {place} without internet.\n"
            f"  Next: check that name with `wsl -l`. If it is right, show this to a developer:\n\n{said}"
        )


