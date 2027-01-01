"""Marks for the tests that cannot do without a program that ChangeView does not bring along."""

import shutil

import pytest

from changeview.textreader import TextReader

# Not the same as TextReader().available, which is also true with only the text reader that is part of Windows
tesseract = pytest.mark.skipif(not TextReader().tesseract, reason="needs Tesseract with its English language data")
ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
