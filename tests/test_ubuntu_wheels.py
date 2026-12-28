"""Choosing the right wheels for an Ubuntu PC, on Windows."""

import zipfile

import pytest
from helpers import entry, project, wheel

from bindle import Problem
from bindle import project as projects
from bindle import wheels as wheel_code
from bindle.wheels import Target, building_tools, check_age, choose


@pytest.fixture
def chosen(tmp_path, monkeypatch):
    count = iter(range(99))

    def do(listed, python="3.12.10", system="ubuntu", lock="", **settings):
        folder = project(tmp_path / f"small{next(count)}", lock=lock, **settings)
        monkeypatch.setattr(wheel_code, "run_uv", lambda *_: listed)
        return choose(projects.read(folder, system), "uv", Target(python, system))

    return do


def test_it_takes_the_wheel_for_linux_and_this_python(tmp_path, chosen):
    store = tmp_path / "store"
    tags = ["cp312-cp312-win_amd64", "cp312-cp312-manylinux_2_36_x86_64", "cp312-cp312-musllinux_1_2_x86_64",
            "cp312-cp312-manylinux_2_28_aarch64", "cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64",
            "cp313-cp313-manylinux_2_35_x86_64", "cp312-cp312-macosx_11_0_arm64"]  # fmt: skip
    listed = entry("fast", *(wheel(store, "fast", tag) for tag in tags)) + entry("pure", wheel(store, "pure"))
    for python, best in (("3.12.1", tags[4]), ("3.13.1", tags[5])):
        found = chosen(listed, python)
        assert [w.file for w in found.wheels] == [f"fast-1.0-{best}.whl", "pure-1.0-py3-none-any.whl"]


@pytest.mark.parametrize("tag", ["manylinux_2_35", "manylinux_2_28", "manylinux2014", "manylinux2010", "manylinux1", "linux"])
def test_all_names_for_old_enough_systems_fit(tmp_path, chosen, tag):
    assert chosen(entry("a", wheel(tmp_path, "a", f"cp312-abi3-{tag}_x86_64"))).wheels


@pytest.mark.parametrize("tag", ["manylinux_2_36_x86_64", "manylinux_3_1_x86_64", "win_amd64", "musllinux_1_2_x86_64"])
def test_a_package_without_a_fitting_file_is_refused_with_the_reason(tmp_path, chosen, tag):
    with pytest.raises(Problem, match=r"(?s)no ready-made file for Ubuntu.*a 1.0.*Why:.*Next:"):
        chosen(entry("a", wheel(tmp_path, "a", f"cp312-cp312-{tag}")))


@pytest.mark.parametrize(
    ("marker", "comes"),
    [
        ("sys_platform == 'linux'", True),
        ("sys_platform == 'win32'", False),
        ("platform_system == 'Linux' and platform_machine == 'x86_64'", True),
        ("os_name == 'nt'", False),
        ("os_name == 'posix'", True),
        ("platform_machine == 'aarch64'", False),
    ],
)
def test_packages_for_other_systems_are_left_out(tmp_path, chosen, marker, comes):
    listed = entry("a", wheel(tmp_path, "a"), more=f'marker = "{marker}"')
    assert [w.package for w in chosen(listed).wheels] == (["a"] if comes else [])


def test_a_wheel_for_windows_that_the_project_names_is_no_source_code(tmp_path, chosen):
    listed = '[[packages]]\nname="a"\nversion="1.0"\narchive={path="wheels/a-1.0-py3-none-win_amd64.whl"}\n'
    with pytest.raises(Problem, match=r"(?s)a 1.0 \(it only has files for other systems.*on an Ubuntu PC"):
        chosen(listed)


def test_the_newest_fitting_file_wins(tmp_path, chosen):
    files = [wheel(tmp_path, "a", f"cp312-cp312-{t}_x86_64") for t in ("manylinux_2_17", "manylinux_2_28", "linux")]
    assert "manylinux_2_28" in chosen(entry("a", *files)).wheels[0].file


def test_a_lock_that_is_only_for_windows_is_refused(tmp_path, chosen):
    """uv then puts nothing for Linux into the list. Without a word, the bindle would be empty."""
    listed = entry("a", wheel(tmp_path, "a"), more="marker = \"sys_platform == 'win32'\"")
    lock = "supported-markers = [\"sys_platform == 'win32'\"]\n"
    with pytest.raises(Problem, match=r"(?s)uv.lock is only for other systems.*environments.*uv lock"):
        chosen(listed, lock=lock)
    assert chosen(listed, lock=lock, system="windows").wheels
    both = "supported-markers = [\"sys_platform == 'win32'\", \"sys_platform == 'linux'\"]\n"
    assert not chosen(listed, lock=both).wheels


def test_packages_for_nvidia_have_other_names_on_linux(tmp_path, chosen):
    listed = "".join(entry(name, wheel(tmp_path, name.replace("-", "_")))
                     for name in ("torch", "nvidia-cublas-cu12", "nvidia-ml-py"))
    assert chosen(listed).nvidia == ["nvidia-cublas-cu12 1.0"]
    assert chosen(listed, system="windows").nvidia == []  # As before.


def test_a_wheel_that_was_built_on_a_newer_ubuntu_is_refused(tmp_path):
    """Its name only says "linux". So look inside, which part of Linux it asks for."""
    for name, inside, fits in (
        ("linux_x86_64", b"\x7fELF GLIBC_2.35 GLIBC_2.2.5", True),
        ("linux_x86_64", b"\x7fELF GLIBC_2.17 GLIBC_2.38", False),
        ("manylinux_2_28_x86_64", b"\x7fELF GLIBC_2.38", True),  # Somebody checked that one.
    ):
        file = wheel(tmp_path / str(len(inside)) / name, "a", f"cp312-cp312-{name}")
        with zipfile.ZipFile(file, "a") as put:
            put.writestr("a/fast.so", inside)
        if fits:
            check_age({file.name: file})
        else:
            with pytest.raises(Problem, match=r"(?s)newer Ubuntu.*2.38.*Next:.*22.04"):
                check_age({file.name: file})


def test_the_building_tools_are_asked_for_ubuntu(tmp_path, monkeypatch):
    asked = []

    def uv(_uv, words, _folder):
        asked.append(" ".join(words))
        return "uv 0.1.0 (x)" if "--version" in words else ""

    monkeypatch.setattr(wheel_code, "run_uv", uv)
    folder = project(tmp_path / "small")
    for system, words in (("windows", "x86_64-pc-windows-msvc"), ("ubuntu", "x86_64-manylinux_2_35")):
        building_tools(projects.read(folder, system), ["."], "uv", Target("3.12.1", system), tmp_path / "store")
        assert words in asked[-1]
    assert len(list((tmp_path / "store").glob("tools-*.toml"))) == 2  # One must not replace the other.
