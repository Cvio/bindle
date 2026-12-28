# Test it on a real PC

## Overview

This test shows if Bindle really works: with a real USB stick, and a second PC. You don't have to know anything about programming. It takes about 30 minutes, and much of that is waiting.

## Outline

- **[What you need](#what-you-need):** two PCs and a stick.
- **[Part 1](#part-1-pack-on-the-first-pc):** pack, on the first PC.
- **[Part 2](#part-2-open-on-the-second-pc):** open, on the second PC.
- **[Part 3](#part-3-three-small-tricks):** try to break it.
- **[Clean up](#clean-up):** leave no mess.
- **[Fill this in](#fill-this-in):** the table with the results.

## What you need

- **The first PC,** with Windows 10 or 11, internet, and the `bindle` folder. [This page](USE_UV.md) shows how to get uv and a project.
- **The second PC,** with Windows 10 or 11. Best is one that nobody ever used for programming. It must have an Intel or AMD processor.
- **A USB stick** with at least 2 GB free. What is on it stays there.

Look up two things on the second PC. Press the Windows key, type `about your pc`, and press Enter. **You should see** "System type". It must say `x64-based processor`. Write down the edition and version of Windows too.

## Part 1: Pack, on the first PC

1. Plug in the stick. Open the Explorer, the yellow folder at the bottom of the screen. Under "This PC", **you should see** the stick with a letter, such as `E:`. If yours has another letter, use that one below.
2. Right-click the stick, and choose "Properties". Write down the "File system", such as `exFAT` or `FAT32`. Close the window.
3. Open the `bindle` folder in the Explorer. Click into the line with the address at the top, type `powershell`, and press Enter. **You should see** a window for commands.
4. Bindle can carry itself. That is the smallest test. Type this, and press Enter:

   ```powershell
   uv run bindle pack . E:\
   ```

   **You should see** steps such as `Copying Python, for the other PC`. At the end stands `Packed: E:\Bindle bindle`. Write down how long it took.
5. At the bottom right of the screen, click the small arrow and then the picture of a stick. Choose "Eject". **You should see** "Safe to Remove Hardware". Now pull out the stick.

## Part 2: Open, on the second PC

1. **Turn off the internet.** Click the network picture at the bottom right, and click "Airplane mode" so that it lights up. If there is a network cable, pull it out. Open a browser, and go to any page. **You should see** that there is no internet.
2. Plug in the stick, and open it in the Explorer. **You should see** the folder `Bindle bindle`. Open it.
3. Double-click **OPEN ME**.
4. Perhaps a blue box appears: **"Windows protected your PC"**. Windows shows it for programs that it doesn't know. You packed this one yourself, so it is fine here. Click **"More info"**, and then **"Run anyway"**. Never do that with a file from somebody that you don't know. Write down if the box came.
5. **You should see** a black window. It says where everything goes, and how much room it needs. Press Enter.
6. Wait. A line fills up, four times. Write down how long it takes. **You should see** `Done! You can take the drive out now.` Another window opens, with the new folder.
7. Press Enter to close the black window. Eject the stick, as in part 1, and **pull it out**.
8. In the new folder, double-click **Start bindle**. If the blue box comes again, do the same as before. **You should see** a black window that waits for commands. Type this, and press Enter:

   ```powershell
   bindle --help
   ```

   **You should see** a text that begins with `usage: bindle`. **That is the moment. It works.**
9. In the same window, type `where python`, and press Enter. The first line **should** have `Bindle\bindle` in it. Close the window.

If anything went differently, take a photo of the screen, and stop here.

## Part 3: Three small tricks

1. **Open it twice.** Plug in the stick, and double-click **OPEN ME** again. **You should see** `It is there already, so there is nothing to do.`
2. **Pull it out too early.** In the Explorer, go to your own folder, then `Bindle`. Delete the folder `bindle` in it. Start **OPEN ME** again, press Enter, and pull out the stick while the first line fills up. **You should see** a message that the drive is gone, or that something stopped the program. It should say what to do next.
3. **Go on.** Plug in the stick, and start **OPEN ME** once more. **You should see** `Done!` again.

## Clean up

On the second PC, delete the folder `Bindle` in your own folder, and turn the internet on again. On the stick, delete `Bindle bindle`. Bindle leaves nothing else behind.

## Fill this in

Don't write names or passwords into it.

| Question | Your answer |
| --- | --- |
| Windows on the second PC, such as "11 Home 24H2" | |
| File system of the stick, and its size | |
| Was the second PC ever used for programming? | |
| How long did packing take? | |
| Did the blue box come? For OPEN ME, for Start, or for both? | |
| Did a virus scanner say something? What? | |
| How long did opening take? | |
| Did `bindle --help` work without the stick and without internet? | |
| Trick 1: what did it say? | |
| Trick 2: what did it say? | |
| Trick 3: did it end with "Done!"? | |
| Which sentence on the screen or on this page was hard to understand? | |

A second round with a large program is worth it. Pack one with a model or with PyTorch, on the stick that you would really use.
