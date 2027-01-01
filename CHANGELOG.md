# Changelog

All notable changes to ChangeView. The newest version is at the top.

## 0.15.1 (31 December 2026)

Fixes problems found by installing and testing 0.15.0 on a second computer. Updating is recommended.

- Video mode: when a tab moved on to another YouTube video, answers could still come from the one before. Each video is now kept apart, also when
  the tab moves on while a video is still being read.
- Card numbers and security codes are now also recognized by the name of a field and by the number in it, and left out of the text. Before, only fields
  that a website marks as card fields were left out.
- Linked words stay in their sentence when a page is read, for example "created by [Guido van Rossum] at [CWI]".
- A link that goes on in the next line is no longer left out.
- Web mode can go back a page: the key alt+left now works.
- Messages that come and go while the AI waits in web mode, such as the steps of a parcel, are now named. One wait can take 20 seconds instead of 10,
  and the answer says when it was cut short.
- When parts of a long page are left out above the lines listed, the answer says so.
- When the next entry of a list, page or card repeats lines of the one before, such as the same item or tag, they are now told with it.
- Text that only moved, and the outline around a button that was just used, are no longer sent as changed pictures.
- Short YouTube videos keep their subtitles.
- Something that only disappears from a video or screen is told in words instead of an empty picture.
- Desktop mode says so when a newer picture shows the same place differently.
- A recording that became ready at the wrong moment no longer ends in an error.
- The advert button is pressed only on YouTube.
- Checking mode calls a list by its label only, and says "no change was seen" when a choice does nothing.
- Setup: choosing videos only now turns web pages off again.
- The Windows text reader starts again by itself after it was stopped.
- `changeview record` says that it is recording only once it really is.
- Removed the terminal commands `ask` and `summarize`, which needed an AI key of your own. Ask your questions in your AI app instead.

## 0.15.0 (30 December 2026)

- Bug finding, forms, lookups and long videos are faster. The tools of checking mode need about a third of the time they did.
- Going through every picture of a two-hour YouTube video took 8 minutes in our test.
- The Windows text reader starts more reliably, and the self-check allows more time on a busy computer.

## 0.14.0 (30 December 2026)

- Desktop mode: reads Windows apps such as Excel, Word and Explorer as text.
- Checking mode: helps an AI find bugs in your own web app.
- Lookups on websites cost less, and videos over 80 minutes are handled more steadily.

## 0.13.0 (29 December 2026)

- One question about a video gets only the parts of the video that fit the question.

## 0.12.0 (29 December 2026)

- Video mode: a small server of its own for questions about long videos.
- One sharp picture for any moment you ask about.

## 0.11.0 (29 December 2026)

- Only the part of the screen that changed is sent.
- Questions about a video can be answered from its subtitles while the pictures are still being prepared.

## 0.10.0 (29 December 2026)

- First version in this repository.
