"""Things real computers and real recordings do that tidy test files do not."""

import base64
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np
import pytest

from changeview import cli, mcp_server, models, textreader
from changeview.ask import Assistant
from changeview.backup import BackupStore, clock, video_frame_at
from changeview.config import Config
from changeview.detector import ChangeDetector
from changeview.frames import list_screenshots, read_image, video_frames, write_image
from changeview.models import Reply
from changeview.pipeline import list_words, name_rows, process
from changeview.textreader import Line

from test_changeview import play, screen
from test_mcp import folder, run  # noqa: F401  (folder is a fixture)

QUIET = dict(use_text_reader=False)
SKIPS_STILL_FRAMES = ("-vf", "setpts='if(lt(N,10),N,10+(N-10)/30)/TB'", "-fps_mode", "vfr",
                      "-c:v", "libx264", "-pix_fmt", "yuv420p")
VIDEOS = {
    # name: (frames per second, ffmpeg options, real time of frame n)
    "steady.mp4": (30, ("-c:v", "libx264", "-pix_fmt", "yuv420p"), lambda n: n / 30),
    "skips.mp4": (30, SKIPS_STILL_FRAMES, lambda n: n if n < 10 else 10 + (n - 10) / 30),
    "skips.mkv": (30, SKIPS_STILL_FRAMES, lambda n: n if n < 10 else 10 + (n - 10) / 30),
    "streamed.webm": (30, ("-c:v", "libvpx", "-f", "webm", "-live", "1"), lambda n: n / 30),
}


def numbered(n):
    """A picture that says which frame it is, in a way that survives video compression."""
    image = np.zeros((96, 320, 3), np.uint8)
    for bit in range(8):
        if n >> bit & 1:
            image[:, bit * 40:bit * 40 + 40] = 255
    return image


def number_of(image):
    return sum(1 << bit for bit in range(8) if image[48, bit * 40 + 20].mean() > 128)


def encode(path, pictures, fps, options):
    height, width = pictures[0].shape[:2]
    job = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
                            "-s", f"{width}x{height}", "-r", str(fps), "-i", "-", *options, str(path)],
                           stdin=subprocess.PIPE)
    for picture in pictures:
        job.stdin.write(picture.tobytes())
    job.stdin.close()
    assert job.wait() == 0


# ---- time in recordings ------------------------------------------------------
@pytest.mark.parametrize("name", VIDEOS)
def test_times_and_zoom_are_right_in_every_kind_of_video(tmp_path, name):
    fps, options, real_time = VIDEOS[name]
    encode(tmp_path / name, [numbered(n) for n in range(100)], fps, options)
    times = [real_time(n) for n in range(100)]
    for n in (0, 1, 5, 9, 10, 11, 50, 98, 99):
        assert number_of(video_frame_at(tmp_path / name, round(times[n], 3))) == n
        if n < 99:
            assert number_of(video_frame_at(tmp_path / name, (times[n] + times[n + 1]) / 2)) == n
    assert number_of(video_frame_at(tmp_path / name, 9999)) == 99
    last = -1
    for frame in video_frames(tmp_path / name, 8):
        assert frame.t > last
        last = frame.t
        showing = max(n for n in range(100) if times[n] <= frame.t + 0.002)
        assert number_of(frame.image) == showing


def test_a_change_after_a_long_still_part_gets_the_right_time(tmp_path):
    before, after = np.full((360, 640, 3), 200, np.uint8), np.full((360, 640, 3), 20, np.uint8)
    encode(tmp_path / "v.mp4", [before] * 10 + [after] * 90, 30, SKIPS_STILL_FRAMES)
    session = process(tmp_path / "v.mp4", tmp_path / "s", Config(**QUIET))
    assert [e.kind for e in session.events] == ["full", "full"]
    assert 10 <= session.events[1].t <= 10.6


def test_clock_never_shows_sixty_seconds():
    assert [clock(t) for t in (0, 41, 59.94, 59.97, 119.96, 3600)] == \
        ["0:00.0", "0:41.0", "0:59.9", "1:00.0", "2:00.0", "1:00:00.0"]


# ---- screenshots ---------------------------------------------------------------
def test_screenshots_are_in_the_order_people_number_them(tmp_path):
    for name in ("10.png", "2.png", "1.png", "Shot (3).png", "Shot (12).png"):
        write_image(tmp_path / name, screen())
    assert [p.name for p in list_screenshots(tmp_path)] == \
        ["1.png", "2.png", "10.png", "Shot (3).png", "Shot (12).png"]


def test_zoom_when_screenshots_differ_in_size(tmp_path):
    (tmp_path / "in").mkdir()
    write_image(tmp_path / "in" / "1.png", np.full((1080, 1920, 3), 240, np.uint8))
    big = np.full((2160, 3840, 3), 240, np.uint8)
    big[400:600, 800:1200] = (0, 0, 255)
    write_image(tmp_path / "in" / "2.png", big)
    process(tmp_path / "in", tmp_path / "s", Config(**QUIET))
    assistant = Assistant(tmp_path / "s", None)
    given = {"seconds": 1, "x": 205, "y": 105, "width": 80, "height": 30}
    crop = cv2.imdecode(np.frombuffer(assistant.run_tool("zoom", given)[1]["data"], np.uint8), 1)
    assert "outside" in assistant.run_tool("zoom", {**given, "x": 5000})[0]["text"]
    assistant.close()
    assert np.abs(crop.astype(int) - (0, 0, 255)).max() < 5


def test_empty_and_unnamed_pictures_give_clear_errors(tmp_path, capsys):
    (tmp_path / "empty.png").write_bytes(b"")
    with pytest.raises(ValueError, match="Could not read"):
        read_image(tmp_path / "empty.png")
    with pytest.raises(ValueError, match=".png"):
        write_image(tmp_path / "picture", screen())
    assert cli.main(["compact", str(tmp_path / "empty.png"), "--out", str(tmp_path / "o.png")]) == 1
    assert "Could not read" in capsys.readouterr().err


# ---- the change detector -----------------------------------------------------------
def test_changed_mask_means_any_color_over_the_limit():
    rng = np.random.default_rng(4)
    detector = ChangeDetector(Config())
    a = rng.integers(0, 256, (200, 300, 3), np.uint8)
    b = np.clip(a.astype(int) + rng.integers(-40, 41, a.shape), 0, 255).astype(np.uint8)
    truth = np.abs(a.astype(int) - b).max(axis=2) > Config().pixel_threshold
    assert np.array_equal(detector.changed_mask(a, b) > 0, truth) and 0 < truth.mean() < 1


def test_impossible_settings_are_refused(tmp_path):
    for bad in ("analysis_fps=0", "small_width=0", "token_tier=huge"):
        config = Config()
        config.set(bad)
        with pytest.raises(ValueError):
            process(tmp_path, tmp_path / "s", config)


# ---- the text reader ----------------------------------------------------------------
def test_one_unreadable_picture_does_not_lose_the_recording(tmp_path, monkeypatch):
    monkeypatch.setattr(textreader.TextReader, "__init__", lambda self: setattr(self, "available", True))
    monkeypatch.setattr(textreader.TextReader, "read", lambda *_: (_ for _ in ()).throw(RuntimeError("no")))
    (tmp_path / "in").mkdir()
    write_image(tmp_path / "in" / "1.png", screen())
    session = process(tmp_path / "in", tmp_path / "s")
    assert len(session.events) == 1 and "could not be read" in session.warnings[0]


@pytest.mark.skipif(not textreader.find_tesseract(), reason="Tesseract is not installed")
def test_tesseract_without_english_counts_as_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    code = "from changeview.textreader import TextReader; print(TextReader().available)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          cwd=cli.__file__.rsplit("changeview", 1)[0])
    assert done.stdout.strip() == "False", done.stderr


# ---- asking an AI ------------------------------------------------------------------------
class Fixed:
    def __init__(self, text):
        self.text, self.asked = text, 0

    def ask(self, *_, **__):
        self.asked += 1
        assert self.asked < 20, "kept asking, which costs money"
        return Reply(self.text)


def test_an_empty_summary_does_not_repeat_paid_requests(tmp_path, monkeypatch, capsys):
    pictures = [p for i in range(30) for p in [screen(str(300 + i))] * 4]
    session = play(tmp_path, pictures, refresh_every_changes=5, image_token_budget=1500)
    for text, code in (("", 1), ("A summary", 0)):
        model = Fixed(text)
        monkeypatch.setattr(models, "connect", lambda *_: model)
        assert cli.main(["summarize", str(session.folder)]) == code
        assert model.asked == 1
    assert "empty summary" in capsys.readouterr().err


def test_answers_with_symbols_can_be_printed_anywhere(tmp_path):
    session = play(tmp_path, [screen()] * 3)
    code = ("import sys, changeview.cli as c, changeview.models as m\n"
            "class A:\n def ask(self, *a, **k): return m.Reply('Total \\u2192 5')\n"
            "m.connect = lambda *a: A()\n"
            "sys.exit(c.main(['ask', sys.argv[1], 'q']))")
    done = subprocess.run([sys.executable, "-c", code, str(session.folder)], capture_output=True,
                          env={**__import__("os").environ, "PYTHONIOENCODING": "cp1252"},
                          cwd=cli.__file__.rsplit("changeview", 1)[0])
    assert done.returncode == 0 and b"Total" in done.stdout, done.stderr


def test_older_subtitle_files_can_be_read(tmp_path):
    text = "1\n00:00:01,000 --> 00:00:02,000\nCaf\u00e9 menu\n"
    for name, encoding in (("a", "cp1252"), ("b", "utf-8"), ("c", "utf-16")):
        (tmp_path / f"{name}.srt").write_bytes(text.encode(encoding))
        store = BackupStore(tmp_path / name)
        assert store.add_transcript(tmp_path / f"{name}.srt") == 1
        assert store.search("caf\u00e9")[0]["text"] == "Caf\u00e9 menu"
        store.close()


# ---- recording the screen ---------------------------------------------------------------------
def test_recording_problems_are_explained(tmp_path, monkeypatch, capsys):
    assert cli.main(["record", str(tmp_path / "no" / "x.mp4"), "--seconds", "1"]) == 1
    monkeypatch.setattr(shutil, "which", lambda _: None)
    assert cli.main(["record", str(tmp_path / "x.mp4"), "--seconds", "1"]) == 1
    errors = capsys.readouterr().err
    assert "No such folder" in errors and "ffmpeg" in errors


def test_slow_capturing_does_not_speed_up_the_recording(tmp_path, monkeypatch):
    from changeview import frames

    class Slow:
        monitors = [{}, {}]
        __enter__ = lambda self: self
        __exit__ = lambda self, *_: None

        def grab(self, _):
            time.sleep(0.25)                   # four pictures a second, while ten are wanted
            return np.zeros((90, 160, 4), np.uint8)
    monkeypatch.setattr(frames, "open_grabber", Slow)
    started = time.perf_counter()
    frames.record_screen(tmp_path / "v.mp4", 2)
    assert time.perf_counter() - started < 4
    video = cv2.VideoCapture(str(tmp_path / "v.mp4"))
    assert video.get(cv2.CAP_PROP_FRAME_COUNT) == 20
    video.release()


# ---- the MCP server --------------------------------------------------------------------------------
def test_folders_moved_by_onedrive_are_found(tmp_path, monkeypatch):
    moved = tmp_path / "OneDrive" / "Desktop"
    moved.mkdir(parents=True)
    monkeypatch.setattr(mcp_server, "moved_folders", lambda: [moved, tmp_path / "missing"])
    assert moved.resolve() in mcp_server.allowed_folders(None)
    assert mcp_server.allowed_folders([str(tmp_path)]) == [tmp_path.resolve()], "a chosen folder is the only one"


@pytest.mark.skipif(sys.platform != "win32", reason="network paths like this only exist on Windows")
@pytest.mark.parametrize("path", [r"\\example.invalid\share\a.png", "//example.invalid/share/a.png",
                                  r"\\?\UNC\example.invalid\share\a.png"])
def test_network_paths_are_refused_without_connecting(folder, monkeypatch, path):
    import ntpath
    real = ntpath._getfinalpathname

    def watched(p):
        assert "example.invalid" not in str(p), "Windows would have connected to that server"
        return real(p)
    monkeypatch.setattr(ntpath, "_getfinalpathname", watched)
    (failed, parts), = run(folder, ("view_screenshot", {"path": path}))
    assert failed and "outside the folders" in parts[0]


def test_failed_recordings_leave_nothing_behind(folder):
    (folder / "bad.mp4").write_bytes(b"not a video")
    (failed, parts), = run(folder, ("open_recording", {"path": "bad.mp4"}))
    assert failed and "Could not open video" in parts[0]
    assert list((folder.parent / "sessions").iterdir()) == []


def test_a_deleted_recording_can_be_opened_again(folder, monkeypatch):
    recordings = mcp_server.Recordings(folder.parent / "sessions", Config(**QUIET))
    monkeypatch.setattr(mcp_server, "WAIT_SECONDS", 0)
    name, job = recordings.open(folder / "steps")
    if job:
        assert job["done"].wait(60)
    monkeypatch.setattr(mcp_server, "WAIT_SECONDS", 60)
    shutil.rmtree(folder.parent / "sessions" / name)
    assert recordings.open(folder / "steps") == (name, None)
    assert recordings.load(name).is_dir()


def test_installing_tesseract_later_reads_recordings_again(folder, monkeypatch):
    recordings, names = mcp_server.Recordings(folder.parent / "sessions", Config()), set()
    for available in (True, False):
        monkeypatch.setattr(textreader.TextReader, "__init__",
                            lambda self, a=available: setattr(self, "available", a))
        names.add(recordings.name_for(folder / "steps"))
    assert len(names) == 2


def test_big_pictures_fit_in_an_answer(folder):
    noise = np.random.default_rng(1).integers(0, 255, (1080, 1920, 3), np.uint8)
    write_image(folder / "big.png", cv2.resize(noise, (3840, 2160)))
    (failed, parts), = run(folder, ("view_screenshot", {"path": "big.png", "detail": "full"}))
    assert not failed and "Use zoom" in parts[0]
    picture = mcp_server.to_picture(read_image(folder / "big.png"))
    assert len(base64.b64encode(picture.data)) <= mcp_server.MAX_ANSWER_BYTES


def test_zoom_outside_the_picture_says_so(folder):
    (failed, parts), = run(folder, ("zoom", {"source": "before.png", "x": 5000, "y": 5, "width": 9, "height": 9}))
    assert failed and "outside the picture, which is 960x540" in parts[0]


# ---- small crops from tables ----------------------------------------------
def test_a_small_crop_says_which_row_it_belongs_to():
    lines = [Line("Waiting", (920, 10, 70, 14), 14), Line("Solved", (920, 76, 60, 14), 14)]
    left = [Line("#6094", (210, 10, 60, 14), 14), Line("Amara", (720, 11, 50, 14), 14),
            Line("#8587", (210, 77, 60, 14), 14)]
    assert name_rows(lines, left) == \
        "Waiting (further left on the same line: #6094, Amara) / Solved (further left on the same line: #8587)"
    assert name_rows(lines, []) == "Waiting / Solved"


def test_wide_tables_keep_the_first_columns():
    lines = [Line(f"c{i}", (i * 100, 10, 40, 14), 14) for i in range(8)]
    assert name_rows([Line("Open", (20, 10, 40, 14), 14)], lines) == \
        "Open (further left on the same line: c0, c1, c6, c7)"


def test_a_shortened_text_list_says_so():
    assert list_words(["aa", "bb"]) == "aa; bb"
    text = list_words([f'"item {i}" (x=1, y={i})' for i in range(100)], 200)
    assert len(text) < 300 and "more not listed" in text and text.count('"') % 2 == 0


@pytest.mark.skipif(not textreader.TextReader().available, reason="needs Tesseract")
def test_a_changed_table_cell_names_its_row(tmp_path):
    def table(status):
        image = np.full((1080, 1920, 3), 255, np.uint8)
        for row in range(12):
            for x, text in ((200, f"T{4100 + row * 7}"), (500, "Printer offline"), (1300, status if row == 5 else "Open")):
                cv2.putText(image, text, (x, 150 + row * 70), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (30, 30, 30), 2, cv2.LINE_AA)
        return image
    shots = tmp_path / "shots"
    shots.mkdir()
    for i, status in enumerate(("Waiting", "Solved")):
        write_image(shots / f"{i}.png", table(status))
    first, change, last = process(shots, tmp_path / "out").events
    assert change.kind == "crop" and "Solved (further left on the same line: T4135" in change.words
    assert last.kind == "full" and "at the end" in last.note


def test_the_closing_picture_is_only_sent_when_something_changed(tmp_path):
    shots = tmp_path / "shots"
    shots.mkdir()
    for i in range(3):
        write_image(shots / f"{i}.png", screen())
    assert [e.kind for e in process(shots, tmp_path / "same", Config(**QUIET)).events] == ["full"]
    changed = screen()
    changed[300:330, 300:400] = (0, 0, 200)
    write_image(shots / "3.png", changed)
    session = process(shots, tmp_path / "changed", Config(**QUIET))
    assert [e.kind for e in session.events] == ["full", "crop", "full"]
    off = process(shots, tmp_path / "off", Config(closing_picture=False, **QUIET))
    assert [e.kind for e in off.events] == ["full", "crop"]
