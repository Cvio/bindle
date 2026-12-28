"""Reading a project, and choosing its files."""

import os
import subprocess

import pytest
from helpers import project

from bindle import Problem
from bindle import project as projects
from bindle.files import long


def test_without_settings_it_makes_good_guesses(tmp_path):
    found = projects.read(project(tmp_path / "small"))
    assert (found.name, found.python, found.groups, found.start) == ("small", "3.12", (), "")


def test_the_settings_win(tmp_path):
    folder = project(
        tmp_path / "small",
        settings='name = "My App"\npython = "3.13"\ngroups = ["dev"]\nstart = "go.cmd"\n'
        '[needs]\nnvidia_driver = "570"\n',
    )
    found = projects.read(folder)
    assert (found.name, found.python, found.groups) == ("My App", "3.13", ("dev",))
    assert found.start == "go.cmd" and found.needs == {"nvidia_driver": "570"}


@pytest.mark.parametrize(
    ("settings", "words"),
    [
        ('nmae = "x"', "nmae"),
        ('groups = "dev"', "must be a list"),
        ('name = "../x"', "can't be a folder name"),
        ('name = "a/b"', "can't be a folder name"),
        ('name = "con"', "can't be a folder name"),
        ('optional = "cpu"', "must be a list"),
        ('start = ["a"]', "must be a text"),
        ("python = 3.10", "must be a text"),
        ('needs = "x"', "needs"),
        ('[needs]\nnvidia = "1"', "nvidia"),
        ('extras = ["../secret"]', "isn't inside"),
        ('extras = ["models/gone"]', "isn't there"),
        ("name = ", "mistake"),
    ],
)
def test_wrong_settings_are_said_in_plain_words(tmp_path, settings, words):
    with pytest.raises(Problem, match=words):
        projects.read(project(tmp_path / "small", settings=settings))


def test_a_folder_that_is_no_project(tmp_path):
    with pytest.raises(Problem, match="no pyproject.toml"):
        projects.read(tmp_path)


def test_without_uv_lock_it_says_what_why_and_which_command(tmp_path):
    folder = project(tmp_path / "small")
    (folder / "uv.lock").unlink()
    before = sorted(folder.rglob("*"))
    with pytest.raises(Problem) as error:
        projects.read(folder)
    text = str(error.value)
    assert "has no uv.lock" in text and "Why:" in text and "    uv lock\n" in text and "Git" in text
    assert sorted(folder.rglob("*")) == before  # Bindle never makes it by itself.


def test_a_project_with_only_a_requirements_txt(tmp_path):
    (tmp_path / "requirements.txt").write_text("numpy\n")
    with pytest.raises(Problem) as error:
        projects.read(tmp_path)
    text = str(error.value)
    assert "requirements.txt" in text and "Why:" in text
    assert "    uv init --bare\n" in text and "    uv add -r requirements.txt\n" in text
    assert [path.name for path in tmp_path.iterdir()] == ["requirements.txt"]


def test_a_part_of_a_workspace_points_to_the_whole(tmp_path):
    folder = project(tmp_path / "small")
    with (folder / "pyproject.toml").open("a") as more:
        more.write('[tool.uv.workspace]\nmembers = ["part"]\n')
    part = project(folder / "part", git=False)
    (part / "uv.lock").unlink()
    with pytest.raises(Problem) as error:
        projects.read(part)
    assert str(folder) in str(error.value) and "part of" in str(error.value)


@pytest.mark.parametrize("git", [True, False])
def test_it_takes_the_projects_files_and_leaves_secrets_and_rubbish(tmp_path, git):
    folder = project(tmp_path / "small", settings='extras = ["models/good"]', git=git)
    for name in (
        "new.py", ".env", "keys/server.pem", ".venv/x.py", "src/__pycache__/a.pyc" if not git else "b.py",
        "models/good/weights.bin", "models/private/mine.bin" if git else "c.py",
    ):  # fmt: skip
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("x")
    found = projects.files(projects.read(folder))
    names, secret = found.names, found.secret
    assert {"new.py", "models/good/weights.bin", "uv.lock", "src/small/__init__.py"} <= set(names)
    assert secret == [".env", "keys/server.pem"]
    wrong = ("private", ".venv", "__pycache__", ".git/", ".env")
    assert not [name for name in names if any(word in name for word in wrong)]


def test_a_secret_inside_of_an_extra_stays_out_too(tmp_path):
    folder = project(tmp_path / "small", settings='extras = ["models"]')
    (folder / "models").mkdir()
    (folder / "models" / "id_rsa").write_text("x")
    (folder / "models" / "a.bin").write_text("x")
    found = projects.files(projects.read(folder))
    assert "models/a.bin" in found.names and found.secret == ["models/id_rsa"]


@pytest.mark.parametrize(
    "name",
    [".env", ".ENV", ".env.local", ".envrc", "a/server.key", "Server.PEM", "x.pfx", "x.p12", "x.ppk",
     "x.kdbx", "id_rsa", "id_ecdsa", "id_ed25519", "keys.toml", "secrets.yaml", "secret.json",
     "credentials.json", ".netrc", "_netrc", ".pypirc", ".npmrc", ".git-credentials",
     "client_secret_12.json", ".aws/credentials"],
)  # fmt: skip
def test_these_are_secrets(name):
    assert projects.SECRET.search(name)


@pytest.mark.parametrize(
    "name", ["keys.example.toml", "keyboard.py", "secrets.py", "monkey", "environment.yml", "src/env.py"]
)
def test_these_are_not(name):
    assert not projects.SECRET.search(name)


def test_if_git_fails_nothing_private_is_packed_by_mistake(tmp_path, monkeypatch):
    """Without Git, nobody knows which files are private. So it must not guess."""
    folder = project(tmp_path / "small")
    (folder / "models").mkdir()
    (folder / "models" / "private.wav").write_text("x")
    monkeypatch.setenv("PATH", "")
    with pytest.raises(Problem, match="Git"):
        projects.files(projects.read(folder))


def test_git_does_not_lose_strange_names_and_long_paths(tmp_path):
    folder = project(tmp_path / "small")
    names = ["with space.txt", "größe/Übung.txt", "日本語/ファイル.txt", "/".join(["a_long_name"] * 25) + "/x.txt"]
    for name in names:
        file = long(folder) / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("x")
    assert set(names) <= set(projects.files(projects.read(folder)).names)


def test_a_folder_that_git_can_not_read_is_said(tmp_path, monkeypatch):
    found = projects.read(project(tmp_path / "small"))
    answer = subprocess.CompletedProcess([], 0, b"a.py\0", b"warning: could not open directory 'x/'")
    monkeypatch.setattr(projects.subprocess, "run", lambda *_a, **_k: answer)
    with pytest.raises(Problem, match="(?s)would be missing.*'x/'"):
        projects.files(found)


def test_a_project_that_git_ignores_as_a_whole(tmp_path):
    folder = project(tmp_path / "outer" / "small", git=False)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path / "outer", check=True)
    (tmp_path / "outer" / ".gitignore").write_text("small/\n")
    with pytest.raises(Problem, match="ignores"):
        projects.files(projects.read(folder))


def test_a_git_project_inside_of_the_project_is_named(tmp_path):
    folder = project(tmp_path / "small")
    project(folder / "vendor" / "other")
    found = projects.files(projects.read(folder))
    assert not [name for name in found.names if name.startswith("vendor")]
    assert found.skipped == ["vendor/other (a Git project of its own)"]


@pytest.mark.skipif(os.name != "nt", reason="A junction is a thing of Windows.")
def test_a_link_that_leads_outside_is_not_followed(tmp_path):
    folder = project(tmp_path / "small", settings='extras = ["models"]')
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "me.wav").write_text("x")
    (folder / "models").mkdir()
    (folder / "models" / "a.bin").write_text("x")
    link, goal = folder / "models" / "link", tmp_path / "private"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(goal)], check=True, capture_output=True)
    names = projects.files(projects.read(folder)).names
    assert "models/a.bin" in names and not [name for name in names if "me.wav" in name]


@pytest.mark.skipif(os.name != "nt", reason="A junction is a thing of Windows.")
def test_a_link_that_git_follows_is_named_and_left_out(tmp_path):
    """For Git, a junction is a usual folder. So it lists the files behind it."""
    folder = project(tmp_path / "small")
    (tmp_path / "private").mkdir()
    (tmp_path / "private" / "me.wav").write_text("x")
    link, goal = folder / "data", tmp_path / "private"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(goal)], check=True, capture_output=True)
    found = projects.files(projects.read(folder))
    assert "data/me.wav" not in found.names
    assert found.skipped == ["data/me.wav (a link that leads out of the project)"]


def test_files_of_an_opened_bindle_are_not_packed_again(tmp_path):
    folder = project(tmp_path / "small", git=False)
    for name in (".bindle/python/python.exe", ".opened_by_bindle"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("x")
    assert not [n for n in projects.files(projects.read(folder)).names if "bindle" in n]


def test_a_name_that_the_opener_needs_for_itself(tmp_path):
    folder = project(tmp_path / "small")
    (folder / "start SMALL.cmd").write_text("x")
    with pytest.raises(Problem, match="start SMALL.cmd"):
        projects.files(projects.read(folder))


def lock(folder, text):
    (folder / "uv.lock").write_text(text)
    return folder


@pytest.mark.parametrize(
    ("needs", "pinned", "venv", "python"),
    [
        (">=3.12", "", "", "3.12"),
        ("<3.14,>=3.11", "", "", "3.11"),  # The first number isn't the lowest one.
        ("==3.12.*", "", "", "3.12"),
        (">=3.12.4", "", "", "3.12"),
        (">3.10,!=3.11.*,<3.14", "", "", "3.10"),
        (">=3.6", "", "", "3.9"),  # The opener itself needs 3.9.
        (">=3.10", "3.13", "3.12", "3.13"),
        (">=3.10", "3.12.10", "", "3.12.10"),
        (">=3.10", "# ours\ncpython-3.13.5-windows-x86_64-none\n", "", "3.13.5"),
        (">=3.10", "", "3.12.4", "3.12"),  # What the person uses now.
        (">=3.12", "", "3.11.4", "3.12"),
    ],
)
def test_which_python(tmp_path, needs, pinned, venv, python):
    folder = lock(project(tmp_path / "small"), f'version = 1\nrequires-python = "{needs}"\n')
    if pinned:
        (folder / ".python-version").write_text(pinned)
    if venv:
        (folder / ".venv").mkdir()
        (folder / ".venv" / "pyvenv.cfg").write_text(f"home = x\nversion_info = {venv}\n")
    assert projects.read(folder).python == python


@pytest.mark.parametrize(
    ("needs", "settings", "pinned", "words"),
    [
        (">=3.12,<3.14", 'python = "3.11"', "", "doesn't fit"),
        (">=3.12", "", "3.10", "doesn't fit"),
        (">=3.12", 'python = "new"', "", "isn't a version"),
        (">=3.12", "", "pypy@3.12", "usual Python"),
        (">=3.12", "", "3.13t", "usual Python"),
        (">=3.7", 'python = "3.8"', "", "3.9"),
        ("<3.9", "", "", "3.9"),
    ],
)
def test_a_python_that_can_not_work_is_refused(tmp_path, needs, settings, pinned, words):
    folder = project(tmp_path / "small", settings=settings)
    lock(folder, f'version = 1\nrequires-python = "{needs}"\n')
    if pinned:
        (folder / ".python-version").write_text(pinned)
    with pytest.raises(Problem, match=words):
        projects.read(folder)


def test_what_does_not_come_along_is_known(tmp_path):
    folder = project(tmp_path / "small", settings='optional = ["cpu"]\ngroups = ["test"]')
    with (folder / "pyproject.toml").open("a") as more:
        more.write("[project.optional-dependencies]\ncpu = []\ncuda = []\n")
        more.write("[dependency-groups]\ndev = []\ntest = []\n")
    found = projects.read(folder)
    assert found.optional == ("cpu",) and found.not_chosen == ("group dev", "optional cuda")
