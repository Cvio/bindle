# The plan

## Overview

Bindle grows in rings. Each ring is useful by itself, and each one is only done when it has worked on a real, clean PC with the internet off.

## Outline

- **[Ring 1](#ring-1-python-projects):** Python projects, Windows to Windows.
- **[The window](#the-window):** the same, with a friendly face.
- **[Ring 2](#ring-2-ubuntu):** Windows to Ubuntu.
- **[Ring 3](#ring-3-installers):** drivers and building tools.
- **[Not planned](#not-planned):** where we stop.

## Ring 1: Python projects

| Part | Status |
| --- | --- |
| Pack a project with its packages, Python, and models | Works |
| Open it on a PC without anything | Works in [a test that plays an empty PC](EMPTY_PC.md) |
| Many kinds of projects, and Python 3.9 to 3.14 | Works, or is refused with a reason |
| Things that go wrong: a full drive, a broken file, a stop halfway | Tested. Nothing of the person gets lost. |
| Real projects | Six of eight work in the test as they are. The other two work after a small change in the project. |
| **A real, clean PC, with a real stick** | **Open.** [This page](TEST_ON_A_REAL_PC.md) shows how. This ring isn't done before that. |

Small things for later:

- While large packages are downloaded, show how much is left, and in which one
- Let the opener work from a folder on the network
- Look for passwords inside of files, not only at the names
- Refuse the internet for every program in the empty PC, not only for Python and uv

## The window

- Plug in a drive, pick a project, and see how full the drive gets
- A list of what comes along, and what stays home
- On the other PC: a checklist that turns green, and one large button
- A drive with several bindles shows all of them

## Ring 2: Ubuntu

| Part | Status |
| --- | --- |
| Pack for Ubuntu on Windows | Works |
| Open it on Ubuntu 22.04, 24.04, and 26.04 | Works in [real, empty Ubuntus](EMPTY_PC.md#the-empty-ubuntu) inside of Windows |
| Things that go wrong: a full PC, a broken file, a stick that is pulled out, a stop halfway | Tested there |
| Parts of Ubuntu itself, without a password | Works, if the project names them |
| Real projects | Six of six open. Two need a file that must be built on Ubuntu once. |
| **A real Ubuntu PC, with a real stick** | **Open.** [This page](TEST_ON_A_REAL_UBUNTU.md) shows how. This ring isn't done before that. |

Small things for later:

- Something to double-click. It needs a real desktop to show that it works.
- Make one opener out of the two, after the one for Windows was tested on a real PC
- On Windows, say it if an older bindle is opened over a newer one. The opener for Ubuntu does.
- Packing on Ubuntu itself
- Other systems, such as Debian, and PCs with an ARM processor

## Ring 3: Installers

Some things can't be in a folder of a project: the NVIDIA driver, and Microsoft's building tools. Their makers offer installers that work without internet. Bindle gets the right one, checks if the PC needs it, and shows the person how to run it. It never installs a driver by itself.

## Not planned

- Every program, and every kind of Linux
- Moving a whole PC. There are good backup programs for that.
- Getting around a PC's rules. If a PC doesn't allow sticks or new programs, ask the person who takes care of it.
