# Benchmarks

Every task ChangeView was measured on, with the method and the full numbers. [Back to the README](../README.md)

## Speed of version 0.15

Versions 0.14 and 0.15 took turns on the same laptop (four cores, 16 GB) on 30 December 2026. The steps of earlier AI runs were replayed without an AI, so
these are the times of ChangeView's tools, not of a whole chat.

| Job | 0.14 | 0.15 | Less time | Rounds each |
|---|---|---|---|---|
| Bug finding, two web apps | 377 s | **127 s** | 66% | 1 |
| Long form | 13.6 s | **3.6 s** | 74% | 1 |
| Eight lookups on real websites | 46 s | **27 s** | 42% | 1 |
| Two-hour YouTube video, per picture | 0.54 s | **0.35 s** | 35% | 3 |
| 100 seconds of a filmed talk in 1080p | 66 s | **51 s** | 23% | 2 |
| Sorting the text of a finished two-hour video, first question | 10.9 s | **1.9 s** | 83% | 1 |

- The whole two-hour video (QGIS course, 1,500 pictures) was finished after 8 minutes and 19 seconds. What is said could be asked about after 5 seconds.
- The answers stayed the same, apart from links that rotate on one website, one picture position, and which brief flashes were caught.
- Text on test pages with 3,722 known words: 3,631 right and 63 wrong with sharp letters, against 3,628 and 53 with Tesseract alone. Blurry letters: no difference.

## Compared with Playwright MCP

ChangeView 0.15.1 in web mode against Microsoft's Playwright MCP 0.0.88, on 1 January 2027 with Claude Haiku 5.5. Both were connected directly, got the
same task text and started on the same open page, and took turns. Scripts checked the answers and what was really done on the page.

**Four new pages.** The pages were written without knowing which tools would be compared, and ChangeView was not changed afterwards. What would
count as a win was written down first: at least as many right answers, and at least 20% cheaper.

| Task, three runs each | Right: ChangeView | Right: Playwright | Tokens | Price | Saved | Time |
|---|---|---|---|---|---|---|
| Find four products in a shop and order them | 21/21 | 21/21 | 149 K against 602 K | $0.0091 against $0.0280 | 68% | 99 s against 102 s |
| Follow a live auction whose messages vanish | 21/21 | 21/21 | 98 K against 400 K | $0.0056 against $0.0178 | 68% | 181 s against 263 s |
| Fill in a form of four pages | 54/54 | 54/54 | 166 K against 584 K | $0.0085 against $0.0221 | 61% | 96 s against 97 s |
| Answer five questions from a table of 62 invoices | 15/15 | 15/15 | 498 K against 692 K | $0.0282 against $0.0293 | 4% | 217 s against 206 s |
| All four | 111/111 | 111/111 | 911 K against 2.28 M | $0.0514 against $0.0971 | 47% | 593 s against 669 s |

- "Price" counts as if neither tool had anything saved at the AI provider when it started. As billed it was $0.0455 against $0.0799, 43% less.
- ChangeView was cheaper in 10 of the 12 pairs of runs. Playwright was cheaper in two of the three rounds with the invoices, where it can read all pages of the
  table with one small program.

**An earlier set of tasks,** the same day, before a fix that is part of 0.15.1:

| Task, three runs each | Right: ChangeView | Right: Playwright | Tokens | Price | Saved | Time |
|---|---|---|---|---|---|---|
| Booking a boat | 3/3 | 3/3 | 47 K against 176 K | $0.0044 against $0.0114 | 61% | 50 s against 43 s |
| Refund desk, 30 requests in a row | 89/90 | 90/90 | 1.37 M against 2.96 M | $0.0372 against $0.0695 | 46% | 269 s against 219 s |
| Reading a list of 30 links | 9/9 | 9/9 | 24 K against 71 K | $0.0034 against $0.0101 | 66% | 51 s against 23 s |
| Following a parcel live | 13/18 | 18/18 | 46 K against 237 K | $0.0036 against $0.0115 | 69% | 154 s against 119 s |
| All four | 114/120 | 120/120 | 1.49 M against 3.45 M | $0.0487 against $0.1025 | 53% | 525 s against 404 s |

- ChangeView missed five parcel messages that came and went while it waited, and the AI decided one refund wrongly. With the fix, three more runs of each of the two tasks were
  all right (18/18 and 90/90), for $0.0421 against Playwright's $0.0810 from before.

The pages are test pages on one laptop, so real websites can come out differently.

## Early tests

One run each unless stated, with Claude Haiku 5.5. "All tokens" counts everything the AI processed, including its thinking and
what it reread at every step. Most of that is rereading, which is much cheaper per token than new input.

| Task | With ChangeView | With full pictures |
|---|---|---|
| Finding 7 planted problems in a small web shop | **7 found**, 3.3 M tokens | 5.5 found, 4.4 M |
| Reading 120 quick captions in an 85-second animated video | **90%**, 0.30 M | 68%, 0.73 M |
| Catching falling balls, 15 seconds each | **10 of 10**, 1.8 M | 6 of 10, 3.3 M |
| The same at 8 seconds each | 3 of 10, 1.4 M | **4 of 10**, 2.3 M |
| Catching balls thrown sideways over sliding scenery, 20 balls | **15 of 20**, 4.7 M (version 0.3.0: 9 of 20, 6.5 M) | not tested |
| 2048, score after 40 moves | 296, 7.5 M | **348**, 10.8 M |

## Using web pages (web mode)

Six made-up tasks in a browser, such as approving claims on a long page, booking a delivery and choosing places on a map.
Two runs of each with Claude Haiku 5.5. Every setup got all 12 right.

| 12 runs each | ChangeView web mode | Screenshots | Page as text |
|---|---|---|---|
| Steps, average (range) | **5.8** (4 to 9) | 14.2 (9 to 24) | 16.5 (6 to 50) |
| Tokens | **34,000** | 288,000 | 374,000 |
| Price | **$0.0021** | $0.0104 | $0.0104 |
| The same without the map task | **$0.0022** | $0.0065 | $0.0042 |

- "Screenshots" and "Page as text" are our own copies of how common computer-use and browser tools work, not the products.
- **What causes the saving:** an earlier test of 48 runs compared two kinds of ChangeView. The one that sent text and kept pictures out cost
  about half as much as the rivals. The one that sent pictures and "only what changed" was no cheaper than plain screenshots. No version had
  "only what changed" switched off, so its own share is not known.
- These were **clean test pages, not real websites**. Real sites have icons without names and several buttons called the
  same. The result on real websites is below.
- It shows that the web mode needs fewer steps and tokens. It does not show that it makes fewer mistakes.
- Handling of native lists, date fields, icons without names and one kind of map was changed after these runs. Repeating the
  recorded actions of the 12 runs with the changed version gave the right result every time.

**On real websites**, version 0.9.0 was tested on six public sites it had not been adjusted to: the time zone files of IANA, the US Naval
Observatory, RubyGems, the WoRMS species register, PostgreSQL and the Debian package search. One run each, Claude Haiku 5.5, 28 December 2026:

| | ChangeView web mode | Screenshots | Playwright CLI (5 sites) |
|---|---|---|---|
| Right | 6 of 6 | 6 of 6 | 5 of 5 |
| Steps, all tasks | **24** | 46 | 30 |
| Tokens | **143,295** | 414,842 | 432,906 |
| Price | **$0.0118** | $0.0217 | $0.0239 |
| Seconds | 154 | **137** | 139 |

**Looking things up, version 0.14** (29 December 2026). One question on each of sixteen real sites, each asked twice, Claude Haiku 5.5. The answers were taken from
the pages without ChangeView before the first run:

| | Right | Steps | Tokens | Price | Seconds |
|---|---|---|---|---|---|
| Eight new sites: ChangeView | 16 of 16 | **52** | **284,898** | **$0.0171** | **276** |
| Eight new sites: screenshots | 16 of 16 | 181 | 797,415 | $0.0374 | 314 |
| First eight sites: ChangeView | 15 of 16 | **67** | **420,828** | **$0.0226** | **404** |
| First eight sites: screenshots | **16 of 16** | 279 | 1,343,434 | $0.0552 | 446 |

- The first eight were Wikipedia, python.org, the Python docs, W3C, Alpine Linux, Hex, NASA JPL and a practice site with ice hockey tables. On python.org ChangeView gave up
  once, because a search step said "found" without showing the passage. That was fixed before the eight new sites were tried.
- The new ones were a practice bookshop, the Python PEPs, Firefox, pkg.go.dev, SQLite, Node.js, Packagist and the NIST WebBook. The Firefox runs of both ways were done
  again, because our test had blocked the address the site forwards to.

**Six other public sites**, the same day and one version earlier, one run each. The web mode was the cheapest, but it used 18% more tokens than
screenshots and was slower. With differences this small, single runs cannot settle which is better:

| | Web mode | Screenshots | Playwright CLI |
|---|---|---|---|
| Right | 6 of 6 | 6 of 6 | 6 of 6 |
| Steps | **43** | 46 | 47 |
| Tokens | 505,450 | **429,810** | 1,065,466 |
| Price | **$0.0222** | $0.0240 | $0.0486 |
| Seconds | 218 | **147** | 174 |

Faults found there were then fixed. Repeated on the same six sites, two improved versions used 328,227 and 378,566 tokens and cost $0.0208 and
$0.0209. That is not a fresh result, because the sites had been used to improve them. Version 0.9.0 combines both.

**Shorter instructions** (version 0.10.0 against 0.9.0, Claude Haiku 5.5, 29 December 2026). Version 0.10.0 explains its tools in fewer words and
repeats less. The long job was done three times with each version, the short ones once:

| Task | Steps, 0.9.0 and 0.10.0 | Tokens read, 0.9.0 and 0.10.0 | Result |
|---|---|---|---|
| Two short calculators | 6 and 6 | 29,214 and **25,268** | all right |
| A calculator with 11 pages | 11 and 11 | 75,259 and **71,052** | both right |
| Form with 25 fields | 3 and 4 | **20,004** and 27,140 | both all fields right |
| Form with 17 fields | 5 and **4** | 36,808 and **24,865** | both all fields right |
| Looking for 12 planted faults in a library app, average of 3 | 29 and **25** | 591,538 and **493,886** | found 6, 6, 5 and 5, 5, 6 |

- The long job took **17% fewer tokens** and cost 6% less ($0.0163 against $0.0173). The runs differ a lot, from 425,596 to 576,940 tokens for 0.10.0 and from
  535,383 to 634,609 for 0.9.0, so the real difference could be smaller or larger.
- The five short jobs together took 8% fewer tokens, and one of them took more.
- Both versions missed about half of the faults. Neither gave a false alarm.
- Reading these runs showed that a menu that does nothing was easy to miss. Version 0.10.0 now adds "Nothing else changed." That was added after the runs.

**Controls that do nothing.** A made-up page with 6 dead controls, three runs without and three with that sentence. With it, 17 of 18 were found, against 15
of 18, and 21% fewer tokens were read. **No gain is claimed:** there were 2 false alarms against 1, and the rule set beforehand allowed no more than before. Both
came from long names that ChangeView had shortened with dots, in all six runs. Shortened names are now marked "(name goes on)", which has not been tried with an AI.

**Real jobs and long forms**, one run each on five other public sites (28 December 2026). The two forms were filled in with made-up details and
never sent; a script then compared every field.

| | Way | Right | Steps | Tokens | Price |
|---|---|---|---|---|---|
| 3 calculators (Social Security, GOV.UK, NOAA) | Web mode | 3 of 3 | **18** | **116,691** | **$0.0070** |
| | Screenshots | 3 of 3 | 28 | 310,089 | $0.0152 |
| 2 long forms (USGS, EPA) | Web mode | 42 of 42 fields | **7** | **50,416** | **$0.0053** |
| | Screenshots | 42 of 42 fields | 32 | 542,776 | $0.0204 |

**Finding planted bugs in web apps** (checking mode, version 0.14, 29 December 2026, Claude Haiku 5.5). Four small apps written for this test, each with
12 planted bugs and a clean twin. Every buggy app was tested twice and every clean one once with each way. Two blind gradings of every report. The second pair of apps was tested again with the
final version, and those are the numbers in the README.

| Apps | | Planted bugs found | False claims on clean apps | Tokens | Price | Seconds |
|---|---|---|---|---|---|---|
| Hall booking and club ledger | **Checking mode**, final 0.14 | **28 of 48** | 0 | **6.0 M** | **$0.18** | not compared |
| | Checking mode, the day before | 32 of 48 | 0 | 5.1 M | $0.16 | 2,141 |
| | Screenshots | 23 or 24 of 48 | 0 | 9.3 M | $0.22 | **843** |
| Clinic and stock list (first round) | **Checking mode** | **26 of 48** | 1 | **3.7 M** | **$0.13** | 1,776 |
| | Screenshots | 19 of 48 | 0 | 13.3 M | $0.56 | **1,644** |

- The false claim in the first round was ChangeView's own fault: "enter" reached a list out of sight and changed its choice. That was corrected before the second round.
- In the first round, one screenshot run on a clean app reached its step limit and gave no report, so it could not make a false claim either.
- Neither way finds everything: a third or more of the planted bugs stayed hidden from checking mode, half from screenshots.
- The two rows of checking mode show how much runs differ from one another.
- On the ledger alone, checking mode cost about as much as screenshots, because a long page is often sent again after a dialog closes.

**Finding problems in two public web apps**, one run each (28 December 2026): a practice shop with planted bugs, and TodoMVC. This was a
draw. Both ways found 14 real problems, and both missed most of the planted behaviour bugs, such as a remove button that does nothing.

| | Real problems | False alarms | Steps | Tokens | Price | Seconds |
|---|---|---|---|---|---|---|
| Web mode | 14 | **1** | 49 | 618,185 | $0.0220 | 304 |
| Screenshots | 14 | 2 | **30** | **515,472** | $0.0222 | **129** |

Please read these with it:

- **One site was replaced after the first results were known.** legislation.gov.uk answered our test browser with "Page Not Found", so no
  setup could do that task. Counted with it, ChangeView used the most tokens (774,198 against 511,776 for screenshots), because it kept
  trying for 40 steps where the others gave up after 8 and 12. It now says when a website answers with an error and when nothing
  helps any more. No AI has tried those two notes yet.
- The Playwright run on Debian was cut off by a mistake in our test script and not repeated.
- One run per site, one model. Signing in, sending a form, uploading files and shops were not tested.
- It is cheaper, not faster.
- Version 0.8.0 **lost** on six other sites (Wikipedia, Python docs, USGS, NASA, GOV.UK, MDN): 5 of 6 right and $0.072, against $0.032 for
  screenshots and $0.055 for Playwright. The causes were fixed since, but those tasks were not all repeated with version 0.9.0.
- Some websites refuse automated browsers. ChangeView does not try to get around that.

## Desktop screens (desktop mode, experimental)

**Real desktop apps as text** (version 0.14, 29 December 2026). File Explorer, Excel, Word and PowerPoint with made-up files, 11 questions and places to click on
in each, and two changes on the way. "ChangeView" is `read_app`, "Screenshots" a full-size picture of the same window at each look. Two runs each, Claude Haiku 5.5:

| 16 runs | ChangeView | Screenshots |
|---|---|---|
| Right | 88 of 88 | 88 of 88 |
| Tokens | **196,460** | 246,969 |
| Price | **$0.0119** | $0.0165 |
| Seconds | 199 | **192** |

- It was cheaper in all four apps (10% to 43%). In PowerPoint, where there is little text to read, it used 9% more tokens.
- A first round with other files ended 87 against 88 of 88: one click in Excel was a column off. The fault was fixed and everything repeated with new files, which is
  the table above. The first round used 17% fewer tokens and cost 39% less.
- Reading and pointing were tested, not clicking: desktop mode only looks.
- Apps that do not support Windows' accessibility interface are read from pictures. With pictures alone, an earlier version cost more than screenshots
  on real apps ($0.0050 against $0.0040, 33 of 33 right both ways).

The made-up screens of the earlier test had far more empty space:

Six made-up desktop screens, 20 questions and places to click on each. One run per screen and way with Claude Haiku 5.5.

| | Full screen | Desktop mode |
|---|---|---|
| Right answers | 120 of 120 | 120 of 120 |
| Picture tokens per screen, notes included | 2,691 | **1,114** |
| Output tokens per screen, with thinking | **756** | 1,144 |
| Price per screen | $0.00120 | **$0.00108** |

- It was 16 to 32% cheaper on five screens and **57% dearer on a time chart**, where the AI thought three times as long. Since then,
  time charts and calendars keep their even spacing. No AI has tried that change yet.
- Only the first look was tested: not the later looks that send what changed, not a real desktop app, and no harder questions.
- The ordinary mode's small picture costs less (about 700 tokens), but in an earlier test on other screens the AI got only 1 of 12
  faint texts right from it, and 12 of 12 from the full screen.

## Long videos

A chat about one video: first "explain this video", then three messages with eight questions each, 24 in all.

| Video | With ChangeView 0.6.0 | With full pictures |
|---|---|---|
| Design talk, 82 minutes | 21.8 right, **0.38 M**, **$0.02** | 22 right, 0.59 M, $0.14 |
| Documentary, 2 h 40 min | **22.2 right**, **0.66 M**, **$0.06** | 21 right, 0.72 M, $0.16 |
| Video with quick cuts, 83 minutes | **22.8 right**, **0.53 M**, **$0.02** | 21.8 right, 0.63 M, $0.14 |

- "Full pictures" means the whole transcript plus one 960x540 picture every 30 seconds, or every minute for the
  documentary. In earlier tests that was cheaper than 1280x720 and about as accurate.
- These are averages of 2 or 3 chats each with Claude Haiku 5.5. Answers were graded without showing which way they came
  from. Single chats differ by a point or so, so read the scores as "about equal", not as a win.
- The design talk was not used to improve ChangeView. The other two were, so the talk is the fairest of the three.
- Much of the low price comes from a rule of Claude Haiku 5.5: a request of more than 100,000 tokens costs five times as
  much per token, and full pictures go over that. Claude Sonnet 5.6 has no such rule, so it was tested too:

| Video | Sonnet 5.6 with ChangeView | Sonnet 5.6 with full pictures |
|---|---|---|
| Design talk (2 chats each) | **24 right**, **0.50 M**, **$0.28** | 23.5 right, 0.57 M, $0.45 |
| Documentary (1 chat each) | **24 right**, 0.75 M, **$0.37** | 21 right, **0.72 M**, $0.56 |
| Video with quick cuts (1 chat each) | **23 right**, 0.80 M, **$0.34** | 22 right, **0.62 M**, $0.49 |

- With Sonnet, ChangeView cost 30 to 40% less, but on two of the videos it used **more** tokens: Sonnet looks closer in
  several small steps, and each step rereads the conversation. Rereading is cheap, so the price still went down.
  What full pictures missed was mostly on screen between two of the pictures.
- The longer the video, the smaller the saving, because everything said is always read.
- **Many questions in one single message are a weak spot.** With all 24 at once, in one ungraded run for each video, the AI
  zoomed again and again and used 0.17 M, 0.45 M and 0.40 M tokens. In earlier tests full pictures needed 0.18 M and
  0.15 M for the last two. The price for Haiku was still lower ($0.02 to $0.04 against $0.08 to $0.10), because most of it
  was rereading. At Sonnet's prices it was about the same.
- ChangeView can miss something that was only visible for a moment and that nobody mentions.
- Dollar amounts use Claude's prices of December 2026, with rereading counted at the 5-minute storing price.

**Following how an artist draws** (four drawing videos of 5 minutes to 2 hours, Claude Haiku 5.5, one run each, 29 December 2026). The AI described
the steps of the drawing and answered questions about things that are only visible, never said:

| | ChangeView | 48 pictures, evenly spread | Subtitles only |
|---|---|---|---|
| Steps of the drawing described | 28 of 40 | **32 of 40** | 22 of 40 |
| Questions about details right | **28 of 40** | 15 of 40 | 0 of 40 |
| Tokens | 683,720 | 264,132 | **66,458** |
| Price | $0.058 | $0.047 | **$0.018** |

ChangeView was clearly better at details, but plain pictures described the order of the work better, and for less money. In one video ChangeView
left out whole stages. The pictures came without subtitles, and pictures with subtitles were not tested.

**One question about a video of over 90 minutes** (video mode 0.14, 30 December 2026, Claude Haiku 5.5). A QGIS course (1:52) and a painting lesson (1:33), 20 chats
with one question each and with each way. The questions and answers were written down beforehand, from pictures and words of the video. Two blind gradings agreed on every answer.

| | 48 even pictures and the subtitles | Video mode |
|---|---|---|
| Something seen at a certain moment | 1 of 10, $0.097 | **10 of 10, $0.015** |
| Something said | 10 of 10, $0.045 | **10 of 10, $0.016** |
| Together | 11 of 20, 1.01 M tokens, $0.142 | **20 of 20, 0.23 M tokens, $0.030** |
| Seconds per answer | **11** | 18 |

- Pictures at even intervals are about two minutes apart in videos this long, so they rarely show a certain moment. That is what the first row measures.
- The subtitles were there after 4 and 6 seconds. Going through all pictures took 23 and 29 minutes on a busy computer. The answers above were given after that.

**One question about a video** (video mode 0.13, 29 December 2026, Claude Haiku 5.5). 18 chats with one question each, about five videos of 5 to 24 minutes. Six
questions were about something only seen, twelve about something said:

| | Right of 18 | Price, 18 chats | The 6 questions about something seen |
|---|---|---|---|
| **Only the parts that fit** | **17** | **$0.0248** | **$0.0104** |
| 48 even pictures and the subtitles | 15 | $0.0694 | $0.0458 |

Tokens for the 18 chats: **184,266** against 467,638.

- With a picture every 8 seconds instead of 48, three videos cost $0.41 for the task below. Video mode 0.12 did them for $0.037.
- Asked for a whole description and 10 answers at once, 0.13 is about 18% cheaper than 0.12, with the same points (81.0 and 81.1 of 101, two rounds).
  Much of that price is the AI's own writing, which no tool can make smaller.

**Video mode, version 0.12** (29 December 2026). Five YouTube videos of 5 to 24 minutes: the three below, and two that had never been used, an Excel lesson
and an origami lesson in which nothing is said. Claude Haiku 5.5 described the course of each video in steps and answered 10 questions about things that were
seen and not said. Two graders who did not know the setups gave points, 101 at most:

| | Points | Right answers of 50 | Price, five videos | Tokens | Steps per video |
|---|---|---|---|---|---|
| **Video mode 0.12** | **79.1** | **38.5** | **$0.0459** | **370,000** | **3 to 5** |
| ChangeView 0.11 | 79.1 | 37.5 | $0.0714 | 1,454,000 | 4 to 13 |
| 48 even pictures and the subtitles | 58.9 | 25 | $0.0623 | 439,000 | 3 |

- One or two runs per video and setup, averaged. Single runs differ by several points. On the two new videos, the video mode got 28.25 and 34 points of 40, version
  0.11 got 29.5 and 30.5, and the pictures 23.25 and 22.
- The old videos were recorded again for 0.12, so its pictures of them are not the very same ones.
- The standard mode has the same new pictures. With them it got 44.75 of 61 points for $0.0316 on the three old videos, in one round: cheaper than 0.11 (about 49 points,
  $0.0444), but lower. For long videos, use the video mode.
- In the origami video nobody says anything. All setups were weak at describing its steps there: 4 to 7 of 10.
- **Live, with an AI**, one spoken and one visual question about a 21-minute video: 56, 37 and 35 seconds, against 73 with 0.11, all right. The first run had a
  browser window that was still loading. In the second the AI gave the title where the tool wanted a name, which cost four calls. Titles work since then.
- The text of a recording full of words, such as a spreadsheet, is made in 1.5 seconds instead of more than 100.
- A video of 1:57 hours: words after 10 seconds, a chosen moment 10 seconds later, all 1,500 moments after 21 minutes, with other work running.
- YouTube's Skip button was pressed five times on real adverts.

**Version 0.11 on real YouTube pages** (29 December 2026). Three videos: 5 and 21 minutes of drawing, and a 21-minute screen recording that had never
been used to improve ChangeView. For each, Claude Haiku 5.5 described the course in steps and answered 10 questions about things that were seen and
not said. Two graders who did not know the setups gave points, 61 at most:

| | Points, round 1 | Points, round 2 | Right answers of 30 | Price, both rounds |
|---|---|---|---|---|
| ChangeView 0.11 | **48.75** | **49.5** | **22 and 23** | $0.0448, $0.0439 |
| 48 even pictures and the subtitles | 38.25 | 34.25 | 18 and 15 | $0.0384, $0.0407 |
| ChangeView 0.10 | 47.25 | not repeated | 22 | $0.0589 |
| 48 even pictures | 36.5 | not repeated | 15 | $0.0375 |
| ChangeView 0.11, one sheet of small pictures and at most 3 looks | 35.75 | not repeated | 12 | $0.0312 |
| Subtitles only | 16.25 | not repeated | 0 | **$0.0116** |

- On the 5-minute video, both ways are about equal over the two rounds. ChangeView's lead comes from the longer ones.
- Versions 0.10 and 0.11 read the same finished recordings. Their difference in price is mostly chance. What 0.11 changes here is the waiting:

| Seconds until | 5 minutes | 21 minutes | 21 minutes, new | 1:57 hours |
|---|---|---|---|---|
| A first answer from the words is possible | 9 | 11 | 18 | 11 |
| A chosen moment is there with its picture | advert still playing | advert still playing | 38 | 38 |
| Every moment has been looked at | 375 | 500 | 370 | not finished: 909 of 1,500 in 10.5 minutes, then the drive was full |

These times were taken on a computer that was busy with other work. **Live, with an AI:** asked one spoken and one visual question about the new
21-minute video, Claude Haiku 5.5 opened it itself and had both right after 73 seconds, 6 steps and $0.0054, with 40 of 319 moments looked at.

**Tighter crops** (0.11 against 0.10, 24 runs with Claude Haiku 5.5 on six made-up screen recordings). Recordings watched change by change cost about 10%
less, with 71 of 72 answers right against 69 of 72. A recording of a large table saved far more, which would raise the average to 33%.

## Captions in short videos

Three short videos with burned-in captions, one run each with Claude Haiku 5.5, 28 December 2026. The captions were listed from the full-quality pictures first.

| | Right | Tokens | Price | Seconds |
|---|---|---|---|---|
| ChangeView | 61 of 62 | 197,875 | **$0.0143** | 324 |
| Screenshots | 61 of 62 | 202,345 | $0.0280 | **115** |

- This is the second round. In the first, ChangeView got 57 of 62, because it did not see captions that move up and down. The caption reader was corrected on these same
  three videos, so other videos may come out differently.
- Two of the ChangeView times are too short: the prepared recordings of the first round were used again. A first look takes minutes.

## Notes on the other tests

- The shop was tested again after fixes that came from a first run on the same shop, so that result is not fresh.
- In fast games the AI's thinking time is the limit. No way of sending pictures changes that.
- For 2048, ask for the whole board (`show` set to "whole"). With changes only, the AI lost track of the board
  and scored 248.

## Token estimates for one recording

| 42-second screen recording | Estimated tokens |
|---|---|
| Full picture every second | 115,713 |
| Shrunk picture every second | 30,100 |
| **ChangeView** | **12,889** |
| ChangeView with both trial features on | 6,516 |

These figures are from before two accuracy fixes. In a later test the fixes added about 14% to ChangeView's
own tokens.

> **Early version.** In a first small test, Claude Haiku 5.5 answered 52 of 54 questions correctly with
> ChangeView and 53 of 54 with a full screenshot after every change. Both ChangeView mistakes had the same
> cause, which has since been fixed. The screens were generated by a computer, so this does **not** show how
> it does on real apps. A larger [experiment](EXPERIMENT.md) is still needed.
