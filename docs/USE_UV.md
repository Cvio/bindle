# Join a project that uses uv

## Overview

Every project here uses **uv**, a program that gets the right Python and the right packages for you. This page gives you a working project in about ten minutes. You need internet for it.

## Outline

- **[Which way is yours?](#which-way-is-yours):** Git and uv, or Bindle.
- **[Get uv](#get-uv):** one command.
- **[Get the project](#get-the-project):** two commands.
- **[What uv.lock is](#what-uvlock-is):** and why it must be in Git.
- **[The few commands](#the-few-commands):** all that you need day to day.
- **[An older project](#an-older-project):** one that has no `uv.lock` yet.
- **[A package without a ready-made file](#a-package-without-a-ready-made-file):** build it once.

## Which way is yours?

| Your PC | What to do |
| --- | --- |
| **Has internet** | Copy the project with Git, and run `uv sync`. You don't need Bindle. |
| **Has no internet** | Ask somebody to pack the project with [Bindle](../README.md), onto a drive |

## Get uv

Open PowerShell: press the Windows key, type `powershell`, and press Enter. A window for commands opens. Type this, and press Enter:

```powershell
winget install --id=astral-sh.uv -e
```

**You should see** `Successfully installed`. Close the window, open a new one, and check it:

```powershell
uv --version
```

**You should see** `uv` and a number, such as `uv 0.11.26`. It must be 0.11 or higher. If winget doesn't work, [uv's own page](https://docs.astral.sh/uv/getting-started/installation/) shows other ways.

You don't have to install Python. uv gets the right one for each project.

## Get the project

You also need Git, a program that keeps every version of a project. If `git --version` shows an error, get it with `winget install --id Git.Git -e`, and open a new window.

Copy the project. Take the address from the page of the project:

```powershell
git clone https://example.org/my_app.git
```

**You should see** `Cloning into 'my_app'...`, and a new folder. Go into it, and get everything:

```powershell
cd my_app
uv sync
```

**You should see** a list of packages, each with a `+` in front. They go into a folder named `.venv`, inside of the project. Nothing else on your PC changes.

## What uv.lock is

A project needs packages: ready-made code from others. There are two files about them.

| File | What it says | Who writes it |
| --- | --- | --- |
| `pyproject.toml` | What the project wants, such as "numpy, any version from 2.0" | People |
| `uv.lock` | What it really got: the exact version of every package, with its fingerprint | Only uv |

**`uv.lock` must be in Git.** Then everybody has the same packages. Without it, each PC could get other versions. "It works on my PC" often comes from that. Bindle also needs it, and refuses a project without it.

Never change `uv.lock` by hand. If Git shows it as changed after `uv add`, that is right. Commit it together with `pyproject.toml`.

## The few commands

| Command | When |
| --- | --- |
| `uv sync` | After you copied the project, and after each `git pull` |
| `uv run python my_file.py` | To start something. uv first checks that all packages are there. |
| `uv add numpy` | The project needs a new package. This changes both files. |
| `uv remove numpy` | The project doesn't need it any more |
| `uv lock` | You changed `pyproject.toml` by hand |
| `uv lock --check` | To ask if both files still fit together. It changes nothing. |

Don't use `pip install`. The package would then be in no list, and it would be missing on every other PC.

## An older project

A project that has only a `requirements.txt` needs these two commands, in its folder:

```powershell
uv init --bare
uv add -r requirements.txt
```

**You should see** two new files, `pyproject.toml` and `uv.lock`. Try the program with `uv run`. If it works, put both files into Git.

## A package without a ready-made file

Most packages come as a **wheel**, a file that is ready to install. A few only have source code, which must be built first. Your PC does that by itself. A PC without internet often can't, so Bindle refuses such a package. You can build its wheel once, and keep it in the project.

The steps are the same for every such package. We tried them with `openai-whisper`, so its names stand here. Take yours from Bindle's message. First download the file ending in `.tar.gz` from the address in the message, with your browser. Then, in the folder of the project:

```powershell
uv build --wheel "$HOME\Downloads\openai_whisper-20250625.tar.gz" -o wheels
```

**You should see** `Successfully built`, and a name that ends in `.whl`. If the name ends in `none-any.whl`, it works on every PC. If it ends in `win_amd64.whl`, it only works on Windows, and only with this version of Python.

Now tell the project to use it. Add these lines to `pyproject.toml`. If there is a `[tool.uv.sources]` already, only add the second line below it:

```toml
[tool.uv.sources]
openai-whisper = { path = "wheels/openai_whisper-20250625-py3-none-any.whl" }
```

Then update the list, and get the packages again:

```powershell
uv lock
uv sync
```

**You should see** no error. Check that Git doesn't ignore the `wheels` folder. If it does, name the folder in `extras` in `bindle.toml`.

### For an Ubuntu PC

A file that ends in `none-any.whl` works there, too. Others must be built **on Ubuntu 22.04**. Files that were built on a newer Ubuntu don't work on an older one, and Bindle refuses them. An Ubuntu 22.04 in WSL, a part of Windows, is fine for that.

Again, the package is only an example, the one that we tried: `pyworld`. On that Ubuntu, with internet, get the tools for building. This needs the password, and is only for the PC that builds:

```sh
sudo apt install build-essential cmake
```

**You should see** some lines, and no error. Now build. The number behind `--python` must be the one of your project:

```sh
uv build --python 3.12 --wheel pyworld-0.3.5.tar.gz -o wheels
```

**You should see** `Successfully built`, and a name that ends in `linux_x86_64.whl`. Copy that file into the folder `wheels` of your project. Then say in `pyproject.toml` that it is only for Linux, and only for this Python:

```toml
[tool.uv.sources]
pyworld = { path = "wheels/pyworld-0.3.5-cp312-cp312-linux_x86_64.whl", marker = "sys_platform == 'linux' and python_full_version >= '3.12' and python_full_version < '3.13'" }
```

Windows goes on with its own file. Run `uv lock`, and try the program once on Ubuntu. A package that was built from source code can differ a little from the ready-made one.
