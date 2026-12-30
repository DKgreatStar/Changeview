"""ChangeView: helps an AI model follow a video or screen while seeing far less of it."""

__version__ = "0.13.0"

import os

# Both have to be set before the picture library loads and before any program is looked up
os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", str(1 << 27))      # a tiny file can unpack to gigabytes
os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")       # never start a program from the current folder
