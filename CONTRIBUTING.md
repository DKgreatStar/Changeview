# Contributing

Bug reports, ideas and pull requests are welcome.

## Report a bug or suggest something

Open an [issue](https://github.com/DKgreatStar/Changeview/issues/new/choose) and pick the form that fits. For security problems, follow
[SECURITY.md](SECURITY.md) instead.

## Change the code

You need Windows and Python 3.12 or newer. Some tests also use Chrome or Edge, [Tesseract](https://github.com/tesseract-ocr/tesseract) and
[ffmpeg](https://ffmpeg.org/).

```
git clone https://github.com/DKgreatStar/Changeview
cd Changeview
pip install -e ".[test]"
python -m pytest
```

- Keep a pull request to one topic, and say what it changes for the user.
- Add a test that fails without your change.
- ChangeView exists to save tokens. If you change what a tool sends, compare the size of its answers before and after, and check that no
  information is lost.
- Nothing in `mcp_server.py`, or in code it calls, may print: the server talks over standard output.
- Leave out recordings, screenshots with private content, and keys.

By contributing you agree that your work is published under the [Apache License 2.0](LICENSE).
