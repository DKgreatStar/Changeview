# ChangeView

**Give AI agents eyes for a fraction of the cost.**

ChangeView is an MCP server that lets Claude and other AI apps use websites, watch videos and read screens without sending a new
screenshot at every step. It sends the page or screen once, then only text and what changed.

![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)

![Booking a room in four steps, screenshots on the left and ChangeView on the right: 4,784 tokens against 1,542](docs/demo.gif)

<sub>Real answers from ChangeView 0.15 on a sample booking page. Token counts are estimates of what each step sends to the AI.</sub>

## Benchmarks

Same task, same AI model. ChangeView used fewer tokens and cost less in every row below, and was as accurate or better in nine of them.

| Task | Right: screenshots | Right: ChangeView | Tokens: screenshots | Tokens: ChangeView | Price: screenshots | Price: ChangeView | Saved |
|---|---|---|---|---|---|---|---|
| Filling in long forms on real websites | 42 of 42 fields | 42 of 42 fields | 543 K | **50 K** | $0.020 | **$0.0053** | **74%** |
| Looking things up on 16 real websites | 32 of 32 | 31 of 32 | 2.1 M | **706 K** | $0.093 | **$0.040** | **57%** |
| Using calculators on real websites | 3 of 3 | 3 of 3 | 310 K | **117 K** | $0.015 | **$0.0070** | **54%** |
| Clicking and typing in test web pages, per task | 12 of 12 | 12 of 12 | 288 K | **34 K** | $0.010 | **$0.0021** | **80%** |
| Finding planted bugs in web apps | 24 of 48 | **28 of 48** | 9.3 M | **6.0 M** | $0.223 | **$0.180** | **20%** |
| Reading Explorer, Excel, Word and PowerPoint | 88 of 88 | 88 of 88 | 247 K | **196 K** | $0.017 | **$0.012** | **28%** |
| Reading captions in short videos | 61 of 62 | 61 of 62 | 202 K | **198 K** | $0.028 | **$0.014** | **49%** |
| One question about a YouTube video, 5 to 24 minutes | 15 of 18 | **17 of 18** | 468 K | **184 K** | $0.069 | **$0.025** | **64%** |
| One question about a video of over 90 minutes | 11 of 20 | **20 of 20** | 1.01 M | **230 K** | $0.142 | **$0.030** | **79%** |
| A long chat about a video of 80 minutes or more | 64.8 of 72 | **66.8 of 72** | 1.94 M | **1.57 M** | $0.44 | **$0.10** | **77%** |

<sub>Measured with Claude Haiku 5.5 on the whole job, including everything the AI rereads and writes. "Screenshots" is our own computer-use style setup: the same AI
gets a full picture at every step. For YouTube and long videos it gets pictures at even intervals with the subtitles, and for the long chats also the whole transcript.
Most rows are one or two runs per task. Lookups, bug finding and captions take ChangeView longer than screenshots. In fast games, and for describing how a drawing is made step by step, plain pictures did as well or better.
[All benchmarks](docs/TESTS.md) has every test, the method and the versions.</sub>

## Features

- **Websites as text.** The AI reads, clicks and types by name, and does many actions in one step.
- **Only what changed.** After the first look, an unchanged screen costs about 13 tokens instead of 714. Crops leave out the background
  that stayed the same.
- **Long videos without the wait.** The subtitles of a YouTube video are usually there within 10 seconds. A sharp picture of any moment you ask about
  follows in 5 to 15 seconds, while the rest is prepared.
- **Zoom on demand.** Small text stays readable, because the original is always kept.
- **Your browser, your computer.** Works with the Chrome or Edge you already have. No extra AI model to download.
- **Off by default.** The AI cannot see your live screen or browser until you allow it.

## Quick start

You need Windows and [Python 3.12 or newer](https://www.python.org/downloads/).

**Without a terminal:** download this project (**Code**, then **Download ZIP**), unpack it, close your AI app and double-click
**Setup ChangeView**. It connects Claude Desktop, Claude Code or Cursor for you. [Step-by-step guide](docs/SETUP.md)

**With a terminal:**

```
pip install git+https://github.com/DKgreatStar/Changeview
claude mcp add --transport stdio changeview-web -- python -P -m changeview mcp --web
python -P -m changeview browser https://example.com
```

Then ask:

> Use the changeview-web tools. In the open tab, look up when the package was last updated.

For other apps, `python -P -m changeview mcp-config --web` prints the settings to paste in.

## Pick a mode

| Mode | Use it for | Start it with |
|---|---|---|
| **Web** | Forms, lookups and other jobs on websites | `mcp --web` |
| **Checking** | Finding bugs in your own web app or test site | `mcp --web --check` |
| **Video** | Questions about long videos, in a browser tab or a file | `mcp --video` |
| **Standard** | Screenshots, recordings, captions in short videos | `mcp` |
| **Desktop** | Reading desktop apps such as Excel, Word and Explorer | `mcp --desktop` |

Each mode is its own small server, so the AI only pays for the tools it needs.

**Things to ask**

- *"Fill in this form with the details from my notes, but do not send it."*
- *"Open demo.mp4 in my Videos folder and tell me when the error appeared."*
- *"Watch the whole video in my YouTube tab and explain it."*
- *"What changed between before.png and after.png?"*

## How it works

1. **Look once.** The AI gets the page as text, or the screen as one small picture.
2. **Send the difference.** After each action, ChangeView compares before and after and sends only what is new, gone or moved.
3. **Zoom when needed.** If the AI needs detail, it asks for a sharp close-up of that spot.

![Three looks at the same screen cost 714, 13 and 60 tokens](docs/looks.png)

[More on how it works](docs/HOW_IT_WORKS.md)

## Security

- The AI can open files only in your Desktop, Documents, Downloads, Pictures and Videos folders. `--folder` changes that.
- Web mode can press any button on a page, including Buy, Send and Delete. It uses a separate browser profile: keep private accounts out of
  it, and keep your AI app's question before each action switched on.
- Web pages can contain text that tries to give the AI orders. ChangeView tells the AI to ignore it, but use it on sites you trust.
- While the ChangeView browser is open, other programs on your computer can control it too. Close it when you are done.
- What the AI looks at is sent to that AI's provider. Text from password and card fields is left out, but pictures are not filtered.

[Full details](docs/REFERENCE.md#privacy-and-security)

## Good to know

- Going through every picture of a two-hour YouTube video took 8 minutes with version 0.15. You can ask questions after about 5 seconds, from what is said,
  while the pictures are still being read.
- ChangeView is built to save money. Some jobs take longer than with screenshots, such as reading quick captions.
- Web mode works with Chrome and Edge, and cannot read inside embedded frames such as some payment boxes.

## Documentation

- [Setup guide](docs/SETUP.md)
- [Reference: all modes, tools and settings](docs/REFERENCE.md)
- [Benchmarks](docs/TESTS.md)
- [How it works](docs/HOW_IT_WORKS.md)
- [Changelog](CHANGELOG.md)

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](CONTRIBUTING.md) explains how, and [SECURITY.md](SECURITY.md) says how to
report a security problem privately.

## License

[Apache License 2.0](LICENSE). Copyright 2026 The ChangeView authors.
