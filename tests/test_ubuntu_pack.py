"""Packing for Ubuntu on Windows, without internet and without WSL."""

import hashlib
import io
import json
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest
from helpers import project, wheel

import bindle.pack as packing
import bindle.ubuntu as ubuntu
from bindle import MANIFEST, Problem
from bindle import __main__ as commands
from bindle.files import fingerprint
from bindle.project import files, read
from bindle.ubuntu_libraries import Libraries
from bindle.wheels import Packages, Wheel

CARRY = Path(packing.__file__).parent


def archive(file: Path, members: dict[str, str]) -> Path:
    file.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(file, "w:gz") as put:
        for name, text in members.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(text), 0o755
            put.addfile(info, io.BytesIO(text.encode()))
    return file


@pytest.fixture
def make(tmp_path, monkeypatch):
    """Pack a small project for both systems. Python and uv are stand-ins."""
    monkeypatch.setattr(packing, "STORE", tmp_path / "store")
    python = archive(tmp_path / "python.tar.gz", {"python/bin/python3.12": "x" * 1000})
    uv = archive(tmp_path / "uv.tar.gz", {"uv-x/uv": "uv"})
    monkeypatch.setattr(ubuntu, "get_python", lambda *_: python)
    monkeypatch.setattr(ubuntu, "get_uv", lambda *_: uv)
    windows, uv_exe = tmp_path / "python", tmp_path / "uv.exe"
    windows.mkdir()
    (windows / "python.exe").write_text("python")
    uv_exe.write_text("uv")
    monkeypatch.setattr(packing, "_python", lambda *_: windows)
    monkeypatch.setattr(packing, "_uv_to_carry", lambda _: uv_exe)
    monkeypatch.setattr(packing, "try_out", lambda *_: None)
    folder = project(tmp_path / "small", git=False)
    drive = tmp_path / "drive"
    drive.mkdir()

    def do(system="ubuntu", wheels=(), **more):
        found = read(folder, system)
        plan = packing.Plan(found, files(found), Packages(list(wheels), ["."]), [], "3.12.10", 1000)
        return packing.pack(plan, drive, uv="uv", **more)

    do.project, do.drive, do.folder = folder, drive, drive / "Bindle small for Ubuntu"
    return do


def a_wheel(tmp_path, name):
    file = wheel(tmp_path / "far", name)
    return Wheel(name, "1.0", file.name, file.as_uri(), fingerprint(file), file.stat().st_size)


def there(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def manifest(folder):
    return json.loads((folder / MANIFEST).read_text(encoding="utf-8"))


def test_everything_is_there_and_has_its_fingerprint(make):
    packed = make()
    found = manifest(make.folder)
    assert packed.folder == make.folder and set(there(make.folder)) == {*found["files"], MANIFEST}
    assert {"open-me.sh", "START HERE.txt", "tools/open_bindle.py", "tools/open_on_ubuntu.py",
            "tools/python.tar.gz", "tools/uv.tar.gz", "project/uv.lock"} <= set(found["files"])  # fmt: skip
    assert not [name for name in found["files"] if name.endswith((".cmd", ".exe"))]
    assert found["system"] == "ubuntu" and found["python"] == "3.12.10" and found["own"] == ["."]
    for name, (size, sha256) in found["files"].items():
        assert (make.folder / name).stat().st_size == size and fingerprint(make.folder / name) == sha256
    assert not packed.tried  # Nobody named a place for it. Then it must say so.


def test_one_drive_holds_both_and_each_has_only_its_own_parts(make):
    windows = make("windows").folder
    before = there(windows)
    make()
    assert there(windows) == before and windows.name == "Bindle small"
    assert not [name for name in before if "ubuntu" in name.lower() or name.endswith((".sh", ".gz"))]
    make("windows")
    assert make.folder.is_dir()


def test_a_bindle_for_windows_with_the_same_folder_name_stays(make):
    (make.project / "bindle.toml").write_text('name = "small for Ubuntu"')
    make("windows")
    before = there(make.folder)
    (make.project / "bindle.toml").unlink()
    with pytest.raises(Problem, match="(?s)for Windows.*Next:"):
        make()
    assert there(make.folder) == before


def test_what_goes_to_ubuntu_has_the_line_ends_of_ubuntu(make):
    make()
    for name, text in there(make.folder).items():
        if name.startswith("tools/open") or name in ("open-me.sh", "START HERE.txt"):
            assert b"\r" not in text, name


def test_the_room_counts_python_twice_and_the_unpacked_packages(make, tmp_path):
    big = wheel(tmp_path / "far", "big", code="#" + "x" * 3_000_000)
    packed_small = tmp_path / "far" / "small-1.0-py3-none-any.whl"
    with zipfile.ZipFile(packed_small, "w", zipfile.ZIP_DEFLATED) as put:
        put.write(big, "inside")
    make()
    without = manifest(make.folder)["room"]
    make(wheels=[Wheel("small", "1.0", packed_small.name, packed_small.as_uri(), "", 0)])
    assert manifest(make.folder)["room"] - without > 3_000_000
    archive(tmp_path / "python.tar.gz", {"python/bin/python3.12": "x" * 1_000_000})
    before = manifest(make.folder)["room"]
    make()
    make(wheels=[Wheel("small", "1.0", packed_small.name, packed_small.as_uri(), "", 0)])
    assert manifest(make.folder)["room"] - before > 1_900_000


def test_a_secret_never_reaches_the_drive(make):
    (make.project / ".env").write_text("TOP-SECRET")
    make()
    assert not [name for name, text in there(make.folder).items() if b"TOP-SECRET" in text or ".env" in name]


def test_a_stopped_packing_can_not_be_opened_and_goes_on(make, monkeypatch):
    real, count = packing.copy, []

    def copy(*words):
        count.append(1)
        if len(count) == 3:
            raise KeyboardInterrupt
        return real(*words)

    with monkeypatch.context() as patch:
        patch.setattr(packing, "copy", copy)
        with pytest.raises(KeyboardInterrupt):
            make()
    assert not (make.folder / MANIFEST).exists() and (make.folder / packing.JOURNAL).exists()
    packed = make()
    assert not packed.kept and not packed.foreign and (make.folder / MANIFEST).exists()


def test_a_full_drive_is_noticed_before_anything_is_written(make):
    with pytest.raises(Problem, match="too full"):
        make(wheels=[Wheel("a", "1", "a.whl", "https://x", "", 10**18)])
    assert not list(make.drive.iterdir())


def test_the_parts_of_ubuntu_come_along(make, tmp_path, monkeypatch):
    deb = tmp_path / "p.deb"
    deb.write_text("deb" * 100)
    place = "libraries/24.04/p.deb"
    found = Libraries({"24.04": {"libportaudio2": place}}, {place: deb}, 5_000_000)
    monkeypatch.setattr(packing.ubuntu_libraries, "get", lambda names, _: found if names else Libraries())
    make()
    before = manifest(make.folder)
    assert not before["library_files"] and place not in before["files"]
    (make.project / "bindle.toml").write_text('[ubuntu]\nlibraries = ["libportaudio2"]')
    make(wheels=[a_wheel(tmp_path, "sounddevice")])
    after = manifest(make.folder)
    assert after["libraries"] == ["libportaudio2"] and after["library_files"] == found.files
    assert (make.folder / place).read_text() == "deb" * 100 and place in after["files"]
    assert after["room"] - before["room"] > 5_000_000
    assert after["loads"] == {"portaudio": ["libportaudio.so.2", "sounddevice"]}
    make("windows")
    assert not {"libraries", "library_files", "loads"} & set(manifest(make.drive / "Bindle small"))


# ---------------------------------------------------------------- The try-out


def test_the_try_out_is_done_in_the_named_place(make, monkeypatch):
    asked = []

    def wsl(command, stdin, **_):
        asked.append(command)
        with tarfile.open(fileobj=stdin) as sent:
            asked.append(sent.getnames())
        return subprocess.CompletedProcess(command, 0, b"", b"")

    monkeypatch.setattr(ubuntu.subprocess, "run", wsl)
    assert make(try_in="my-ubuntu").tried
    assert asked[0][:3] == ["wsl.exe", "-d", "my-ubuntu"]
    assert {"project/pyproject.toml", "python.tar.gz", "uv.tar.gz", "try.sh"} <= set(asked[1])


def test_a_failed_try_out_never_touches_the_drive(make, monkeypatch):
    for code, said, words in ((1, b"no editables", "try-out failed.*no editables"), (127, b"", "try-out failed")):
        answer = subprocess.CompletedProcess([], code, b"", said)
        monkeypatch.setattr(ubuntu.subprocess, "run", lambda *_a, answer=answer, **_k: answer)
        with pytest.raises(Problem, match=f"(?s){words}"):
            make(try_in="my-ubuntu")
    answer = subprocess.CompletedProcess([], ubuntu.COMPILED, b"fast.so", b"")
    monkeypatch.setattr(ubuntu.subprocess, "run", lambda *_a, **_k: answer)
    with pytest.raises(Problem, match="(?s)must be compiled.*fast.so"):
        make(try_in="my-ubuntu")

    def missing(*_a, **_k):
        raise FileNotFoundError("wsl.exe")

    monkeypatch.setattr(ubuntu.subprocess, "run", missing)
    with pytest.raises(Problem, match="(?s)WSL.*Next:"):
        make(try_in="my-ubuntu")
    assert not list(make.drive.iterdir())


# ---------------------------------------------------------------- Python and uv for Linux


@pytest.fixture
def web(monkeypatch):
    """A made-up internet: addresses, and what is there."""
    pages: dict[str, bytes] = {}

    class Answer(io.BytesIO):
        headers: dict = {}

    def urlopen(address, timeout=0):
        address = getattr(address, "full_url", address)
        if address not in pages:
            raise OSError(f"no internet: {address}")
        return Answer(pages[address])

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    return pages


def test_python_comes_as_the_official_archive_with_its_fingerprint(tmp_path, monkeypatch, web):
    top = "https://github.com/astral-sh/python-build-standalone/releases/download/20260623"
    address = f"{top}/cpython-3.12.13%2B20260623-linux.tar.gz"
    copy = address.replace("https://github.com/astral-sh/", "https://releases.astral.sh/github/")
    said = json.dumps([{"key": "cpython-3.12.13-linux-x86_64-gnu", "version": "3.12.13", "url": copy}])
    monkeypatch.setattr(ubuntu, "run_uv", lambda *_: said)
    good = hashlib.sha256(b"python").hexdigest()
    web[address] = b"python"
    web[f"{top}/SHA256SUMS"] = (
        f"{'0' * 64}  other.tar.gz\n{good}  cpython-3.12.13+20260623-linux.tar.gz\n".encode()
    )
    file = ubuntu.get_python("uv", "3.12.13", tmp_path / "store")
    assert file.read_bytes() == b"python"
    web.clear()
    assert ubuntu.get_python("uv", "3.12.13", tmp_path / "store") == file  # Without internet.
    file.write_bytes(b"broken")
    with pytest.raises(Problem, match="(?s)could not be downloaded.*Next:"):
        ubuntu.get_python("uv", "3.12.13", tmp_path / "store")
    web[address] = b"broken"
    with pytest.raises(Problem, match="came out broken"):
        ubuntu.get_python("uv", "3.12.13", tmp_path / "store")


def test_uv_for_linux_has_the_same_version_as_the_one_here(tmp_path, monkeypatch, web):
    monkeypatch.setattr(ubuntu, "run_uv", lambda *_: "uv 0.11.26 (396ef7ce4 2026-06-30 x86_64-pc-windows-msvc)")
    top = "https://github.com/astral-sh/uv/releases/download/0.11.26/uv-x86_64-unknown-linux-gnu.tar.gz"
    web[top] = b"uv"
    web[top + ".sha256"] = f"{hashlib.sha256(b'uv').hexdigest()} *uv-x86_64-unknown-linux-gnu.tar.gz\n".encode()
    file = ubuntu.get_uv("uv", tmp_path / "store")
    assert file.read_bytes() == b"uv" and "0.11.26" in file.name
    web.clear()
    assert ubuntu.get_uv("uv", tmp_path / "store") == file
    monkeypatch.setattr(ubuntu, "run_uv", lambda *_: "uv 0.12.0")
    with pytest.raises(Problem, match="(?s)uv 0.12.0 for Linux.*Why:.*Next:"):
        ubuntu.get_uv("uv", tmp_path / "store")


def test_a_fingerprint_that_is_no_fingerprint_is_refused(tmp_path, monkeypatch, web):
    monkeypatch.setattr(ubuntu, "run_uv", lambda *_: "uv 0.11.26")
    top = "https://github.com/astral-sh/uv/releases/download/0.11.26/uv-x86_64-unknown-linux-gnu.tar.gz"
    web[top] = web[top + ".sha256"] = b"<html>Please log in</html>"
    with pytest.raises(Problem, match="fingerprint"):
        ubuntu.get_uv("uv", tmp_path / "store")


def test_the_exact_python_for_linux(tmp_path, monkeypatch):
    found = read(project(tmp_path / "small"), "ubuntu")
    keys = ["cpython-3.12.99-windows-x86_64-none", "cpython-3.12.13-linux-x86_64-gnu",
            "cpython-3.12.98-linux-x86_64-musl", "cpython-3.12.97-linux-x86_64_v3-gnu"]  # fmt: skip
    said = json.dumps([{"key": key, "version": key.split("-")[1]} for key in keys])
    monkeypatch.setattr(packing.projects, "run_uv", lambda *_: said)
    assert packing.exact_python("uv", found) == "3.12.13"
    monkeypatch.setattr(packing.projects, "run_uv", lambda *_: "[]")
    with pytest.raises(Problem, match="no Python 3.12 for Ubuntu"):
        packing.exact_python("uv", found)


# ---------------------------------------------------------------- The commands


def test_the_commands_ask_for_ubuntu_and_say_what_the_person_must_know(make, monkeypatch, capsys):
    (make.project / "bindle.toml").write_text('start = "go.cmd"')
    found = read(make.project, "ubuntu")
    plan = packing.Plan(found, files(found), Packages([], []), [], "3.12.10", 1000, [*found.notes, "a note"])
    asked = []
    monkeypatch.setattr(commands, "plan", lambda *a, **k: asked.append(k) or plan)
    monkeypatch.setattr(commands, "pack", lambda *_a, **k: asked.append(k) or packing.Packed(make.folder))
    assert commands.main(["look", str(make.project), "--for", "ubuntu"]) == 0
    said = capsys.readouterr().out
    assert asked[0] == {"system": "ubuntu"} and "for Ubuntu with Python 3.12.10" in said
    assert "a note" in said and "[ubuntu]" in said
    assert commands.main(["pack", str(make.project), str(make.drive), "--for", "ubuntu", "--try-in", "x"]) == 0
    said = capsys.readouterr().out
    assert asked[2]["try_in"] == "x"
    assert "wasn't tried out" in said and "START HERE" in said and "OPEN ME" not in said
    monkeypatch.setattr(commands, "pack", lambda *_a, **_k: packing.Packed(make.folder, tried=True))
    commands.main(["pack", str(make.project), str(make.drive), "--for", "ubuntu"])
    assert "wasn't tried out" not in capsys.readouterr().out


def test_a_place_to_try_it_only_makes_sense_for_ubuntu(make, capsys):
    assert commands.main(["pack", str(make.project), str(make.drive), "--try-in", "x"]) == 1
    assert "--for ubuntu" in capsys.readouterr().err
