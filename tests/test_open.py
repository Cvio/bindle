"""The part that runs on the other PC, without that PC. uv is a stand-in here."""

import ast
import errno
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import bindle
from bindle import files

CARRY = Path(bindle.__file__).parent / "carry"
CODE = CARRY / "tools" / "open_bindle.py"
spec = importlib.util.spec_from_file_location("open_bindle", CODE)
opening = importlib.util.module_from_spec(spec)
spec.loader.exec_module(opening)

GOOD = {"system": "Windows", "machine": "AMD64", "free": 10**12, "long_paths": False}
ONE = {"project/a.txt": "one", "project/sub/b.txt": "two"}
START = "Start App.cmd"


def make(folder: Path, project=ONE, wheels=("a",), python="3.12.1", **more) -> dict:
    """A bindle, with stand-ins for Python and the packages."""
    texts = {"tools/uv.exe": "uv", "tools/python/python.exe": python, "tools/python/Lib/os.py": "os",
             "requirements.txt": "".join(f"{w}==1\n" for w in wheels),
             **{f"wheels/{w}-1.whl": w for w in wheels}, **project}  # fmt: skip
    prints = {}
    for name, text in texts.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
        prints[name] = [len(text), files.fingerprint(folder / name)]
    manifest = {"format": bindle.FORMAT, "name": "App", "packed": "2026-01-01 10:00:00", "size": 6, "room": 20,
                "own": ["."], "needs": {}, "start": "", "python": python, "longest": 20, "files": prints, **more}  # fmt: skip
    (folder / "bindle.json").write_text(json.dumps(manifest))
    return manifest


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Open a bindle. `pc.fail` stops it at one of uv's three steps."""

    def run(_uv, words, folder, _settings):
        step = "venv" if words[0] == "venv" else "own" if "--editable" in words else "packages"
        venv = folder / ".venv"
        if step == "venv":
            assert not venv.exists()
            # uv refuses to look into a folder that isn't there, even if no package is needed.
            assert (folder / ".bindle" / "wheels").is_dir()
            venv.mkdir()
            (venv / "pyvenv.cfg").write_text(Path(words[-2]).read_text())
        elif step == "packages":
            for wheel in (folder / ".bindle" / "wheels").iterdir():
                (venv / f"{wheel.stem}.py").write_text(wheel.read_text())
        else:
            (venv / "own.pth").write_text(str(folder))
        if step == do.fail:
            raise do.error

    def do(manifest=None, stick=None):
        stick = stick or do.stick
        monkeypatch.setattr(opening, "HERE", stick)
        return opening.open_here(manifest or json.loads((stick / "bindle.json").read_text()), do.target)

    monkeypatch.setattr(opening, "run", run)
    do.stick, do.target, do.fail, do.error = tmp_path / "stick", tmp_path / "App", None, KeyboardInterrupt()
    return do


def there(folder: Path) -> dict[str, str]:
    """The files that a person sees."""
    return {
        name: path.read_text(encoding="utf-8")
        for path in folder.rglob("*")
        if path.is_file() and not (name := path.relative_to(folder).as_posix()).startswith((".bindle", ".venv"))
        and name not in (opening.MARK, START)
    }  # fmt: skip


def test_both_sides_speak_the_same_language():
    assert opening.FORMAT == bindle.FORMAT and opening.PART == files.PART


def test_it_uses_only_what_comes_with_python_and_never_the_internet():
    names = set()
    for node in ast.walk(ast.parse(CODE.read_text(encoding="utf-8"), feature_version=(3, 9))):
        if isinstance(node, ast.Import):
            names |= {each.name.split(".")[0] for each in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module.split(".")[0])
    assert names <= sys.stdlib_module_names
    assert not names & {"socket", "ssl", "urllib", "http", "ftplib", "smtplib", "asyncio", "xmlrpc"}


def test_everything_arrives(pc):
    make(pc.stick, start="go now.cmd")
    opened = pc()
    assert there(pc.target) == {"a.txt": "one", "sub/b.txt": "two"} and not opened.notes
    text = (pc.target / START).read_bytes().decode("utf-8")
    # The whole path, because some PCs don't start a file by its name alone.
    assert 'call "%~dp0go now.cmd"\r\n' in text and "UV_OFFLINE=1" in text and "chcp 65001" in text
    assert (pc.target / ".venv" / "a-1.py").exists() and (pc.target / ".venv" / "own.pth").exists()
    left = {path.name for path in (pc.target / ".bindle").iterdir()}
    assert left == {"python-3.12.1", "uv.exe", "requirements.txt", "files.json"}


@pytest.mark.parametrize(
    "name", ["project/a.txt", "tools/python/Lib/os.py", "tools/uv.exe", "wheels/a-1.whl", "requirements.txt"]
)
def test_one_changed_byte_or_a_missing_file_is_noticed(pc, name):
    make(pc.stick)
    good = (pc.stick / name).read_text()
    (pc.stick / name).write_text("X" + good[1:])
    with pytest.raises(opening.Problem, match=f"{name} is broken on the drive"):
        pc()
    assert there(pc.target) == {} and not list(pc.target.rglob("*" + opening.PART))
    (pc.stick / name).unlink()
    with pytest.raises(opening.Problem, match=f"{name} is missing on the drive"):
        pc()
    (pc.stick / name).write_text(good)
    pc()  # It goes on from there.
    assert there(pc.target) == {"a.txt": "one", "sub/b.txt": "two"}


def test_a_project_without_any_packages(pc):
    make(pc.stick, wheels=())
    pc()
    assert (pc.target / ".venv" / "own.pth").exists()


def test_an_extra_file_in_the_bindle_is_not_brought(pc):
    make(pc.stick)
    for name in ("project/evil.py", "wheels/evil-1.whl", "tools/python/evil.dll"):
        (pc.stick / name).write_text("evil")
    pc()
    assert not [path for path in pc.target.rglob("*") if "evil" in path.name]


def test_a_broken_newer_bindle_changes_nothing(pc, tmp_path):
    make(pc.stick)
    pc()
    before = there(pc.target)
    newer = tmp_path / "newer"
    make(newer, {**ONE, "project/a.txt": "new", "project/z.txt": "new"}, ("b",))
    (newer / "project" / "z.txt").write_text("X")
    with pytest.raises(opening.Problem, match="z.txt is broken"):
        pc(stick=newer)
    assert there(pc.target) == before and (pc.target / ".venv" / "a-1.py").exists()


def test_the_drive_is_pulled_out(pc, tmp_path, monkeypatch):
    make(pc.stick)

    def gone(source):
        if source.name == "b.txt":
            pc.stick.rename(tmp_path / "in the pocket")
            raise opening.DriveError(OSError(errno.ENODEV, "gone"))
        yield source.read_bytes()

    with monkeypatch.context() as patch:
        patch.setattr(opening, "_pieces", gone)
        with pytest.raises(opening.Problem, match="(?s)drive is gone.*plug it in"):
            pc()
    (tmp_path / "in the pocket").rename(pc.stick)
    pc()
    assert there(pc.target) == {"a.txt": "one", "sub/b.txt": "two"}


def test_a_bad_list_can_not_write_outside_of_the_folder(pc, tmp_path):
    manifest = make(pc.stick)
    for evil in ("project/../../evil.txt", "project/C:/evil.txt", "project//evil.txt", "project/a.txt:evil"):
        manifest["files"] = {evil: [1, "x"]}
        with pytest.raises(opening.Problem, match="bindle.json is broken"):
            pc(manifest)
    manifest = {**make(pc.stick), "own": ["../.."]}
    with pytest.raises(opening.Problem, match="broken"):
        pc(manifest)
    assert not list(tmp_path.rglob("evil*"))


@pytest.mark.parametrize("name", ["../x", "C:/x", "..", "a/../../x"])
def test_a_bad_name_can_not_lead_elsewhere(name, tmp_path, monkeypatch, capsys):
    make(tmp_path / "stick", name=name)
    monkeypatch.setattr(opening, "HERE", tmp_path / "stick")
    assert opening.main(["--yes", "--to", str(tmp_path / "pc")]) == opening.TOLD
    assert "broken" in capsys.readouterr().out


def test_an_unfinished_or_strange_bindle_is_refused(tmp_path):
    make(tmp_path)
    assert opening.read_manifest(tmp_path)["name"] == "App"
    (tmp_path / "UNFINISHED").write_text("x")
    with pytest.raises(opening.Problem, match="isn't finished"):
        opening.read_manifest(tmp_path)
    (tmp_path / "UNFINISHED").unlink()
    make(tmp_path, format=99)
    with pytest.raises(opening.Problem, match="another version"):
        opening.read_manifest(tmp_path)
    for text in ("{", "[]", "{}", '{"files": 1}'):
        (tmp_path / "bindle.json").write_text(text)
        with pytest.raises(opening.Problem, match="broken"):
            opening.read_manifest(tmp_path)
    make(tmp_path, files={"project/a.txt": [3, ""]})  # A file without a fingerprint.
    with pytest.raises(opening.Problem, match="broken"):
        opening.read_manifest(tmp_path)


# ---------------------------------------------------------------- The check of the PC


def test_what_can_not_work_is_refused_before_anything_is_written(tmp_path):
    manifest, target = make(tmp_path / "stick"), tmp_path / "pc"
    check = opening.check_pc
    assert check(manifest, target, GOOD) == []
    for wrong, words in (
        ({"system": "Linux"}, "doesn't fit this PC"),
        ({"machine": "ARM64"}, "(?s)ARM64.*Why:.*Next:"),
        ({"machine": "x86"}, "doesn't fit"),
        ({"free": 3}, "(?s)too full.*Next:"),
    ):
        with pytest.raises(opening.Problem, match=words):
            check(manifest, target, {**GOOD, **wrong})
    assert not target.exists()


def test_what_was_copied_before_a_stop_doesnt_need_room_again(pc):
    manifest = {**make(pc.stick), "room": 20}
    pc.fail = "packages"
    with pytest.raises(KeyboardInterrupt):
        pc()
    copied = sum(size for name, (size, _) in manifest["files"].items() if name.startswith(("tools/py", "wh", "pr")))
    opening.check_pc(manifest, pc.target, {**GOOD, "free": 20 - copied})
    with pytest.raises(opening.Problem, match="too full"):
        opening.check_pc(manifest, pc.target, {**GOOD, "free": 19 - copied})


def test_a_path_that_is_too_long(tmp_path):
    target = tmp_path / "pc" / "App"
    fits = 259 - len(str(target)) - 1
    manifest = make(tmp_path / "stick", longest=fits)
    assert opening.check_pc(manifest, target, GOOD) == []
    manifest["longest"] = fits + 1
    with pytest.raises(opening.Problem, match=r"(?s)260 letters.*--to C:\\B"):
        opening.check_pc(manifest, target, GOOD)
    assert opening.check_pc(manifest, target, {**GOOD, "long_paths": True}) == []
    manifest["longest"] = 255
    with pytest.raises(opening.Problem, match="shorter names"):
        opening.check_pc(manifest, target, GOOD)


def test_the_nvidia_driver(tmp_path):
    manifest = make(tmp_path / "stick", needs={"nvidia_driver": "570.65", "nvidia_why": "Training"})

    def said(manifest, driver):
        return "".join(opening.check_pc(manifest, tmp_path / "pc", {**GOOD, "driver": driver}))

    assert said(manifest, "621.24") == said(manifest, "570.65") == ""
    old, none = said(manifest, "551.1"), said(manifest, None)
    assert "too old: 551.1" in old and "Training" in old and "Next:" in old
    assert "No NVIDIA driver" in none and "Training needs" in none and "Next:" in none
    manifest = make(tmp_path / "stick", nvidia=["torch 2+cu128"])  # Nobody wrote a [needs] part.
    assert "No NVIDIA driver" in said(manifest, None) and said(manifest, "1.0") == ""


# ---------------------------------------------------------------- What a person made stays


def test_a_folder_that_isnt_from_bindle_is_never_touched(pc):
    make(pc.stick)
    pc.target.mkdir()
    (pc.target / "mine.txt").write_text("mine")
    with pytest.raises(opening.Problem, match="(?s)isn't from Bindle.*Next:"):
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


def test_a_deleted_file_comes_back(pc):
    make(pc.stick)
    pc()
    (pc.target / "a.txt").unlink()
    assert not pc().already and there(pc.target) == {"a.txt": "one", "sub/b.txt": "two"}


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
    assert not (pc.target / "old").exists()
    notes = "\n".join(opened.notes)
    assert "sub/b.txt" in notes and "mine.txt" in notes and "old2.txt" in notes and aside in notes
    assert {path.name for path in (pc.target / ".venv").iterdir()} == {"pyvenv.cfg", "b-1.py", "own.pth"}
    assert (pc.target / ".venv" / "pyvenv.cfg").read_text() == "3.13.1"
    assert not (pc.target / ".bindle" / "python-3.12.1").exists()
    # And back again. The person's files still stay.
    pc()
    assert there(pc.target)["sub/b.txt"] == "I changed it" and there(pc.target)["mine.txt"] == "I made it"
    assert there(pc.target)["a.txt"] == "one"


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


def test_what_python_makes_by_itself_is_no_change(pc, tmp_path):
    make(pc.stick, OLDER)
    pc()
    for folder in (pc.target / ".venv" / "__pycache__", pc.target / "old" / "__pycache__"):
        folder.mkdir()
        (folder / "x.pyc").write_text("x")
        (folder / "x.nbi").write_text("x")  # Numba keeps its own files there.
    make(tmp_path / "newer", NEWER)
    opened = pc(stick=tmp_path / "newer")
    assert not opened.notes and not (pc.target / "old").exists()


def test_a_folder_where_a_file_should_go_and_the_other_way_round(pc):
    make(pc.stick)
    pc.target.mkdir()
    (pc.target / opening.MARK).write_text("x")
    (pc.target / "a.txt").mkdir()
    (pc.target / "a.txt" / "mine.txt").write_text("mine")
    (pc.target / "sub").write_text("mine")
    assert pc().notes
    assert (pc.target / "a.txt" / "mine.txt").read_text() == (pc.target / "sub").read_text() == "mine"


def test_a_lost_book_means_that_nothing_is_replaced(pc, tmp_path):
    make(pc.stick)
    pc()
    (pc.target / ".bindle" / "files.json").write_text("{")
    make(tmp_path / "newer", NEWER)
    pc(stick=tmp_path / "newer")
    assert there(pc.target)["a.txt"] == "one"
    assert there(pc.target)["Newer files, packed 2026-01-01 10.00.00/a.txt"] == "new"


# ---------------------------------------------------------------- Stopped halfway


@pytest.mark.parametrize("error", [KeyboardInterrupt(), opening.Problem("x"), OSError(errno.ENOSPC, "full")])
@pytest.mark.parametrize("step", ["venv", "packages", "own"])
@pytest.mark.parametrize("with_older", [True, False])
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
@pytest.mark.parametrize("stop_at", range(1, 26, 3))
def test_it_is_killed_at_any_moment(pc, tmp_path, monkeypatch, stop_at, then):
    """After each kill, the person's files are there, and a second try finishes.

    With the older one, it must still know which of the newer files are its own.
    """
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
    assert not [name for name in found if "a.txt" in name and name != "a.txt"]
    assert (pc.target / ".venv" / ("b-1.py" if then == "newer" else "a-1.py")).exists()


# ---------------------------------------------------------------- What the person reads


def test_the_words_for_a_full_disk_and_a_locked_file(tmp_path, monkeypatch, capsys):
    make(tmp_path / "stick")
    monkeypatch.setattr(opening, "HERE", tmp_path / "stick")
    monkeypatch.setattr(opening, "check_pc", lambda *_: [])
    for error, words in (
        (OSError(errno.ENOSPC, "x"), "is full"),
        (OSError(errno.EROFS, "x"), "is protected"),
        (PermissionError(13, "x", "a.dll"), "a.dll"),
        (OSError(errno.EIO, "x"), "Windows says"),
        (KeyboardInterrupt(), "Stopped"),
    ):

        def fail(*_, error=error):
            raise error

        monkeypatch.setattr(opening, "open_here", fail)
        assert opening.main(["--yes", "--to", str(tmp_path / "pc")]) == opening.TOLD
        said = capsys.readouterr().out
        assert words in said and ("Next:" in said or "again" in said)


def test_uv_says_that_the_disk_is_full(tmp_path, monkeypatch):
    answer = subprocess.CompletedProcess([], 1, "", "error: failed to write (os error 112)")
    monkeypatch.setattr(opening.subprocess, "run", lambda *_a, **_k: answer)
    with pytest.raises(OSError, match="No space"):
        opening.run(Path("uv"), [], tmp_path, {})
    answer.stderr = "something else"
    with pytest.raises(opening.Problem, match="(?s)didn't work.*something else"):
        opening.run(Path("uv"), [], tmp_path, {})


@pytest.mark.skipif(os.name != "nt", reason="Only Windows can run it.")
@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"PROCESSOR_ARCHITECTURE": "ARM64"}, "doesn't fit this PC"),
        ({"PROCESSOR_ARCHITECTURE": "x86"}, "doesn't fit this PC"),
        ({}, "isn't complete"),
        ({"with": b"MZ this is no program"}, "Something stopped"),
    ],
)
def test_open_me_speaks_even_if_python_can_not_run(tmp_path, change, words):
    folder = tmp_path / "a (strange) & folder"
    (folder / "tools" / "python").mkdir(parents=True)
    (folder / "OPEN ME.cmd").write_bytes((CARRY / "OPEN ME.cmd").read_bytes())
    if broken := change.pop("with", None):
        (folder / "tools" / "python" / "python.exe").write_bytes(broken)
    settings = {**os.environ, "BINDLE_NO_PAUSE": "1", **change}
    done = subprocess.run(
        f'cmd /s /c ""{folder / "OPEN ME.cmd"}""', env=settings, capture_output=True, text=True
    )
    assert done.returncode == 1 and words in done.stdout and "Next:" in done.stdout


def test_files_for_windows_have_the_line_ends_of_windows():
    for file in CARRY.rglob("*.cmd"):
        assert file.read_bytes().count(b"\n") == file.read_bytes().count(b"\r\n") > 0
