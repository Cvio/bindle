"""Small made-up projects of every kind. Each one is packed, opened, and started, or refused.

They use the real uv. The slow ones also use the internet, and the tool that plays an empty PC.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from helpers import wheel

import bindle.pack as packing
from bindle import Problem

pytestmark = pytest.mark.skipif(os.name != "nt" or not shutil.which("uv"), reason="It needs Windows and uv.")
BUILD = '[build-system]\nrequires = ["uv_build>=0.11,<0.12"]\nbuild-backend = "uv_build"\n'


def write(folder: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        file = packing.long(folder) / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
    return folder


def about(name: str, needs: str = "[]", python: str = ">=3.12", more: str = "", build: str = BUILD) -> str:
    return (
        f'[project]\nname = "{name}"\nversion = "1.0"\nrequires-python = "{python}"\n'
        f"dependencies = {needs}\n{more}\n{build}"
    )


def lock(folder: Path, *more: str) -> Path:
    done = subprocess.run(["uv", "lock", "-q", *more], cwd=folder, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return folder


def everything(folder: Path) -> dict[str, int]:
    return {str(path): path.stat().st_mtime_ns for path in folder.rglob("*")}


@pytest.fixture(scope="session")
def store(tmp_path_factory):
    """Keeps what was downloaded. With BINDLE_STORE, also for the next time."""
    return Path(os.environ.get("BINDLE_STORE") or tmp_path_factory.mktemp("store"))


@pytest.fixture
def whole_way(tmp_path, store, monkeypatch):
    """Pack it, open it on an empty PC, and run the command there. The project isn't changed."""
    from empty_pc import try_bindle

    monkeypatch.setattr(packing, "STORE", store)

    def do(folder: Path, command: str, stick: str = "stick"):
        before = everything(folder)
        plan = packing.plan(folder)
        drive = tmp_path / stick
        drive.mkdir(exist_ok=True)
        packed = packing.pack(plan, drive)
        assert everything(folder) == before
        report = try_bindle(packed.folder, tmp_path / "pc", command, project=folder)
        assert report.good, report
        return report, plan

    return do


# ---------------------------------------------------------------- Quick: only looking


@pytest.fixture
def offline(tmp_path, monkeypatch):
    monkeypatch.setenv("UV_OFFLINE", "1")
    monkeypatch.setattr(packing, "STORE", tmp_path / "store")


FLAT = '[[tool.uv.index]]\nname = "own"\nurl = "packages"\nformat = "flat"\ndefault = true\n'


def test_the_choice_of_the_real_uv(tmp_path, offline):
    """Markers, extras, groups, a folder as an index, a wheel as a file, and parts of a workspace."""
    folder = tmp_path / "my app"
    for name in ("win", "linux", "old", "new", "chosen", "other", "grouped", "ungrouped"):
        wheel(folder / "packages", name)
    wheel(folder / "single", "alone")
    needs = """["win; sys_platform == 'win32'", "linux; sys_platform == 'linux'",
        "old; python_version < '3.12'", "new; python_version >= '3.12'", "alone", "part"]"""
    more = (
        '[project.optional-dependencies]\nyes = ["chosen"]\nno = ["other"]\n'
        '[dependency-groups]\nyes = ["grouped"]\ndev = ["ungrouped"]\n'
        '[tool.uv.workspace]\nmembers = ["part"]\n[tool.uv.sources]\npart = { workspace = true }\n'
        'alone = { path = "single/alone-1.0-py3-none-any.whl" }\nlocal = { path = "local" }\n' + FLAT
    )
    write(folder, {
        "pyproject.toml": about("app", needs, ">=3.11", more), "src/app/__init__.py": "",
        ".python-version": "3.12",
        "part/pyproject.toml": about("part", '["local"]', ">=3.11",
                                     '[tool.uv.sources]\nlocal = { path = "../local" }\n'),
        "part/src/part/__init__.py": "",
        "local/pyproject.toml": about("local", python=">=3.11"), "local/src/local/__init__.py": "",
        "bindle.toml": 'optional = ["yes"]\ngroups = ["yes"]\n',
    })  # fmt: skip
    lock(folder)
    before = everything(folder)
    plan = packing.plan(folder)
    assert [w.package for w in plan.packages.wheels] == ["alone", "chosen", "grouped", "new", "win"]
    assert sorted(plan.packages.own) == [".", "local", "part"] and not plan.tools
    assert plan.project.not_chosen == ("group dev", "optional no")
    assert plan.python.startswith("3.12.") and plan.python != "3.12.0"
    assert everything(folder) == before


def test_an_old_uv_lock_is_noticed_and_the_project_stays_as_it_is(tmp_path, offline):
    wheel(tmp_path / "app" / "packages", "one")
    wheel(tmp_path / "app" / "packages", "two")
    # With "dynamic", uv would have to build it, and that leaves files behind.
    setup = '[build-system]\nrequires = []\nbuild-backend = "tool"\nbackend-path = ["."]\n'
    tool = (
        "import tomllib\nfrom pathlib import Path\nPath('LEFT BEHIND').touch()\n"
        "def prepare_metadata_for_build_editable(folder, settings=None):\n"
        "    (Path(folder) / 'app-2.0.dist-info').mkdir()\n"
        "    (Path(folder) / 'app-2.0.dist-info' / 'METADATA').write_text("
        "'Metadata-Version: 2.2\\nName: app\\nVersion: 2.0\\n' + ''.join(f'Requires-Dist: {n}\\n' for n in "
        "tomllib.loads(Path('pyproject.toml').read_text())['project']['dependencies']))\n"
        "    return 'app-2.0.dist-info'\n"
        "prepare_metadata_for_build_wheel = prepare_metadata_for_build_editable\n"
    )
    text = about("app", '["one"]', more=FLAT)
    for dynamic in (False, True):
        if dynamic:
            text = text.replace('version = "1.0"', 'dynamic = ["version"]').replace(BUILD, setup)
        folder = write(tmp_path / "app", {"pyproject.toml": text, "tool.py": tool})
        lock(folder)
        (folder / "LEFT BEHIND").unlink(missing_ok=True)
        before = everything(folder)
        project = packing.projects.read(folder)
        chosen = packing.projects.files(project)
        packing.check_lock(project, chosen, "uv")
        assert everything(folder) == before
        (folder / "pyproject.toml").write_text(text.replace('["one"]', '["one", "two"]'))
        before = everything(folder)
        with pytest.raises(Problem, match="doesn't fit pyproject.toml"):
            packing.check_lock(project, chosen, "uv")
        assert everything(folder) == before


def test_a_project_that_is_no_package_itself(tmp_path, offline):
    wheel(tmp_path / "app" / "packages", "one")
    folder = write(tmp_path / "app", {"pyproject.toml": about("app", '["one"]', more=FLAT, build="")})
    plan = packing.plan(lock(folder))
    assert plan.packages.own == [] and [w.package for w in plan.packages.wheels] == ["one"]


def test_a_package_from_outside_and_a_wrong_group_are_refused(tmp_path, offline):
    outside = {"pyproject.toml": about("outside"), "src/outside/__init__.py": ""}
    write(tmp_path / "outside", outside)
    source = '[tool.uv.sources]\noutside = { path = "../outside" }\n'
    folder = write(tmp_path / "app", {"pyproject.toml": about("app", '["outside"]', more=source)})
    with pytest.raises(Problem, match="outside of its folder"):
        packing.plan(lock(folder))
    write(folder, {"pyproject.toml": about("app"), "bindle.toml": 'groups = ["nope"]'})
    with pytest.raises(Problem, match="(?s)bindle.toml.*nope"):
        packing.plan(lock(folder))


# ---------------------------------------------------------------- Slow: the whole way


@pytest.mark.slow
def test_way_markers_extras_groups_and_all_kinds_of_sources(tmp_path, whole_way):
    folder = tmp_path / "app"
    wheel(folder / "single", "alone")
    address = "https://files.pythonhosted.org/packages/b7/ce/149a00dd41f10bc29e5921b496af8b574d8413afcd5e30dfa0ed46c2cc5e/six-1.17.0-py2.py3-none-any.whl"  # noqa: E501
    more = (
        '[project.optional-dependencies]\nsound = ["soundfile"]\nweb = ["flask"]\n'
        '[dependency-groups]\nmore = ["pluggy"]\ndev = ["pytest"]\n'
        '[tool.uv.sources]\nalone = { path = "single/alone-1.0-py3-none-any.whl" }\n'
        f'local = {{ path = "libs/local" }}\nsix = {{ url = "{address}" }}\n'
    )
    needs = """["numpy", "six", "alone", "local", "uvloop; sys_platform != 'win32'", "colorama"]"""
    write(folder, {
        "pyproject.toml": about("app", needs, more=more), "src/app/__init__.py": "answer = 42\n",
        "libs/local/pyproject.toml": about("local", build='[build-system]\nrequires = ["setuptools"]\n'
                                           'build-backend = "setuptools.build_meta"\n'),
        "libs/local/src/local/__init__.py": "",
        "models/a.bin": "model", ".env": "TOP-SECRET", "models/.env": "TOP-SECRET",
        "bindle.toml": 'name = "My App"\noptional = ["sound"]\ngroups = ["more"]\nextras = ["models"]\n'
                       'start = "go.cmd"\n',
        "go.cmd": "@echo off\nuv run python go.py\n",
        "go.py": "import app, numpy, six, alone, local, soundfile, pluggy, colorama, sys, importlib.util as u\n"
                 "assert not any(map(u.find_spec, ('flask', 'pytest', 'uvloop')))\n"
                 "print('WORKS', app.answer, open('models/a.bin').read(), sys.prefix)\n",
    })  # fmt: skip
    report, _ = whole_way(lock(folder), "")  # Its own Start file.
    assert "WORKS 42 model" in report.said and str(tmp_path / "pc").lower() in report.said.lower()
    for place in ("stick", "pc"):
        assert not [p for p in (tmp_path / place).rglob("*") if p.is_file() and b"TOP-SECRET" in p.read_bytes()]


@pytest.mark.slow
def test_way_workspace(tmp_path, whole_way):
    """One project with three packages, and each is built with another tool."""
    more = (
        '[tool.uv.workspace]\nmembers = ["live", "reference"]\n[tool.uv.sources]\n'
        "live = { workspace = true }\nreference = { workspace = true }\n"
    )
    hatch = '[build-system]\nrequires = ["hatchling"]\nbuild-backend = "hatchling.build"\n'
    folder = write(tmp_path / "app", {
        "pyproject.toml": about("app", '["live"]', more=more), "src/app/__init__.py": "",
        "live/pyproject.toml": about("live", '["reference"]', build=hatch), "live/src/live/__init__.py": "",
        "reference/pyproject.toml": about("reference", build="").replace(
            'version = "1.0"', 'dynamic = ["version"]')
            + '[tool.setuptools.dynamic]\nversion = { attr = "reference.version" }\n',
        "reference/src/reference/__init__.py": "version = '3.4'\n",
    })  # fmt: skip
    command = "python -c \"import app, live, reference; print('WORKS', reference.version)\""
    report, plan = whole_way(lock(folder), command)
    assert "WORKS 3.4" in report.said and len(plan.packages.own) == 3
    # If a building tool were missing, would the try-out notice it?
    plan_ = packing.plan(folder)
    tools = {w.file: packing.STORE / w.file for w in plan_.tools if w.package != "editables"}
    assert len(tools) == len(plan_.tools) - 1
    python, uv = packing._python("uv", plan_.python), packing._uv_to_carry(shutil.which("uv"))
    with pytest.raises(Problem, match="(?s)try-out failed.*editables"):
        packing.try_out(folder, plan_.files.names, plan_.packages.own, uv, python, tools)


@pytest.mark.slow
@pytest.mark.parametrize(
    ("needs", "pin", "version"),
    [(">=3.9", "", "3.9."), (">=3.10,<3.12", "", "3.10."), (">=3.10", "3.11.9", "3.11.9"),
     (">=3.13", "", "3.13."), (">=3.10", "3.14", "3.14.")],
)  # fmt: skip
def test_way_python(tmp_path, whole_way, needs, pin, version):
    files = {"pyproject.toml": about("app", '["markupsafe"]', needs), "src/app/__init__.py": ""}
    folder = write(tmp_path / "app", files | ({".python-version": pin} if pin else {}))
    command = 'python -c "import app, markupsafe._speedups, sys; print(sys.version)"'
    report, plan = whole_way(lock(folder), command)
    assert plan.python.startswith(version) and f"\n{plan.python} " in report.said


@pytest.mark.slow
def test_way_names(tmp_path, whole_way):
    deep = "/".join(["a_long_name_of_a_folder"] * 5)
    folder = write(tmp_path / "Mein größtes Projekt 日本 & (more)", {
        "pyproject.toml": about("app"), "src/app/__init__.py": "",
        "bindle.toml": 'name = "Größe 日本"\nstart = "los geht\'s ü.cmd"\n',
        "los geht's ü.cmd": "@echo off\r\nchcp 65001 >nul\r\npython \"größe\\日本 語.py\"\r\n",
        "größe/日本 語.py": f"import app; print('WORKS', open('{deep}/end.txt').read())",
        f"{deep}/end.txt": "deep",
    })  # fmt: skip
    report, _ = whole_way(lock(folder), "", stick="Stick mit Übung & 日本 (1)")
    assert "WORKS deep" in report.said


@pytest.mark.slow
def test_way_refused(tmp_path, store, monkeypatch):
    """From Git, only source code, code for a compiler, and only for another system."""
    monkeypatch.setattr(packing, "STORE", store)
    for needs, words in (
        ('["iniconfig @ git+https://github.com/pytest-dev/iniconfig@v2.0.0"]', "from Git"),
        ('["docopt"]', "only has source code"),
        ('["uvloop"]', "other systems"),
        ('["numpy==2.0.0"]', "only has source code for this Python"),
    ):
        folder = write(tmp_path / "app", {"pyproject.toml": about("app", needs, ">=3.13"), "src/app/a.py": ""})
        with pytest.raises(Problem, match=words):
            packing.plan(lock(folder))
    monkeypatch.setattr(packing, "fetch", lambda *_: pytest.fail("Too late."))
    build = '[build-system]\nrequires = ["setuptools", "cython"]\n'
    folder = write(tmp_path / "app", {"pyproject.toml": about("app", build=build)})
    with pytest.raises(Problem, match="compiler"):
        packing.plan(lock(folder))


@pytest.mark.slow
def test_way_second_index(tmp_path, store, monkeypatch):
    """PyTorch with CUDA, or without. Only the choice, because it has 3 GB."""
    monkeypatch.setattr(packing, "STORE", store)
    more = (
        '[project.optional-dependencies]\ncpu = ["torch==2.8.0"]\ncuda = ["torch==2.8.0"]\n'
        '[tool.uv]\nconflicts = [[{ extra = "cpu" }, { extra = "cuda" }]]\n[tool.uv.sources]\n'
        'torch = [{ index = "cpu", extra = "cpu" }, { index = "cuda", extra = "cuda" }]\n'
        '[[tool.uv.index]]\nname = "cpu"\nurl = "https://download.pytorch.org/whl/cpu"\nexplicit = true\n'
        '[[tool.uv.index]]\nname = "cuda"\nurl = "https://download.pytorch.org/whl/cu128"\nexplicit = true\n'
    )
    folder = write(tmp_path / "app", {"pyproject.toml": about("app", python="==3.12.*", more=more)})
    lock(folder)
    for part, version, least, most in (("cpu", "2.8.0+cpu", 1e8, 1e9), ("cuda", "2.8.0+cu128", 2e9, 5e9)):
        write(folder, {"bindle.toml": f'optional = ["{part}"]'})
        plan = packing.plan(folder)
        torch = next(w for w in plan.packages.wheels if w.package == "torch")
        assert torch.version == version and least < torch.size < most
        assert plan.packages.nvidia == (["torch 2.8.0+cu128"] if part == "cuda" else [])
    write(folder, {"bindle.toml": 'optional = ["cpu", "cuda"]'})
    with pytest.raises(Problem, match="only one of them"):
        packing.plan(folder)


@pytest.mark.slow
def test_way_requirements(tmp_path, whole_way):
    """The commands in the kind message really make a project that can be packed."""
    folder = write(tmp_path / "app", {"requirements.txt": "colorama\n", "go.py": "import colorama"})
    with pytest.raises(Problem) as error:
        packing.plan(folder)
    commands = [line.strip() for line in str(error.value).splitlines() if line.startswith("    uv ")]
    assert len(commands) == 2
    for command in commands:
        subprocess.run(command.split(), cwd=folder, check=True, capture_output=True)
    shutil.rmtree(folder / ".venv", ignore_errors=True)
    whole_way(folder, "python go.py")


# ---------------------------------------------------------------- Slow: a whole life


def opener(packed: Path, home: Path) -> subprocess.Popen:
    settings = {**os.environ, "BINDLE_NO_PAUSE": "1", "PYTHONUTF8": "1"}
    return subprocess.Popen(
        [packed / "tools" / "python" / "python.exe", "-X", "utf8", packed / "tools" / "open_bindle.py",
         "--yes", "--to", home], env=settings, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        encoding="utf-8",
    )  # fmt: skip


def kill_when(process: subprocess.Popen, there) -> None:
    """End it at once, as if the power failed, when something exists."""
    import time

    for _ in range(12000):
        if there():
            assert process.poll() is None, "It was ready too early, so this test shows nothing."
            subprocess.run(["taskkill", "/f", "/t", "/pid", str(process.pid)], capture_output=True)
            process.wait()
            return
        if process.poll() is not None:
            raise AssertionError(process.stdout.read())
        time.sleep(0.005)
    raise AssertionError("It never came so far.")


@pytest.mark.slow
def test_way_life(tmp_path, store):
    """Killed while packing and opening, opened twice, changed by a person, and brought up to date."""
    import sys

    folder = write(tmp_path / "app", {
        "pyproject.toml": about("app", '["markupsafe"]'), "src/app/__init__.py": "version = 1\n",
        "old.txt": "old", "notes.txt": "from the project",
    })  # fmt: skip
    lock(folder)
    drive, home = tmp_path / "stick", tmp_path / "home"
    drive.mkdir()
    packed, target = drive / "Bindle app", home / "app"
    settings = {**os.environ, "BINDLE_STORE": str(store)}
    command = [sys.executable, "-m", "bindle", "pack", str(folder), str(drive)]

    packing_ = subprocess.Popen(command, env=settings, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                encoding="utf-8")  # fmt: skip
    kill_when(packing_, lambda: (packed / "tools" / "python" / "Lib").exists())
    assert (packed / "UNFINISHED").exists() and not (packed / "bindle.json").exists()
    done = subprocess.run(command, env=settings, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert "aren't from Bindle" not in done.stdout and not list(packed.rglob("*" + packing.PART))

    for moment in (".bindle/python-*/Lib/json", ".bindle/cache", ".bindle/new/Start app.cmd"):
        found = lambda moment=moment: list(target.glob(moment))  # noqa: E731
        kill_when(opener(packed, home), found)
    process = opener(packed, home)
    assert "Done!" in process.communicate()[0]
    ask = [target / ".venv" / "Scripts" / "python.exe", "-c",
           "import app, sys, importlib.util as u; print(app.version, bool(u.find_spec('markupsafe')),"
           " bool(u.find_spec('colorama')))"]  # fmt: skip
    assert subprocess.run(ask, capture_output=True, text=True).stdout.split() == ["1", "True", "False"]
    said = opener(packed, home).communicate()[0]
    assert "there already" in said and "4 of 4" not in said

    (target / "notes.txt").write_text("mine")
    (target / "diary.txt").write_text("mine")
    write(folder, {"pyproject.toml": about("app", '["colorama"]'), "src/app/__init__.py": "version = 2\n",
                   "notes.txt": "newer"})  # fmt: skip
    (folder / "old.txt").unlink()
    lock(folder)
    assert subprocess.run(command, env=settings, capture_output=True).returncode == 0
    said = opener(packed, home).communicate()[0]
    assert "Done!" in said and "notes.txt" in said
    assert subprocess.run(ask, capture_output=True, text=True).stdout.split() == ["2", "False", "True"]
    assert (target / "notes.txt").read_text() == (target / "diary.txt").read_text() == "mine"
    assert not (target / "old.txt").exists()
    assert [p.read_text() for p in target.glob("Newer files*/notes.txt")] == ["newer"]
