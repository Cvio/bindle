"""Packing, without internet and without Python for Windows. The slow tests do it for real."""

import errno
import json
import os
import zipfile
from dataclasses import replace

import pytest
from helpers import project, wheel

import bindle.pack as packing
import bindle.wheels as choosing
from bindle import MANIFEST, Problem
from bindle import __main__ as commands
from bindle.files import fingerprint
from bindle.project import Project, files, read
from bindle.wheels import Packages, Wheel


@pytest.fixture
def make(tmp_path, monkeypatch):
    """Pack a small project. Python and uv are stand-ins."""
    monkeypatch.setattr(packing, "STORE", tmp_path / "store")
    uv, python = tmp_path / "uv.exe", tmp_path / "python"
    uv.write_text("uv")
    python.mkdir()
    (python / "python.exe").write_text("python")
    monkeypatch.setattr(packing, "_python", lambda *_: python)
    monkeypatch.setattr(packing, "_uv_to_carry", lambda _: uv)
    monkeypatch.setattr(packing, "try_out", lambda *_: None)
    folder = project(tmp_path / "small", git=False)  # Quicker. Git has its own tests.
    drive = tmp_path / "drive"
    drive.mkdir()

    def do(**more):
        found = read(folder)
        packages = Packages(more.pop("wheels", []), ["."])
        size = more.pop("size", 1000)
        plan = packing.Plan(found, files(found), packages, [], "3.12.10", size)
        return packing.pack(plan, drive, uv=str(uv), **more)

    do.project, do.drive, do.folder = folder, drive, drive / "Bindle small"
    return do


def there(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def manifest(folder):
    return json.loads((folder / MANIFEST).read_text(encoding="utf-8"))


def a_wheel(tmp_path, name="a", code=""):
    file = wheel(tmp_path / "far", name, code=code)
    return Wheel(name, "1.0", file.name, file.as_uri(), fingerprint(file), file.stat().st_size)


def test_everything_is_there_and_has_its_fingerprint(make, tmp_path):
    folder = make(wheels=[a_wheel(tmp_path)]).folder
    found = manifest(folder)
    assert set(there(folder)) == {*found["files"], MANIFEST}
    assert {"OPEN ME.cmd", "START HERE.txt", "tools/uv.exe", "tools/open_bindle.py",
            "tools/python/python.exe", "wheels/a-1.0-py3-none-any.whl"} <= set(found["files"])  # fmt: skip
    assert found["own"] == ["."] and found["python"] == "3.12.10"
    assert (folder / "requirements.txt").read_text() == "a==1.0\n"
    for name, (size, sha256) in found["files"].items():
        assert (folder / name).stat().st_size == size and fingerprint(folder / name) == sha256


def test_the_room_counts_what_a_wheel_holds_unpacked(tmp_path):
    big = wheel(tmp_path, "big", code="#" + "x" * 1_000_000)
    small = tmp_path / "small.whl"
    with zipfile.ZipFile(small, "w", zipfile.ZIP_DEFLATED) as put:
        put.write(big, "deep/inside")
    size = small.stat().st_size
    assert size < 10_000
    room, longest = packing.needs_on_the_pc({"small.whl": small}, {"small.whl": size}, "3.12.1")
    without, _ = packing.needs_on_the_pc({}, {"small.whl": size}, "3.12.1")
    assert room - without > 1_000_000 and longest == len(".venv/Lib/site-packages/deep/inside")
    sizes = {"project/" + "x" * 150: 1, "tools/python/a": 1}
    assert packing.needs_on_the_pc({}, sizes, "3.12.1")[1] == 150


def test_packing_again_brings_it_up_to_date_and_writes_only_what_changed(make, monkeypatch):
    (make.project / "old" / "deep").mkdir(parents=True)
    (make.project / "old" / "deep" / "old.txt").write_text("old")
    folder = make().folder
    (make.project / "old" / "deep" / "old.txt").unlink()
    (make.project / "new.txt").write_text("new")
    lock = (make.project / "uv.lock").read_text()
    (make.project / "uv.lock").write_text(lock.replace("3.12", "3.11"))  # As long as before.
    written, real = [], packing.copy
    monkeypatch.setattr(packing, "copy", lambda s, t, *p: written.append(t.name) or real(s, t, *p))
    assert make().folder == folder
    assert sorted(written) == ["new.txt", "uv.lock"]
    assert "3.11" in (folder / "project" / "uv.lock").read_text()
    assert (folder / "project" / "new.txt").exists() and not (folder / "project" / "old").exists()
    assert "project/old/deep/old.txt" not in manifest(folder)["files"]


def test_nothing_of_somebody_else_in_the_bindle_is_changed_or_deleted(make):
    folder = make().folder
    (folder / "wheels").mkdir(exist_ok=True)
    mine = {"project/photo.jpg": "mine", "wheels/mine.whl": "mine", "notes.txt": "mine"}
    for name, text in mine.items():
        (folder / name).write_text(text)
    (folder / "project" / "uv.lock").write_text("I changed this on the drive")
    (folder / "project" / ".gitignore").write_text("this too")
    (make.project / ".gitignore").unlink()  # It goes away in the project.
    packed = make()
    for name, text in mine.items():
        assert (folder / name).read_text() == text
    assert set(mine) <= set(packed.foreign) and "project/.gitignore" in packed.foreign
    assert [name.split("/", 1)[1] for name in packed.kept] == ["project/uv.lock"]
    assert (folder / packed.kept[0]).read_text() == "I changed this on the drive"
    assert (folder / "project" / "uv.lock").read_text() == (make.project / "uv.lock").read_text()
    assert not set(manifest(folder)["files"]) & {*mine, "project/.gitignore"}


@pytest.mark.parametrize("stop_at", range(1, 9, 2))
def test_a_stopped_packing_can_not_be_opened_and_goes_on(make, monkeypatch, stop_at):
    (make.project / "old.txt").write_text("old")
    make()
    (make.folder / "mine.txt").write_text("mine")
    (make.project / "old.txt").unlink()
    for name in ("a.txt", "b.txt", "c.txt", "d.txt"):
        (make.project / name).write_text("new")
    real, count = os.replace, []

    def stop(source, target):
        count.append(target)
        if len(count) == stop_at + 1:
            raise KeyboardInterrupt
        real(source, target)

    with monkeypatch.context() as patch:
        patch.setattr("os.replace", stop)
        try:
            make()
        except KeyboardInterrupt:
            assert not (make.folder / MANIFEST).exists() and (make.folder / packing.JOURNAL).exists()
    packed = make()
    assert not packed.kept and packed.foreign == ["mine.txt"]
    assert set(there(make.folder)) == {*manifest(make.folder)["files"], MANIFEST, "mine.txt"}
    assert not (make.folder / "project" / "old.txt").exists()


def test_a_half_file_of_a_killed_packing_goes_away(make):
    make()
    (make.folder / "project" / ("x" + packing.PART)).write_text("half")
    assert make().foreign == []


def test_a_folder_of_somebody_else_is_never_touched(make):
    make.folder.mkdir()
    (make.folder / "photo.jpg").write_text("x")
    with pytest.raises(Problem, match="isn't a bindle"):
        make()
    assert there(make.folder) == {"photo.jpg": b"x"}


def test_a_full_drive_is_noticed_before_anything_is_written(make):
    with pytest.raises(Problem, match="too full"):
        make(wheels=[Wheel("a", "1", "a.whl", "https://x", "", 10**18)])
    assert not list(make.drive.iterdir())


def test_a_drive_with_large_blocks_needs_more_room(make, monkeypatch):
    monkeypatch.setattr(packing, "block", lambda _: 10**15)
    with pytest.raises(Problem, match="too full"):
        make()


def test_fat32_and_a_file_over_4_gb(make, monkeypatch):
    large = Wheel("big", "1", "big-1.whl", "https://x", "", 5 * 10**9)
    monkeypatch.setattr(packing, "fetch", lambda *_: pytest.fail("It must say so before."))
    monkeypatch.setattr(packing, "file_system", lambda _: "FAT32")
    with pytest.raises(Problem, match=r"(?s)big-1.whl.*FAT32.*exFAT"):
        make(wheels=[large])
    assert not list(make.drive.iterdir())


def test_a_missing_drive_and_one_inside_of_the_project(make, tmp_path):
    make.drive.rmdir()
    with pytest.raises(Problem, match="plug in"):
        make()
    inner = make.project / "out"
    inner.mkdir()
    found = read(make.project)
    plan = packing.Plan(found, files(found), Packages([], []), [], "3.12.1", 1)
    with pytest.raises(Problem, match="inside of the project"):
        packing.pack(plan, inner, uv="uv")


def broken_drive(monkeypatch, error, after=3):
    """The drive has a problem when the fourth file is copied."""
    real, count = packing.copy, []

    def copy(source, target, *more):
        count.append(target)
        if len(count) > after:
            raise error
        return real(source, target, *more)

    monkeypatch.setattr(packing, "copy", copy)


def windows_error(number):
    return OSError(None, "Windows says no", "E:\\x", number) if os.name == "nt" else OSError(number, "no")


@pytest.mark.skipif(os.name != "nt", reason="These are numbers of Windows.")
@pytest.mark.parametrize(
    ("error", "words"),
    [
        (OSError(errno.ENOSPC, "No space left"), "is full"),
        (lambda: windows_error(112), "is full"),
        (lambda: windows_error(19), "allow writing"),
        (lambda: windows_error(1167), "is gone"),
        (lambda: windows_error(21), "is gone"),
        (OSError(errno.EINVAL, "strange"), "has a problem"),
    ],
)
def test_the_drive_fails_in_the_middle(make, monkeypatch, error, words):
    make()
    for name in ("a.txt", "b.txt", "c.txt", "d.txt", "e.txt"):
        (make.project / name).write_text(name)
    with monkeypatch.context() as patch:
        broken_drive(patch, error() if callable(error) else error)
        with pytest.raises(Problem, match=words) as problem:
            make()
    assert "Next:" in str(problem.value) and "The drive" in str(problem.value)
    assert not (make.folder / MANIFEST).exists()
    assert make().kept == [] and "project/e.txt" in manifest(make.folder)["files"]


def test_a_file_of_the_project_that_can_not_be_read(make, monkeypatch):
    broken_drive(monkeypatch, PermissionError(13, "in use", str(make.project / "uv.lock")), after=0)
    with pytest.raises(Problem, match="I can't read .*uv.lock"):
        make()


def test_without_internet_the_older_bindle_stays_as_it_is(make, monkeypatch):
    make()
    before = there(make.folder)

    def gone(*_):
        raise Problem("no internet")

    monkeypatch.setattr(packing, "fetch", gone)
    with pytest.raises(Problem, match="no internet"):
        make()
    assert there(make.folder) == before


def test_a_failed_try_out_never_touches_the_drive(make, monkeypatch):
    def fails(*_):
        raise Problem("The try-out failed")

    monkeypatch.setattr(packing, "try_out", fails)
    with pytest.raises(Problem, match="try-out"):
        make()
    assert not list(make.drive.iterdir())


def test_a_secret_never_reaches_the_drive(make):
    (make.project / "models").mkdir()
    for name in (".env", "server.key", "models/.env", "models/a.bin"):
        (make.project / name).write_text("TOP-SECRET" if name != "models/a.bin" else "fine")
    (make.project / "bindle.toml").write_text('extras = ["models"]')
    folder = make().folder
    assert "project/models/a.bin" in there(folder)
    assert not [name for name, text in there(folder).items() if b"TOP-SECRET" in text or ".env" in name]


def test_strange_names_and_long_paths(make):
    deep = "/".join(["a_long_name_of_a_folder"] * 12)
    names = ["with space.txt", "größe/Übung.txt", "日本語/ファイル.txt", f"{deep}/end.txt", "n" * 240 + ".txt"]
    for name in names:
        file = packing.long(make.project) / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(name, encoding="utf-8")
    (make.project / "bindle.toml").write_text('name = "Größe 日本"', encoding="utf-8")
    folder = make().folder
    found = manifest(folder)
    for name in names:
        assert f"project/{name}" in found["files"]
        assert (packing.long(folder) / "project" / name).read_text(encoding="utf-8") == name
    assert folder.name == "Bindle Größe 日本" and found["longest"] == len(deep) + 8


def test_it_says_how_far_it_is(make, tmp_path):
    said = []
    make(wheels=[a_wheel(tmp_path)], size=2000, say=lambda text, share: said.append((text, share)))
    assert all(0 <= share <= 1 for _, share in said) and said[-1] == ("Done", 1.0)


@pytest.mark.parametrize("system", ["windows", "ubuntu"])
def test_a_uv_lock_with_a_newer_format_is_refused(tmp_path, system):
    """Bindle reads uv.lock itself, too. In a format that it doesn't know, it must not guess."""
    folder = project(tmp_path / "small")
    lock = (folder / "uv.lock").read_text()
    (folder / "uv.lock").write_text(lock.replace("version = 1\n", "version = 1\nrevision = 99\n"))
    read(folder, system)  # uv only added something. Older programs can still read it.
    for number in ("2", '"1"', "0"):
        (folder / "uv.lock").write_text(lock.replace("version = 1\n", f"version = {number}\n"))
        with pytest.raises(Problem, match=r"(?s)uv.lock has the format.*I only know 1.*Next:.*UPDATES"):
            read(folder, system)


def test_a_list_from_uv_with_a_newer_format_is_refused(tmp_path):
    found = read(project(tmp_path / "small"))
    for number, fine in (("1.0", True), ("1.1", True), ("2.0", False)):
        listed = {"lock-version": number, "packages": []}
        if fine:
            assert choosing._sort(listed, found, choosing.Target("3.12.1")).wheels == []
        else:
            with pytest.raises(Problem, match=r"(?s)newer format.*Next:.*UPDATES"):
                choosing._sort(listed, found, choosing.Target("3.12.1"))


def test_uv_lock_that_does_not_fit(tmp_path, monkeypatch):
    folder = project(tmp_path / "small")
    found = read(folder)

    def old(*_):
        raise Problem("error: The lockfile at `uv.lock` needs to be updated, but `--check` was provided.")

    monkeypatch.setattr(packing.projects, "run_uv", old)
    with pytest.raises(Problem) as error:
        packing.check_lock(found, files(found), "uv")
    text = str(error.value)
    assert "doesn't fit pyproject.toml" in text and "Why:" in text and "    uv lock\n" in text

    def offline(*_):
        raise Problem("dns error")

    monkeypatch.setattr(packing.projects, "run_uv", offline)
    with pytest.raises(Problem, match="(?s)can't find out.*internet.*dns error"):
        packing.check_lock(found, files(found), "uv")


def test_the_exact_python(tmp_path, monkeypatch):
    found = read(project(tmp_path / "small"))
    keys = ["cpython-3.12.9-windows-x86_64-none", "cpython-3.12.13-windows-x86_64-none",
            "cpython-3.12.99-linux-x86_64-gnu", "cpython-3.12.98+freethreaded-windows-x86_64-none"]  # fmt: skip
    said = json.dumps([{"key": key, "version": key.split("-")[1].split("+")[0]} for key in keys])
    monkeypatch.setattr(packing.projects, "run_uv", lambda *_: said)
    assert packing.exact_python("uv", found) == "3.12.13"
    monkeypatch.setattr(packing.projects, "run_uv", lambda *_: "[]")
    with pytest.raises(Problem, match="no Python 3.12 for Windows"):
        packing.exact_python("uv", found)


def test_a_missing_and_an_old_uv(monkeypatch):
    monkeypatch.setattr(packing.shutil, "which", lambda _: None)
    with pytest.raises(Problem, match="isn't on this PC"):
        packing.find_uv()
    monkeypatch.setattr(packing.shutil, "which", lambda _: "uv")
    monkeypatch.setattr(packing.projects, "run_uv", lambda *_: "uv 0.8.1 (x)")
    with pytest.raises(Problem, match="uv self update"):
        packing.find_uv()


def test_the_commands_say_what_stays_home(make, monkeypatch, capsys):
    (make.project / ".env").write_text("x")
    found = read(make.project)
    plan = packing.Plan(found, files(found), Packages([], [], ["torch 2+cu128"]), [], "3.12.10", 1000)
    monkeypatch.setattr(commands, "plan", lambda _: plan)
    monkeypatch.setattr(commands, "pack", lambda *_a, **_k: packing.Packed(make.folder, ["k"], ["f"]))
    # What Windows PowerShell makes of:  pack "C:\my app\" E:\
    assert commands.main(["pack", f'{make.project}" {make.drive}']) == 0
    said = capsys.readouterr().out
    for word in ("3.12.10", ".env", "torch 2+cu128", "Packed:", "eject", "OPEN ME", "k", "f"):
        assert word in said

    def bad(_):
        raise Problem("Something is wrong")

    monkeypatch.setattr(commands, "plan", bad)
    assert commands.main(["look", "x"]) == 1 and "Something is wrong" in capsys.readouterr().err


def test_extra_packages_that_stay_home_are_explained(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "x"\n[project.optional-dependencies]\ncuda = ["torch>=2"]\n'
        '[dependency-groups]\ndev = ["a"]\nexamples = ["opencv-python~=4.1", {include-group = "dev"}]\n',
        encoding="utf-8",
    )
    project = Project(tmp_path, "x", "3.12", groups=("dev",))
    commands.stay_home(project)
    assert not capsys.readouterr().out  # Nothing stays home, so nothing is said.
    commands.stay_home(replace(project, not_chosen=("group examples", "optional cuda")))
    said = capsys.readouterr().out
    assert "stay home. That is usually fine" in said
    assert "examples, with opencv-python, another group" in said and "cuda, with torch" in said
    assert 'groups = ["dev", "examples"]' in said and 'optional = ["cuda"]' in said
