# Set up ChangeView

ChangeView is a free add-on that helps an AI app look at videos, screenshots and web pages for less money. Setting it up takes about five
minutes and needs an internet connection.

You need one of these AI apps, installed and opened at least once: **Claude Desktop**, **Claude Code** or **Cursor**.

## Steps

1. **Install Python**, the free program that ChangeView runs on, from [python.org/downloads](https://www.python.org/downloads/). You need
   version 3.12 or newer. On Windows, do not use the Microsoft Store to get it.
2. **Download ChangeView:** on its GitHub page, press the green **Code** button, then **Download ZIP**.
3. **Unpack the ZIP file.** On Windows, right-click it and choose **Extract All**. On a Mac, double-click it. Put the folder somewhere you
   will find it again.
4. **Close your AI app.** Use Quit, not only the close button.
5. **Start the setup file** in the folder:
   - Windows: double-click **Setup ChangeView**. If a blue box says "Windows protected your PC", choose **More info**, then **Run anyway**.
   - Mac: double-click **Setup ChangeView.command**. If the Mac blocks it, open **System Settings**, **Privacy & Security**, scroll down and
     choose **Open Anyway** ([Apple's explanation](https://support.apple.com/guide/mac-help/mh40617)).
   - Linux: open a terminal (the window for typed commands) in the folder and type `bash "Setup ChangeView.command"`.

   Only do this with a copy you downloaded from the project's own page.
6. **Answer the questions.** Type the number and press Enter. If unsure, just press Enter: you get videos and screenshots, and the AI cannot
   click anything.
7. **Read the last line.** "Everything works." means you are done.
8. **Open your AI app again** and ask, for example: *"What happens in the video demo.mp4 in my Downloads folder?"*

The AI can open files only in your Desktop, Documents, Downloads, Pictures and Videos folders. What it looks at is sent to the company
behind your AI app.

## If you chose web pages

The AI uses its own separate browser window. Open it first by double-clicking **Open ChangeView browser** (Mac:
**Open ChangeView browser.command**). You need Chrome, Edge or Brave.

**The AI can click and type there, and could press any button, including Buy, Send and Delete.** Do not sign in to your bank or other private
accounts in that window, and close it when you are done.

## Two optional extras

The setup tells you if they are missing, and gives the line to type to get them.

- **Tesseract** reads captions (words written over a video) and blurry text. Sharp text is read by Windows itself.
- **ffmpeg** is only for recording your screen.

## If something goes wrong

| What you see | What to do |
|---|---|
| "Python 3.12 or newer was not found" | Do step 1, then start the setup file again |
| "Setting up did not finish" | Check your internet connection, quit your AI app, start the setup file again |
| "No supported AI app was found" | Install your AI app, open it once, quit it, start the setup file again |
| "Left alone: its settings file is not valid JSON" | The app's settings file has a typing mistake. Nothing was changed. Ask someone to fix the file named on screen |
| "ChangeView did not answer within 19 seconds" | Start the setup file again. The first time can be slow while virus protection checks the new files |
| The AI app does not mention ChangeView | Quit the app completely and open it again. Then start the setup file again and read its last lines |
| The Mac says the file cannot be run | In Terminal, type `bash ` (with a space), drag the setup file into the window, press Enter |

## Update or remove

- **Update or repair:** download the new ZIP and start its setup file. Or start the old one again.
- **Remove it from your AI apps:** quit them, open a terminal and type one line.
  - Windows (Start menu, type `cmd`): `"%USERPROFILE%\.changeview\app\Scripts\python.exe" -P -m changeview setup --remove`
  - Mac or Linux: `~/.changeview/app/bin/python -P -m changeview setup --remove`
- **Delete it completely:** after that, delete the folder `.changeview` in your home folder, and the folder you unpacked. The `.changeview`
  folder also holds prepared recordings and the separate browser's sign-ins.
