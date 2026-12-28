"""The whole way from this PC to a real, empty Ubuntu. Slow, and only with a WSL made for it.

Set BINDLE_TEST_UBUNTU to the names, such as "bindle-test-2204 bindle-test-2404". The page
docs/EMPTY_PC.md shows how to make one. Without that, these tests are skipped.
"""

import os
import sys
from pathlib import Path

import pytest
from helpers import project

from bindle.pack import pack, plan

sys.path.insert(0, str(Path(__file__).parents[1] / "tools"))
from empty_ubuntu import EmptyUbuntu  # noqa: E402

NAMES = os.environ.get("BINDLE_TEST_UBUNTU", "").split()
pytestmark = [pytest.mark.slow, pytest.mark.skipif(not NAMES, reason="BINDLE_TEST_UBUNTU isn't set")]

GO = """#!/bin/sh
python -c "import small, markupsafe._speedups; print('answer', small.answer)"
"""
# For a story of several steps in one home. $stick is the drive, and everything runs as the person.
STORY = r"""
umount -l /mnt/wslg /mnt/wsl /tmp/.X11-unix 2>/dev/null
cat > /bindle-test/story.sh
chmod 644 /bindle-test/story.sh
setpriv --reuid 1000 --regid 1000 --init-groups env -i HOME=/home/tester USER=tester TERM=dumb \
  LANG=C.UTF-8 PATH=/usr/local/bin:/usr/bin:/bin stick=/media/tester/STICK/both bash /bindle-test/story.sh 2>&1
"""


@pytest.fixture(scope="module")
def bindles(tmp_path_factory):
    """Two versions of a small program, each packed for Ubuntu. The second one lost a file."""
    top = tmp_path_factory.mktemp("way")
    folder = project(top / "small")
    text = (folder / "pyproject.toml").read_text()
    (folder / "pyproject.toml").write_text(text.replace("[build", 'dependencies = ["markupsafe==3.0.3"]\n[build', 1))
    (folder / "bindle.toml").write_text('name = "My small app"\nstart = "./go.sh"\n')
    (folder / "go.sh").write_text(GO, newline="\n")
    (folder / "notes.txt").write_text("one")
    (folder / "old.txt").write_text("old")
    (folder / "uv.lock").unlink()
    os.system(f'uv lock --quiet --directory "{folder}"')
    both = top / "both"
    for name in ("first", "second"):
        (both / name).mkdir(parents=True)
        pack(plan(folder, system="ubuntu"), both / name)
        (folder / "old.txt").unlink(missing_ok=True)
        (folder / "notes.txt").write_text("two")
        (folder / "src/small/__init__.py").write_text("answer = 43\n")
    return both


@pytest.fixture(params=NAMES)
def lab(request):
    return EmptyUbuntu(request.param)


@pytest.mark.parametrize("kind", ["exfat", "vfat"])
def test_the_whole_way(bindles, lab, kind):
    report = lab.run(next((bindles / "first").iterdir()), kind=kind)
    assert report.good, str(report)
    assert "answer 42" in report.said and "Done!" in report.said


@pytest.mark.parametrize("command", [
    "python -c 'import socket; socket.create_connection((\"1.1.1.1\", 80), 3)' || true",
    "python -c 'import socket; socket.create_connection((\"2606:4700:4700::1111\", 80), 3)' || true",
    "python -c 'import socket; socket.gethostbyname(\"example.org\")' || true",
], ids=["IPv4", "IPv6", "a name"])  # fmt: skip
def test_the_lab_counts_a_program_that_tries(bindles, command):
    report = EmptyUbuntu(NAMES[0]).run(next((bindles / "first").iterdir()), command)
    assert int(report.facts["tries"]) > 0, str(report)
    assert len(report.wrong) == 1 and "reach the internet" in report.wrong[0]


def test_the_lab_notices_a_program_that_fails(bindles):
    report = EmptyUbuntu(NAMES[0]).run(next((bindles / "first").iterdir()), "exit 7")
    assert report.wrong == ["the program failed"], str(report)


def tell(lab, bindles, story: str, kind: str = "exfat") -> str:
    lab.bring(bindles, kind)
    done = lab.root("unshare", "-n", "-m", "sh", "-c", STORY, input=story.encode(), capture_output=True)
    return done.stdout.decode("utf-8", "replace")


def test_a_person_answers_the_questions(bindles, lab):
    said = tell(lab, bindles, r"""
cd "$stick/first/"* || exit
printf '\ny\n' | sh open-me.sh --to "$HOME/My 100% \$places"
cd ~ && "$HOME/My 100% \$places/My small app/Start My small app.sh"
cat ~/.local/share/applications/*.desktop
echo "left: $(ls -A ~/My*/)"
""")
    assert "Press Enter to go on" in said and "It is in the menu now" in said and "answer 42" in said
    assert "Exec=sh " in said and "Terminal=true" in said and "left: My small app\n" in said


def test_killed_at_many_moments_and_opened_again(bindles, lab):
    said = tell(lab, bindles, r"""
cd "$stick/first/"*
for wait in 0.05 0.2 0.5 0.8 1.2 1.6 2; do
  setsid sh open-me.sh --yes > /dev/null 2>&1 &
  sleep $wait; kill -9 -- -$! 2>/dev/null; wait $! 2>/dev/null
done
sh open-me.sh --yes | grep Done!
"$HOME/Bindle/My small app/Start My small app.sh"
echo "left: $(ls -A ~/Bindle)"; echo "inside: $(ls -A ~/Bindle/*/ | tr '\n' ' ')"
""")
    assert "Done!" in said and "answer 42" in said and "left: My small app\n" in said
    assert "bindle-part" not in said, said


def test_a_newer_version_and_the_work_of_the_person(bindles, lab):
    said = tell(lab, bindles, r"""
cd "$stick/first/"*; sh open-me.sh --yes > /dev/null; app="$HOME/Bindle/My small app"
echo mine > "$app/notes.txt"; echo work > "$app/work.txt"
sh open-me.sh --yes | grep -E "nothing to do|You changed"
cd "$stick/second/"*; sh open-me.sh --yes | grep -E "brought up to date|You changed"
echo "notes: $(cat "$app/notes.txt"), work: $(cat "$app/work.txt"), old: $(ls "$app/old.txt" 2>&1 | wc -l)"
"$app/Start My small app.sh"
rm -rf "$app/src" "$app/.venv/lib/python3.12/site-packages/markupsafe"
sh open-me.sh --yes | grep Done!; "$app/Start My small app.sh"
""")
    assert "brought up to date" in said and "You changed" in said
    assert "notes: mine, work: work, old: 1" in said
    assert said.count("answer 43") == 2, said


def test_what_goes_wrong_is_said_clearly(bindles, lab):
    said = tell(lab, bindles, r"""
cp -r "$stick/first/"* /tmp/broken; cd /tmp/broken
printf x >> wheels/markupsafe*.whl; echo "--- wheel"; sh open-me.sh --yes; echo "code $?"
head -c 100000 "$stick"/first/*/tools/python.tar.gz > tools/python.tar.gz
echo "--- python"; sh open-me.sh --yes; echo "code $?"
rm bindle.json; cp "$stick"/first/*/tools/python.tar.gz tools/
echo "--- half"; sh open-me.sh --yes; echo "code $?"; cd /; rm -rf /tmp/broken
rm -rf ~/Bindle; mkdir -p ~/Bindle/"My small app"; echo x > ~/Bindle/"My small app"/x; cd "$stick/first/"*
echo "--- foreign"; sh open-me.sh --yes; echo "code $?"
echo "--- place"; sh open-me.sh --yes --to=/usr/x; echo "code $?"
echo "left: $(ls -A ~/Bindle) $(find ~ -type f | wc -l)"
""")
    assert said.count("That didn't work.") == 5 and said.count("Next:") >= 5 and said.count("code 1") == 5, said
    assert "I can't write into /usr/x" in said
    assert "Traceback" not in said and "left: My small app 1" in said, said


def test_a_full_pc_and_a_drive_that_is_pulled_out(bindles, lab):
    lab.bring(bindles, "exfat")
    done = lab.root("unshare", "-n", "-m", "sh", "-s", capture_output=True, input=rb"""
mkdir -p /home/tester/small; mount -t tmpfs -o size=150m,uid=1000 tmpfs /home/tester/small
person() { setpriv --reuid 1000 --regid 1000 --init-groups env -i HOME=/home/tester PATH=/usr/bin:/bin LANG=C.UTF-8 "$@" 2>&1; }
cd /media/tester/STICK/both/first/*; echo "--- full"
person sh open-me.sh --yes --to /home/tester/small; echo "code $?"
echo "--- pulled"
for wait in 0.3 0.9 1.5; do
  ( cd /media/tester/STICK/both/first/* && person sh open-me.sh --yes ) & sleep $wait
  cd /; umount -l /media/tester/STICK; wait $!; echo "code $?"
  mount -t exfat -o loop,uid=1000,gid=1000,noexec /bindle-test/stick.img /media/tester/STICK
done
cd /media/tester/STICK/both/first/*; person sh open-me.sh --yes | grep Done!
""")  # fmt: skip
    said = done.stdout.decode("utf-8", "replace")
    assert "too full" in said.split("--- pulled")[0], said
    assert said.rstrip().endswith("Done! The PC has its own copy now.") and "Traceback" not in said, said


def test_the_administrator_is_sent_back(bindles, lab):
    lab.bring(bindles, "exfat")
    done = lab.root("sh", "-c", "cd /media/tester/STICK/both/first/*; SUDO_USER=tester sh open-me.sh --yes; ls -A /home/tester", capture_output=True)
    assert "without the word sudo" in done.stdout.decode() and "Bindle" not in done.stdout.decode().split("sudo.")[-1]
