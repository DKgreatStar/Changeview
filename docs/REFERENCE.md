# Reference

Every mode, tool and setting. [Back to the README](../README.md)

## Web mode

The AI reads the page as text, uses things by name ("Open, next to Order 12"), does many actions in one step and hears only what
changed. Several things with the same name get a number, such as #12. Each step waits until the page has finished loading. A map or drawing
larger than its window is joined into one picture that it can click in. If a step does not fit, ChangeView stops there and says so. For games, videos and judging a design, use the ordinary ChangeView.

It cannot read inside embedded frames, such as some payment and sign-in boxes. It is a small server of its own, because an AI rereads the text
of every tool at each step. It can be connected next to the ordinary mode.

## Video mode

For questions about long videos, in a tab of the ChangeView browser or in a file. It is a small server of its own with three tools:

```
claude mcp add --transport stdio changeview-video -- python -P -m changeview mcp --video
python -P -m changeview browser https://www.youtube.com
```

| Tool | What it does |
|---|---|
| `open_video` | Everything said and the most telling words on screen, as text with times. With `find`, for one or two questions, only the parts that fit. Works while the video is still being prepared |
| `look_closer` | For each time asked about: one sharp picture, small ones of what else was shown around it, and the words on screen |
| `zoom` | A part of such a picture at full size, at one or several times |

It does the same work as the ordinary mode with descriptions that are a quarter as long, and opening a video gives its text at once. A video can be named by
the words of its title. The AI can see the tabs of the ChangeView browser and move the video in them, but not click or type. For quick burned-in captions use
`moving_video` of the ordinary mode.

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

`record_tab` does the looking itself and sends the AI no pictures until it asks for some. It waits for
adverts, or skips them when the site offers that, leaves copy-protected video alone, and puts the video back where it was.

**Whole videos:** *"Watch the whole video in my YouTube tab and explain it."* ChangeView goes through it by
itself, one look every four seconds (every six for the longest videos). In tests, 21 minutes took 6 to 8 minutes and
about 60 MB, and two hours took 15 to 20 minutes and about 250 MB. You can ask at once: on YouTube, ChangeView opens the transcript by itself, and the AI
answers from the words until the pictures are there. On other sites, open the transcript panel first. If the drive
gets nearly full, the recording ends early, keeps what it has and says so. The computer is kept awake meanwhile, but closing a laptop's lid can still
put it to sleep. ChangeView then tries to reconnect and carry on. That is tested only with a simulated sleep.

### Looking things up on long pages and lists

In web mode the AI can give the words it is looking for. It then gets only the parts of the page around them, with the names of what it can use next. A `find` step
with the name of a button, such as *Next page*, goes on through up to 20 pages until the words appear.

### Checking mode: find problems in a web app

Add `--check` to the web mode to test a site or an app:

```
claude mcp add --transport stdio changeview-check -- python -P -m changeview mcp --web --check
```

Two tools come with it. `try_controls` tries every list, tick box, search field and Clear button of a page by itself, outside of forms, says what each one did, and
puts them back. `findings` gives a numbered list of what was measured, such as faint text, words that are cut off or a change that stayed after Cancel, and names
what has not been tried. Use it on test systems: to find problems, the AI also sends forms.

### Desktop mode: read desktop apps

`read_app` reads a window as text: its words, its buttons and fields, and where to click them on the real screen. Later calls send only what changed. It works with apps
that support Windows' accessibility interface, such as Explorer, Excel, Word and PowerPoint. For other apps the AI uses the pictures below.

For desktop apps and screenshots with small print, connect the desktop mode. It is a small server of its own with five tools
(`read_app`, `look_at_screen`, `view_screenshot`, `zoom` and `screen_position`):

```
python -P -m changeview mcp-config --desktop
claude mcp add --transport stdio changeview-desktop -- python -P -m changeview mcp --desktop
```

The first look shows the whole screen in one sharp picture, with wide empty stretches cut down to narrow ones. Nothing is moved or shrunk,
except on screens larger than the AI can take. Later looks show only what changed. When a screen has little empty space, the AI gets
the full picture.

**It only looks.** It cannot click or type in desktop apps. If another tool does the clicking, the AI first asks `screen_position` for the
real place on the screen. **`--desktop` lets the AI see your live screen and read any open window, with the titles of all of them,** whenever it decides to, so close private windows first.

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

## Privacy and security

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
  [the guide](../README.md#security).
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
finished one in [examples/report.html](../examples/report.html); download it to view it.

`ask` needs two more packages: `pip install ".[ask]"`. It reads your key from `ANTHROPIC_API_KEY`. For other AI services, add
`--provider openai --model NAME --base-url ADDRESS`. Your key is sent to that address, so only use one
you trust. Never put a key in a file here.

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

## Packing out empty space (preview)

![A screen, its packed version and the rebuilt screen](compact.png)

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

The screens are in [examples/screens](../examples/screens), so you can repeat this. The feature is off until it has been tested with AI models.

## Limits

- Measured mainly with Claude Haiku 5.5. The runs behind every number are in [Benchmarks](TESTS.md).
- Windows 11 is the supported system. Setup also passes on Mac and Linux, but the full test suite does not pass there yet.
- It is built for screens. In camera footage, games and animation everything changes at once, so
  `watch_recording` saves nothing there. Use `moving_video`. It shows only one moment of every camera shot, so an
  action within a shot can be missed.
- Captions are read best when they have an outline or a box. Plain colored letters without one can be missed.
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

## Related work

Other projects that reduce what an AI has to look at, as of 28 December 2026:

**Web pages**

- [Playwright CLI](https://github.com/microsoft/playwright-cli) from Microsoft shows the changes in a page's text after small changes. It was
  part of the [tests on real websites](TESTS.md)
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

ChangeView brings web pages, screens, screenshots and recordings together in one tool.
