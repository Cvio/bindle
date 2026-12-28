# Test it on a real Ubuntu PC

## Overview

This test shows if a bindle for Ubuntu really works: with a real USB stick, and a real PC with Ubuntu. You don't have to know Ubuntu, or anything about programming. It takes about 40 minutes.

## Outline

- **[What you need](#what-you-need):** a Windows PC, an Ubuntu PC, and a stick.
- **[Words](#words):** four words that you will meet.
- **[Part 1](#part-1-pack-on-windows):** pack, on Windows.
- **[Part 2](#part-2-look-around-on-ubuntu):** find your way on the Ubuntu PC.
- **[Part 3](#part-3-open-it):** open the bindle, and start the program.
- **[Part 4](#part-4-the-menu):** start it from the menu.
- **[Part 5](#part-5-three-small-tricks):** try to break it.
- **[Clean up](#clean-up):** leave no mess.
- **[Fill this in](#fill-this-in):** the table with the results.

## What you need

- **The first PC,** with Windows 10 or 11, internet, and the `bindle` folder. [This page](USE_UV.md) shows how to get uv.
- **The second PC,** with Ubuntu 22.04 or newer, and an Intel or AMD processor. You must be able to log in. You don't need its password for anything else.
- **A USB stick** with at least 1 GB free. What is on it stays there.

## Words

| Word | In plain words |
| --- | --- |
| Terminal | A window where you type commands. You type one line, and press Enter. |
| Files | The app that shows your folders, as the Explorer does on Windows. Its picture is a folder, on the left side of the screen. |
| Home | Your own folder on Ubuntu. In commands it is written `~`. |
| Eject | To tell the PC that you want to pull out the stick. In Files, it is a small arrow next to the name of the stick. |

**Copy and paste in the terminal** need one more key than usual: Ctrl, Shift, and C to copy, and Ctrl, Shift, and V to paste. If you select text with the mouse, you can also click with the right button.

## Part 1: Pack, on Windows

1. Plug in the stick, and look up its letter in the Explorer. Below it is `E:`. If yours has another letter, use that one.
2. Right-click the stick, and choose "Properties". Write down the "File system", such as `exFAT` or `FAT32`. Close the window.
3. Open the `bindle` folder in the Explorer. Click into the line with the address at the top, type `powershell`, and press Enter. **You should see** a window for commands.
4. Bindle can carry itself. That is the smallest test. Type this, and press Enter:

   ```powershell
   uv run bindle pack . E:\ --for ubuntu
   ```

   **You should see** some steps, and near the end `Packed: E:\Bindle bindle for Ubuntu`. Then comes a note that it wasn't tried out. That is right: Windows can't run programs for Ubuntu.
5. At the bottom right of the screen, click the small arrow and then the picture of a stick. Choose "Eject". **You should see** "Safe to Remove Hardware". Now pull out the stick.

## Part 2: Look around, on Ubuntu

1. Log in. Click the corner at the **top right** of the screen. A small menu opens. Turn off Wi-Fi there, or turn on "Airplane Mode". If there is a network cable, pull it out.
2. Open the terminal: press the keys **Ctrl, Alt, and T** together. **You should see** a dark window. It shows a short line that ends with `$`. There it waits for you.
3. Type this, and press Enter:

   ```sh
   cat /etc/os-release
   ```

   **You should see** about ten lines. Write down what stands after `PRETTY_NAME`, such as `Ubuntu 24.04.3 LTS`.
4. Type `python3 --version`, and press Enter. Write down what it says. "Not found" is fine too. Bindle doesn't need it.
5. Close the terminal: type `exit`, and press Enter.

## Part 3: Open it

1. Plug in the stick. **You should see** its name in the app Files, on the left. Click it. If Files isn't open, click the picture of a folder on the left side of the screen.
2. Open the folder **Bindle bindle for Ubuntu**. **You should see** `open-me.sh` and `START HERE.txt` in it.
3. Click with the **right** mouse button on an empty place in that folder. Choose **"Open in Terminal"**. **You should see** the dark window again. The line now has the name of the folder in it.

   Is there no "Open in Terminal"? Write that down. Then press Ctrl, Alt, and T together. Type `sh` and a space. Drag the file `open-me.sh` from Files into the window, let go, and press Enter. Go on with number 5.
4. Type this, and press Enter:

   ```sh
   sh open-me.sh
   ```

5. **You should see** `Getting ready`, and after a few seconds where the program goes, and how much room it needs. It also says `Password: not needed`. If anything asks you for a password, stop, and write it down.
6. Press Enter. **You should see** four steps, and then `Done!`. Write down how long it took.
7. It asks if the program shall be in the menu. Type `y`, and press Enter. **You should see** the name of a small file.
8. A little above, it shows a line that starts the program. It looks like this, with your name in it: `'/home/you/Bindle/bindle/Start bindle.sh'`. Select that line with the mouse, with both `'` marks. Click it with the right button, and choose "Copy".
9. Now the stick can go. Type `cd`, and press Enter. In Files, click the small arrow next to the stick. **You should see** that it disappears from the list. **Pull it out.** If Ubuntu says that the stick is busy, write that down.
10. In the terminal, paste the line: click with the right button, and choose "Paste". Press Enter. **You should see** `Everything is ready`.
11. Type this, and press Enter:

    ```sh
    bindle --help
    ```

    **You should see** a text that begins with `usage: bindle`. **That is the moment. It works.**
12. Type `which python`, and press Enter. **You should see** a line with `/Bindle/bindle/` in it. Type `exit`, and press Enter.

If anything went differently, take a photo of the screen, and stop here.

## Part 4: The menu

This part was never tried on a real desktop. So every answer helps.

1. Press the Windows key. Type `bindle`. **You should see** an entry with that name. It may have a plain picture.
2. Press Enter. **You should see** a dark window that says `Everything is ready`. Type `exit`, and press Enter. It says `Press Enter to close this window`.

## Part 5: Three small tricks

1. **Open it twice.** Plug in the stick, and do number 1 to 6 of part 3 again. **You should see** `It is there already, so there is nothing to do.`
2. **Pull it out too early.** In Files, click "Home", and then the folder `Bindle`. Delete the folder `bindle` in it. Start `sh open-me.sh` again, press Enter, and pull out the stick at once. **You should see** a message that says what is wrong, and what to do next. If it was too quick for you, that is fine. Write it down.
3. **Go on.** Plug in the stick, and open it once more. **You should see** `Done!` again.

## Clean up

1. In Files, click "Home", and delete the folder `Bindle`.
2. The entry in the menu is one small file. Open a terminal, type this, and press Enter:

   ```sh
   rm -i ~/.local/share/applications/bindle-*.desktop
   ```

   It asks before it deletes. **You should see** a name that begins with `bindle-`. Type `y`, and press Enter.
3. Turn the internet on again. On the stick, delete the folder `Bindle bindle for Ubuntu`.

## Fill this in

Don't write names or passwords into it.

| Question | Your answer |
| --- | --- |
| What stands after `PRETTY_NAME`? | |
| File system of the stick, and its size | |
| Was the PC ever used for programming? | |
| Was there "Open in Terminal"? | |
| Did anything ask for a password? | |
| How long did opening take? | |
| Did ejecting work, or was the stick busy? | |
| Did `bindle --help` work without the stick and without internet? | |
| The menu: was the entry there, and did it start? | |
| Trick 1: what did it say? | |
| Trick 2: what did it say? | |
| Trick 3: did it end with `Done!`? | |
| Which sentence on the screen or on this page was hard to understand? | |

**A second round** is worth it, with a program that has a window, or uses the microphone. No test showed these on a real Ubuntu yet: a window on the screen, a real sound card, and an NVIDIA card.
