"""What a project says about Ubuntu, and what in it would break there."""

import pytest
from helpers import project

from bindle import Problem
from bindle.portable import differences
from bindle.project import files, read

SETTINGS = """
name = "App"
start = "my app.cmd"
extras = ["models"]
groups = ["win"]
[needs]
nvidia_driver = "570.65"
nvidia_why = "Training"
[ubuntu]
start = "./go.sh"
groups = ["lin"]
libraries = ["libportaudio2"]
"""


@pytest.fixture
def small(tmp_path):
    def do(settings=SETTINGS, **files_):
        folder = project(tmp_path / "small", settings=settings, git=False)
        (folder / "models").mkdir()
        for name, text in {"models/a.bin": "x", **files_}.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_bytes(text.encode())
        return folder

    return do


def test_what_stands_under_ubuntu_wins_there_and_only_there(small):
    folder = small()
    windows, ubuntu = read(folder), read(folder, "ubuntu")
    assert (windows.system, windows.start, windows.groups, windows.libraries) == ("windows", "my app.cmd", ("win",), ())
    assert (ubuntu.system, ubuntu.start, ubuntu.groups) == ("ubuntu", "./go.sh", ("lin",))
    assert ubuntu.libraries == ("libportaudio2",) and ubuntu.name == "App" and ubuntu.extras == ("models",)
    # The numbers of the drivers differ between the two systems, but not the first part.
    assert windows.needs["nvidia_driver"] == "570.65"
    assert ubuntu.needs == {"nvidia_driver": "570", "nvidia_why": "Training"}


def test_the_needs_of_ubuntu_are_taken_as_they_are(small):
    folder = small(SETTINGS + '[ubuntu.needs]\nnvidia_driver = "570.26"\n')
    assert read(folder, "ubuntu").needs == {"nvidia_driver": "570.26"}
    assert read(folder).needs["nvidia_driver"] == "570.65"


@pytest.mark.parametrize("start", ["my app.cmd", "Go.BAT --fast", "tools\\\\go", "powershell x"])
def test_a_start_for_windows_is_not_used_on_ubuntu(small, start):
    found = read(small(f'start = "{start}"'), "ubuntu")
    assert found.start == "" and "[ubuntu]" in "".join(found.notes)


def test_a_start_that_works_on_both_is_used_on_both(small):
    found = read(small('start = "python -m small"'), "ubuntu")
    assert found.start == "python -m small" and not found.notes


@pytest.mark.parametrize(
    ("settings", "words"),
    [
        ("[ubuntu]\nstrat = 'x'", r"\[ubuntu\].*strat"),
        ("[ubuntu]\nname = 'x'", r"\[ubuntu\].*name"),
        ("[ubuntu]\ngroups = 'x'", "must be a list"),
        ("[ubuntu]\nlibraries = ['../x']", "libraries"),
        ("[ubuntu.needs]\nx = 1", "don't know"),
        ("ubuntu = 'x'", "must be a part of its own"),
        ("libraries = ['a']", "don't know"),
    ],
)
def test_a_mistake_in_the_ubuntu_part_is_named_also_when_packing_for_windows(small, settings, words):
    folder = small(settings)
    for system in ("windows", "ubuntu"):
        with pytest.raises(Problem, match=f"(?s){words}"):
            read(folder, system)


def test_the_start_file_of_ubuntu_has_another_name(small):
    folder = small("[ubuntu]\nstart = 'x'", **{"Start small.cmd": "x"})
    assert "Start small.cmd" in files(read(folder, "ubuntu")).names
    with pytest.raises(Problem, match="Start small.cmd"):
        files(read(folder))
    (folder / "Start small.cmd").rename(folder / "Start small.sh")
    assert "Start small.sh" in files(read(folder)).names
    with pytest.raises(Problem, match="Start small.sh"):
        files(read(folder, "ubuntu"))


def test_a_project_that_was_opened_can_be_packed_again(small):
    folder = small("", **{"Start small.sh": "x", "Start small.cmd": "x", ".opened_by_bindle": "x"})
    for system in ("windows", "ubuntu"):
        assert not [name for name in files(read(folder, system)).names if "tart" in name]


# ---------------------------------------------------------------- Names and line ends


def said(folder, names=None):
    found = read(folder, "ubuntu")
    return "\n".join(differences(found, files(found).names if names is None else names))


def test_a_healthy_project_has_nothing_to_say(small):
    code = 'open("models/a.bin")\nprint("\\n", "Models are fine", "A.txt")\n'
    assert said(small("", **{"src/small/a.py": code, "go.sh": "#!/bin/sh\necho\n"})) == ""


def test_a_name_with_other_big_letters_is_found(small):
    text = said(small("", **{"src/small/a.py": 'x = 1\nopen("Models/a.bin")\nopen("A.BIN")\n'}))
    assert "src/small/a.py:2" in text and "Models/a.bin" in text and "models/a.bin" in text
    assert "src/small/a.py:3" in text


def test_a_path_with_the_slashes_of_windows_is_found(small):
    text = said(small("", **{"src/small/a.py": 'open("models\\\\a.bin")\nopen(r"models\\a.bin")\n'}))
    assert "a.py:1" in text and "a.py:2" in text


def test_line_ends_of_windows_in_a_script(small):
    crlf = "#!/bin/sh\r\necho\r\n"
    text = said(small("", **{"go.sh": crlf, "tool": crlf, "x.py": crlf, "notes.txt": "a\r\n"}))
    assert "go.sh" in text and "tool" in text and ".gitattributes" in text
    assert "x.py" not in text and "notes.txt" not in text


def test_the_start_script_must_have_the_line_ends_of_ubuntu(small):
    folder = small("[ubuntu]\nstart = './go.sh --fast'", **{"go.sh": "#!/bin/sh\r\necho\r\n"})
    with pytest.raises(Problem, match=r"(?s)go.sh.*Why:.*Next:"):
        said(folder)


def test_a_start_script_that_does_not_come_along(small):
    with pytest.raises(Problem, match=r"(?s)gone.sh.*Next:"):
        said(small("[ubuntu]\nstart = './gone.sh'"))


def test_two_names_that_windows_takes_for_one(small):
    text = said(small(""), ["src/A.txt", "src/a.txt"])
    assert "src/A.txt" in text and "src/a.txt" in text


def test_git_and_the_disk_write_a_name_differently(small):
    assert "MODELS/a.bin" in said(small(""), ["MODELS/a.bin"])


def test_a_name_that_is_too_long_for_ubuntu(small):
    """Windows counts letters, Ubuntu counts bytes. A Japanese letter has three."""
    folder = small("")
    assert said(folder, ["n" * 255]) == ""
    for name in ("日" * 86, "日" * 82):  # The second is too long while it is copied.
        with pytest.raises(Problem, match="(?s)too long.*Next:"):
            said(folder, [f"src/{name}"])
