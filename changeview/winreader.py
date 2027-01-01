"""The text reader that is part of Windows. It is quicker than Tesseract, and nothing has to be installed for it.

It runs in helper programs that stay open, because starting one takes longer than reading a picture."""

from __future__ import annotations

import atexit
import ctypes
import os
import queue
import struct
import subprocess
import threading
from pathlib import Path

import numpy as np

HELPERS = 3                          # more of them would take the processor away from the browser and the video
LARGEST = 2560                       # pixels on a side. More takes longer and does not read better
START_SECONDS, READ_SECONDS = 12, 60

# Only single quotation marks, because it is handed over on the command line. And no command that lives in a module, such as
# Add-Type or New-Object: AI apps start programs with few settings, and then PowerShell searches all modules for it, for minutes
SCRIPT = """
$ErrorActionPreference = 'Stop'
$PSModuleAutoLoadingPreference = 'None'
$null = [Reflection.Assembly]::LoadWithPartialName('System.Runtime.WindowsRuntime')
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]
$picture = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType = WindowsRuntime]
$gray = [Windows.Graphics.Imaging.BitmapPixelFormat]::Gray8
$copy = @($picture.GetMethods() | Where-Object { $_.Name -eq 'CreateCopyFromBuffer' -and $_.GetParameters().Count -eq 4 })[0]
$wait = @([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
$wait = $wait.MakeGenericMethod([Windows.Media.Ocr.OcrResult])
$english = [Windows.Globalization.Language]::new('en-US')
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($english)
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
$from = [IO.BinaryReader]::new([Console]::OpenStandardInput())
$to = [IO.StreamWriter]::new([Console]::OpenStandardOutput(), [Text.UTF8Encoding]::new($false))
$to.NewLine = [string][char]10
if ($engine) { $to.WriteLine('ready') } else { $to.WriteLine('none') }
$to.Flush()
while ($engine) {
  try { $width = $from.ReadInt32() } catch { break }
  $height = $from.ReadInt32()
  $bytes = $from.ReadBytes($width * $height)
  try {
    $buffer = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($bytes)
    $bitmap = $copy.Invoke($null, @($buffer, $gray, $width, $height))
    $found = $wait.Invoke($null, @($engine.RecognizeAsync($bitmap))).GetAwaiter().GetResult()
    $bitmap.Dispose()
    foreach ($line in $found.Lines) {
      foreach ($word in $line.Words) {
        $box = $word.BoundingRect
        $to.Write([string][int]$box.X + ' ' + [int]$box.Y + ' ' + [int]$box.Width + ' ' + [int]$box.Height + ' ' + $word.Text + [char]9)
      }
      $to.WriteLine()
    }
    $to.WriteLine('.')
  } catch { $to.WriteLine('!') }
  $to.Flush()
}
"""

Word = tuple[int, int, int, int, str]


class HelperGone(RuntimeError):
    """The helper had ended before it was asked."""


class Helper:
    def __init__(self) -> None:
        root = os.environ.get("SystemRoot", r"C:\Windows")
        program = Path(root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        self.process = subprocess.Popen(
            [str(program), "-NoProfile", "-NonInteractive", "-Command", SCRIPT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW)
        self.ready = self._line(START_SECONDS) == "ready"
        if not self.ready:
            self.close()

    def _line(self, seconds: float) -> str | None:
        """One answer, or None when the helper is gone. A helper that hangs is ended, which also ends the wait for it."""
        end = threading.Timer(seconds, self.process.kill)
        end.start()
        try:
            line = self.process.stdout.readline()
            return line.decode("utf-8", "replace").rstrip("\r\n") if line else None
        finally:
            end.cancel()

    def read(self, gray: np.ndarray) -> list[list[Word]]:
        height, width = gray.shape
        try:
            self.process.stdin.write(struct.pack("<ii", width, height) + gray.tobytes())
            self.process.stdin.flush()
        except OSError:
            self.close()                       # otherwise the same dead helper is asked again and again
            raise HelperGone("The Windows text reader has stopped.") from None
        lines: list[list[Word]] = []
        while True:
            line = self._line(READ_SECONDS)
            if line == ".":
                return lines
            if line == "!":
                raise RuntimeError("The Windows text reader could not read a picture.")
            if line is None:
                self.close()
                raise RuntimeError("The Windows text reader has stopped.")
            words = [w.split(" ", 4) for w in line.split("\t") if w]
            lines.append([(int(x), int(y), int(w), int(h), text) for x, y, w, h, text in words])

    def give_way(self, to_others: bool) -> None:
        kind = subprocess.BELOW_NORMAL_PRIORITY_CLASS if to_others else subprocess.NORMAL_PRIORITY_CLASS
        ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(int(self.process._handle)), kind)

    def close(self) -> None:
        self.ready = False
        self.process.kill()


class WindowsReader:
    """Up to HELPERS helpers, opened when they are first needed."""

    def __init__(self) -> None:
        self.free: queue.LifoQueue[Helper | None] = queue.LifoQueue()
        for _ in range(HELPERS):
            self.free.put(None)
        self.all: list[Helper] = []
        self.gives_way = False
        atexit.register(self.close)

    def give_way(self, to_others: bool) -> None:
        """Let other programs go first, such as the browser whose video is being watched."""
        self.gives_way = to_others
        for helper in list(self.all):
            helper.give_way(to_others)

    def works(self) -> bool:
        try:
            return self.read(np.full((60, 60), 255, np.uint8)) == []
        except (RuntimeError, OSError):
            return False

    def read(self, gray: np.ndarray) -> list[list[Word]]:
        try:
            return self._read(gray)
        except HelperGone:                     # it ended while nobody looked: once more, with a new one
            return self._read(gray)

    def _read(self, gray: np.ndarray) -> list[list[Word]]:
        helper = self.free.get()
        try:
            if helper is None or not helper.ready:
                helper = Helper()
                self.all.append(helper)
                if not helper.ready:
                    raise RuntimeError("Windows has no text reader here.")
                helper.give_way(self.gives_way)
            return helper.read(gray)
        finally:
            self.free.put(helper if helper and helper.ready else None)

    def close(self) -> None:
        for helper in self.all:
            helper.close()
        self.all.clear()
