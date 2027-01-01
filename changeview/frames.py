"""Read frames from a video file, a folder of screenshots, or the live screen."""

from __future__ import annotations

import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import cv2
import numpy as np

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
HOLD_SECONDS = 3.0      # how long a still picture is repeated when a recording skips still frames


@dataclass
class Frame:
    t: float            # seconds from the start
    image: np.ndarray   # BGR, original size


def read_image(path: Path) -> np.ndarray:
    # imdecode copes with non-English characters in Windows paths; imread does not
    data = np.fromfile(str(path), dtype=np.uint8)
    try:
        image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    except cv2.error as problem:               # also when it would unpack to gigabytes, see __init__.py
        raise ValueError(f"Could not read image: {path}. It may be damaged, or larger than 134 million pixels") from problem
    if image is None:
        raise ValueError(f"Could not read image: {path}")
    return image


def write_image(path: Path, image: np.ndarray) -> None:
    if path.suffix.lower() not in IMAGE_TYPES:
        raise ValueError(f"{path.name} needs a picture ending, such as .png")
    ok, data = cv2.imencode(path.suffix, image)
    if not ok:
        raise ValueError(f"Could not write image: {path}")
    data.tofile(str(path))


def by_name(path: Path) -> tuple:
    """Sorts 2.png before 10.png, the way people number files."""
    parts = re.split(r"(\d+)", path.name.lower())
    return [int(p) if i % 2 else p for i, p in enumerate(parts)], path.name


def list_screenshots(folder: Path) -> list[Path]:
    files = sorted((p for p in folder.iterdir() if p.suffix.lower() in IMAGE_TYPES
                    and (not p.is_symlink() or p.resolve().is_relative_to(folder.resolve()))), key=by_name)
    if not files:
        raise ValueError(f"No screenshots found in {folder}")
    return files


def video_frames(path: Path, fps: float) -> Iterator[Frame]:
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise ValueError(f"Could not open video: {path}")
    source_fps = cap.get(cv2.CAP_PROP_FPS)
    usual_gap = 1 / source_fps if source_fps > 0 else 1 / 30
    step = 1.0 / fps
    due, last_t = 0.0, None
    latest, uneven = None, False
    try:
        while cap.grab():
            # Many screen recorders skip frames while nothing moves, so counting frames would give
            # the wrong time. Ask for the real one.
            t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if last_t is None:
                t = max(0.0, t)
            elif t <= last_t:
                t = last_t + usual_gap
            if latest is not None and t - last_t > 1.5 * step:
                # The screen stood still. Show that, so a change is reported when it happened
                uneven = True
                due = max(due, last_t + step)
                while due + 1e-6 < min(t, last_t + HOLD_SECONDS):
                    yield Frame(due, latest)
                    due += step
            last_t = t
            waiting = t + 1e-6 < due
            if waiting and not uneven:
                continue
            ok, image = cap.retrieve()
            if not ok:
                continue
            latest = image
            if waiting:
                continue
            due += step
            if due < t:
                due = t + step
            yield Frame(t, image)
    finally:
        cap.release()


def screenshot_frames(folder: Path, seconds_each: float = 1.0) -> Iterator[Frame]:
    for i, path in enumerate(list_screenshots(folder)):
        yield Frame(i * seconds_each, read_image(path))


def timed_name(t: float) -> str:
    """File name for a look taken at a known time. See screenshot_at."""
    return f"look-{round(t * 1000):010d}ms.jpg"


def look_times(files: list[Path]) -> list[float]:
    """Seconds for each screenshot: from the names made by timed_name, or else one second apart."""
    found = [re.fullmatch(r"look-(\d+)ms", p.stem) for p in files]
    return [int(at[1]) / 1000 for at in found] if all(found) else [float(i) for i in range(len(files))]


def screenshot_at(folder: Path, t: float) -> Path:
    """The screenshot showing at time t. Files are one second apart unless their names hold a time."""
    files = list_screenshots(folder)
    showing = [p for p, at in zip(files, look_times(files)) if at <= t + 0.001]
    return showing[-1] if showing else files[0]


def open_source(source: str | Path, fps: float) -> Iterator[Frame]:
    path = Path(source)
    if path.is_dir():
        return screenshot_frames(path)
    if not path.exists():
        raise FileNotFoundError(f"No such video or folder: {path}")
    return video_frames(path, fps)


def open_grabber():
    """The screen capturer. Newer versions of mss renamed it."""
    try:
        import mss
    except ImportError as exc:
        raise RuntimeError("Looking at the screen needs one more package: pip install mss") from exc
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


def record_screen(out: Path, seconds: float, fps: int = 10, monitor: int = 1, started=lambda: None) -> None:
    """Record the live screen to a video file. Needs `pip install mss` and ffmpeg. `started` is called once it really records."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not Path(ffmpeg).is_absolute():
        raise RuntimeError("Recording needs ffmpeg, which was not found. Install it from "
                           "https://ffmpeg.org/download.html and open a new terminal.")
    if not out.absolute().parent.is_dir():
        raise ValueError(f"No such folder: {out.absolute().parent}")
    with open_grabber() as grabber:
        if not 1 <= monitor < len(grabber.monitors):
            raise ValueError(f"There is no monitor {monitor}. This computer has {len(grabber.monitors) - 1}.")
        area = grabber.monitors[monitor]
        shot = np.array(grabber.grab(area))
        h, w = shot.shape[0] // 2 * 2, shot.shape[1] // 2 * 2
        process = subprocess.Popen(
            [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
             "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", str(out)],
            stdin=subprocess.PIPE)
        started()
        start = time.perf_counter()
        total, written, stopped = max(1, int(seconds * fps)), 0, False
        try:
            while written < total:
                shot = np.array(grabber.grab(area))[:h, :w, :3].tobytes()
                # When capturing is slower than the frame rate, repeat the picture so time stays right
                due = min(total, int((time.perf_counter() - start) * fps) + 1)
                for _ in range(max(1, due - written)):
                    process.stdin.write(shot)
                    written += 1
                delay = start + written / fps - time.perf_counter()
                if delay > 0:
                    time.sleep(delay)
        except KeyboardInterrupt:
            stopped = True
        except OSError:
            pass                               # ffmpeg quit early; its exit code is checked below
        finally:
            try:
                process.stdin.close()
            except OSError:
                pass
            process.wait()
        if process.returncode and not stopped:
            raise RuntimeError(f"ffmpeg could not save {out}. Its message is above.")
