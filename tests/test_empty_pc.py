"""Does the test tool notice programs that cheat? Without this, its "none" means nothing."""

import json
import os
import sys

import pytest

pytestmark = pytest.mark.skipif(os.name != "nt", reason="The tool is for Windows.")
if os.name == "nt":
    import empty_pc


@pytest.fixture
def pc(tmp_path):
    found = empty_pc.EmptyPC(tmp_path / "pc")
    yield found
    found.close()


def test_it_is_empty(pc):
    pc.nothing_in_sight()
    code, said, _ = pc.run("set", 20)
    assert code == 0 and "UV_" not in said and "PYTHON" not in said and "VIRTUAL_ENV" not in said
    assert os.environ["USERPROFILE"].lower() not in said.lower().replace(str(pc.place).lower(), "")


def test_a_program_that_asks_a_proxy_is_seen_and_refused(pc):
    pc.run("curl.exe -s -m 5 http://example.org/secret & curl.exe -s -m 5 https://example.org/", 30)
    seen = "\n".join(pc.internet())
    assert "GET http://example.org/secret" in seen and "CONNECT example.org:443" in seen


def test_a_program_that_goes_around_the_proxy_is_seen(pc):
    """192.0.2.1 is an address for examples. Nobody is there."""
    pc.run("curl.exe -s -m 2 --noproxy * http://192.0.2.1:81/", 30)
    assert pc.internet() == ["Windows: a connection to 192.0.2.1, door 81"]


@pytest.mark.parametrize(
    ("code", "seen"),
    [
        ("socket.create_connection(('192.0.2.1', 80), 1)", "192.0.2.1"),
        ("socket.getaddrinfo('example.org', 443)", "example.org"),
        ("socket.gethostbyname('example.org')", "example.org"),
        ("socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b'x', ('192.0.2.1', 53))", "192.0.2.1"),
        # This PC itself is allowed.
        ("s = socket.create_server(('127.0.0.1', 0)); socket.create_connection(s.getsockname())", ""),
        ("socket.getaddrinfo('localhost', 80)", ""),
    ],
)
def test_python_is_refused_and_written_down(pc, code, seen):
    program = pc.place / "cheat.py"
    program.write_text(f"{empty_pc.WATCH}\nimport socket\n{code}\nprint('GOT THROUGH')\n", encoding="utf-8")
    _, said, _ = pc.run(f'"{sys.executable}" -S "{program}"', 30)
    assert ("GOT THROUGH" in said) == (not seen), said
    assert len(pc.internet()) == bool(seen) and seen in "".join(pc.internet())
    assert any("python" in each.lower() for each in pc.programs)


def test_a_program_that_never_ends_is_stopped(pc):
    code, _, seconds = pc.run("ping -t 127.0.0.1", 1)
    assert code and seconds < 10


def test_the_hidden_folders_come_back(tmp_path):
    (tmp_path / "a").mkdir()
    with pytest.raises(ZeroDivisionError), empty_pc._hidden([tmp_path / "a"]):
        assert not (tmp_path / "a").exists()
        raise ZeroDivisionError
    assert (tmp_path / "a").exists()


def test_a_trace_of_the_first_pc_is_found(tmp_path):
    place = tmp_path / ".venv" / "Lib"
    place.mkdir(parents=True)
    (place / "good.pth").write_text("C:\\other")
    (place / "bad.pth").write_text("c:\\First\\project\\src")
    (place / "direct_url.json").write_text(json.dumps({"url": "file:///C:/first/project"}))
    found = empty_pc._traces(tmp_path, [empty_pc.Path("C:\\first\\project")])
    assert found == [".venv/Lib/bad.pth", ".venv/Lib/direct_url.json"]


def test_the_room_counts_a_file_with_two_names_once(tmp_path):
    (tmp_path / "a").write_bytes(b"x" * 5000)
    os.link(tmp_path / "a", tmp_path / "b")
    (tmp_path / "c").write_bytes(b"x")
    assert empty_pc._room(tmp_path) == 3 * 4096


def test_a_file_that_gets_its_second_name_while_it_counts(tmp_path, monkeypatch):
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
    (tmp_path / "a" / "x").write_bytes(b"x")
    real, linked = os.stat, []

    def stat(path, *more, **others):
        found = real(path, *more, **others)
        if str(path).endswith("x") and not linked:
            linked.append(True)
            os.link(tmp_path / "a" / "x", tmp_path / "b" / "x")
        return found

    monkeypatch.setattr(empty_pc.os, "stat", stat)
    assert empty_pc._room(tmp_path) == 4096


def test_only_a_clean_report_is_good():
    def report(**more):
        return empty_pc.Report("x", **{"opened": True, "works": True, "promised": 9, "fullest": 9, **more})

    assert report().good
    for bad in ({"opened": False}, {"works": False}, {"fullest": 10}, {"internet": ["x"]},
                {"strangers": ["x"]}, {"traces": ["x"]}):  # fmt: skip
        assert not report(**bad).good
