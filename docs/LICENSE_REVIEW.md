# Licenses to check

## Overview

What Bindle uses and carries from others. This is a list for a person to check. It makes no judgment.

## Outline

- **[In Bindle](#in-bindle):** what it uses by itself.
- **[On the stick](#on-the-stick):** what it copies to other PCs.

## In Bindle

| What | Used for | What it says | Checked by a person |
| --- | --- | --- | --- |
| `packaging` | Reads the names of wheels, and which Python a project needs | Not looked up yet | No |
| `pytest` | Runs the tests. Never carried. | Its package names MIT | No |
| `uv_build` | Makes a package of Bindle itself. uv gets it when it is needed. | Not looked up yet | No |
| `uv` | Finds and installs packages. Bindle starts it as a program. | Not looked up yet | No |

| Ubuntu, as a small root file system | The test tool opens bindles in it. Never carried. | Not looked up yet | No |
| `exfatprogs`, `dosfstools` | Make the drives of the test Ubuntu. Never carried. | Not looked up yet | No |

`pip` was in this list before. Bindle doesn't use it any more.

## On the stick

| What | Where it comes from | What it says | Checked by a person |
| --- | --- | --- | --- |
| `uv.exe` | A copy of the one on this PC | Not looked up yet | No |
| Python | uv downloads it | Not looked up yet | No |
| The packages of a project | The addresses in its `uv.lock` | Each one has its own license. **Look at them before you give a bindle to somebody else.** | No |
| Building tools, such as `hatchling`, `editables`, `setuptools`, and `wheel` | The package index of the project. Only if a project needs them. | Not looked up yet | No |
| Models and other extras | The project | The same | No |
| uv for Linux | Its official releases on GitHub. Only in a bindle for Ubuntu. | Not looked up yet | No |
| Python for Linux | The official releases of `python-build-standalone` on GitHub. Only in a bindle for Ubuntu. | Not looked up yet. Its `licenses` folder isn't in the small version that we carry. | No |
| Parts of Ubuntu, as `.deb` files | Ubuntu's archive. Only those that a project names in `libraries`, and what they need themselves. | Each one has its own license, in `usr/share/doc/<name>/copyright` inside of it. **Look at them before you give a bindle to somebody else.** | No |
