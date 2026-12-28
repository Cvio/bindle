# Keep Bindle healthy

## Overview

Bindle leans on other things: uv, Python, Ubuntu, Windows. They all change over the years. This page says what gets old, how you notice it, and how to update without breaking anything. New features are in [the plan](PLAN.md).

## Outline

- **[A simple rhythm](#a-simple-rhythm):** when to look.
- **[What gets old](#what-gets-old):** each part, and what breaks.
- **[Limits of versions](#limits-of-versions):** what `<0.12` means, and when to raise it.
- **[How to update](#how-to-update):** step by step.
- **[How to go back](#how-to-go-back):** if it fails.
- **[Old sticks and new Bindles](#old-sticks-and-new-bindles):** what works together today.
- **[Dates to look at again](#dates-to-look-at-again):** when support ends.

## A simple rhythm

- **Every three months:** read the tables on this page, and look if something is due. If nothing is, you are done in ten minutes.
- **Before every release:** the same. A release is a version that you give to other people.
- **At once:** if Bindle says that a format is newer than it knows.

Nothing here happens by itself. Bindle never looks for updates, and never contacts anybody for that. A person decides, and a person does it.

## What gets old

| What | We use now | Where it is written | How you notice a change | What breaks if you miss it |
| --- | --- | --- | --- | --- |
| uv | 0.11, tested with 0.11.26 | `OLDEST_UV` in `src/bindle/pack.py` | `uv --version` on the PC that packs. The [list of versions](https://github.com/astral-sh/uv/releases) says what changed. | uv may answer in another way. Then Bindle stops while packing. |
| Format of `uv.lock` | 1 | `LOCK_FORMAT` in `src/bindle/project.py` | Bindle stops, and says so | Nothing is packed, until Bindle knows the new format |
| Format of uv's list, `pylock.toml` | 1 | `_sort` in `src/bindle/wheels.py` | Bindle stops, and says so | The same |
| Python inside of a bindle | 3.9 to 3.15 | `OLDEST` and `NEWEST` in `src/bindle/project.py` | The table with [dates](#dates-to-look-at-again) | A project that needs a newer Python is refused |
| Python for Bindle itself | 3.11 and newer | `requires-python` in `pyproject.toml` | The same table | An old Python gets no repairs for security any more |
| Ubuntu | 22.04, 24.04, 26.04 | `RELEASES` in `src/bindle/ubuntu_libraries.py` | A new one comes every two years, in April | Parts of Ubuntu can't come along for the new one. The opener says so, with a command. |
| The oldest Ubuntu | glibc 2.35, from 22.04 | `GLIBC` in `src/bindle/wheels.py`, and `OLDEST_GLIBC` in `src/bindle/carry_ubuntu/tools/open_on_ubuntu.py`. Change both. | Packages stop to offer files for it | Bindle says that a package has no ready-made file |
| Names of Ubuntu's packages | From the lists of the three Ubuntus | `PACKAGES` in `open_on_ubuntu.py` | With each new Ubuntu | The advice about missing parts could name a wrong package |
| Windows | 10 and 11 | `check_pc` in `src/bindle/carry/tools/open_bindle.py` | A test on [a real PC](TEST_ON_A_REAL_PC.md) | Perhaps a new guard of Windows stops the opener |
| `uv_build`, the tool that builds Bindle | 0.11 | `[build-system]` in `pyproject.toml` | uv warns while it builds, or can't build | Little at first, because the older one stays available. One day it may not know a new Python. |
| Our packages, `packaging` and `pytest` | The versions in `uv.lock` | `uv.lock` | `uv lock --upgrade --dry-run` shows newer ones, and changes nothing | Little at first. New kinds of package names are not understood. |
| Format of a bundle | 1 | `FORMAT`, in `src/bindle/__init__.py` and in `open_bindle.py`. A test checks that they are the same. | Only we change it | See [old sticks](#old-sticks-and-new-bindles) |

*glibc* is the part of Linux that nearly every program uses. A program made for a newer one doesn't start on an older one.

## Limits of versions

In `pyproject.toml` stands this line:

```toml
requires = ["uv_build>=0.11.26,<0.12"]
```

In plain words: "Take `uv_build` 0.11.26 or newer, but nothing from 0.12 on."

**Why is there an upper end?** The makers of uv raise the **middle** number when something may break. 0.11.27 only repairs things. 0.12 may want another way of writing `pyproject.toml`. Without the upper end, your project would get 0.12 on the day it appears, and could stop working although you changed nothing. [Their page](https://docs.astral.sh/uv/concepts/build-backend/) recommends such an upper end, and [this one](https://docs.astral.sh/uv/reference/policies/versioning/) explains the numbers.

**When do you raise it?** When you have the time to test, and not on the day that a new version comes. Good reasons are: you need something new, the old one gets no repairs any more, or your uv is already newer.

**How far?** To the next middle number, such as `>=0.12,<0.13`. Then test, as below.

Projects have such limits too. If a project has `required-version` in `pyproject.toml`, the uv on your PC must fit, or it refuses to work.

## How to update

**One thing at a time.** If you change three things and a test fails, you don't know which one it was.

1. **Start clean.** In the `bindle` folder, type this. **You should see** `nothing to commit, working tree clean`.

   ```powershell
   git status
   ```

2. **Make a branch.** That is a copy of the project for trying things. **You should see** `Switched to a new branch`.

   ```powershell
   git switch -c update-uv
   ```

3. **Change one thing.** For a package of ours, this gets the newest one. If there is a newer one, **you should see** `Updated`, with the old and the new number.

   ```powershell
   uv lock --upgrade-package packaging
   ```

   For the other things in the table above, change the place that stands there.
4. **Run the quick tests.** They take about half a minute. **You should see** `passed`, and no `failed`.

   ```powershell
   uv run pytest
   ```

5. **Run the same with the other Pythons.** Do it for 3.11, 3.12, and 3.13. **You should see** the same as before.

   ```powershell
   uv run --isolated --python 3.13 pytest
   ```

6. **Run the slow tests.** They need internet, and about ten minutes. For Ubuntu, they also need [a test Ubuntu](EMPTY_PC.md#the-empty-ubuntu). Without one, some are skipped.

   ```powershell
   uv run pytest -m slow
   ```

7. **Take one real project.** Pack it, open it on another PC or [an empty one](EMPTY_PC.md), and use it for a minute.
8. **Write it down.** Add a line to [the decisions](DECISIONS.md): what you changed, and why. Change the number on this page too.
9. **Keep it.** Save it, and bring it back into `main`. **You should see** a list of the changed files.

   ```powershell
   git add -A
   git commit -m "update uv to 0.12"
   git switch main
   git merge update-uv
   ```

**A new Ubuntu** needs a little more: add it to `RELEASES`, make a test Ubuntu of it, run the slow tests there, and check the names in `PACKAGES`. Ubuntu has a list of all files for that, named `Contents-amd64.gz`, in the folder of each version on [archive.ubuntu.com](https://archive.ubuntu.com/ubuntu/dists/).

## How to go back

**You haven't saved it yet?** This throws away what you changed since the last commit. Look at `git status` first, because it can't be undone.

```powershell
git restore .
```

**You saved it, but only in the branch?** Then `main` is still as it was. **You should see** `Switched to branch 'main'`.

```powershell
git switch main
```

**It is in `main` already?** This makes a new commit that takes back the last one. Nothing gets lost.

```powershell
git revert HEAD
```

**uv itself is too new?** This gets an exact older one. It only works if you got uv from its own installer.

```powershell
uv self update 0.11.26
```

After each of these, run `uv sync`, and then the quick tests.

## Old sticks and new Bindles

**Each bindle carries its own opener.** So a bindle on a stick doesn't need any Bindle on the other PC, and it doesn't care how new yours is.

There is only one format until now, number 1. This is what is true today. Each line has a test in `tests/test_updates.py`.

| What you do | What happens |
| --- | --- |
| Open an old bindle | Its own opener opens it |
| Open a newer bindle over an older one, on the same PC | It is brought up to date. Files that you changed stay. |
| Open an older bindle over a newer one | It works, and you have the older version again. On Ubuntu, it warns you first. |
| Open a bindle with another format than its opener knows | It stops, and says: "This bindle comes from another version of Bindle." This only happens if somebody mixed the files of two bindles. |
| A later Bindle writes its list on the PC in another way, and then you open an older bindle | The older one doesn't understand the list. It then replaces nothing that is there. Its own files go into a folder next to yours. |
| Pack with this Bindle over a bindle with a newer format | It writes a complete bindle with its own format. Files that it doesn't know stay on the stick. |

**What nobody can promise:** that an old bindle runs on every later Windows or Ubuntu. Its Python and its packages are as old as the bindle.

**If you change the format one day,** raise `FORMAT` in both places. Keep the tests with the first format. They show that an old stick still gets a clear answer.

## Dates to look at again

After these dates, the makers don't repair holes in the security any more. The dates come from the official pages, and were read in December 2026. Makers sometimes move them, so look there again.

| What | Support ends | What to do then | Official page |
| --- | --- | --- | --- |
| Python 3.9 and 3.10 | Ended in October 2025 and October 2026 | Bindle still carries them, because some projects need them. Move your project to a newer one. | [Python](https://devguide.python.org/versions/) |
| Python 3.11 | October 2027 | Raise `requires-python` of Bindle to 3.12 | The same |
| Python 3.12 | October 2028 | The same, to 3.13 | The same |
| Python 3.13 | October 2029 | The same, to 3.14 | The same |
| Python 3.14 | October 2030 | The same, to 3.15 | The same |
| Python 3.15 | October 2031 | Look which ones are there | The same |
| Ubuntu 22.04 | May 2027 | Decide if 24.04 becomes the oldest one. Raise both numbers of glibc. | [Ubuntu](https://ubuntu.com/about/release-cycle) |
| Ubuntu 24.04 | May 2029 | The same, with 26.04 | The same |
| Ubuntu 26.04 | May 2031 | Look which ones are there | The same |

For Ubuntu, this is the end of the usual support ("standard security maintenance"). Ubuntu also offers a longer one.
