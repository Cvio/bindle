"""The commands: `bindle look` and `bindle pack`."""

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

from bindle import Problem
from bindle.files import words
from bindle.pack import Plan, pack, plan
from bindle.project import Project

MAY_BE_MISSING = """
Please note: some packages ask for parts that not every Ubuntu has.
  Is it bad?  Often not. Many packages can do more than the program uses.
  Next: open it on the Ubuntu PC. It says at the end what is really missing, and how to get it."""
NOT_TRIED = """
Please note: this bindle wasn't tried out. Windows can't run programs for Ubuntu.
  Is it bad?  Usually not. Every file was checked, but nobody installed it yet.
  Next: open it once on an Ubuntu PC, before you go to a place without internet. Then you
        can still pack it again. Or, if this PC has an Ubuntu in WSL, pack again with
        --try-in and its name. The command  wsl -l  shows the names."""
SHOWN = 20  # Longer lists only fill the window.


def show(text: str, share: float) -> None:
    if sys.stdout.isatty():
        end = "\n" if share >= 1 else ""
        print(f"\r{text:<44} [{'#' * int(20 * share):<20}] {share:4.0%}", end=end, flush=True)
    elif text != show.last:
        print(text, flush=True)
    show.last = text


show.last = ""


def listed(title: str, names: list[str]) -> None:
    if names:
        print(f"  {title}")
        for name in names[:SHOWN]:
            print(f"        {name}")
        if len(names) > SHOWN:
            print(f"        and {len(names) - SHOWN} more")


def describe(found: Plan) -> None:
    print(f"\n{found.project.name}, for {found.project.system.title()} with Python {found.python}")
    print(f"  {len(found.packages.wheels):5} packages")
    print(f"  {len(found.files.names):5} files of the project")
    print(f"        about {words(found.size)} on the drive")
    listed("Left out, because they often hold passwords:", found.files.secret)
    listed("Left out, for another reason:", found.files.skipped)
    stay_home(found.project)
    if found.packages.nvidia and "nvidia_driver" not in found.project.needs:
        listed("Made for NVIDIA cards. The other PC needs one, with a new driver:", found.packages.nvidia)
    for note in found.notes:
        print("  Please note: " + note.replace("\n", "\n        "))


def stay_home(project: Project) -> None:
    """Say which extra packages aren't packed, if that is bad, and how to bring them."""
    if not project.not_chosen:
        return
    pyproject = tomllib.loads((project.folder / "pyproject.toml").read_text("utf-8"))
    of_kind = {
        "group": pyproject.get("dependency-groups", {}),
        "optional": pyproject.get("project", {}).get("optional-dependencies", {}),
    }
    lines, bring = [], {}
    for each in project.not_chosen:
        kind, name = each.split(" ", 1)
        inside = [
            re.match(r"[\w.\-]*", package)[0] if isinstance(package, str) else "another group"
            for package in of_kind[kind].get(name, [])
        ]
        lines.append(f"{name}, with {', '.join(inside[:4])}{' ...' if len(inside) > 4 else ''}")
        bring.setdefault(kind, name)
    listed("These extra packages stay home. That is usually fine:", lines)
    print("      The normal packages of the program all come along. Extra ones are for something")
    print("      special, such as tests or examples. Do you need one? Write this into bindle.toml:")
    for kind, name in bring.items():
        key, chosen = ("groups", project.groups) if kind == "group" else ("optional", project.optional)
        print(f"        {key} = {json.dumps([*chosen, name])}")


def without_quotes(words: list[str]) -> list[str]:
    """PowerShell turns `"D:\\my app\\" E:\\` into one strange word. Take it apart again."""
    return [part.strip() for word in words for part in word.split('"') if part.strip()]


def main(words: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # No name of a file may stop it.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(
        prog="bindle", description="Carry a Python project to a PC without internet."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    look = commands.add_parser("look", help="show what would be packed, and write nothing")
    look.add_argument("project", type=Path)
    do = commands.add_parser("pack", help="pack a project onto a drive")
    do.add_argument("project", type=Path)
    do.add_argument("drive", type=Path, help="such as E:\\")
    for each in (look, do):
        each.add_argument("--for", dest="system", choices=("windows", "ubuntu"), default="windows",
                          help="what the other PC runs")  # fmt: skip
    do.add_argument("--try-in", default="", metavar="NAME",
                    help="the name of an Ubuntu in WSL on this PC, to try it out there")  # fmt: skip
    options = parser.parse_args(without_quotes(sys.argv[1:] if words is None else words))
    try:
        for_ubuntu = options.system == "ubuntu"
        if getattr(options, "try_in", "") and not for_ubuntu:
            raise Problem("--try-in only works together with --for ubuntu.\n  Next: add that, or leave it out.")
        found = plan(options.project, system="ubuntu") if for_ubuntu else plan(options.project)
        describe(found)
        if options.command == "pack":
            print()
            more = {"try_in": options.try_in} if for_ubuntu else {}
            packed = pack(found, options.drive, say=show, **more)
            listed("Somebody changed these on the drive. They are kept here:", packed.kept)
            listed("These aren't from Bindle, and were left alone:", packed.foreign)
            print(f"\nPacked: {packed.folder}")
            print("Tell Windows to eject the drive before you pull it out.")
            if for_ubuntu:
                print("On the Ubuntu PC, open that folder, and read START HERE.")
                if packed.missing:
                    print(MAY_BE_MISSING)
                    listed("Asked for:", [f"{name}, by {who}" for name, who in packed.missing.items()])
                if not packed.tried:
                    print(NOT_TRIED)
            else:
                print("On the other PC, double-click OPEN ME in that folder.")
    except Problem as problem:
        print(f"\nThat didn't work.\n\n{problem}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped. Pack it again to go on. What is there already is kept.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
