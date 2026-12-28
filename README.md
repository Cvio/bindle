# Bindle

*A bindle is the small bundle on a stick that a wanderer carries over the shoulder. Everything you own, on a stick.*

**New here?** [Bindle in one minute](docs/SIMPLE.md) explains it without any special words.

## Overview

Bindle packs any Python project that uses [uv](docs/USE_UV.md) onto a USB stick, with **everything** that it needs: Python itself, every package, and large files such as models. The other PC needs nothing. No Python, no installing, and no internet.

**Does the other PC have internet? Then you don't need Bindle.** Copy the project with Git, and run `uv sync`. [This page](docs/USE_UV.md) shows how.

## Outline

- **[Where we are](#where-we-are):** what works today.
- **[Pack](#pack):** on the PC with internet.
- **[Open](#open):** on the PC without it.
- **[For an Ubuntu PC](#for-an-ubuntu-pc):** pack on Windows, open on Ubuntu.
- **[Bring a newer version](#bring-a-newer-version):** and what happens to your changes.
- **[Tell it more](#tell-it-more):** models, a start button, and what the other PC must have.
- **[Good to know](#good-to-know):** what stays out, and what can go wrong.
- **[Pages](#pages):** where to read more.

## Where we are

| Ring | What it carries | Status |
| --- | --- | --- |
| 1 | Python projects, from Windows to Windows | **Works** in tests. Not tried on a second, real PC yet. |
| 2 | The same, from Windows to Ubuntu 22.04, 24.04, and 26.04 | **Works** in tests, in real Ubuntus inside of Windows. Not tried on a real PC yet. |
| | A friendly window for packing and opening | Next |
| 3 | Installers for drivers and building tools | Planned |

## Pack

You need three things:

- **[uv](docs/USE_UV.md#get-uv)**, version 0.11 or newer. It gets Python and packages.
- **This `bindle` folder.** Open PowerShell in it: in the Explorer, click into the line with the address, type `powershell`, and press Enter.
- **A project that uses uv.** It has the files `pyproject.toml` and `uv.lock`. If yours doesn't, Bindle says which commands make them.

First look at what would be packed. This writes nothing to the project or the drive:

```powershell
uv run bindle look D:\projects\my_app
```

**You should see** the version of Python, the number of packages and files, the size, and what stays home. If the project can't be packed, it says why, and what to do.

Then plug in the stick. Say it is drive `E:`

```powershell
uv run bindle pack D:\projects\my_app E:\
```

**You should see** some steps, then `Packed:` and a folder on the stick, such as `E:\Bindle my_app`. The first time takes minutes, because everything is downloaded.

Tell Windows to eject the stick before you pull it out. If you don't, the last files may be missing.

## Open

On the other PC:

1. Open the folder on the stick, and double-click **OPEN ME**.
2. If a blue box says "Windows protected your PC", click "More info", and then "Run anyway". Only do this if you know who packed it.
3. Press Enter. It says where it goes, and how much room it needs.
4. When it says `Done!`, you can take the stick out.
5. Double-click the **Start** file that it shows you.

Everything goes into one folder, `Bindle` in your own folder. Nothing else on the PC is changed. To get rid of it, delete that folder.

To put it somewhere else, open PowerShell in the folder on the stick, and type:

```powershell
& ".\OPEN ME.cmd" --to D:\Programs
```

**You should see** the new place after "It goes to".

## For an Ubuntu PC

You still pack on Windows. Only say who it is for:

```powershell
uv run bindle look D:\projects\my_app --for ubuntu
uv run bindle pack D:\projects\my_app E:\ --for ubuntu
```

**You should see** the same steps as before, and a folder such as `E:\Bindle my_app for Ubuntu`. One stick can hold both, for Windows and for Ubuntu.

On the Ubuntu PC:

1. Open that folder in the app Files. Click with the right mouse button on an empty place, and choose "Open in Terminal". A window for commands opens.
2. Type `sh open-me.sh`, and press Enter. It never needs a password.
3. Press Enter again. When it says `Done!`, it shows a line that starts the program.

There is nothing to double-click for opening. Ubuntu doesn't start programs from a USB stick.

**It must be** Ubuntu 22.04 or newer, with an Intel or AMD processor. Systems that are made from Ubuntu, such as Linux Mint 21 and newer, or Debian 12, might work. Nobody tested them, and the opener says so.

**Is there an Ubuntu inside of your Windows?** That part is named WSL. Then Bindle can try out the bindle there, before it writes to the stick. The command `wsl -l` shows the names:

```powershell
uv run bindle pack D:\projects\my_app E:\ --for ubuntu --try-in Ubuntu
```

It works in a small folder there, and deletes it afterwards. Without `--try-in`, Bindle says that the bindle wasn't tried out.

## Bring a newer version

Pack it again onto the same stick. Only what changed is copied. Then open it again on the other PC.

**Your work there is safe.** Bindle remembers every file that it wrote. If you changed one, yours stays, and the newer one goes into a folder next to it. Files that you made yourself are never touched. It names them all at the end.

If the packing or the opening is stopped halfway, just start it again. It goes on from there.

## Tell it more

Put a file called `bindle.toml` into your project. Every line is optional:

```toml
name = "My App"
python = "3.12"
groups = ["dev"]                 # Groups of packages from pyproject.toml.
optional = ["cuda"]              # Optional packages from pyproject.toml.
extras = ["models/my_model"]     # Files that Git ignores, but the app needs.
start = "my_app.cmd"             # What the Start file runs.

[needs]
nvidia_driver = "570.65"         # Bindle checks this before anything is installed.
nvidia_why = "Training a model"  # So that the message says what it is for.
```

Without `start`, the Start file opens a window for commands, with everything ready.

**Is something different on Ubuntu?** Put it below a line `[ubuntu]`, at the end of the file. What stands there wins on Ubuntu, and Windows doesn't look at it:

```toml
[ubuntu]
start = "./my_app.sh"            # A script of your project, or a command.
libraries = ["libmagic1"]        # Parts of Ubuntu itself. Bindle brings them, without a password.
```

`groups`, `optional`, `extras`, `python`, and a table `[ubuntu.needs]` work there, too. If you don't know which `libraries` you need, open the bindle once on Ubuntu. It says at the end what is missing, and which line to write.

A few packages look for such a part only while they run. Bindle knows some common ones. If it misses one, the program itself says which file it can't find, such as `libzbar.so.0`. Then write the package of Ubuntu that has this file into `libraries`.

## Good to know

- **Secrets stay home.** Files that often hold passwords, such as `.env`, `*.key`, and `keys.toml`, are never packed. Bindle names what it left out. It only looks at the **names**. A password inside of another file is not found.
- **Everything is checked.** Each file has a fingerprint, so a broken copy is noticed when it is opened.
- **It tries itself out** on your PC first, without using the internet. Only then does it write to the stick.
- **Your project is never changed.** Bindle only reads it.
- **An old stick may refuse large files.** Sticks with the FAT32 format can't hold files over 4 GB. Bindle tells you, and exFAT solves it.
- **Only packages with a ready-made file** for the other PC's system can come along. Bindle names those that have none.
- **Only for a usual (x64) processor.** A PC with an ARM processor is refused.
- **Downloads stay on your PC,** in `%LOCALAPPDATA%\Bindle\store`. So the next time is quick. You may delete that folder.

## Pages

| Page | What it tells you |
| --- | --- |
| [Bindle in one minute](docs/SIMPLE.md) | What it is for, for everybody |
| [Join a project that uses uv](docs/USE_UV.md) | For a friend: get uv, and start in ten minutes |
| [How it works](docs/HOW_IT_WORKS.md) | What is on the stick, and why, in plain words |
| [Test it on a real PC](docs/TEST_ON_A_REAL_PC.md) | A test with a stick and a second PC, step by step |
| [Test it on a real Ubuntu PC](docs/TEST_ON_A_REAL_UBUNTU.md) | The same for Ubuntu. You don't have to know it. |
| [The empty PC](docs/EMPTY_PC.md) | Test tools that play another PC, and what they can't show |
| [Keep Bindle healthy](docs/UPDATES.md) | What gets old over the years, and how to update |
| [The plan](docs/PLAN.md) | What comes next |
| [Decisions](docs/DECISIONS.md) | Every choice, and why |
| [Licenses to check](docs/LICENSE_REVIEW.md) | What we use and carry from others |
| [CLAUDE.md](CLAUDE.md) | Rules for the AI assistant |
