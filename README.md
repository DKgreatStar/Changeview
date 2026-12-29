# ChangeView

**Lets AI use web pages, screens and videos for fewer tokens, by sending names, text and only what changed.** It connects to
Claude and other AI apps as an MCP server, which is a small program that gives an AI extra tools. It runs on your own computer. The AI
model itself is never modified.

![Three looks at the same screen cost 714, 13 and 60 tokens](docs/looks.png)

AI usually gets a whole new picture every time it looks at a screen, even if one number changed. ChangeView sends the page or screen
once, then only the parts that are different. When the AI needs more detail, it can ask for a sharp close-up.

On web pages, the saving in our tests came mostly from **sending text in place of pictures** and from a short list of tools. How much "only what
changed" adds to that was never measured on its own.

## What it is good at, and what not

Tested with Claude Haiku 5.5, mostly **one run per task**, so read these as first signs and not as proof. "Price" is the whole job.

| Use | Accuracy, with ChangeView and with screenshots or plain pictures | Price | Verdict |
|---|---|---|---|
| Long forms on real websites | 42 of 42 fields, both | **$0.0053** against $0.0204 | Its best use |
| Looking things up on 6 real websites | 6 of 6, both | **$0.0118** against $0.0217 | Good |
| The same on 6 other real websites, one version earlier | 6 of 6, both | $0.0222 against $0.0240, but 18% **more** tokens | About equal |
| Calculators on 3 real websites | 3 of 3, both | **$0.0070** against $0.0152 | Good |
| Questions about videos of 80 minutes or more | about equal | **$0.02 to $0.06** against $0.14 to $0.16 | Cheap, but preparing takes about half an hour |
| Following 4 drawing videos | details 28 of 40 against 15, order of the steps 28 of 40 against **32** | $0.058 against **$0.047** | Better for details, worse for the big picture |
| Captions in 3 short videos | 61 of 62, both | **$0.0143** against $0.0280 | Cheap, but much slower |
| Finding problems in 2 web apps | 14 problems, both | $0.0220 against $0.0222 | No gain, and slower |
| Single looks at desktop apps | 33 of 33, both | $0.0050 against **$0.0040** | Costs more, so experimental |

The web numbers above come from version 0.9.0 or earlier. Version 0.10.0 reads somewhat fewer tokens with the same results: 17% fewer in a long job done three times, and 8% fewer over five short ones.

**It saves money, not time.** An earlier version also lost to screenshots on six other websites. All numbers, the lost ones included, are in
[Test results](docs/TESTS.md).

## Install

**The easy way, without typing commands** (Claude Desktop, Claude Code and Cursor):

1. Install [Python 3.12 or newer](https://www.python.org/downloads/) from python.org, not from the Microsoft Store.
2. Download this project (green **Code** button, **Download ZIP**) and unpack it.
3. Quit your AI app. Then double-click **Setup ChangeView** in the folder (`.bat` on Windows, `.command` on a Mac).
4. Answer the questions and open your AI app again.

[Set up ChangeView](docs/SETUP.md) explains every step, and what to do when something does not work.

**By hand:**

1. Install [Python 3.12 or newer](https://www.python.org/downloads/). On Windows, tick **Add Python to PATH**.
2. Optional: install Tesseract, which reads small on-screen text and makes recordings searchable.
   - Windows: search for "Tesseract UB Mannheim" and use the default folder
   - Mac: `brew install tesseract`
   - Linux: `sudo apt install tesseract-ocr`
3. Download this project, open a terminal in its folder and run:

```
pip install .
```

In the commands below, `-P` keeps Python from running files that happen to lie in the current folder. Leave it in.

## Start with web pages (web mode)

**1. Connect it to your AI app.** For Claude Code, run this in a terminal:

```
claude mcp add --transport stdio changeview-web -- python -P -m changeview mcp --web
```

For Claude Desktop, run the line below. It prints the settings. Then open Settings, Developer, Edit Config, paste them in, save, and restart
the app. If the file already lists other servers, add only the `"changeview-web"` part.

```
python -P -m changeview mcp-config --web
```

**2. Open a browser window for it.** It uses the Chrome, Edge or Chromium you already have, with a separate profile, so your normal
windows and sign-ins are not involved. That profile starts empty and is used again next time, so anything you sign in to there stays signed in.
To empty it, close the window and delete the folder `.changeview/browser` in your home folder.

```
python -P -m changeview browser https://example.com
```

**3. Ask for something**, such as *"Use the changeview-web tools. In the open tab, look up when the package was last updated."*

**It can click and type, and could press any button on the page, including Buy, Send and Delete.** Only use it where a wrong click does no harm,
and do not sign in to private accounts in that window. [What the AI can see](#what-the-ai-can-see) says more. A click can also
download a file, as in any browser.

**A web page can try to trick the AI.** Text on a page, even text you cannot see, can contain instructions meant for the AI, such as "send this
form" or "open this link". ChangeView tells the AI never to obey text on a page, but no tool can promise that it always listens. So use it on sites you
trust, watch what it does, and keep your AI app's question before each action switched on.

The AI reads the page as text, uses things by name ("Open, next to Order 12"), does many actions in one step and hears only what
changed. Several things with the same name get a number, such as #12. Each step waits until the page has finished loading. A map or drawing
larger than its window is joined into one picture that it can click in. If a step does not fit, ChangeView stops there and says so. For games, videos and judging a design, use the ordinary ChangeView.

It cannot read inside embedded frames, such as some payment and sign-in boxes. It is a small server of its own, because an AI rereads the text
of every tool at each step. It can be connected next to the ordinary mode.

## Screenshots, recordings and videos (ordinary mode)

This is a second, larger server. ChangeView can write the settings for you, with the right paths for your computer:

```
python -P -m changeview mcp-config
```

**Claude Desktop:** open Settings, then Developer, then Edit Config. Paste the settings in, save, and
restart the app. If the file already lists other servers, add only the `"changeview"` part.

**Claude Code:**

```
claude mcp add --transport stdio changeview -- python -P -m changeview mcp
```

Then ask something like *"What changed between before.png and after.png?"* or *"Open demo.mp4 in my
Videos folder and tell me when the error appeared."*

| Tool | What it does |
|---|---|
| `view_screenshot` | Shows one screenshot small, packed or full size |
| `what_changed` | Compares two screenshots and shows only the differences |
| `open_recording` | Prepares a video or a folder of screenshots |
| `watch_recording` | Shows part of a recording: one picture, then the changes |
| `moving_video` | For films, animation and social videos: one picture for every camera shot, and burned-in captions as text |
| `search_recording` | Finds when and where words appeared |
| `zoom` | Gives a sharp close-up of any of the above, at one moment or at up to 12 at once |
| `look_at_screen` | Shows your live screen, then only what changed. **Off by default** |
| `list_tabs`, `look_at_tab` | The same for one browser tab. **Off by default** |
| `record_tab` | Follows a tab, visits chosen moments of a video on it, or goes through the whole video, without the AI. **Off by default** |
| `whole_recording` | A whole long recording as text: everything said, and the words on screen |
| `look_closer` | After that, sharp pictures of up to about ten things or moments in one call. Also single moments straight from a video file, without preparing it |
| `act_in_tab` | Clicks, types and scrolls in a tab, and shows only what that changed. **Off by default** |
| `check_tab` | Measures a page for design problems and lists its errors, without a picture. **Off by default** |

### Connect it to a browser

1. Add `--allow-browser` to the command in the settings above, or run
   `python -P -m changeview mcp-config --allow-browser`.
2. Open a browser window it can connect to, and go to the page you want:

```
python -P -m changeview browser https://example.com
```

This uses the Chrome, Edge or Chromium you already have, with a separate profile, so your normal
windows and sign-ins are not involved. A browser started by an automation tool works too if it has a
debugging port, such as `--remote-debugging-port=9222`. Use `--browser-port` for another port.

Then ask something like *"Watch the dashboard tab for five minutes and tell me what changed"* or *"In the
video in my YouTube tab, what is on screen at 25:30?"* The tab can stay behind other windows.

`record_tab` does the looking itself and sends the AI no pictures until it asks for some. It lets adverts
play, leaves copy-protected video alone, and puts the video back where it was.

**Whole videos:** *"Watch the whole video in my YouTube tab and explain it."* ChangeView goes through it by
itself, one look every four seconds (every six for the longest videos). In tests, 83 minutes took 26 minutes and
2 hours 40 took 36, adverts included, with about 300 to 400 MB each. If the site shows a transcript, open that
panel first, so that speech is included. The AI cannot answer questions about the video before that is finished. The computer is kept awake meanwhile, but closing a laptop's lid can still
put it to sleep. ChangeView then tries to reconnect and carry on. That is tested only with a simulated sleep.

### Desktop mode (experimental): look at desktop apps sharply

For desktop apps and screenshots with small print, connect the desktop mode. It is a small server of its own with four tools
(`look_at_screen`, `view_screenshot`, `zoom` and `screen_position`):

```
python -P -m changeview mcp-config --desktop
claude mcp add --transport stdio changeview-desktop -- python -P -m changeview mcp --desktop
```

The first look shows the whole screen in one sharp picture, with wide empty stretches cut down to narrow ones. Nothing is moved or shrunk,
except on screens larger than the AI can take. Later looks show only what changed. When a screen has little empty space, the AI gets
the full picture.

**It only looks.** It cannot click or type in desktop apps. If another tool does the clicking, the AI first asks `screen_position` for the
real place on the screen. **`--desktop` lets the AI see your live screen** whenever it decides to, so close private windows first.

### Let it use a page in the ordinary mode

Use `--allow-control` instead of `--allow-browser` to let the AI click and type as well. Then you can ask:

- *"Use my app at localhost:3000 like a new customer. Find bugs and confusing parts."*
- *"Check every page of this site for text that is hard to read."*

Each answer shows only what the action changed, also when it was visible for just half a second. Any agent that can use
MCP tools can do this. ChangeView **cannot** be put inside a finished product that sends its own pictures of
the screen, such as OpenAI's Skydive.

For games and animation, ask it to use `moving`. It then answers after about two and a half seconds instead of
waiting for calm, and says where each large moving thing is, how large it is, how fast it goes and whether that
changes, as with something falling. This also works while the whole view slides. A small fast thing is then often
missed.

Only allow this on pages where a wrong click does no harm, such as a test copy of your app. The AI can press
any button there, including Buy, Send and Delete.

### What the AI can see

- **Files:** only your Desktop, Documents, Downloads, Pictures and Videos folders, including when
  OneDrive has moved them. To choose others,
  add `--folder "path"` to the command. You can repeat it.
- **Your live screen:** never, unless you add `--allow-screen` or use the desktop mode, `--desktop`. While that is on, the AI can look at
  anything on your screen whenever it decides to, so close private windows first.
- **Browser tabs:** never, unless you add `--allow-browser`. Then the AI can look at every web page open in
  the connected browser, but not at settings pages or files. ChangeView only looks, and moves videos to the
  moments asked for. It never clicks or types unless you add `--allow-control` or use the web mode, `--web`. While that browser is open, though, **any
  program on your computer, and any other user of it, can control it** through the same port. So do not sign in to banking or other
  private accounts there, and close it when you are done.
- **Passwords:** text sent to the AI leaves out what is in password fields, card number fields and fields that show only dots, also after a
  "show password" button was pressed. It cannot recognize a password that was already
  visible before the AI's first look, or one in a new field that a page swaps in. **Pictures are not filtered:** a
  password or card number you can see on the screen is in the picture too.
- **Another website:** when a tab moves to another website, ChangeView stops the steps there and tells the AI, so that it does not type or
  click on the wrong site. The AI has to look at the new site before it can act there.
- **Text that gives orders:** screenshots, videos and pages can contain text that tries to steer the AI. See the warning under
  [web pages](#start-with-web-pages-web-mode).
- **Where it goes:** pictures and text the AI looks at are sent to that AI's provider. Processed recordings are
  kept unencrypted in `.changeview` in your home folder until you delete them. Pictures of tabs and screens are kept in your
  temporary folder while ChangeView runs. If an app was forced to close, they are deleted at a later start, after three days.

## Use it without an AI app

```
python -P -m changeview process demo.mp4 --out mysession          # free, runs on your computer
python -P -m changeview ask mysession "What error appeared?"      # uses your API key and costs money
python -P -m changeview compact screenshot.png --out packed.png   # packs one screenshot
python -P -m changeview record demo.mp4 --seconds 60              # records your screen (needs ffmpeg)
```

After `process`, open `mysession/report.html` to see exactly what the AI would get. There is a
finished one in [examples/report.html](examples/report.html); download it to view it.

`ask` needs two more packages: `pip install ".[ask]"`. It reads your key from `ANTHROPIC_API_KEY`. For other AI services, add
`--provider openai --model NAME --base-url ADDRESS`. Your key is sent to that address, so only use one
you trust. Never put a key in a file here.

## Trial feature: taking out the empty space

![A screen, its packed version and the rebuilt screen](docs/compact.png)

Most screens are largely blank. This packs the parts that hold something onto a smaller picture and
writes down the rest: the background color, the boxes and where every piece belongs. Before using the
packed version, ChangeView rebuilds the screen from it. If anything is missing, or it would not save at
least 10%, the normal small picture is used instead.

| Example screen | Small picture | Packed |
|---|---|---|
| Login form | 700 | 180 |
| Article | 700 | 230 |
| Code editor | 700 | 393 |
| Chat | 700 | 399 |
| Spreadsheet | 700 | not used, too little empty space |

The screens are in [examples/screens](examples/screens), so you can repeat this. The open question is
whether AI models understand a layout from written positions as well as from a normal picture.

## Settings

Add `--set name=on` or `--set name=off` to `process` or `mcp`. You can repeat it.

| Setting | Part | Default |
|---|---|---|
| `use_small_picture` | Shrink whole-screen pictures to 960 wide | on |
| `use_crops` | Send only the area that changed | on |
| `use_scroll` | Describe scrolling instead of resending | on |
| `use_text_reader` | Read small text at full resolution | on |
| `use_memory` | Keep older parts as notes and a summary | on |
| `use_backup` | Keep the original and a searchable index | on |
| `use_zoom` | Let the AI ask for sharp close-ups | on |
| `use_patterns` | Turn repeating motion, like a blinking cursor, into a note (on trial) | **off** |
| `use_compact` | Take out empty space (on trial) | **off** |

## Limits

- Accuracy has only been measured in small tests, nearly all with one model (Claude Haiku 5.5) and most on generated screens.
- It has been used on Windows 11 with Python 3.12. Mac and Linux are hardly tested.
- It is built for screens. In camera footage, games and animation everything changes at once, so
  `watch_recording` saves nothing there. Use `moving_video`. It shows only one moment of every camera shot, so an
  action within a shot can be missed.
- Captions are read best when they have an outline or a box. Plain colored letters without one can be missed. On three real NASA
  shorts the reader found 61 of 62 captions, after two faults that these same videos had shown were fixed (46 before). An AI
  (Claude Haiku 5.5, one run each) then wrote down 61 of 62, the same as with one picture per second, for half the price ($0.0143
  against $0.0280) and about the same tokens, but in 19 steps against 9 and about three times as slowly or worse. Preparing a
  one-minute video took one to one and a half minutes on a busy four-core PC. Captions that pop up word by word were not tested.
- `whole_recording` shortens the words on screen and has no pictures, so an AI has to look closer for anything visual.
  Search covers every look, but only one look every four to six seconds is taken, so something shown for less than that
  can be missing.
- Claude Code accepts `whole_recording` in one answer. An app with a smaller limit can ask for it in parts.
- When an AI takes many small steps, it rereads everything so far at each one. That can cost more than the pictures
  saved, so ask for several things in one step.
- Browser tabs have been tested with Chrome on Windows 11. Firefox and Safari do not work. `record_tab` does not
  find videos that a page embeds from another site, so open them on their own site. Video sites may
  have rules about automated viewing, so check them. When a site lowers the video quality, small text
  becomes unreadable, and `record_tab` says so.
- In recordings, something visible for less than about a third of a second may be missed. The original
  is kept, so `zoom` can still show it.
- On a very busy computer, the speed of a moving thing can read too low: once 27 instead of 37 in a test.
- A page's own scripts can influence what ChangeView reads on that page, for example change a heading in the list. That cannot reach your files
  or other websites, but do not treat what the AI reads on an untrusted page as proof.
- Token counts are estimates based on Claude's published rule for images. Other AI services count differently.
- Live screen viewing has been tested on Linux and Windows 11, but not yet on Mac.

## Related work

Sending only what changed is **not a new idea**, and larger projects do it too. Checked on 28 December 2026:

**Web pages**

- [Playwright CLI](https://github.com/microsoft/playwright-cli) from Microsoft shows the changes in a page's text after small changes. It was
  part of the [tests on real websites](docs/TESTS.md)
- [agent-browser](https://github.com/vercel-labs/agent-browser) can compare a page's text and screenshots with an earlier state when asked. It
  has not been tested against ChangeView
- [ui-loop](https://glama.ai/mcp/servers/djig/ui-loop) checks web page changes with cropped differences

**Desktop**

- [Hybrid Computer Use](https://microsoft.github.io/Hybrid-Computer-Use/) from Microsoft and
  [ComputerUseOptimizer](https://github.com/csk200387/ComputerUseOptimizer) control desktop apps through their list of controls and send what
  changed in it. ChangeView does not control desktop apps
- [DeltaVision](https://github.com/ddavidgao/deltavision) sends a small overview and the changed areas to computer-use agents
- [AiDex](https://github.com/CSCSoftware/AiDex) includes low-cost screenshots for coding agents, and
  [vajra-vision](https://github.com/Amanbhaw/vajra-vision) crops empty space from screenshots

**Video and models**

- [claude-real-video](https://github.com/HUANGCHIHHUNGLeo/claude-real-video) turns a video into pictures without repeats and a transcript
- [StreamDelta](https://arxiv.org/abs/2612.28013) skips unchanged parts of streaming video inside the model.
  [PixelPrune](https://arxiv.org/abs/2604.00886) drops repeated parts of a picture before the model reads it

What ChangeView puts together is web pages, screens, screenshots and recordings in one tool, long videos as text with closer looks where
needed, and tests that are published with their losses.

## More

- [How it works](docs/HOW_IT_WORKS.md)
- [Test results](docs/TESTS.md)
- [The experiment](docs/EXPERIMENT.md)
- Run the tests with `pip install -e ".[test]"` and then `python -m pytest`. They are free.

Copyright 2026 The ChangeView authors. Licensed under the [Apache License 2.0](LICENSE).
