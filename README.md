# ChangeView

**Give AI agents eyes for a fraction of the cost.**

ChangeView is an MCP server that lets Claude and other AI apps use websites, watch videos and read screens without sending a new
screenshot at every step. It sends the page or screen once, then only text and what changed.

[![tests](https://github.com/DKgreatStar/Changeview/actions/workflows/tests.yml/badge.svg)](https://github.com/DKgreatStar/Changeview/actions/workflows/tests.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)

![Booking a room in four steps, screenshots on the left and ChangeView on the right: 4,784 tokens against 1,542](docs/demo.gif)

<sub>Real answers from ChangeView 0.15 on a sample booking page. Token counts are estimates of what each step sends to the AI.</sub>

## Benchmarks

Same task, same AI model. Compared with screenshots, ChangeView used fewer tokens and cost less in all ten kinds of task, and was as accurate or better in nine of them.

<p>Each pair reads: screenshots → <b>ChangeView</b>.</p>
<table>
<thead>
<tr><th align="left">Task</th><th align="right">Saved on price</th><th align="center">Right answers</th><th align="center">Tokens</th><th align="center">Price</th></tr>
</thead>
<tbody>
<tr><th colspan="5" align="left">Websites</th></tr>
<tr><td>Long forms on real sites</td><td align="right"><b>74%</b></td><td align="center">42/42&nbsp;→&nbsp;<b>42/42</b></td><td align="center">543&nbsp;K&nbsp;→&nbsp;<b>50&nbsp;K</b></td><td align="center">$0.020&nbsp;→&nbsp;<b>$0.0053</b></td></tr>
<tr><td>Look-ups on 16 real sites</td><td align="right"><b>57%</b></td><td align="center">32/32&nbsp;→&nbsp;<b>31/32</b></td><td align="center">2.1&nbsp;M&nbsp;→&nbsp;<b>706&nbsp;K</b></td><td align="center">$0.093&nbsp;→&nbsp;<b>$0.040</b></td></tr>
<tr><td>Calculators on real sites</td><td align="right"><b>54%</b></td><td align="center">3/3&nbsp;→&nbsp;<b>3/3</b></td><td align="center">310&nbsp;K&nbsp;→&nbsp;<b>117&nbsp;K</b></td><td align="center">$0.015&nbsp;→&nbsp;<b>$0.0070</b></td></tr>
<tr><td>Clicking in test pages, per task</td><td align="right"><b>80%</b></td><td align="center">12/12&nbsp;→&nbsp;<b>12/12</b></td><td align="center">288&nbsp;K&nbsp;→&nbsp;<b>34&nbsp;K</b></td><td align="center">$0.010&nbsp;→&nbsp;<b>$0.0021</b></td></tr>
<tr><td>Planted bugs in web apps</td><td align="right"><b>20%</b></td><td align="center">24/48&nbsp;→&nbsp;<b>28/48</b></td><td align="center">9.3&nbsp;M&nbsp;→&nbsp;<b>6.0&nbsp;M</b></td><td align="center">$0.223&nbsp;→&nbsp;<b>$0.180</b></td></tr>
<tr><th colspan="5" align="left">Apps</th></tr>
<tr><td>Explorer, Excel, Word, PowerPoint</td><td align="right"><b>28%</b></td><td align="center">88/88&nbsp;→&nbsp;<b>88/88</b></td><td align="center">247&nbsp;K&nbsp;→&nbsp;<b>196&nbsp;K</b></td><td align="center">$0.017&nbsp;→&nbsp;<b>$0.012</b></td></tr>
<tr><th colspan="5" align="left">Videos</th></tr>
<tr><td>Captions in short videos</td><td align="right"><b>49%</b></td><td align="center">61/62&nbsp;→&nbsp;<b>61/62</b></td><td align="center">202&nbsp;K&nbsp;→&nbsp;<b>198&nbsp;K</b></td><td align="center">$0.028&nbsp;→&nbsp;<b>$0.014</b></td></tr>
<tr><td>Question on a 5–24 min video</td><td align="right"><b>64%</b></td><td align="center">15/18&nbsp;→&nbsp;<b>17/18</b></td><td align="center">468&nbsp;K&nbsp;→&nbsp;<b>184&nbsp;K</b></td><td align="center">$0.069&nbsp;→&nbsp;<b>$0.025</b></td></tr>
<tr><td>Question on a 90+ min video</td><td align="right"><b>79%</b></td><td align="center">11/20&nbsp;→&nbsp;<b>20/20</b></td><td align="center">1.01&nbsp;M&nbsp;→&nbsp;<b>230&nbsp;K</b></td><td align="center">$0.142&nbsp;→&nbsp;<b>$0.030</b></td></tr>
<tr><td>Long chat about an 80+ min video</td><td align="right"><b>77%</b></td><td align="center">64.8/72&nbsp;→&nbsp;<b>66.8/72</b></td><td align="center">1.94&nbsp;M&nbsp;→&nbsp;<b>1.57&nbsp;M</b></td><td align="center">$0.44&nbsp;→&nbsp;<b>$0.10</b></td></tr>
</tbody>
</table>

<sub>Measured with Claude Haiku 5.5 on the whole job, including everything the AI rereads and writes. "Screenshots" is our own computer-use style setup: the same AI
gets a full picture at every step. For YouTube and long videos it gets pictures at even intervals with the subtitles, and for the long chats also the whole transcript.
Most rows are one or two runs per task. In these tests ChangeView took longer for bug finding, captions and questions about long videos. In fast games, and for describing how a drawing is made step by step, plain pictures did as well or better.
[All benchmarks](docs/TESTS.md) has every test, the method and the versions.</sub>

### Compared with Playwright MCP

The same web tasks with Microsoft's [Playwright MCP](https://github.com/microsoft/playwright-mcp), which also gives the AI pages as text: the same right
answers for about half the price.

<p>Each pair reads: Playwright MCP → <b>ChangeView</b>.</p>
<table>
<thead>
<tr><th align="left">Task</th><th align="right">Saved on price</th><th align="center">Right answers</th><th align="center">Tokens</th><th align="center">Price</th></tr>
</thead>
<tbody>
<tr><td>Find four products in a shop and order them</td><td align="right"><b>68%</b></td><td align="center">21/21&nbsp;→&nbsp;<b>21/21</b></td><td align="center">602&nbsp;K&nbsp;→&nbsp;<b>149&nbsp;K</b></td><td align="center">$0.0280&nbsp;→&nbsp;<b>$0.0091</b></td></tr>
<tr><td>Follow a live auction whose messages vanish</td><td align="right"><b>68%</b></td><td align="center">21/21&nbsp;→&nbsp;<b>21/21</b></td><td align="center">400&nbsp;K&nbsp;→&nbsp;<b>98&nbsp;K</b></td><td align="center">$0.0178&nbsp;→&nbsp;<b>$0.0056</b></td></tr>
<tr><td>Fill in a form of four pages</td><td align="right"><b>61%</b></td><td align="center">54/54&nbsp;→&nbsp;<b>54/54</b></td><td align="center">584&nbsp;K&nbsp;→&nbsp;<b>166&nbsp;K</b></td><td align="center">$0.0221&nbsp;→&nbsp;<b>$0.0085</b></td></tr>
<tr><td>Answer five questions from a table of 62 invoices</td><td align="right"><b>4%</b></td><td align="center">15/15&nbsp;→&nbsp;<b>15/15</b></td><td align="center">692&nbsp;K&nbsp;→&nbsp;<b>498&nbsp;K</b></td><td align="center">$0.0293&nbsp;→&nbsp;<b>$0.0282</b></td></tr>
<tr><td><b>All four</b></td><td align="right"><b>47%</b></td><td align="center">111/111&nbsp;→&nbsp;<b>111/111</b></td><td align="center">2.28&nbsp;M&nbsp;→&nbsp;<b>911&nbsp;K</b></td><td align="center">$0.0971&nbsp;→&nbsp;<b>$0.0514</b></td></tr>
</tbody>
</table>

<sub>Claude Haiku 5.5, three runs per task and tool on test pages, ChangeView 0.15.1 and Playwright MCP 0.0.88. On large tables both cost about the same.
[Method, and an earlier set of tasks](docs/TESTS.md#compared-with-playwright-mcp).</sub>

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
| **Standard** | Screenshots, recordings, captions in short videos (captions need the free Tesseract) | `mcp` |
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
- What the AI looks at is sent to that AI's provider. Text from password fields and recognized card fields is left out, but pictures are not filtered.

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
