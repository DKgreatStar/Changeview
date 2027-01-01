# How it works

```mermaid
flowchart TD
    A[Live screen, browser tab, screenshot or recording] --> B[Change detector]
    A --> K[(Backup: original and search index)]
    B -->|first picture, big change or refresh| C[Small whole-screen picture]
    B -->|small change| D[Crop of what changed]
    B -->|scrolling| E[Note plus the newly visible strip]
    B -->|repeating motion, on trial| F[Pattern note]
    C -.->|on trial| G[Empty space taken out]
    C --> H[Messages with picture numbers and times]
    G --> H
    D --> H
    E --> H
    F --> H
    H --> I[AI model]
    I -->|look back, search, zoom| K
    K --> I
```

## The main decisions, and why

**Compare with what was last sent, not with the last frame.** Slow changes are tiny from one frame to
the next. Comparing with what the AI last saw means they add up until they are noticed.

**Wait for things to settle.** An area has to be still for a third of a second before it is sent, so an
animation is not sent in every in-between state. After 2.5 seconds it is sent anyway.

**Use the recording's own clock.** Many screen recorders skip frames while nothing moves, so counting
frames gives the wrong time. Times come from the video itself, and zoom checks where a jump landed.

**Never cut a word in half.** When $741 becomes $749, only one digit changes. The crop grows to cover
the whole number and a little of its surroundings.

**Leave out what stayed the same.** Around that, the unchanged background is cut away, whatever its colour. Filmed parts keep their
surroundings, because a scrap of a face or a landscape means nothing alone. The text says where the crop was on the screen.

**Say which row it is.** A crop that only shows "Urgent" does not tell which row of a table changed, and
in tests Claude sometimes picked the wrong one. The text with a small crop also lists what stands
further left on the same line. This needs the text reader.

**Send a fresh whole picture now and then.** By default that is after 10 changes or 60 seconds, so
mistakes cannot pile up forever. The best number is an open question. A recording also ends with a whole
picture if anything changed since the last one, because "what does it say now" is a common question and
in tests Claude sometimes missed the last small crop.

**Small first, sharp on request.** Whole screens are 960 pixels wide. The original stays in the backup,
and the AI can zoom into any moment of it.

**Number everything.** Each picture has a mark such as `[IMG 12, 0:41.0]`. Older pictures are dropped
from the conversation, but their marks stay in the notes so the AI can ask to see them again.

**Search does not depend on the change detector.** The whole screen is also read every five seconds, so
a moment the detector missed can still be found.

**Let the program do the looking.** When an AI takes many looks at a page itself, every picture passes
through it and is reread at each later step. `record_tab` takes the looks without the AI and saves them as a
recording, so the AI only reads the parts it needs.

**Ask the tab, not the screen.** Chrome's debugging port gives a picture of one tab even when it is covered.
Browsers nearly stop covered tabs, so ChangeView asks for the tab to run as if it were on screen while it is
connected. Video frames are read from the video itself, without the player's buttons. If a site does not
allow that, a picture of the tab is used. Only fixed scripts are run in the page, never text from the AI.

**A long video becomes one text, read once.** `record_tab` with `whole_video` visits every fourth second of a video
and keeps the pictures, the words on screen and the transcript on this computer. No tokens are used.
`whole_recording` then gives an AI all of it as text: everything that was said, and under each half minute the words
that were on screen and were not said. Speech over about 45,000 tokens loses its "the", "a" and "um", and nothing else,
because without "was", "he was fired" would say the opposite. What the text reader made of faces and scenery is left
out: a word has to look like a word, or be read twice, or be said. When not all screen words fit, headings go first,
then short labels, then lines with names and numbers that were not said. The text says how much was left out, and where.

**The words come first.** The transcript of a YouTube video is opened and read before any picture, even while an advert plays. The AI can
answer from it at once and says that it has not seen the pictures yet. A moment it asks for goes to the front of the queue. After
that comes one look a minute, then the rest. If an advert can be skipped, ChangeView presses the site's own button.

**Not without end.** After 12 closer looks at one recording in a row, the AI is told to answer with what it has and to say what it is not
sure of. A limit of 3 was cheaper, but lost almost half of the right answers.

**Then one closer look.** `look_closer` takes everything an AI still needs in one call. For words, it gives the screens
they were on as sharp pictures. For time marks, it gives pictures of the 45 seconds around them, without repeats, plus
the words on screen. An AI rereads the whole conversation at every step, so ten small look-ups cost far more than one
large one. A second look is always possible. A trial version refused it, and then an AI also stopped looking in its next
answers. A recording with little text also gets small pictures, because the text alone would not explain it.

**A close-up also says what is written there.** An AI that can not quite read a small note tends to zoom again and again,
and each zoom rereads everything. So `zoom` also gives the words the text reader found in that area. If the area has
none, it gives the words elsewhere on that screen with their positions.

**Loose writing is understood.** Times and lists that an AI writes as one text, such as `"[27:24, 28:10]"`, are read as
meant, because every refused call costs a whole extra step.

**A finished recording is never thrown away.** If Windows will not let the finished folder be renamed, it is copied,
and if that fails too it stays where it is and the answer says where. When the link to the browser breaks,
`record_tab` connects again and goes back to the moment it was at.

**A moving video becomes shots and captions.** When everything moves, there are no small changes to send.
`moving_video` finds the cuts and sends one small picture for every shot. Burned-in captions are read six
times a second from the original: white, colored, dark or plain letters are separated from the moving picture by
their shape and edge, and then sent as text with the time. Captions are looked for at the height where letters sit most often;
when hardly any are there, every block of letters that holds still is read, wherever it is. `look_closer` and `zoom` also take the
video file itself and fetch single moments from it, so checking one caption does not start the long preparation.

**Moving things become numbers: one formula for every large object.** With `moving`, `act_in_tab` takes up
to six pictures from the browser's own stream within 0.4 seconds, each with the exact time it was drawn.
`motion.py` first works out whether the whole view slides. Then it finds what moves differently, follows
each object back through the pictures by its appearance, and fits one formula to all the places it was:
position, speed and, if it falls or speeds up, how the speed changes. An object it can not recognize again
gets no formula. The AI can then calculate where things will be.

**One step to act and see.** An AI that uses a computer usually gets a full screenshot after every click.
`act_in_tab` does several steps at once and sends only what they changed. The browser sends ChangeView a picture at
every change, so an error message that is gone after half a second is reported too. Positions are those
of the small picture. The scripts are fixed, passwords are never read out, and a page's "Are you sure?"
box is answered with Cancel unless the AI says otherwise.

**Video mode: one sharp picture instead of six small ones.** Records of real chats showed that 43 of 46 zooms went back to a moment the AI had just been
shown, in pictures too small to read. A closer look now gives the asked time as one picture 960 pixels wide, with up to four small ones below it for what else
was shown around it. That is a third fewer tokens and spares most zooms, each of which would make the AI reread everything. Only the asked times and a little after
them are loaded first, and the answer does not wait longer than 3 seconds for the words in them. Three tools with short descriptions do the rest.

**One question, a few parts of the text.** Most questions need a minute of a video, not all of it. For those the AI gives words that fit, and gets only
the half minutes around them. Each comes with the part after it, and the answer says that much more was said. For a summary it still gets everything.

**Web mode: few steps, small steps.** Everything said so far is reread at every step, so the number of steps matters most. In the web
mode the AI gets the whole page once as text, also what is further down, and names things instead of giving positions, so
it never scrolls or looks for a place. It can send up to 60 actions at once with looks in between. A name has to fit one thing only.
If it does not, everything stops there and the answer says what was done. A thing without a name gets a number that stays
with it. Pictures are kept in a temporary folder and numbered, and sent only when the AI asks or when text cannot tell what
changed. A map that is larger than its window is dragged along by ChangeView and joined into one overview. Every look and every name
waits until the page has stopped loading and changing, up to a limit, so the AI needs no guessed pauses. Things that share a name get a
number that stays with them. When the website answers with an error such as 404, or when four answers in a row brought nothing new,
the answer says so, so that the AI does not go on trying.

**Desktop mode: sharp, without the empty space.** A model is charged for the size of a picture, so rows and columns with nothing in them
are cut down to 12 pixels. Everything else keeps its order and its original pixels. Faint text counts as something. Cutting a screen
into rearranged parts was tested too: it cost the AI more thinking than it saved, and more mistakes. Evenly spaced lines with
things lying across some of them, as in a calendar or a time chart, are a scale. That stretch is never cut, or equal weeks would look unequal. Each
picture remembers which pixels of the screen it shows, so any position in it can be turned back into the exact place.

**Only the part that was asked for.** A results page easily has 5,000 letters, and the answer stands in one line. Given the words to look for, web mode sends the
lines around them, with the names of the columns and of what can be used next. A step that finds something shows the passage itself, also when the page did not change.

**Let the program press the buttons.** In recorded bug hunts, most steps went into trying one menu after the other. `try_controls` does that round alone and
reports one line for each choice, so the AI spends its steps on forms and dialogs. The closing list has one numbered line per measured fact, because facts that stood
together in one long line were overlooked.

**An app's own words, not its picture.** Windows gives screen readers the names, values and places of what is in a window. Desktop mode reads the same
interface and joins it into rows with column names. A row that changes later repeats its column names, so that no cell is mixed up.

**Native lists and date fields** open outside the page or ignore typed text, so their value is set directly, and the page is told.
A value that does not fit is refused with the choices or the right way to write it.

**Measure what can be measured.** `check_tab` finds low contrast, tiny text, small or covered buttons, missing
labels and broken pictures with a fixed script. That costs a few words where a judgment from a picture would
cost hundreds of tokens and be less exact.

**Check before packing.** Taking out empty space could lose something. The packed version is used only
if the screen can be rebuilt from it: at most 0.5% of the area may have the wrong color, and at most 2%
of the text and icon edges may be missing.

**Wait for the page, not for the clock.** After a click, `calm.py` watches what the page still has under way: requests, timers that have not run
yet, animations and changes. As soon as nothing is left, the answer goes out. Pages that never come to rest get the same longest waiting time as before.

**Two text readers.** Sharp pictures are read by the text reader that is part of Windows, which stays loaded and needs about a third of the time.
Blurry ones go to Tesseract, which is better at them. `CHANGEVIEW_READER=tesseract` uses Tesseract for everything.
In fonts whose zero has a dot or a line through it, such as the one of Windows Terminal, the Windows reader often gets zeros wrong. Zoom shows the picture itself.

**Sort once.** The text of a finished recording is sorted the first time it is needed and kept beside it, so later questions start at once.

**Look for scrolling on a narrow copy.** The distance is guessed on a picture an eighth as wide and then checked at full size.

## Tried and left out

- **Skipping parts of a video where nothing seems to change:** it saved 1 to 4% of the looks before words got lost.
- **Playing a video at 16 times the speed instead of jumping through it:** no quicker, and with uneven gaps.
- **One formula for the whole picture**, such as "everything moved left by 40": it failed on real animation,
  where the background, the characters and the camera all move differently. One formula per object works, see
  above.
- **Shrinking changed areas that hold large letters:** not built. In most earlier test runs those areas were 0 to 3% of
  all tokens (7% in 2048), so there is little to save, and smaller letters risk being misread. Only an animated video
  watched change by change spent far more on them, and `moving_video` now handles that.
- **Adjusting the waiting time by itself:** it never did better than a fixed tenth of a second.
- **Scene cuts without reading the captions:** 43% of the captions, because several captions share one shot.
- **Dropping every word the text reader doubts:** 105 of 120 captions instead of 109, because real words went too.
- **An overview of small pictures**, twelve to a sheet, until version 0.5.1: 21 and 17 of 24 right on
  the design talk, where the text gives about 22. The pictures showed too little, so much depended on what came after.
- **Number codes or nicknames instead of words for each scene:** 1 and 7 of 24 moments found, where plain words found 14.
  The detail has to be written down at the start, because looking a code up later cannot bring back what it left out.
- **Finding a scene by matching words, without an AI:** about 9 of 24 in three guesses. "Ponytail on blood-red" does not
  match "black bangs against red glow". Letting an AI choose from the 24 best gave about 14.
- **Numbering things that come back, without an AI:** drawn characters were recognized again, filmed people hardly ever.
- **Looking things up in the backup** made no difference on short app recordings, where the AI already had
  everything. On the animated video it raised the captions found from 35% to 94% with a quarter of the tokens.

## Files

| File | Part |
|---|---|
| `detector.py` | Change detector, scrolling, crops |
| `compact.py` | Empty-space remover and its rebuild check |
| `patterns.py` | Repeating motion |
| `textreader.py` | On-screen text, and which reader is used |
| `winreader.py` | The text reader that is part of Windows |
| `calm.py` | Notices when a page has nothing left to do |
| `pipeline.py` | Runs a recording through everything |
| `backup.py` | Original recording and search index |
| `digest.py` | A whole long recording as text |
| `overview.py` | Scenes and small pictures of a recording with little text |
| `captions.py` | Camera shots and burned-in captions of moving videos |
| `control.py` | Clicks, typing, brief messages and page checks |
| `web.py` | The web mode: its tools, steps by name, and telling what changed as text |
| `fitting.py` | Only the parts of a page around the words looked for |
| `checks.py` | The checking mode: what each step did, what can be measured, and what is left to try |
| `round.py` | The automatic round through lists, filters and searches |
| `video.py` | The video mode: three tools for long videos |
| `desktop.py` | The desktop mode: its tools, and what changed on the screen |
| `uia.py` | Reads the windows of desktop apps through Windows' accessibility interface |
| `apps.py` | A window as text, and what changed in it |
| `tight.py` | A sharp picture without empty space, and the way back to real positions |
| `page.py` | The page as text, and finding things by name |
| `whole_map.py` | One overview of a map larger than its window |
| `motion.py` | A sliding view, and one formula for every large moving object |
| `browser.py` | Connection to one browser tab |
| `ask.py` | Messages, memory, look back, search and zoom |
| `mcp_server.py` | Tools for AI apps |
| `models.py` | Connections to AI services |
| `experiment/` | The research experiment |

All positions the AI sees are pixels of the small whole-screen picture. In the desktop mode they are pixels of the numbered picture. Inside the code, boxes are in
original pixels.
