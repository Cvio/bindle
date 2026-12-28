"""Open a bindle in an empty Ubuntu in WSL, without internet, and say what happened.

It only works with a WSL whose name begins with "bindle-test-", because it empties the home
folder there. `docs/EMPTY_PC.md` shows how to make one, and says what this can't show.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tarfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

START = "bindle-test-"
IMAGES = {"exfat": "iocharset=utf8,errors=remount-ro", "vfat": "utf8=1,shortname=mixed"}

# As the administrator of that Ubuntu: a fresh home, and a fresh drive made from an empty image.
PREPARE = r"""set -e
cd /
kind=$1; options=$2; size=$3
umount /media/tester/STICK 2>/dev/null || true
find /home/tester -mindepth 1 -delete
rm -rf /bindle-test/stick.img
mkdir -p /bindle-test /media/tester/STICK
cp --sparse=always /$kind.img /bindle-test/stick.img
# As Ubuntu mounts a drive. On top, nothing may be started from it.
mount -t "$kind" -o "loop,uid=1000,gid=1000,nosuid,nodev,noexec,$options" /bindle-test/stick.img /media/tester/STICK
tar -xf - --no-same-owner --no-same-permissions -C /media/tester/STICK
sync
"""

# In a room of its own, without any network. It writes "@name value" lines for the report.
RUN = r"""cd /
exec 2>&1
umount -l /mnt/wslg /mnt/wsl /tmp/.X11-unix 2>/dev/null
echo "nameserver 192.0.2.1" > /bindle-test/resolv.conf
mount --bind /bindle-test/resolv.conf "$(readlink -f /etc/resolv.conf)" 2>/dev/null ||
  { rm -f /etc/resolv.conf; cp /bindle-test/resolv.conf /etc/resolv.conf; }
# The PC may talk to itself. Many programs do that.
LC_ALL=C perl -e 'socket(S,2,1,0); my $up=pack("a16s","lo",65); ioctl(S,0x8914,$up) or die'
tries() {
  awk '/^Ip:/ && !names { split($0, n); names = 1; next }
       /^Ip:/ { for (i in n) if (n[i] == "OutNoRoutes") sum += $i } END { print sum + 0 }' /proc/net/snmp > /bindle-test/a
  awk '/^Ip6OutNoRoutes/ { print $2 }' /proc/net/snmp6 > /bindle-test/b
  echo $(($(cat /bindle-test/a) + $(cat /bindle-test/b)))
}
person() {
  setpriv --reuid 1000 --regid 1000 --init-groups env -i HOME=/home/tester USER=tester LOGNAME=tester \
    SHELL=/bin/bash TERM=dumb LANG=C.UTF-8 PATH=/usr/local/bin:/usr/bin:/bin "$@"
}
person timeout 10 bash -c 'exec 3<>/dev/tcp/185.125.190.36/80' 2>/dev/null; echo "@download $?"
person timeout 30 getent hosts ubuntu.com >/dev/null; echo "@lookup $?"
echo "@proof $(tries)"
echo "@sudo $(person sudo -n true 2>/dev/null && echo yes)"
echo "@windows $(find /mnt/c /mnt/d -mindepth 1 -maxdepth 1 2>/dev/null | wc -l)"

folder=$(cat /bindle-test/folder); name=$(cat /bindle-test/name); wait=$(cat /bindle-test/wait)
before=$(tries)
( while :; do du -sxk /home/tester 2>/dev/null | cut -f1; sleep 0.2; done ) > /bindle-test/room &
counting=$!
list() { find /media/tester/STICK -type f -printf '%p %s %T@\n' | sort | sha256sum; }
stick=$(list)
begin=$(date +%s%N)
cd "$folder" && person sh open-me.sh --yes $(cat /bindle-test/more); echo "@opened $?"
echo "@seconds $(( ($(date +%s%N) - begin) / 1000000 ))"
kill $counting; wait $counting 2>/dev/null
echo "@opening_tries $(( $(tries) - before ))"; before=$(tries)
echo "@room $(sort -n /bindle-test/room | tail -1)"
cd /
[ "$stick" = "$(list)" ] || echo "@stick changed"
umount /media/tester/STICK; echo "@gone $([ -e "$folder" ]; echo $?)"
echo "@home $(ls -A /home/tester | tr '\n' ' ')"
echo "@inside $(ls -A /home/tester/Bindle | tr '\n' ' ')"

program="/home/tester/Bindle/$name/Start $name.sh"
if [ -s /bindle-test/command ]; then
  { sed '$d' "$program"; cat /bindle-test/command; } > "/home/tester/Bindle/$name/.try.sh"
  program="/home/tester/Bindle/$name/.try.sh"; chmod 755 "$program"
fi
echo "@try"
begin=$(date +%s%N)
person timeout "$wait" "$program" < /dev/null; code=$?; echo; echo "@ran $code"
echo "@ran_seconds $(( ($(date +%s%N) - begin) / 1000000 ))"
echo "@tries $(( $(tries) - before ))"
"""


@dataclass
class Report:
    said: str = ""  # All that was on the screen.
    facts: dict[str, str] = field(default_factory=dict)
    promised: int = 0
    wrong: list[str] = field(default_factory=list)

    @property
    def good(self) -> bool:
        return not self.wrong

    def __str__(self) -> str:
        facts = "".join(f"  {name}: {value}\n" for name, value in self.facts.items())
        wrong = "".join(f"  WRONG: {each}\n" for each in self.wrong)
        return f"{self.said}\n{facts}  promised room: {self.promised // 1024} KB\n{wrong}{'GOOD' if self.good else 'NOT GOOD'}"


class EmptyUbuntu:
    def __init__(self, name: str) -> None:
        if not name.startswith(START):
            raise SystemExit(f"{name} may belong to a person. The name must begin with {START}")
        self.name = name

    def root(self, *command: str, stdin=None, **more) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["wsl.exe", "-d", self.name, "-u", "root", "--cd", "/", "-e", *command],
            stdin=stdin, env={**os.environ, "WSL_UTF8": "1"}, **more,
        )  # fmt: skip

    def write(self, file: str, text: str) -> None:
        self.root("sh", "-c", f"mkdir -p /bindle-test && cat > /bindle-test/{file}", input=text.encode(), check=True)

    def bring(self, folder: Path, kind: str) -> None:
        """Copy the bindle onto a made-up drive, as plain files: no links, and no run marks."""
        self.write("prepare.sh", PREPARE)
        process = subprocess.Popen(
            ["wsl.exe", "-d", self.name, "-u", "root", "--cd", "/", "-e", "sh", "/bindle-test/prepare.sh",
             kind, IMAGES[kind], "0"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )  # fmt: skip
        said: list[bytes] = []
        reader = threading.Thread(target=lambda: said.append(process.stdout.read()))
        reader.start()
        try:
            with tarfile.open(fileobj=process.stdin, mode="w|") as put:
                for file in sorted(folder.rglob("*")):
                    if file.is_file():
                        info = put.gettarinfo(file, f"{folder.name}/{file.relative_to(folder).as_posix()}")
                        info.mode = 0o644
                        with file.open("rb") as read:
                            put.addfile(info, read)
            process.stdin.close()
        except OSError:
            pass  # What it says below is the better message.
        reader.join()
        if process.wait():
            raise SystemExit(f"The made-up drive doesn't work: {said[0].decode('utf-8', 'replace')}")

    def run(self, folder: Path, command: str = "", kind: str = "exfat", wait: int = 600, more: str = "") -> Report:
        manifest = json.loads((folder / "bindle.json").read_text(encoding="utf-8"))
        self.bring(folder, kind)
        for name, text in {"run.sh": RUN, "folder": f"/media/tester/STICK/{folder.name}", "name": manifest["name"],
                           "command": command, "wait": str(wait), "more": more}.items():  # fmt: skip
            self.write(name, text)
        done = self.root("unshare", "-n", "-m", "sh", "/bindle-test/run.sh", capture_output=True)
        report = Report(promised=manifest["room"])
        for line in done.stdout.decode("utf-8", "replace").splitlines():
            if found := re.fullmatch(r"@(\w+) ?(.*)", line):
                report.facts[found[1]] = found[2]
            else:
                report.said += line + "\n"
        self._judge(report)
        return report

    @staticmethod
    def _judge(report: Report) -> None:
        def number(name: str) -> int:
            return int(report.facts.get(name) or -1)

        checks = {
            "the lab isn't cut off, a download worked": number("download") > 0 and number("lookup") > 0,
            "the lab doesn't count tries": number("proof") > 0,
            "the person can use sudo, or sees files of Windows": not report.facts.get("sudo") and number("windows") == 0,
            "opening failed": number("opened") == 0,
            "opening tried to reach the internet": number("opening_tries") == 0,
            "the drive was still there": number("gone") == 1,
            "something was left outside of the folder": report.facts.get("home", "").split() == ["Bindle"],
            "something else is in the folder": len(re.findall(r"\.bindle-", report.facts.get("inside", "."))) == 0,
            "Bindle wrote to the drive": "stick" not in report.facts,
            "the program failed": number("ran") == 0,
            f"the program tried to reach the internet {number('tries')} times": number("tries") == 0,
            "it needed more room than promised": number("room") * 1024 <= report.promised,
        }
        report.wrong = [words for words, fine in checks.items() if not fine]


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("bindle", type=Path, help="the folder that Bindle packed")
    parser.add_argument("ubuntu", help=f"the name of the WSL. It begins with {START}")
    parser.add_argument("--try", dest="command", default="", help="run this, and not the Start file")
    parser.add_argument("--drive", choices=sorted(IMAGES), default="exfat")
    parser.add_argument("--timeout", type=int, default=600)
    options = parser.parse_args()
    report = EmptyUbuntu(options.ubuntu).run(options.bindle, options.command, options.drive, options.timeout)
    print(report)
    return 0 if report.good else 1


if __name__ == "__main__":
    sys.exit(main())
