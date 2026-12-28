# How it works

## Overview

Bindle makes a shopping list, buys everything on it, and packs it with the cookware. The other PC then cooks without a shop nearby. This page follows a project from one PC to the other.

## Outline

- **[Packing](#packing):** seven steps, with internet.
- **[On the stick](#on-the-stick):** what each part is for.
- **[Opening](#opening):** five steps, without internet.
- **[On the other PC](#on-the-other-pc):** what is in the folder there.
- **[If it is stopped](#if-it-is-stopped):** why nothing gets lost.
- **[For Ubuntu](#for-ubuntu):** what is different.
- **[Words](#words):** every special word on this page.

## Packing

First, everything happens **on this PC**. The stick isn't touched yet.

1. **Read the project.** Is it a uv project? Does `uv.lock` still fit `pyproject.toml`? If not, Bindle stops, and says which command helps.
2. **Pick the packages.** `uv.lock` names the exact version of each one, with its address and its fingerprint. Most come in many versions of the same thing: for Windows, for Linux, for each Python. Bindle picks the one that fits the other PC.
3. **Pick the files.** It takes the files that Git knows, and the extras from `bindle.toml`. It leaves out secrets.
4. **Get the packages, Python, and uv,** and check each fingerprint. They stay on this PC, so the next time is quick.
5. **Try it out.** It installs the project's own parts in a corner, with only what will be on the stick. If a tool is missing, you hear it while you still have internet.

Only then comes **the stick**:

6. **Check the stick.** Is there room? Can it hold large files?
7. **Copy.** Files that are there already, and are the same, are skipped. At the very end it writes `bindle.json`. Without that file, a bindle can't be opened. So a half one is never used by mistake.

## On the stick

| Part | What it is |
| --- | --- |
| `OPEN ME.cmd` | What you double-click. It starts the Python on the stick. |
| `tools/` | Python, uv, and the program that opens the bindle |
| `wheels/` | The packages |
| `project/` | Your project, with its extras |
| `requirements.txt` | The exact versions |
| `bindle.json` | The list of all files, with their sizes and fingerprints |

You can keep other files on the stick, even inside of this folder. Bindle leaves them alone.

## Opening

1. **Look at the PC first:** the kind of Windows and processor, the free room, the length of the paths, and the NVIDIA driver if the project needs one.
2. **Copy** Python, the packages, and the project into a corner, and check each file on the way.
3. **Install** the packages from there. uv is told that there is no internet, so it never tries.
4. **Put the files of the program in their place.** Files that you changed stay as they are.
5. **Write the Start file.** It sets everything that the program needs, only for that program.

The stick can come out after that, because the PC has its own copy of everything.

## On the other PC

| Part | What it is |
| --- | --- |
| The files of the project | They are yours. Change what you like. |
| `Start My App.cmd` | Starts the program |
| `.venv` | The installed packages |
| `.bindle` | Bindle's own corner: Python, uv, and a list of what it wrote. Keep nothing of yours in here. |
| `Newer files, packed ...` | Only there if you changed a file, and a newer one came. Yours is still in its old place. |
| `.venv of ...` | Only there if you changed the installed packages. It is your version of them. |

## If it is stopped

Somebody pulls out the stick, the PC is full, or the power fails. Then this helps:

- **A half file never has its real name.** It gets the name when it is complete and checked.
- **There is a list before there is a change.** Bindle first writes down what it is about to make. So the next time it knows what is its own.
- **The older version waits.** It goes only when the newer one is installed.

So the way on is always the same: start it again.

## For Ubuntu

You pack on Windows, and open on Ubuntu. The steps are the same. These things are different:

| What | On Windows | On Ubuntu | Why |
| --- | --- | --- | --- |
| Packages | Files for Windows | Files for Linux. They must fit Ubuntu 22.04, the oldest one. | `uv.lock` knows both |
| Python and uv | As folders | As two packed files, just as their makers publish them | Python for Linux has *links*, files that only point to others. A USB stick can't store them. |
| How you open it | Double-click | One line in the terminal | Ubuntu doesn't start programs from a USB stick |
| Trying it out | Always, on this PC | Only in a WSL that you name | Windows can't run programs for Ubuntu |

**The opening begins with a trick.** `open-me.sh` is a text that Ubuntu's `sh` reads. It copies Python to the PC first, into a small corner. That Python then does the rest. The corner goes away at the end.

**The mark "may be run".** On Ubuntu, a file is only a program if it has this mark. A USB stick forgets it. So the opener looks at the first letters of each file, and gives the mark to scripts and programs.

**Parts of Ubuntu itself.** Some packages need one, such as `libmagic1`, which knows kinds of files. Usually you would install it, with a password and internet. If you name it in `libraries`, Bindle takes the same file from Ubuntu's own archive, for all three Ubuntus, and checks its fingerprint. The opener only **unpacks** it into the folder of the program. What the PC has already is left out. At the end, the opener asks for each file of the packages if something is missing.

**What breaks on Ubuntu.** `look --for ubuntu` reads the project, and names what works only on Windows. For example, for Ubuntu `Data.csv` and `data.csv` are two different files. Windows also ends each line in another way, and that breaks scripts of Ubuntu. Bindle never changes the project.

## Words

| Word | In plain words |
| --- | --- |
| Archive | Many files packed into one, such as a `.zip` or a `.tar.gz` |
| Fingerprint | A short text made from a file. If one letter in the file changes, the text changes too. Its real name is SHA-256. |
| Package | A piece of ready-made code that a project uses |
| PATH | The list of places where Windows looks for a program |
| uv | A program that gets Python and packages for a project |
| `uv.lock` | The list with the exact version of every package. [More about it](USE_UV.md#what-uvlock-is) |
| Terminal | A window where you type commands |
| Wheel | A package as one file, ready to install. Its name ends in `.whl`. |
| WSL | A part of Windows that runs a real Ubuntu inside of it |
