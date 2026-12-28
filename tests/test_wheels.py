"""Choosing the right wheels for the other PC, and getting them safely."""

import http.client
import urllib.error

import pytest
from helpers import entry, project, wheel

from bindle import Problem
from bindle import project as projects
from bindle import wheels as wheel_code
from bindle.wheels import Target, building_tools, choose, fetch


@pytest.fixture
def chosen(tmp_path, monkeypatch):
    """Choose from a list that uv could have given."""
    count = iter(range(99))

    def do(listed, python="3.12.10", **settings):
        folder = project(tmp_path / f"small{next(count)}", **settings)
        monkeypatch.setattr(wheel_code, "run_uv", lambda *_: listed)
        return choose(projects.read(folder), "uv", Target(python))

    return do


def test_it_takes_the_wheel_for_windows_and_this_python(tmp_path, chosen):
    store = tmp_path / "store"
    tags = ["cp312-cp312-win_amd64", "cp313-cp313-win_amd64", "cp312-cp312-manylinux_2_28_x86_64",
            "cp312-cp312-win_arm64", "cp310-abi3-win_amd64"]  # fmt: skip
    listed = entry("fast", *(wheel(store, "fast", tag) for tag in tags)) + entry("pure", wheel(store, "pure"))
    for python, best in (("3.12.1", tags[0]), ("3.13.1", tags[1]), ("3.11.1", tags[4])):
        found = chosen(listed, python)
        assert [w.file for w in found.wheels] == [f"fast-1.0-{best}.whl", "pure-1.0-py3-none-any.whl"]


@pytest.mark.parametrize(
    ("marker", "comes"),
    [
        ("sys_platform == 'win32'", True),
        ("sys_platform == 'linux'", False),
        ("python_version < '3.12'", False),
        ("python_full_version < '3.12.4'", False),  # 3.12 alone would say yes to this one.
        ("python_full_version >= '3.12.4'", True),
        ("platform_machine == 'ARM64'", False),
    ],
)
def test_packages_for_other_systems_and_pythons_are_left_out(tmp_path, chosen, marker, comes):
    listed = entry("a", wheel(tmp_path, "a"), more=f'marker = "{marker}"')
    assert [w.package for w in chosen(listed).wheels] == (["a"] if comes else [])


def test_the_projects_own_packages_are_known(chosen):
    listed = '[[packages]]\nname="small"\ndirectory={path=".",editable=true}\n'
    listed += '[[packages]]\nname="live"\ndirectory={path="live",editable=false}\n'
    assert chosen(listed).own == [".", "live"]


def test_two_versions_of_one_package_are_refused(tmp_path, chosen):
    """uv gives this for optional parts that exclude each other, such as "cpu" and "cuda"."""
    listed = entry("a", wheel(tmp_path, "a")) + entry("a", wheel(tmp_path, "a"), version="2.0")
    listed += entry("a", wheel(tmp_path, "a", "cp312-cp312-macosx_11_0_arm64"), version="3.0")
    with pytest.raises(Problem, match="a: 1.0, 2.0, 3.0"):
        chosen(listed)


GIT = '\n[[packages]]\nname="b"\nversion="2"\nvcs={type="git",url="https://example.org/b",commit-id="1"}\n'
SOURCE = '\n[[packages]]\nname="c"\nversion="3"\nsdist={url="https://example.org/c-3.tar.gz"}\n'
ARCHIVE = '\n[[packages]]\nname="d"\nversion="4"\narchive={path="d-4.tar.gz"}\n'


def test_all_missing_packages_are_named_at_once_with_the_reason(tmp_path, chosen):
    listed = entry("a", wheel(tmp_path, "a", "cp312-cp312-win_arm64")) + GIT + SOURCE + ARCHIVE
    with pytest.raises(Problem) as error:
        chosen(listed)
    lines = {line.split()[0]: line for line in str(error.value).splitlines() if line.startswith("    ")}
    assert "other systems" in lines["a"] and "from Git" in lines["b"]
    assert "only has source code" in lines["c"] and "only has source code" in lines["d"]
    assert "Why:" in str(error.value) and "Next:" in str(error.value)
    assert "https://example.org/c-3.tar.gz" in str(error.value) and "docs/USE_UV.md" in str(error.value)


def test_a_wheel_in_the_project_and_one_with_an_address(tmp_path, chosen):
    file = wheel(tmp_path / "small0" / "w", "a")
    far = wheel(tmp_path / "far", "b")
    listed = '[[packages]]\nname="a"\nversion="1.0"\narchive={path="w/a-1.0-py3-none-any.whl",hashes={}}\n'
    listed += f'[[packages]]\nname="b"\nversion="1.0"\narchive={{url="{far.as_uri()}",hashes={{}}}}\n'
    found = chosen(listed).wheels
    assert [w.file for w in found] == [file.name, far.name] and found[0].size == file.stat().st_size
    assert set(fetch(found, tmp_path / "store")) == {file.name, far.name}
    listed = '[[packages]]\nname="a"\nversion="1.0"\narchive={path="w/gone-1.0-py3-none-any.whl"}\n'
    with pytest.raises(Problem, match="isn't there"):
        chosen(listed)


def test_a_part_outside_of_the_project_is_said(chosen):
    with pytest.raises(Problem, match="outside of its folder"):
        chosen('[[packages]]\nname="o"\ndirectory={path="../other",editable=true}\n')


def test_packages_for_nvidia_are_noticed(tmp_path, chosen):
    listed = entry("torch", wheel(tmp_path, "torch"), version="2.8.0+cu128")
    listed += entry("a", wheel(tmp_path, "a"))
    assert chosen(listed).nvidia == ["torch 2.8.0+cu128"]


def test_the_chosen_parts_are_asked_for(tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(wheel_code, "run_uv", lambda _uv, words, _folder: asked.append(words) or "")
    folder = project(tmp_path / "small", settings='groups = ["dev"]\noptional = ["cpu"]')
    choose(projects.read(folder), "uv", Target("3.12.1"))
    text = " ".join(asked[0])
    assert "--group dev" in text and "--extra cpu" in text and "--frozen" in text

    def fail(*_):
        raise Problem("error: Group `dev` is not defined")

    monkeypatch.setattr(wheel_code, "run_uv", fail)
    with pytest.raises(Problem, match=r"(?s)bindle.toml.*Group `dev`"):
        choose(projects.read(folder), "uv", Target("3.12.1"))


def test_fetching_uses_the_store(tmp_path, chosen, monkeypatch):
    found = chosen(entry("a", wheel(tmp_path, "a"))).wheels
    done = []
    places = fetch(found, tmp_path / "store", done.append)
    assert places == {"a-1.0-py3-none-any.whl": tmp_path / "store" / "a-1.0-py3-none-any.whl"}
    assert sum(done) == found[0].size
    monkeypatch.setattr(wheel_code, "_download", lambda *_: pytest.fail("It has it already."))
    assert fetch(found, tmp_path / "store") == places


def test_a_broken_file_in_the_store_is_fetched_again(tmp_path, chosen):
    found = chosen(entry("a", wheel(tmp_path, "a"))).wheels
    kept = fetch(found, tmp_path / "store")[found[0].file]
    good = kept.read_bytes()
    kept.write_bytes(b"X" + good[1:])
    fetch(found, tmp_path / "store")
    assert kept.read_bytes() == good


def test_it_asks_for_a_size_that_the_list_doesnt_say(tmp_path, chosen):
    file = wheel(tmp_path, "a")
    listed = entry("a", file).replace(f"size = {file.stat().st_size},", "")
    assert "size =" not in listed
    assert chosen(listed).wheels[0].size == file.stat().st_size


def test_a_broken_download_is_never_kept(tmp_path, chosen):
    found = chosen(entry("a", wheel(tmp_path, "a"), broken=True)).wheels
    with pytest.raises(Problem, match="came out broken"):
        fetch(found, tmp_path / "store")
    assert not list((tmp_path / "store").iterdir())


def test_a_download_that_ends_early_is_noticed_without_a_fingerprint(tmp_path):
    """PyTorch's list doesn't always have fingerprints."""
    file = wheel(tmp_path, "a")
    short = wheel_code.Wheel("a", "1.0", file.name, file.as_uri(), "", file.stat().st_size + 1)
    with pytest.raises(Problem, match="came out broken"):
        fetch([short], tmp_path / "store")
    assert not list((tmp_path / "store").iterdir())


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (urllib.error.URLError("no way"), "no internet"),
        (http.client.IncompleteRead(b"x"), "no internet"),
        (TimeoutError(), "no internet"),
        (urllib.error.HTTPError("https://x", 401, "Unauthorized", {}, None), "password"),
        (urllib.error.HTTPError("https://x", 404, "Not Found", {}, None), "isn't there any more"),
    ],
)
def test_a_failed_download_is_said_in_plain_words(tmp_path, monkeypatch, error, words):
    def fail(*_args, **_more):
        raise error

    monkeypatch.setattr(wheel_code.urllib.request, "urlopen", fail)
    gone = wheel_code.Wheel("a", "1.0", "a.whl", "https://example.org/a.whl", "", 5)
    with pytest.raises(Problem, match=words) as problem:
        fetch([gone], tmp_path / "store")
    assert "could not be downloaded" in str(problem.value) and "Next:" in str(problem.value)


def test_a_full_disk_of_this_pc_is_not_called_no_internet(tmp_path, monkeypatch):
    file = wheel(tmp_path, "a")

    def full(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(wheel_code.shutil, "copyfileobj", full)
    found = wheel_code.Wheel("a", "1.0", file.name, file.as_uri(), "", 5)
    with pytest.raises(Problem, match="is full"):
        fetch([found], tmp_path / "store")


def tools(tmp_path, monkeypatch, answer):
    folder = tmp_path / "small"
    if not folder.exists():
        project(folder)
    for name, text in (
        ("one", '[build-system]\nrequires = ["hatchling"]\n'),
        ("two", "[project]\n"),
        ("new", '[build-system]\nrequires = ["uv_build>=99"]\n'),
    ):
        (folder / name).mkdir(exist_ok=True)
        (folder / name / "pyproject.toml").write_text(text)
    monkeypatch.setattr(wheel_code, "run_uv", answer)
    own = [".", "one", "two", "new"]
    return building_tools(projects.read(folder), own, "uv", Target("3.12.1"), tmp_path / "store")


def test_the_building_tools_that_uv_doesnt_have(tmp_path, monkeypatch):
    wanted, good = [], entry("tool", wheel(tmp_path, "tool"))

    def answer(_uv, words, folder):
        if words == ["--version"]:
            return "uv 0.11.26 (abc 2026-06-30)"
        wanted.append((folder / words[-1]).read_text().splitlines())
        return good

    found = tools(tmp_path, monkeypatch, answer)
    assert wanted == [["editables", "hatchling"], ["setuptools>=40.8", "wheel"], ["uv_build>=99"]]
    assert [w.file for w in found] == ["tool-1.0-py3-none-any.whl"]  # Once, not three times.

    def offline(_uv, words, _folder):
        if words == ["--version"]:
            return "uv 0.11.26 (abc 2026-06-30)"
        raise Problem("no internet")

    assert tools(tmp_path, monkeypatch, offline) == found  # It remembers the last answer.


def test_a_package_that_must_be_compiled_is_refused(tmp_path):
    folder = project(tmp_path / "small")
    for tool in ("maturin>=1", "Cython", "scikit-build-core", "pybind11", "meson-python"):
        text = f'[build-system]\nrequires = ["setuptools", "{tool}"]\n'
        (folder / "part").mkdir(exist_ok=True)
        (folder / "part" / "pyproject.toml").write_text(text)
        with pytest.raises(Problem, match="(?s)part.*compiler"):
            building_tools(projects.read(folder), ["part"], "uv", Target("3.12.1"), tmp_path)
    for tool in ("setuptools-scm", "hatch-vcs"):
        text = f'[build-system]\nrequires = ["setuptools", "{tool}"]\n[project]\ndynamic = ["version"]\n'
        (folder / "part" / "pyproject.toml").write_text(text)
        with pytest.raises(Problem, match="(?s)part.*Git"):
            building_tools(projects.read(folder), ["part"], "uv", Target("3.12.1"), tmp_path)
