# The empty PC

## Overview

A test tool opens a bindle on this PC, but hides everything that this PC has. It shows if a bindle leans on something that another PC wouldn't have. It comes close to an empty PC, but it isn't one.

## Outline

- **[Use it](#use-it):** one command.
- **[What it does](#what-it-does):** step by step.
- **[What it can't show](#what-it-cant-show):** read this before you trust it.
- **[The empty Ubuntu](#the-empty-ubuntu):** the same for bindles for Ubuntu.
- **[What the empty Ubuntu can't show](#what-the-empty-ubuntu-cant-show):** the same warning.

## Use it

Pack something first. Then give the tool the folder of the bindle, and a **new** folder for the test:

```powershell
uv run python tools/empty_pc.py "E:\Bindle My App" D:\bindle-test\pc
```

**You should see** what the opener and the program say, and then a list that ends with `GOOD` or `NOT GOOD`.

| More | What it does |
| --- | --- |
| `--try "python -m my_app --help"` | Runs this in the opened copy, not the Start file. Take something that ends by itself. |
| `--project D:\copy\my_app` | Also hides the project that was packed. Give it a **copy**, because it gets another name for a moment. |
| `--timeout 600` | Stops the program after so many seconds |

All of the test stays in the new folder. Delete it when you are done.

## What it does

1. **It hides this PC.** Only Windows' own folders are on the PATH, the list of places where Windows looks for programs. The user's folder is empty. No setting of uv, pip, or Python gets in. It checks that `python`, `uv`, and `git` can't be found.
2. **It opens the bindle,** with the same `OPEN ME.cmd` that a person double-clicks.
3. **It hides the first PC.** The drive and the copy of the project get another name. So nothing can lean on them.
4. **It starts the program.**
5. **It writes down every try to reach the internet,** in three ways:

| Who tries | How it is seen | Is it refused? |
| --- | --- | --- |
| Programs that ask a proxy, a helper for the internet. uv does. | The tool is that proxy | Yes |
| Python code | Python itself tells about each connection | Yes |
| Any other program | Windows has a list of all connections. The tool looks at it about 50 times a second. | No, it is only seen |

6. **It writes down every program that ran.** If one came from another place on this PC, it is named.
7. **It counts the room** at the fullest moment, and compares it with what the opener promised.
8. **It looks for traces:** small files that still name the folder of the first PC.

## What it can't show

- **A missing part of Windows.** This PC may have something that an empty one lacks, such as Microsoft's "Visual C++" files, a graphics driver, or codecs for sound and video.
- **An older or another Windows.** It is always the one of this PC.
- **A program that isn't Python and goes around the proxy.** It is seen, but not stopped. A very quick try could be missed. So could a question for an address (DNS), because Windows asks it for the program.
- **The registry,** where Windows keeps its settings. Programs can still read it, also the list of installed Pythons.
- **Full paths.** A program that has `C:\Program Files\...` written inside could still find it there. The list of programs would show it, but a file that is only read isn't shown.
- **A real drive.** Nothing here is slow, nearly full, formatted as exFAT, or pulled out.
- **A guard.** Virus scanners, the blue box of Windows, and the rules of a company act differently on another PC.
- **A person** who reads the messages for the first time.

So the last word has [a real PC](TEST_ON_A_REAL_PC.md).

## The empty Ubuntu

For bindles for Ubuntu, there is a second tool. It uses a real Ubuntu, in the part of Windows that is named WSL. Its name must begin with `bindle-test-`. The tool refuses all others, because it empties the home folder.

**Make one, once:**

1. Download a small Ubuntu from its makers, such as `ubuntu-base-24.04.5-base-amd64.tar.gz` from [cdimage.ubuntu.com](https://cdimage.ubuntu.com/ubuntu-base/releases/). Next to it is a file `SHA256SUMS`. Compare the fingerprint with what this command shows. **You should see** the same long text:

   ```powershell
   Get-FileHash D:\bindle-test\ubuntu-base-24.04.5-base-amd64.tar.gz
   ```

2. Make a WSL of it. **You should see** `The operation completed successfully.`

   ```powershell
   wsl --import bindle-test-2404 D:\bindle-test\wsl\2404 D:\bindle-test\ubuntu-base-24.04.5-base-amd64.tar.gz
   ```

3. In the `bindle` folder, prepare it. This turns off the bridge to Windows, and makes two empty drives. **You should see** `Ready.` Some warnings about `locale` above it are fine.

   ```powershell
   wsl -d bindle-test-2404 -u root -e sh tools/prepare_empty_ubuntu.sh
   wsl --terminate bindle-test-2404
   ```

**Use it:**

```powershell
uv run python tools/empty_ubuntu.py "E:\Bindle My App for Ubuntu" bindle-test-2404
```

**You should see** what the opener and the program say, some numbers, and `GOOD` or `NOT GOOD`. The options `--try` and `--timeout` are the same as above. `--drive vfat` takes a drive with FAT32, and not exFAT.

**What it does:**

1. It copies the bindle onto a drive in an image file, with exFAT or FAT32. So links and the marks of programs are lost, as on a real stick. Nothing can be started from that drive.
2. It cuts off the internet, and proves it: a download and a question for a name must fail first. Then it counts every further try. Ubuntu itself counts them, so no program can go around it.
3. A person without administrator rights opens the bindle.
4. The drive is taken away, and only then does the program start.
5. It looks if anything was left outside of the folder, or written to the drive. It compares the room with what was promised.

**All of it in one go.** This opens a small program in each of the Ubuntus that you name. It also stops it halfway, breaks files, and pulls out the drive:

```powershell
$env:BINDLE_TEST_UBUNTU = "bindle-test-2204 bindle-test-2404"
uv run pytest -m slow tests/test_ubuntu_way.py
```

**Remove it again.** This deletes that Ubuntu with all that is in it. Look at the name twice, because it can't be undone:

```powershell
wsl --unregister bindle-test-2404
```

## What the empty Ubuntu can't show

- **A desktop.** There is no app Files, no "Open in Terminal", no menu, and no window on a screen. The entry for the menu was only checked by a program that knows the rules for such files.
- **A real USB port.** The drive is an image file. It is mounted with the options that we know from Ubuntu, but Ubuntu didn't do it by itself. "Mounted" means that the drive is made visible in a folder.
- **A sound card, a microphone, or a camera.** Programs for them load, but nothing was heard.
- **An NVIDIA card with Ubuntu's own driver.**
- **The core of Ubuntu.** It is the one of WSL, and not Ubuntu's own.
- **A guard,** such as rules of a company, or the rules that newer Ubuntus have for some programs.
- **A person** who reads the messages for the first time.

So here too, the last word has [a real PC](TEST_ON_A_REAL_UBUNTU.md).
