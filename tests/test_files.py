"""Copying single files."""

import pytest

from bindle import files


def test_a_copy_that_breaks_off_leaves_the_old_file_as_it_was(tmp_path):
    (tmp_path / "new").write_text("new")
    (tmp_path / "old").write_text("old")

    def stop(_):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        files.copy(tmp_path / "new", tmp_path / "old", stop)
    assert (tmp_path / "old").read_text() == "old"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["new", "old"]


def test_it_returns_the_fingerprint_of_what_it_wrote(tmp_path):
    (tmp_path / "a").write_text("abc")
    done = []
    found = files.copy(tmp_path / "a", tmp_path / "deep" / "b", done.append)
    assert found == files.fingerprint(tmp_path / "deep" / "b") == files.fingerprint(tmp_path / "a")
    assert found.startswith("ba7816bf") and done == [3]


@pytest.mark.parametrize(
    ("size", "text"), [(5, "5 bytes"), (12_345_678, "12 MB"), (4_100_000_000, "4.1 GB"), (45e9, "45 GB")]
)
def test_sizes_in_words(size, text):
    assert files.words(size) == text
