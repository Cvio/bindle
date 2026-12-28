"""Old bundles with a new Bindle, and the other way round. docs/UPDATES.md promises just this.

What stands here as text was written by the first version with the format 1. Never change it to
make a test green. A bindle on a stick in a drawer can't be changed either.
"""

import json
from pathlib import Path

import pytest
import test_open as on_windows
import test_ubuntu_open as on_ubuntu
from test_open import pc as windows_pc  # noqa: F401
from test_pack import make as packer  # noqa: F401
from test_ubuntu_open import pc as ubuntu_pc  # noqa: F401
from test_ubuntu_open import ubuntu  # noqa: F401

import bindle

# The names in bindle.json, and in the book that the opener writes on the other PC.
MANIFEST = {"format", "name", "packed", "size", "room", "own", "needs", "start", "python", "longest", "files"}
BOOK = """{"what": "Bindle remembers here which files it made.", "opened": "2025-01-01 10:00:00",
 "building": false, "files": {"a.txt": ["%s"], "gone.txt": ["%s"]}, "venv": null}"""
PCS = [("windows_pc", on_windows), ("ubuntu_pc", on_ubuntu)]


@pytest.fixture(params=PCS, ids=["windows", "ubuntu"])
def other_pc(request):
    name, code = request.param
    return request.getfixturevalue(name), code


def test_the_format_is_the_same_everywhere():
    assert bindle.FORMAT == on_windows.opening.FORMAT == on_ubuntu.base.FORMAT == 1


def test_todays_openers_open_what_the_first_version_wrote(other_pc):
    pc, code = other_pc
    whole = code.make(pc.stick)
    old = {name: value for name, value in whole.items() if name in MANIFEST | {"system"}}
    assert MANIFEST <= set(old)
    (pc.stick / "bindle.json").write_text(json.dumps(old))
    code.opening.HERE = pc.stick
    assert read_manifest(code)(pc.stick)["name"] == "App"
    pc()
    assert (pc.target / "a.txt").read_text() == "one"


def read_manifest(code):
    return getattr(code, "base", code.opening).read_manifest


@pytest.mark.parametrize("number", [0, 2, "1", None])
@pytest.mark.parametrize("code", [on_windows, on_ubuntu], ids=["windows", "ubuntu"])
def test_a_bindle_with_another_format_is_refused_with_a_clear_message(tmp_path, code, number):
    """That only happens if somebody mixes the files of two bindles. Each one has its own opener."""
    code.make(tmp_path, format=number)
    problem = getattr(code, "base", code.opening).Problem
    with pytest.raises(problem, match=r"(?s)another version of Bindle.*Next: pack it again"):
        read_manifest(code)(tmp_path)


def test_a_newer_bindle_opens_over_the_folder_of_the_first_version(other_pc):
    """The book of the first version is still understood: old files go, and changed ones stay."""
    pc, code = other_pc
    code.make(pc.stick, {"project/a.txt": "new", "project/b.txt": "b"})
    (pc.target / ".bindle").mkdir(parents=True)
    for name, text in (("a.txt", "old"), ("gone.txt", "gone"), ("mine.txt", "mine")):
        (pc.target / name).write_text(text)
    prints = tuple(bindle.files.fingerprint(pc.target / name) for name in ("a.txt", "gone.txt"))
    (pc.target / ".bindle" / "files.json").write_text(BOOK % prints)
    (pc.target / ".opened_by_bindle").write_text("2025-01-01 10:00:00")
    pc()
    assert (pc.target / "a.txt").read_text() == "new" and (pc.target / "mine.txt").read_text() == "mine"
    assert not (pc.target / "gone.txt").exists()


@pytest.mark.parametrize("book", ['{"book": 2}', '{"files": 5, "venv": 0}', "", '[1, 2]'])
def test_a_book_that_a_later_version_wrote_costs_nobody_a_file(other_pc, book):
    """An older bindle, opened over a newer one. What it doesn't understand, it leaves alone."""
    pc, code = other_pc
    code.make(pc.stick, {"project/a.txt": "from the older bindle"})
    (pc.target / ".bindle").mkdir(parents=True)
    (pc.target / "a.txt").write_text("from the newer one")
    (pc.target / ".bindle" / "files.json").write_text(book)
    (pc.target / ".opened_by_bindle").write_text("2030-01-01 10:00:00")
    pc()
    texts = [p.read_text() for p in pc.target.rglob("a.txt")]
    assert sorted(texts) == ["from the newer one", "from the older bindle"]


@pytest.mark.parametrize("shape", ["same", "other"])
def test_packing_over_a_bindle_with_a_newer_format(packer, shape):  # noqa: F811
    """This Bindle can't know the newer format. It writes a whole bindle, and loses no file."""
    folder = packer().folder
    newer = json.loads((folder / "bindle.json").read_text()) | {"format": 2}
    if shape == "other":
        newer["files"] = [{"path": "project/x", "print": "abc"}]
    (folder / "bindle.json").write_text(json.dumps(newer))
    (folder / "of a newer Bindle.txt").write_text("keep")
    again = packer()
    assert json.loads((folder / "bindle.json").read_text())["format"] == bindle.FORMAT
    assert "of a newer Bindle.txt" in again.foreign
    on_windows.opening.read_manifest(Path(folder))
