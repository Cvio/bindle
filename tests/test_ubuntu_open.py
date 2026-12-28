"""The part that runs on the Ubuntu PC, tested without Ubuntu. uv and its tools are stand-ins.

What only a real Ubuntu can show is in `test_ubuntu_way.py`.
"""

import ast
import errno
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

import bindle
from bindle import files

CARRY = Path(bindle.__file__).parent / "carry"
CARRY_UBUNTU = Path(bindle.__file__).parent / "carry_ubuntu"
CODE = CARRY_UBUNTU / "tools" / "open_on_ubuntu.py"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# A copy of its own, because the opener for Ubuntu changes a word in the common part.
base = load("open_bindle", CARRY / "tools" / "open_bindle.py")
opening = load("open_on_ubuntu", CODE)

UBUNTU = {"ID": "ubuntu", "VERSION_ID": "24.04", "PRETTY_NAME": "Ubuntu 24.04"}
GOOD = {"system": "Linux", "machine": "x86_64", "free": 10**12, "glibc": (2, 35), "about": UBUNTU}
ONE = {"project/a.txt": "one", "project/sub/b.txt": "two"}
START = "Start App.sh"


def tar(members: dict[str, str]) -> bytes:
    put = io.BytesIO()
    with tarfile.open(fileobj=put, mode="w:gz") as archive:
        for name, text in members.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(text), 0o755
            archive.addfile(info, io.BytesIO(text.encode()))
    return put.getvalue()


def make(folder: Path, project=ONE, wheels=("a",), python="3.12.1", **more) -> dict:
    """A bindle for Ubuntu, with stand-ins for Python and the packages."""
    texts = {"tools/uv.tar.gz": tar({"uv-x/uv": "uv", "uv-x/uvx": "uvx"}),
             "tools/python.tar.gz": tar({"python/bin/python3": python, "python/lib/os.py": "os"}),
             "requirements.txt": "".join(f"{w}==1\n" for w in wheels).encode(),
             **{f"wheels/{w}-1.whl": w.encode() for w in wheels},
             **{name: text.encode() for name, text in project.items()}}  # fmt: skip
    prints = {}
    for name, text in texts.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(text)
        prints[name] = [len(text), files.fingerprint(folder / name)]
    manifest = {"format": bindle.FORMAT, "system": "ubuntu", "name": "App", "packed": "2026-01-01 10:00:00",
                "size": 6, "room": 20, "own": ["."], "needs": {}, "start": "", "python": python, "longest": 20,
                "files": prints, **more}  # fmt: skip
    (folder / "bindle.json").write_text(json.dumps(manifest))
    return manifest


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Open a bindle. `pc.fail` stops it at one of uv's three steps."""

    def run(uv, words_, folder, settings):
        assert uv.read_text() == "uv" and settings["UV_OFFLINE"] == "1"
        step = "venv" if words_[0] == "venv" else "own" if "--editable" in words_ else "packages"
        venv = folder / ".venv"
        if step == "venv":
            assert not venv.exists() and (folder / ".bindle" / "wheels").is_dir()
            venv.mkdir()
            (venv / "pyvenv.cfg").write_text(Path(words_[-2]).read_text())
        elif step == "packages":
            for wheel in (folder / ".bindle" / "wheels").iterdir():
                (venv / f"{wheel.stem}.py").write_text(wheel.read_text())
        else:
            (venv / "own.pth").write_text(str(folder))
        if step == do.fail:
            raise do.error

    def do(manifest=None, stick=None, release="24.04"):
        stick = stick or do.stick
        monkeypatch.setattr(base, "HERE", stick)
        return opening.open_here(manifest or json.loads((stick / "bindle.json").read_text()), do.target, release)

    monkeypatch.setattr(opening, "run", run)
    do.stick, do.target, do.fail, do.error = tmp_path / "stick", tmp_path / "App", None, KeyboardInterrupt()
    return do


def there(folder: Path) -> dict[str, str]:
    return {
        name: path.read_text(encoding="utf-8")
        for path in folder.rglob("*")
        if path.is_file() and not (name := path.relative_to(folder).as_posix()).startswith((".bindle", ".venv"))
        and name not in (opening.MARK, START)
    }  # fmt: skip


def test_it_uses_only_what_comes_with_python_and_never_the_internet():
    names = set()
    for node in ast.walk(ast.parse(CODE.read_text(encoding="utf-8"), feature_version=(3, 9))):
        if isinstance(node, ast.Import):
            names |= {each.name.split(".")[0] for each in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module.split(".")[0])
    assert names <= {*sys.stdlib_module_names, "open_bindle"}
    assert not names & {"socket", "ssl", "urllib", "http", "ftplib", "smtplib", "asyncio", "xmlrpc"}


def test_everything_arrives(pc):
    make(pc.stick, start="./go.sh")
    opened = pc()
    assert there(pc.target) == {"a.txt": "one", "sub/b.txt": "two"} and not opened.notes
    text = (pc.target / START).read_bytes().decode("utf-8")
    assert text.startswith("#!/bin/sh\n") and text.endswith("\n./go.sh\n") and "\r" not in text
    assert "UV_OFFLINE=1" in text and "LD_LIBRARY_PATH" not in text
    assert (pc.target / ".venv" / "pyvenv.cfg").read_text() == "3.12.1"
    assert (pc.target / ".venv" / "a-1.py").exists() and (pc.target / ".venv" / "own.pth").exists()
    left = {path.name for path in (pc.target / ".bindle").iterdir()}
    assert left == {"python-3.12.1", "uv", "requirements.txt", "files.json", "window.sh", "menu.sh"}


def test_without_a_start_it_opens_a_window_for_commands(pc):
    make(pc.stick)
    assert "window.sh" in pc().file.read_text()


@pytest.mark.parametrize(
    "name", ["project/a.txt", "tools/python.tar.gz", "tools/uv.tar.gz", "wheels/a-1.whl", "requirements.txt"]
)
def test_one_changed_byte_or_a_missing_file_is_noticed(pc, name):
    make(pc.stick)
    good = (pc.stick / name).read_bytes()
    (pc.stick / name).write_bytes(good[:-1] + b"X" if good[-1:] != b"X" else good[:-1] + b"Y")
    with pytest.raises(opening.Problem, match=f"{name} is broken on the drive"):
        pc()
    assert there(pc.target) == {} and not list(pc.target.rglob("*" + base.PART))
    (pc.stick / name).unlink()
    with pytest.raises(opening.Problem, match=f"{name} is missing on the drive"):
        pc()
    (pc.stick / name).write_bytes(good)
    pc()
    assert there(pc.target) == {"a.txt": "one", "sub/b.txt": "two"}


def test_a_project_without_any_packages(pc):
    make(pc.stick, wheels=())
    pc()
    assert (pc.target / ".venv" / "own.pth").exists()


def test_a_folder_that_isnt_from_bindle_is_never_touched(pc):
    make(pc.stick)
    pc.target.mkdir()
    (pc.target / "mine.txt").write_text("mine")
    with pytest.raises(opening.Problem, match="(?s)isn't from Bindle.*Next:.*sh open-me.sh --to"):
        pc()
    assert [path.name for path in pc.target.iterdir()] == ["mine.txt"]


def test_opening_twice_does_nothing_the_second_time(pc, monkeypatch):
    make(pc.stick)
    pc()
    (pc.target / "a.txt").write_text("mine")
    before = {path: path.stat().st_mtime_ns for path in pc.target.rglob("*") if path.is_file()}
    monkeypatch.setattr(opening, "run", lambda *_: pytest.fail("Nothing has to be installed."))
    opened = pc()
    assert opened.already and opened.file == pc.target / START
    assert {path: path.stat().st_mtime_ns for path in pc.target.rglob("*") if path.is_file()} == before


@pytest.mark.parametrize(
    "name", ["a.txt", START, ".bindle/uv", ".bindle/python-3.12.1/lib/os.py", ".venv/a-1.py", ".bindle/menu.sh"]
)
def test_a_deleted_file_comes_back(pc, name):
    make(pc.stick)
    pc()
    good = (pc.target / name).read_bytes()
    (pc.target / name).unlink()
    assert not pc().already and (pc.target / name).read_bytes() == good


NEWER = {"project/a.txt": "new", "project/sub/b.txt": "new", "project/mine.txt": "from the drive",
         "project/c.txt": "same"}  # fmt: skip
OLDER = {**ONE, "project/c.txt": "same", "project/old/gone.txt": "old", "project/old2.txt": "old"}


def test_a_newer_bindle_over_an_older_one_keeps_what_the_person_did(pc, tmp_path):
    make(pc.stick, OLDER)
    pc()
    for name, text in (("sub/b.txt", "I changed it"), ("mine.txt", "I made it"), ("old2.txt", "I changed it")):
        (pc.target / name).write_text(text)
    make(tmp_path / "newer", NEWER, ("b",), "3.13.1", packed="2026-02-02 10:00:00")
    opened = pc(stick=tmp_path / "newer")
    aside = "Newer files, packed 2026-02-02 10.00.00"
    assert there(pc.target) == {
        "a.txt": "new", "c.txt": "same",
        "sub/b.txt": "I changed it", "mine.txt": "I made it", "old2.txt": "I changed it",
        f"{aside}/sub/b.txt": "new", f"{aside}/mine.txt": "from the drive",
    }  # fmt: skip
    notes = "\n".join(opened.notes)
    assert "sub/b.txt" in notes and "mine.txt" in notes and "old2.txt" in notes and aside in notes
    assert {path.name for path in (pc.target / ".venv").iterdir()} == {"pyvenv.cfg", "b-1.py", "own.pth"}
    assert (pc.target / ".venv" / "pyvenv.cfg").read_text() == "3.13.1"
    assert not (pc.target / ".bindle" / "python-3.12.1").exists()


def test_a_changed_start_file_and_changed_packages_stay(pc, tmp_path):
    make(pc.stick)
    pc()
    (pc.target / START).write_text("mine")
    (pc.target / ".venv" / "my_package.py").write_text("mine")
    make(tmp_path / "newer", NEWER, start="x")
    opened = pc(stick=tmp_path / "newer")
    assert (pc.target / START).read_text() == "mine"
    kept = [path for path in pc.target.glob(".venv of *") if (path / "my_package.py").exists()]
    assert len(kept) == 1 and str(kept[0]) in "\n".join(opened.notes)


STOPS = [(step, error, older) for step in ("venv", "packages", "own")
         for error in (KeyboardInterrupt(), OSError(errno.ENOSPC, "full")) for older in (True, False)]  # fmt: skip


# The slow run tries all of them. The quick one has each step, each error, and both beginnings.
@pytest.mark.parametrize(("step", "error", "with_older"), [
    each if number in (2, 5, 7, 8) else pytest.param(*each, marks=pytest.mark.slow)
    for number, each in enumerate(STOPS)
])  # fmt: skip
def test_the_installing_is_stopped(pc, tmp_path, step, error, with_older):
    make(tmp_path / "newer", NEWER, ("b",))
    if with_older:
        make(pc.stick, OLDER)
        pc()
        (pc.target / "sub" / "b.txt").write_text("mine")
    pc.fail, pc.error = step, error
    with pytest.raises(type(error)):
        pc(stick=tmp_path / "newer")
    if with_older and step != "own" and not isinstance(error, KeyboardInterrupt):
        assert (pc.target / ".venv" / "a-1.py").exists() and there(pc.target)["a.txt"] == "one"
    pc.fail = None
    pc(stick=tmp_path / "newer")
    assert there(pc.target)["sub/b.txt"] == ("mine" if with_older else "new")
    assert there(pc.target)["a.txt"] == "new"
    assert {path.name for path in (pc.target / ".venv").iterdir()} == {"pyvenv.cfg", "b-1.py", "own.pth"}
    assert not list(pc.target.glob(".venv of *")) and not (pc.target / ".bindle" / "old-venv").exists()


@pytest.mark.parametrize("then", ["newer", "older"])
@pytest.mark.parametrize(  # The slow run tries every moment.
    "stop_at", [each if each in (6, 20) else pytest.param(each, marks=pytest.mark.slow) for each in range(32)]
)
def test_it_is_killed_at_any_moment(pc, tmp_path, monkeypatch, stop_at, then):
    make(pc.stick, OLDER)
    pc()
    (pc.target / "sub" / "b.txt").write_text("mine")
    make(tmp_path / "newer", NEWER, ("b",), "3.13.1")
    real, count = os.replace, []

    def replace(source, target):
        count.append(target)
        if len(count) == stop_at + 1:
            raise KeyboardInterrupt
        real(source, target)

    with monkeypatch.context() as patch:
        patch.setattr("os.replace", replace)
        try:
            pc(stick=tmp_path / "newer")
        except KeyboardInterrupt:
            assert there(pc.target)["sub/b.txt"] == "mine"
    pc(stick=tmp_path / "newer" if then == "newer" else pc.stick)
    found = there(pc.target)
    assert found["sub/b.txt"] == "mine" and found["a.txt"] == ("new" if then == "newer" else "one")
    assert ("old/gone.txt" in found) == (then == "older") and not list(pc.target.glob(".venv of *"))
    assert (pc.target / ".venv" / ("b-1.py" if then == "newer" else "a-1.py")).exists()


def test_what_must_get_the_run_mark(tmp_path):
    for text, wanted in ((b"#!/bin/sh\n", True), (b"\x7fELF\x02", True), (b"MZ", False), (b"", False), (b"# x", False)):
        (tmp_path / "x").write_bytes(text)
        assert opening.is_program(tmp_path / "x") == wanted


# ---------------------------------------------------------------- The check of the PC


def test_what_can_not_work_is_refused_before_anything_is_written(tmp_path):
    manifest, target = make(tmp_path / "stick"), tmp_path / "pc"
    check = opening.check_pc
    assert check(manifest, target, GOOD) == []
    for wrong, said in (
        ({"system": "Windows"}, "doesn't fit this PC"),
        ({"machine": "aarch64"}, "(?s)aarch64.*Why:.*Next:"),
        ({"free": 3}, "(?s)too full.*Next:"),
        ({"glibc": (2, 34)}, "(?s)too old.*22.04.*Next:"),
    ):
        with pytest.raises(opening.Problem, match=said):
            check(manifest, target, {**GOOD, **wrong})
    with pytest.raises(opening.Problem, match="made for Windows"):
        check({**manifest, "system": "windows"}, target, GOOD)
    assert not target.exists()


def test_another_linux_gets_a_warning_and_may_go_on(tmp_path):
    manifest = make(tmp_path / "stick")
    mint = {**GOOD, "about": {"ID": "linuxmint", "PRETTY_NAME": "Linux Mint 22"}}
    said = "".join(opening.check_pc(manifest, tmp_path / "pc", mint))
    assert "Linux Mint 22" in said and "Is it bad?" in said and "Next:" in said


def test_the_nvidia_driver(tmp_path):
    manifest = make(tmp_path / "stick", needs={"nvidia_driver": "570.26", "nvidia_why": "Training"})

    def said(manifest, driver):
        return "".join(opening.check_pc(manifest, tmp_path / "pc", {**GOOD, "driver": driver}))

    assert said(manifest, "570.26") == said(manifest, "580.1") == ""
    assert "too old: 551.1" in said(manifest, "551.1") and "Additional Drivers" in said(manifest, "551.1")
    assert "No NVIDIA driver" in said(manifest, None) and "Training" in said(manifest, None)
    manifest = make(tmp_path / "stick", nvidia=["nvidia-cublas-cu12 1"])
    assert "No NVIDIA driver" in said(manifest, None) and said(manifest, "1.0") == ""


# ---------------------------------------------------------------- Parts of Ubuntu


DEBS = {"libraries": ["libportaudio2"],
        "library_files": {"22.04": {"libportaudio2": "libraries/22.04/p.deb"},
                          "24.04": {"libportaudio2": "libraries/24.04/p.deb", "libjack": "libraries/24.04/j.deb"}}}  # fmt: skip


def with_debs(folder):
    return make(folder, {**ONE, "libraries/22.04/p.deb": "p22", "libraries/24.04/p.deb": "p24",
                         "libraries/24.04/j.deb": "j24"}, **DEBS)  # fmt: skip


@pytest.fixture
def ubuntu(pc, monkeypatch):
    """dpkg-deb, dpkg-query, and ldd are stand-ins."""
    ubuntu = type("Ubuntu", (), {"installed": set(), "missing": "", "deb_fails": ""})()

    def run(command, **_):
        out, error = "", ""
        if command[0] == "dpkg-query":
            out = "install ok installed" if command[-1] in ubuntu.installed else "unknown ok not-installed"
        elif command[0] == "dpkg-deb":
            error, place = ubuntu.deb_fails, Path(command[3]) / opening.LIBRARY_FOLDERS[0]
            place.mkdir(parents=True, exist_ok=True)
            text = Path(command[2]).read_text()
            (place / f"lib{text}.so.2").write_text(text)
        else:
            out = ubuntu.missing
        return subprocess.CompletedProcess(command, 1 if error else 0, out, error)

    monkeypatch.setattr(opening.subprocess, "run", run)
    return ubuntu


def test_the_parts_for_this_ubuntu_are_unpacked_and_found(pc, ubuntu):
    with_debs(pc.stick)
    opened = pc()
    place = pc.target / ".bindle" / "libraries" / "usr" / "lib" / "x86_64-linux-gnu"
    assert {path.name for path in place.iterdir()} == {"libp24.so.2", "libj24.so.2"} and not opened.notes
    assert 'LD_LIBRARY_PATH="$here/.bindle/libraries/usr/lib/x86_64-linux-gnu' in opened.file.read_text()
    assert not list(pc.target.rglob("*.deb"))


def test_parts_in_a_folder_below_and_the_settings_for_sound_are_found(pc, ubuntu, monkeypatch):
    """libpulse keeps one of its parts in a folder below. ALSA wants its settings, or it crashes."""
    with_debs(pc.stick)
    real = opening.subprocess.run

    def run(command, **more):
        if command[0] == "dpkg-deb":
            for name in ("usr/lib/x86_64-linux-gnu/pulseaudio/libpulsecommon.so", "usr/share/alsa/alsa.conf",
                         "usr/lib/x86_64-linux-gnu/notes/readme.txt"):  # fmt: skip
                (Path(command[3]) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(command[3]) / name).write_text("x")
        return real(command, **more)

    monkeypatch.setattr(opening.subprocess, "run", run)
    text = pc().file.read_text()
    assert ":$here/.bindle/libraries/usr/lib/x86_64-linux-gnu/pulseaudio" in text and "notes" not in text
    assert 'ALSA_CONFIG_DIR="$here/.bindle/libraries/usr/share/alsa"' in text


def test_a_part_that_ubuntu_has_already_is_left_out(pc, ubuntu):
    with_debs(pc.stick)
    ubuntu.installed = {"libjack"}
    text = pc().file.read_text()
    assert [path.name for path in (pc.target / ".bindle" / "libraries").rglob("*.so.*")] == ["libp24.so.2"]
    assert "ALSA" not in text


def test_another_version_of_ubuntu_gets_the_exact_command(pc, ubuntu):
    with_debs(pc.stick)
    notes = "".join(pc(release="25.10").notes)
    assert "sudo apt install libportaudio2" in notes and "Is it bad?" in notes and "22.04, 24.04" in notes


def test_a_part_that_can_not_be_unpacked(pc, ubuntu):
    with_debs(pc.stick)
    ubuntu.deb_fails = "bad archive"
    with pytest.raises(opening.Problem, match="(?s)could not be unpacked.*Next:.*bad archive"):
        pc()
    ubuntu.deb_fails = "write error (No space left on device)"
    with pytest.raises(OSError, match="No space"):
        pc()


def test_missing_parts_are_named_with_the_package_and_the_command(pc, ubuntu):
    make(pc.stick, loads={"no-such-thing": ["libno-such-thing.so.3", "sounddevice"]})
    place = pc.target / ".venv" / "lib" / "python3.12" / "site-packages" / "cv2"

    def ldd_sees(_target):  # The files of the package are there before ldd is asked.
        place.mkdir(parents=True, exist_ok=True)
        (place / "cv2.abi3.so").write_text("x")
        (place / "libown.so.1").write_text("x")

    opening_tell, opening.tell_python = opening.tell_python, ldd_sees
    ubuntu.missing = ("\tlibc.so.6 => /lib/libc.so.6 (0x1)\n\tlibGL.so.1 => not found\n"
                      "\tlibown.so.1 => not found\n")  # fmt: skip
    try:
        notes = "".join(pc().notes)
    finally:
        opening.tell_python = opening_tell
    with_debs(pc.stick)  # The parts that came along are asked, too.
    ubuntu.missing = "\tlibdeep.so.1 => not found\n"
    assert "libdeep.so.1, for the parts of Ubuntu on the drive" in "".join(pc().notes)
    assert "libGL.so.1, for cv2" in notes and "libno-such-thing.so.3, for sounddevice" in notes
    assert "libown" not in notes and "libc.so.6" not in notes
    assert "sudo apt install libgl1\n" in notes and "Is it bad?" in notes
    assert 'libraries = ["libgl1"]' in notes and "I don't know their packages" in notes


def test_a_part_that_bindle_does_not_know_gets_no_made_up_command():
    """With one wrong name, apt installs nothing at all."""
    text = opening.tell_missing({"libmimerapi.so": "pyside6"}, "24.04")
    assert "libmimerapi.so, for pyside6" in text and "packages.ubuntu.com" in text
    assert "sudo" not in text and "libraries =" not in text
    many = opening.tell_missing({f"lib{number}.so.1": "a" for number in range(30)}, "24.04")
    assert "and 10 more" in many
    both = opening.tell_missing({"libcups.so.2": "a", "libasound.so.2": "a"}, "26.04")
    assert "install libasound2t64 libcups2t64\n" in both and '["libasound2", "libcups2"]' in both


@pytest.mark.parametrize(
    ("library", "release", "package"),
    [
        ("libGL.so.1", "22.04", "libgl1"),
        ("libportaudio.so.2", "24.04", "libportaudio2"),
        ("libxcb-cursor.so.0", "24.04", "libxcb-cursor0"),
        ("libusb-1.0.so.0", "24.04", "libusb-1.0-0"),
        ("libdbus-1.so.3", "24.04", "libdbus-1-3"),
        ("libgthread-2.0.so.0", "22.04", "libglib2.0-0"),
        ("libgthread-2.0.so.0", "24.04", "libglib2.0-0t64"),
        ("libasound.so.2", "26.04", "libasound2t64"),
        ("libGLESv2.so.2", "24.04", "libgles2"),
        ("libgdk_pixbuf-2.0.so.0", "24.04", "libgdk-pixbuf-2.0-0"),
        ("libharfbuzz.so.0", "22.04", "libharfbuzz0b"),
        ("libnss3.so", "24.04", "libnss3"),
        ("libno-such-thing.so.3", "24.04", ""),
    ],
)
def test_the_name_of_the_package(library, release, package):
    assert opening.package_of(library, release) == package


def test_python_finds_a_part_that_came_on_the_drive(tmp_path):
    """The little file in the packages, in a real Python."""
    target = tmp_path / "with [strange] name"
    site = target / ".venv" / "lib" / "python3.12" / "site-packages"
    library = target / opening.LIBRARIES / opening.LIBRARY_FOLDERS[0] / "libnosuchthing.so.2"
    for folder in (site, library.parent):
        folder.mkdir(parents=True)
    library.write_text("x")
    opening.tell_python(target)
    code = ("import _bindle_libraries; from ctypes.util import find_library as f; "
            "print(f('nosuchthing')); print(f('neither'))")  # fmt: skip
    done = subprocess.run([sys.executable, "-c", code], cwd=site, capture_output=True, text=True)
    first, second = done.stdout.splitlines()
    assert Path(first).samefile(library) and second == "None", done.stderr


# ---------------------------------------------------------------- The menu


def test_the_menu_is_only_changed_after_a_yes(pc, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))
    monkeypatch.setattr(base, "HERE", pc.stick)
    monkeypatch.setattr(opening, "check_pc", lambda *_: [])
    make(pc.stick)
    answers = []
    monkeypatch.setattr("builtins.input", lambda _="": answers.pop(0))
    entries = lambda: list((tmp_path / "share").rglob("*.desktop"))  # noqa: E731
    for given in (["", ""], ["", "n"]):
        answers[:] = given
        assert opening.main(["--to", str(tmp_path / "pc")]) == 0 and not entries() and not answers
    assert opening.main(["--yes", "--to", str(tmp_path / "pc")]) == 0 and not entries()
    answers[:] = ["", "y"]
    assert opening.main(["--to", str(tmp_path / "pc")]) == 0 and len(entries()) == 1
    said = capsys.readouterr().out
    assert str(entries()[0]) in said and "Password:    not needed" in said
    answers[:] = [""]  # It is there already, so it isn't asked again.
    assert opening.main(["--to", str(tmp_path / "pc")]) == 0 and not answers
    entries()[0].write_text("mine")
    assert opening.main(["--yes", "--menu", "--to", str(tmp_path / "pc")]) == 0
    assert entries()[0].read_text() == "mine" and "you changed it" in capsys.readouterr().out


def test_strange_letters_in_the_menu_entry():
    text = opening.menu_text({"name": "Größe"}, Path('/home/a b/100% "$x`'))
    line = next(line for line in text.splitlines() if line.startswith("Exec="))
    assert line.endswith('100%% \\\\"\\\\$x\\\\`' + f"{os.sep}.bindle{os.sep}menu.sh\"".replace("\\", "\\\\\\\\"))


# ---------------------------------------------------------------- What the person reads


def test_only_programs_get_the_mark_that_they_may_be_run(pc, monkeypatch):
    """Windows has no such mark, so this only looks who gets one."""
    marked = []
    monkeypatch.setattr(Path, "chmod", lambda path, mode, **_: marked.append((path.name, mode & 0o111)))
    make(pc.stick, {"project/go.sh": "#!/bin/sh\n", "project/tool": "\x7fELF", "project/a.txt": "one"})
    pc()
    assert {(name, bits) for name, bits in marked if name != "uv"} == {("go.sh", 0o111), ("tool", 0o111), (START, 0o111)}


def test_what_was_copied_before_a_stop_needs_no_room_again(pc):
    manifest = make(pc.stick)  # The files of the project have three letters each, and the wheel one.
    corner = pc.target / ".bindle" / "new"
    (corner / "sub").mkdir(parents=True)
    (corner / "a.txt").write_text("one")
    (corner / "sub" / "b.txt").write_text("tw")  # Half a file doesn't count.
    assert opening.here_already(manifest, pc.target) == 0  # Not from Bindle.
    (pc.target / opening.MARK).write_text("x")
    assert opening.here_already(manifest, pc.target) == 3


def test_an_older_bindle_over_a_newer_one_says_so(pc, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(base, "HERE", pc.stick)
    monkeypatch.setattr(opening, "check_pc", lambda *_: [])
    for packed, words in (("2026-01-01 10:00:00", ""), ("2026-02-01 10:00:00", "brought up to date"),
                          ("2025-12-31 23:00:00", "NEWER one here, from 2026-02-01")):  # fmt: skip
        make(pc.stick, packed=packed)
        assert opening.main(["--yes", "--to", str(tmp_path / "pc")]) == 0
        said = capsys.readouterr().out
        assert words in said and ("NEWER" in said) == ("NEWER" in words)


def test_the_words_for_a_full_disk_and_a_locked_file(tmp_path, monkeypatch, capsys):
    make(tmp_path / "stick")
    monkeypatch.setattr(base, "HERE", tmp_path / "stick")
    monkeypatch.setattr(opening, "check_pc", lambda *_: [])
    for error, said_ in (
        (OSError(errno.ENOSPC, "x"), "is full"),
        (OSError(errno.EROFS, "x"), "is protected"),
        (PermissionError(13, "x", "a.so"), "a.so"),
        (OSError(errno.EIO, "x"), "Ubuntu says"),
        (KeyboardInterrupt(), "Stopped"),
    ):

        def fail(*_, error=error):
            raise error

        monkeypatch.setattr(opening, "open_here", fail)
        assert opening.main(["--yes", "--to", str(tmp_path / "pc")]) == opening.TOLD
        said = capsys.readouterr().out
        assert said_ in said and ("Next:" in said or "again" in said) and "Windows" not in said


def test_uv_says_that_the_disk_is_full(tmp_path, monkeypatch):
    answer = subprocess.CompletedProcess([], 1, "", "error: failed to write (os error 28)")
    monkeypatch.setattr(opening.subprocess, "run", lambda *_a, **_k: answer)
    with pytest.raises(OSError, match="No space"):
        opening.run(Path("uv"), [], tmp_path, {})
    answer.stderr = "something else"
    with pytest.raises(opening.Problem, match="(?s)didn't work.*something else"):
        opening.run(Path("uv"), [], tmp_path, {})


def test_every_file_for_ubuntu_has_the_line_ends_of_ubuntu():
    for file in CARRY_UBUNTU.rglob("*"):
        if file.is_file() and "__pycache__" not in file.parts:
            assert b"\r" not in file.read_bytes(), file.name


def test_no_message_for_ubuntu_talks_about_windows():
    text = CODE.read_text(encoding="utf-8") + (CARRY_UBUNTU / "open-me.sh").read_text(encoding="utf-8")
    code = re.sub(r"(?m)^\s*#.*$|\"\"\".*?\"\"\"", "", text, flags=re.DOTALL)
    assert "OPEN ME" not in code and "PowerShell" not in code and "the Explorer" not in code
