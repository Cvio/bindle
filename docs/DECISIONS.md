# Decisions

## Overview

Every choice we made, in one line, with the reason. If you want to change one, add a new line that says so. Don't change an old one.

## Outline

- **[The list](#the-list):** all choices, oldest first.

## The list

| # | Choice | Why |
| --- | --- | --- |
| D1 | Build it in rings, and start with Python projects from Windows to Windows | "Anything at all" is never finished. A small ring helps from the first day. |
| D2 | The stick carries its own Python | Then the other PC needs nothing, and the opener can be real, tested code |
| D3 | Take the addresses and fingerprints from `uv.lock` | uv has no command that only downloads. Its list has all that is needed, also for systems other than this one. |
| D4 | The opener uses only what comes with Python | Nothing else is there yet when it runs |
| D5 | Everything goes into one folder, and Windows is not changed | Easy to understand, and easy to remove |
| D6 | `bindle.json` is written last | A half bindle can't be opened |
| D7 | Leave out files that often hold passwords, and say so | A stick gets lost easily |
| D8 | Try the install before saying "done" | A first test with a real project missed a tool that no list had named |
| D9 | Measure the unpacked size of every wheel | PyTorch grows from 0.6 to 3 GB. The first guess was too low. |
| D10 | Every project that Bindle packs is a uv project with a `uv.lock` | Then the exact version of everything is known. One way that always works is better than many that sometimes do. |
| D11 | Bindle never changes a project. It only says which commands help. | It is somebody's work. They must see each change. |
| D12 | If Git is there but fails, stop. Don't take all files instead. | Git knows which files are private. Without it, private files could be packed. |
| D13 | Python comes from `bindle.toml`, else `.python-version`, else the one in `.venv`, else the lowest that fits | The first two are wishes. The third is what the person uses, so it is known to work. |
| D14 | Python 3.9 is the oldest | The opener runs with the Python that it carries, and needs 3.9 |
| D15 | `optional` in `bindle.toml` picks optional packages. `extras` stays the word for files. | `extras` was the word for files already |
| D16 | Fetch and try out everything on this PC first. Touch the drive only then. | A project that can't work is refused early. Lost internet can't damage an older bindle. |
| D17 | Ask uv for its `pylock.toml` list, in place of matching names in `uv.lock` | It says the exact file and the source of each package. Two packages can have the same name and version. |
| D18 | Get the building tools with `uv pip compile`, not with `pip` | One program less, with fingerprints, and the last answer is kept for a day without internet |
| D19 | Refuse packages from Git, packages with only source code, and code that must be compiled | The other PC would have to build them, and it has no tools. The message says how to make a ready file once. |
| D20 | Check `uv.lock` in the project itself, but in a copy if uv would have to build something | Building leaves files behind, and Bindle never changes a project |
| D21 | A bindle keeps a list of its own files. Only those are changed or deleted. | People put their own files on a drive. What they changed is moved to a folder with the date. |
| D22 | `room` and the check of the drive count whole blocks | A large stick can use 128 KB for a file of 1 KB. Python alone has thousands of small files. |
| D23 | The opened folder has a book, `.bindle/files.json`, with the fingerprint of every file that Bindle wrote | A file with another fingerprint was changed by a person. It stays, and the newer one goes into a folder next to it. |
| D24 | The new version is copied and checked in a corner first. The program is replaced only when its packages are installed. | A broken drive, or a stop halfway, leaves the older version working |
| D25 | If somebody changed the installed packages, the whole `.venv` is kept under another name | Nobody can tell which of the changes matter |
| D26 | Opening the same bindle twice does nothing the second time | People click twice. If a file is missing, it is repaired. |
| D27 | Without an NVIDIA driver, warn and go on. On an ARM PC, stop. | Most programs work without the card. None of the carried programs is made for ARM. |
| D28 | No `uv pip check` at the end of opening | It complains about wrong lists of other people's packages, although the program works |
| D29 | If a path gets too long for Windows, stop and say so, unless this PC allows long ones | A file that can't be opened later is worse than a clear word now |
| D30 | Bindle itself runs with Python 3.11 and newer | That is the oldest one with a reader for `.toml` files |
| D31 | Windows Sandbox isn't here, so a tool of our own plays the empty PC. It says what it can't show. | A test that promises too much is worse than none |
| D32 | The Start file names the whole path of what it starts | Some PCs don't start a file from the current folder by its name alone |
| D33 | A package without a wheel is built by a person, once, and kept in the project. Bindle doesn't build it. | It would be another file on each PC, and it can fail in many ways. Tried with `openai-whisper`: it works. |
| D34 | Ring 2 is Ubuntu 22.04 and newer, packed on Windows with `--for ubuntu` | Most people with Linux at home have it. `uv.lock` has the files for Linux already. |
| D35 | What stands in `[ubuntu]` in `bindle.toml` wins there. Old files stay valid. | One project, one file. Windows doesn't look at that part, but a mistake in it is named. |
| D36 | Python and uv for Ubuntu are carried as the untouched official archives | uv on Windows can unpack a Python for Linux, but silently loses its links. The archives also have official fingerprints. |
| D37 | Take these archives from GitHub, not from the copy that uv names | The copy refuses downloads by Python's own tools. The files are the same, and their fingerprints are checked. |
| D38 | Choose wheels for glibc 2.35, the one of Ubuntu 22.04. Look inside of wheels that only say "linux". | A file for a newer one would fail there with a message that nobody understands |
| D39 | The opener for Ubuntu uses the careful parts of the one for Windows, and that one stays as it is | A person is testing it on a real PC right now. One opener for both can come later. |
| D40 | It is opened with one line in the terminal. Nothing to double-click is offered. | Ubuntu starts nothing from a USB stick, and without a real desktop we can't show that another way works |
| D41 | Trying out needs `--try-in` and the name of a WSL | A WSL belongs to a person, so Bindle doesn't start one by itself. Without it, Bindle says plainly that it wasn't tried out. |
| D42 | Parts of Ubuntu come as `.deb` files, for three Ubuntus. They are only unpacked, into the folder of the program. | No password, and nothing in the system changes. Tried in empty Ubuntus with sound, pictures, and windows. |
| D43 | The center of Ubuntu, such as glibc, is never brought. Neither is what the PC has already. | Another version of it next to Ubuntu's own would break programs |
| D44 | The names of packages for missing parts come from Ubuntu's own lists. An unknown one gets no command. | First they were guessed. One wrong name, and `apt` installs nothing at all. |
| D45 | An entry in the menu only after a yes | It is the only file outside of the folder |
| D46 | Refuse `sudo`. On another Linux, warn and go on. | With `sudo`, the files would belong to the administrator. Other systems may work, but nobody tested them. |
| D47 | Stop if `uv.lock` has another `version` than 1. A newer `revision` is fine. | uv raises `version` when older programs can't read it any more. If Bindle guessed, a package could be missing. |
| D48 | A test Ubuntu must have a name that begins with `bindle-test-` | The test tool empties its home folder. A mistake must not hit somebody's own Ubuntu. |
| D49 | The dates and versions to look at stand in [one page](UPDATES.md), and nothing looks by itself | No contact to the internet that nobody asked for. A person decides. |
| D50 | Bindle knows no project by name. What a project needs stands in its own `bindle.toml`. Packages that load a part of Ubuntu by themselves stand in one list, from the code of those packages. | The first examples came from one project, and made it look as if Bindle were only for that |
