# CLAUDE.md: Bindle

## Overview

Bindle carries a Python project to a PC without internet, on a drive. Work test-first, one small step at a time, and teach the developer you're working with as you go.

## Outline

- **[Read first](#read-first):** where the facts are.
- **[Writing](#writing):** for people of every level.
- **[Hard rules](#hard-rules):** things you never do.
- **[Working](#working):** tests, commits, and pushes.

## Read first

[How it works](docs/HOW_IT_WORKS.md), [the empty PC](docs/EMPTY_PC.md), [the plan](docs/PLAN.md), and [the decisions](docs/DECISIONS.md). Before you change a version or a format, read [how to keep Bindle healthy](docs/UPDATES.md).

## Writing

- Every page has an Overview, an Outline with links, and then the details in the same order.
- Write for somebody who has never programmed. Plain words, and short sentences.
- After every command, say what the reader should see.
- A message on the screen says what is wrong, why, and what to do next.
- No promises about things that aren't built.
- Bindle is for every uv project. Don't name one of our own projects in the code, the messages, or the guides, and take examples from different fields.

## Hard rules

**Other people's data**

- Never delete or change anything that Bindle didn't make: on the drive, or on the other PC.
- Never pack secrets. If a new kind of secret file turns up, add it to `SECRET` in `src/bindle/project.py`.
- The other PC's settings stay as they are. No entries in the registry, and no change of the system's PATH.
- Never install a driver, and never ask for administrator rights, without the person starting it.

**The openers** (`src/bindle/carry/` for Windows, `src/bindle/carry_ubuntu/` for Ubuntu)

- They use only what comes with Python. On Ubuntu, also plain `sh`, and programs that every Ubuntu has.
- The one for Ubuntu uses parts of the one for Windows. Run the tests of both after a change.
- They never use the internet.
- Never start, change, or remove a WSL whose name doesn't begin with `bindle-test-`. The others belong to a person.

**No outside contact**

- Never contact, message, post, comment, or open issues anywhere, for any reason. Never draft such messages either.

**Other**

- Never write a developer's name or personal details in docs, code, or tests.
- Never make a license judgment. Add new things to `docs/LICENSE_REVIEW.md` for a person to check.
- Don't add a package without asking.

## Working

- Write the test first, see it fail, then write the code.
- `uv run pytest` is quick, and needs no internet. `uv run pytest -m slow` packs and opens real projects, and takes about ten minutes. Set `BINDLE_STORE` to a folder, and it keeps the downloads. Run both before a commit that changes packing or opening. With `BINDLE_TEST_UBUNTU` set to the names of [test Ubuntus](docs/EMPTY_PC.md#the-empty-ubuntu), the slow run also opens bindles there.
- One commit for each small step. Push only when the developer says so.
- Log each choice in `docs/DECISIONS.md`.
