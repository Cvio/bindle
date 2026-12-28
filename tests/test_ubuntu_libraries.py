"""Parts that belong to Ubuntu itself, and that a package of Python only asks for."""

import gzip
import hashlib
import io
import struct
import zipfile

import pytest
from helpers import project, wheel
from test_ubuntu_open import opening

import bindle.ubuntu_libraries as libraries
from bindle import Problem
from bindle.project import read
from bindle.wheels import Wheel


def stanza(name, depends="", provides="", content=b"", version="1.0"):
    return (
        f"Package: {name}\nArchitecture: amd64\nVersion: {version}\nInstalled-Size: 100\nDepends: {depends}\n"
        + (f"Provides: {provides}\n" if provides else "")
        + f"Filename: pool/{name}_{version}_amd64.deb\nSize: {len(content)}\n"
        f"SHA256: {hashlib.sha256(content).hexdigest()}\nDescription: x\n more: text\n"
    )


@pytest.fixture
def archive(monkeypatch):
    """A made-up archive of Ubuntu. `pages` is what stands where."""
    pages: dict[str, bytes] = {}
    top = libraries.ARCHIVE

    def add(release, *stanzas, part="main", pocket=""):
        address = f"{top}/dists/{release}{pocket}/{part}/binary-amd64/Packages.gz"
        pages[address] = gzip.compress("\n".join(stanzas).encode())

    def urlopen(address, timeout=0):
        address = getattr(address, "full_url", address)
        if address not in pages:
            raise OSError(f"no internet: {address}")
        answer = io.BytesIO(pages[address])
        answer.headers = {}
        return answer

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    for release in libraries.RELEASES.values():
        for pocket in ("", "-updates"):
            for part in ("main", "universe"):
                add(release, part=part, pocket=pocket)
        for name in ("libportaudio2", "libjack0", "libasound2t64", "libnew1"):
            for version in ("1.0", "2.0"):
                pages[f"{top}/pool/{name}_{version}_amd64.deb"] = name.encode() + version.encode()
    add.pages = pages
    return add


def everywhere(archive, *stanzas, **more):
    for release in libraries.RELEASES.values():
        archive(release, *stanzas, **more)


PORTAUDIO = stanza("libportaudio2", "libasound2t64 (>= 1.0), libc6 (>= 2.34), libjack0 (>= 1) | libjack-old",
                   content=b"libportaudio21.0")  # fmt: skip
JACK = stanza("libjack0", "libc6, libstdc++6, python3, sound-tools", content=b"libjack01.0")
SOUND = stanza("libasound2t64", "libportaudio2", "libasound2 (= 1.0)", content=b"libasound2t641.0")


def test_a_library_comes_with_what_it_needs_for_each_ubuntu(tmp_path, archive):
    everywhere(archive, PORTAUDIO, part="universe")
    everywhere(archive, JACK, SOUND, stanza("libc6"), stanza("libstdc++6"), stanza("python3"))  # They are there.
    found = libraries.get(["libportaudio2"], tmp_path / "store")
    assert set(found.files) == {"22.04", "24.04", "26.04"}
    for release, names in found.files.items():
        # Not the center of Ubuntu itself. Another version of that would break programs.
        assert set(names) == {"libportaudio2", "libjack0", "libasound2t64"}
        assert names["libjack0"] == f"libraries/{release}/libjack0_1.0_amd64.deb"
    assert found.sources["libraries/22.04/libjack0_1.0_amd64.deb"].read_bytes() == b"libjack01.0"
    assert found.room == 3 * 100 * 1024  # Only one Ubuntu is unpacked.


def test_a_newer_one_from_the_updates_wins(tmp_path, archive):
    everywhere(archive, stanza("libnew1", content=b"libnew11.0"))
    everywhere(archive, stanza("libnew1", content=b"libnew12.0", version="2.0"), pocket="-updates")
    found = libraries.get(["libnew1"], tmp_path / "store")
    assert found.files["24.04"]["libnew1"].endswith("libnew1_2.0_amd64.deb")


def test_an_older_name_leads_to_the_newer_one(tmp_path, archive):
    """Ubuntu 24.04 gave many parts a new name that ends in t64."""
    everywhere(archive, SOUND.replace("Depends: libportaudio2", "Depends: "))
    assert set(libraries.get(["libasound2"], tmp_path / "store").files["24.04"]) == {"libasound2t64"}


def test_a_library_that_ubuntu_does_not_have(tmp_path, archive):
    with pytest.raises(Problem, match="(?s)Ubuntu 22.04 has no.*libportaudio.*Why:.*Next:"):
        libraries.get(["libportaudio"], tmp_path / "store")


def test_a_broken_library_is_noticed(tmp_path, archive):
    everywhere(archive, stanza("libnew1", content=b"libnew11.0"))
    for name in archive.pages:
        if name.endswith(".deb"):
            archive.pages[name] = b"libnew1BAD"
    with pytest.raises(Problem, match="came out broken"):
        libraries.get(["libnew1"], tmp_path / "store")


def test_the_second_time_needs_no_internet(tmp_path, archive):
    everywhere(archive, stanza("libnew1", content=b"libnew11.0"))
    first = libraries.get(["libnew1"], tmp_path / "store")
    archive.pages.clear()
    assert libraries.get(["libnew1"], tmp_path / "store") == first
    with pytest.raises(Problem, match="(?s)could not be downloaded.*Next:"):
        libraries.get(["libnew1"], tmp_path / "other")


def test_without_a_wish_nothing_is_asked(tmp_path, monkeypatch):
    monkeypatch.setattr("urllib.request.urlopen", lambda *_a, **_k: pytest.fail("Nobody asked for one."))
    found = libraries.get([], tmp_path)
    assert (found.files, found.sources, found.room) == ({}, {}, 0)


# ---------------------------------------------------------------- What a wheel asks for


def elf(*needed: str) -> bytes:
    """The smallest library that says which others it needs."""
    names, places = b"\0", []
    for each in needed:
        places.append(len(names))
        names += each.encode() + b"\0"
    dynamic = b"".join(struct.pack("<QQ", 1, place) for place in places)
    dynamic += struct.pack("<QQ", 5, 0x1000 + 176) + struct.pack("<QQ", 0, 0)
    start = 176 + len(names)
    head = b"\x7fELF\x02\x01\x01" + bytes(9)
    head += struct.pack("<HHIQQQIHHHHHH", 3, 62, 1, 0, 64, 0, 0, 64, 56, 2, 0, 0, 0)
    load = struct.pack("<IIQQQQQQ", 1, 4, 0, 0x1000, 0, 1 << 20, 1 << 20, 4096)
    points = struct.pack("<IIQQQQQQ", 2, 4, start, 0x1000 + start, 0, len(dynamic), len(dynamic), 8)
    return (head + load + points).ljust(176, b"\0") + names + dynamic


def test_reading_what_a_library_needs():
    assert libraries.needed_by(elf("libGL.so.1", "libc.so.6")) == ["libGL.so.1", "libc.so.6"]
    for broken in (b"", b"MZ", b"\x7fELF", elf("libGL.so.1")[:150], b"\x7fELF" + b"\xff" * 300):
        assert libraries.needed_by(broken) == []


def with_libraries(folder, name, **files):
    file = wheel(folder, name, "cp312-cp312-linux_x86_64")
    with zipfile.ZipFile(file, "a") as put:
        for inside, needed in files.items():
            put.writestr(f"{name}/{inside.replace('_so', '.so')}", elf(*needed))
    return file


def test_what_the_wheels_need_and_nobody_brings(tmp_path):
    one = with_libraries(tmp_path, "one", fast_so=["libGL.so.1", "libc.so.6", "libown.so", "libodd.so.3"])
    two = with_libraries(tmp_path, "two", libown_so=["libstdc++.so.6", "libodd.so.3"])
    found = libraries.not_brought({one.name: one, two.name: two})
    # A desktop has libGL, but a server doesn't. Nobody has libodd.
    assert found == {"libodd.so.3": "one"}


def test_a_package_that_loads_a_part_by_itself_is_known(tmp_path):
    folder = project(tmp_path / "small", settings="", git=False)
    found = [Wheel("sounddevice", "0.5", "s.whl", "https://x", "", 1), Wheel("a", "1", "a.whl", "https://x", "", 1)]
    note = "".join(libraries.notes(read(folder, "ubuntu"), found))
    assert "sounddevice" in note and "[ubuntu]" in note and 'libraries = ["libportaudio2"]' in note
    (folder / "bindle.toml").write_text('[ubuntu]\nlibraries = ["libportaudio2"]')
    assert not libraries.notes(read(folder, "ubuntu"), found)
    assert libraries.loads(found) == {"portaudio": ["libportaudio.so.2", "sounddevice"]}


def test_each_part_that_is_known_by_name_fits_to_the_list_of_ubuntu():
    """A wrong name would make `apt` install nothing at all."""
    for package, (name, file, ubuntu) in libraries.LOAD.items():
        assert file.startswith(f"lib{name}.so"), package
        assert opening.BY_LIBRARY[file] == ubuntu, package
