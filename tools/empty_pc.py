"""Open a bindle as close to an empty PC as possible, and prove that it needs nothing.

    uv run python tools/empty_pc.py "D:\\stick\\Bindle My App" D:\\test --try "python -c \\"import my_app\\""

It opens the bindle in a new folder, hides the drive and the project, starts the program, and
writes down every program that ran and every try to reach the internet. What it can't show
stands in docs/EMPTY_PC.md. It only uses what comes with Python, and works on Windows only.
"""

import argparse
import ctypes
import json
import os
import socketserver
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Put into the opened copy. Python then tells about each connection, and refuses it.
WATCH = '''
import os, sys
_book = os.environ.get("BINDLE_WATCH")
def _here(host):
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    return host in (None, "", "localhost", "::1", "0.0.0.0", "::") or str(host).startswith("127.")
def _watch(event, args):
    if event == "socket.getaddrinfo":
        host = args[0]
    elif event in ("socket.gethostbyname", "socket.gethostbyaddr"):
        host = args[0]
    elif event in ("socket.connect", "socket.sendto") and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    if not _here(host) and host != os.environ.get("COMPUTERNAME"):
        with open(_book, "a", encoding="utf-8") as book:
            book.write(f"Python: {event} {host}\\n")
        raise OSError(10051, "The empty PC has no internet")
if _book:
    sys.addaudithook(_watch)
'''


@dataclass
class Report:
    bindle: str
    opened: bool = False
    works: bool = False
    seconds_to_open: float = 0
    seconds_to_start: float = 0
    promised: int = 0  # Bytes, as Bindle says before it starts.
    fullest: int = 0  # Bytes that were really used, at the fullest moment.
    after: int = 0  # Bytes that stay.
    internet: list[str] = field(default_factory=list)  # Every try. It must be empty.
    strangers: list[str] = field(default_factory=list)  # Programs from other places on this PC.
    traces: list[str] = field(default_factory=list)  # Files that still name the first place.
    said: str = ""

    @property
    def good(self) -> bool:
        clean = not (self.internet or self.strangers or self.traces)
        return self.opened and self.works and clean and self.fullest <= self.promised


class _Refuse(socketserver.StreamRequestHandler):
    """Programs that ask for a proxy land here. They are written down and refused."""

    def handle(self) -> None:
        self.request.settimeout(5)
        try:
            line = self.rfile.readline(2000).decode("ascii", "replace").strip()
            self.server.asked.append(f"Proxy: {line}")
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        except OSError as error:
            self.server.asked.append(f"Proxy: a try that broke off ({error})")


class EmptyPC:
    """One folder that plays another PC. Everything of the test stays inside of it."""

    def __init__(self, place: Path) -> None:
        self.place = place.resolve()
        if self.place.exists() and any(self.place.iterdir()):
            raise SystemExit(f"{self.place} must be new or empty.")
        self.home, self.temp = self.place / "home", self.place / "temp"
        self.book = self.place / "internet.txt"
        for folder in (self.home, self.temp, self.place / "data"):
            folder.mkdir(parents=True, exist_ok=True)
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Refuse)
        self.server.daemon_threads, self.server.asked = True, []
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.programs: set[str] = set()
        self.connections: set[str] = set()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def settings(self) -> dict[str, str]:
        """No setting of this PC gets in, except the ones that Windows itself needs."""
        root = os.environ["SYSTEMROOT"]
        path = [rf"{root}\System32", rf"{root}\System32\Wbem", rf"{root}\System32\WindowsPowerShell\v1.0"]
        if not any((Path(root) / name).exists() for name in ("py.exe", "python.exe")):
            path.insert(1, root)
        proxy = f"http://127.0.0.1:{self.server.server_address[1]}"
        found = {
            "SYSTEMROOT": root, "WINDIR": root, "SYSTEMDRIVE": os.environ["SYSTEMDRIVE"],
            "COMSPEC": rf"{root}\System32\cmd.exe", "PATH": ";".join(path),
            "PATHEXT": ".COM;.EXE;.BAT;.CMD", "OS": "Windows_NT",
            "PROCESSOR_ARCHITECTURE": os.environ["PROCESSOR_ARCHITECTURE"],
            "NUMBER_OF_PROCESSORS": os.environ.get("NUMBER_OF_PROCESSORS", "4"),
            "TEMP": str(self.temp), "TMP": str(self.temp), "USERPROFILE": str(self.home),
            "HOMEDRIVE": self.home.drive, "HOMEPATH": str(self.home)[2:], "USERNAME": "somebody",
            "APPDATA": str(self.home / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(self.home / "AppData" / "Local"),
            "PROGRAMDATA": str(self.place / "data"),
            # Some PCs have this. Then a program needs its whole path, or ".\\" in front.
            "NODEFAULTCURRENTDIRECTORYINEXEPATH": "1",
            "BINDLE_NO_PAUSE": "1", "BINDLE_WATCH": str(self.book),
        }  # fmt: skip
        for name in ("APPDATA", "LOCALAPPDATA"):
            Path(found[name]).mkdir(parents=True, exist_ok=True)
        for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            found[name] = proxy
        return found

    def nothing_in_sight(self) -> None:
        """Without this, the test would prove nothing."""
        for name in ("python", "python3", "py", "uv", "pip", "git", "conda"):
            done = subprocess.run(
                ["cmd", "/c", "where", name], env=self.settings(), cwd=self.temp, capture_output=True
            )
            if done.returncode == 0:
                raise SystemExit(f"This PC isn't empty enough: {done.stdout.decode(errors='replace')}")

    def run(self, command: str, timeout: float) -> tuple[int, str, float]:
        """Run it, and watch every program that it starts."""
        started = time.monotonic()
        output = self.place / "output.txt"
        with output.open("wb") as write, _Job() as job:
            process = subprocess.Popen(
                f'cmd /s /c "{command}"', env=self.settings(), cwd=self.temp, stdin=subprocess.DEVNULL,
                stdout=write, stderr=subprocess.STDOUT,
            )  # fmt: skip
            job.add(process)
            while process.poll() is None:
                for number in job.members():
                    if program := _program(number):
                        self.programs.add(program)
                self.connections |= _connections(set(job.members()))
                if time.monotonic() - started > timeout:
                    job.stop()
                    process.wait()
                    break
                time.sleep(0.01)
        seconds = time.monotonic() - started
        return process.returncode, output.read_bytes().decode("utf-8", "replace"), seconds

    def internet(self) -> list[str]:
        """Every try, however it was seen."""
        told = self.book.read_text(encoding="utf-8").splitlines() if self.book.exists() else []
        return sorted({*told, *self.server.asked, *self.connections})


def try_bindle(
    bindle: Path, place: Path, command: str = "", project: Path | None = None, timeout: float = 1800
) -> Report:
    """Open a bindle, hide where it came from, and start it.

    command: what to run in the opened copy. Empty means the Start file itself.
    project: the project that was packed. It is renamed while the program runs. Only give a
    copy that may be renamed.
    """
    bindle = bindle.resolve()
    manifest = json.loads((bindle / "bindle.json").read_text(encoding="utf-8"))
    report = Report(bindle=manifest["name"], promised=manifest["room"])
    pc = EmptyPC(place)
    try:
        pc.nothing_in_sight()
        with _fullest(pc.place) as used:
            code, said, report.seconds_to_open = pc.run(f'"{bindle / "OPEN ME.cmd"}" --yes', timeout)
        report.fullest, report.said = used[0], said
        target = pc.home / "Bindle" / manifest["name"]
        report.opened = code == 0 and "Done!" in said
        if report.opened:
            start = target / f"Start {manifest['name']}.cmd"
            if command:  # The same settings as the Start file, with another last line.
                lines = start.read_text(encoding="utf-8").splitlines()
                start = target / "Try it.cmd"
                start.write_bytes("\r\n".join([*lines[:-1], command, ""]).encode("utf-8"))
            (target / ".venv" / "Lib" / "site-packages" / "sitecustomize.py").write_text(WATCH, "utf-8")
            report.after = sum(p.stat().st_size for p in target.rglob("*") if p.is_file())
            hide = [folder for folder in (bindle, project) if folder]
            report.traces = _traces(target, hide)
            with _hidden(hide):
                code, said, report.seconds_to_start = pc.run(f'"{start}"', timeout)
            report.works = code == 0
            report.said += f"\n--- {command or start.name} ---\n{said}"
        report.internet = pc.internet()
        ours = tuple(str(p).lower() + "\\" for p in (os.environ["SYSTEMROOT"], bindle, pc.place))
        report.strangers = sorted(p for p in pc.programs if not p.lower().startswith(ours))
    finally:
        pc.close()
    (pc.place / "report.json").write_text(json.dumps(asdict(report), indent=1), encoding="utf-8")
    return report


@contextmanager
def _hidden(folders: list[Path]):
    """Rename them, so that nothing can lean on them. They always get their names back."""
    done = []
    try:
        for folder in folders:
            away = folder.with_name(folder.name + " (hidden by the test)")
            folder.rename(away)
            done.append((away, folder))
        yield
    finally:
        for away, folder in reversed(done):
            away.rename(folder)


def _room(place: Path) -> int:
    """The room of all files, in whole blocks. uv gives one file two names. That counts once."""
    seen, room = set(), 0
    for where, _, names in os.walk(place):
        for name in names:
            try:
                about = os.stat(os.path.join(where, name))
            except OSError:  # It is gone already.
                continue
            if about.st_ino in seen:
                continue
            seen.add(about.st_ino)
            room += -(-about.st_size // 4096) * 4096
    return room


def _traces(target: Path, hidden: list[Path]) -> list[str]:
    """Small files of the installed packages that still name a place on the first PC."""
    texts = [t for folder in hidden for t in (str(folder), folder.as_posix(), str(folder).replace("\\", "\\\\"))]
    wanted = [text.lower().encode("utf-8") for text in texts]
    places = [*(target / ".venv").rglob("*.pth"), *(target / ".venv").rglob("direct_url.json"),
              *(target / ".venv").rglob("*.cfg"), *(target / ".venv" / "Scripts").glob("*"),
              *(target / ".bindle").glob("*.*"), *target.glob("*.cmd")]  # fmt: skip
    found = []
    for path in places:
        if path.is_file() and path.stat().st_size < 5_000_000:
            text = path.read_bytes().lower()
            if any(each in text for each in wanted):
                found.append(path.relative_to(target).as_posix())
    return sorted(set(found))


@contextmanager
def _fullest(place: Path):
    """How much room is used at the fullest moment? It counts again and again.

    It doesn't ask for the free room of the disk, because other programs also write to it.
    """
    used, stop = [0], threading.Event()

    def watch() -> None:
        while not stop.wait(0.3):
            used[0] = max(used[0], _room(place))

    thread = threading.Thread(target=watch)
    thread.start()
    try:
        yield used
    finally:
        stop.set()
        thread.join()


# ---------------------------------------------------------------- Windows


class _Job:
    """Holds a program and all programs that it starts. They end together."""

    def __init__(self) -> None:
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateJobObjectW.restype = wintypes.HANDLE
        self.handle = wintypes.HANDLE(self.kernel.CreateJobObjectW(None, None))

    def __enter__(self):
        return self

    def __exit__(self, *_) -> None:
        self.stop()
        self.kernel.CloseHandle(self.handle)

    def add(self, process: subprocess.Popen) -> None:
        if not self.kernel.AssignProcessToJobObject(self.handle, wintypes.HANDLE(int(process._handle))):
            process.kill()
            raise OSError(ctypes.get_last_error(), "The program can't be watched")

    def members(self) -> list[int]:
        room = 1024
        kind = type("List", (ctypes.Structure,), {"_fields_": [
            ("all", wintypes.DWORD), ("listed", wintypes.DWORD), ("ids", ctypes.c_size_t * room)]})  # fmt: skip
        found = kind()
        self.kernel.QueryInformationJobObject(self.handle, 3, ctypes.byref(found), ctypes.sizeof(found), None)
        return list(found.ids[: found.listed])

    def stop(self) -> None:
        self.kernel.TerminateJobObject(self.handle, 1)


def _program(number: int) -> str:
    """The file of a running program."""
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, number)
    if not handle:
        return ""
    name, size = ctypes.create_unicode_buffer(2000), wintypes.DWORD(2000)
    ok = kernel.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, name, ctypes.byref(size))
    kernel.CloseHandle(wintypes.HANDLE(handle))
    return name.value if ok else ""


def _connections(numbers: set[int]) -> set[str]:
    """Connections of these programs that lead out of this PC. Windows has a list of them."""
    found = set()
    for family, length in ((2, 24), (23, 56)):  # The older and the newer kind of address.
        size = wintypes.DWORD(0)
        ask = ctypes.windll.iphlpapi.GetExtendedTcpTable
        ask(None, ctypes.byref(size), False, family, 5, 0)
        data = ctypes.create_string_buffer(size.value + 4096)
        size = wintypes.DWORD(len(data))
        if ask(data, ctypes.byref(size), False, family, 5, 0):
            continue
        for index in range(int.from_bytes(data.raw[:4], "little")):
            row = data.raw[4 + index * length : 4 + (index + 1) * length]
            words = [int.from_bytes(row[i : i + 4], "little") for i in range(0, length, 4)]
            if family == 2:
                state, address, port, number = words[0], row[12:16], row[16:18], words[5]
                here = address[0] in (0, 127)
                text = ".".join(map(str, address))
            else:
                address, port, state, number = row[24:40], row[44:46], words[12], words[13]
                here = address in (bytes(16), bytes(15) + b"\1") or address[:13] == bytes(10) + b"\xff\xff\x7f"
                text = address.hex(":", 2)
            if number in numbers and state != 2 and not here:
                found.add(f"Windows: a connection to {text}, door {int.from_bytes(port, 'big')}")
    return found


def show(report: Report) -> None:
    def size(count: int) -> str:
        return f"{count / 1e6:,.0f} MB"

    print(f"\n{report.bindle}")
    print(f"  Opened:      {'yes' if report.opened else 'NO'}, in {report.seconds_to_open:.0f} seconds")
    print(f"  Works:       {'yes' if report.works else 'NO'}, in {report.seconds_to_start:.0f} seconds")
    ok = "" if report.fullest <= report.promised else "  MORE THAN PROMISED"
    print(f"  Room:        {size(report.fullest)} used, {size(report.promised)} promised{ok}")
    print(f"  Stays:       {size(report.after)}")
    for title, names in (
        ("Internet", report.internet), ("Strangers", report.strangers), ("Traces", report.traces),
    ):  # fmt: skip
        print(f"  {title + ':':<12} {'none' if not names else ''}")
        for name in names[:20]:
            print(f"      {name}")
    print(f"\n{'GOOD' if report.good else 'NOT GOOD'}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Open a bindle as if this PC were empty.")
    parser.add_argument("bindle", type=Path, help="the folder of the bindle")
    parser.add_argument("place", type=Path, help="a new folder for the test")
    parser.add_argument("--try", dest="command", default="", help="run this, not the Start file")
    parser.add_argument("--project", type=Path, help="a copy of the project, to rename meanwhile")
    parser.add_argument("--timeout", type=float, default=1800, help="in seconds")
    options = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    report = try_bindle(options.bindle, options.place, options.command, options.project, options.timeout)
    print(report.said)
    show(report)
    return 0 if report.good else 1


if __name__ == "__main__":
    sys.exit(main())
