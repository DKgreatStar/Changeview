"""Checks every part against recordings whose exact contents are known."""

import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import cv2
import numpy as np
import pytest

from changeview.ask import Assistant
from changeview.backup import BackupStore
from changeview.config import Config
from changeview.detector import ChangeDetector
from changeview.experiment import run as experiment
from changeview.experiment.screens import KINDS, draw, make_questions, make_sequence
from changeview.frames import Frame
from changeview.pipeline import Pipeline, Session, process
from changeview.report import write_report
from changeview.textreader import TextReader
from changeview.tokens import image_tokens

import needs

FPS = 8
W, H = 1920, 1080
needs_reader = pytest.mark.skipif(not TextReader().available, reason="Tesseract is not installed")


def screen(price="741", title="Orders"):
    image = np.full((H, W, 3), 245, np.uint8)
    cv2.rectangle(image, (0, 0), (W, 70), (90, 60, 40), -1)
    cv2.putText(image, title, (30, 48), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 2, cv2.LINE_AA)
    for i in range(8):
        cv2.putText(image, f"Item number {i + 1} in the list", (80, 170 + i * 100),
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (40, 40, 40), 2, cv2.LINE_AA)
    cv2.putText(image, f"${price}", (900, 270), cv2.FONT_HERSHEY_SIMPLEX, 1, (40, 40, 40), 2, cv2.LINE_AA)
    return image


def spinner(image, phase, x=1500, y=400):
    cv2.circle(image, (x, y), 40, (205, 205, 205), 8, cv2.LINE_AA)
    cv2.ellipse(image, (x, y), (40, 40), phase * 45, 0, 90, (200, 90, 20), 8, cv2.LINE_AA)
    return image


def play(tmp_path, pictures, **settings):
    config = Config(use_backup=False, use_text_reader=False, **settings)
    pipeline = Pipeline(tmp_path / "s", config)
    for i, image in enumerate(pictures):
        pipeline.step(Frame(i / FPS, image))
    return pipeline.finish()


# ---- change detector -------------------------------------------------------
def test_still_screen_sends_one_picture(tmp_path):
    session = play(tmp_path, [screen()] * 80)
    assert [e.kind for e in session.events] == ["full"]
    assert session.events[0].size == [960, 540]


def test_one_changed_digit_sends_the_whole_number(tmp_path):
    session = play(tmp_path, [screen("741")] * 10 + [screen("749")] * 30)
    assert [e.kind for e in session.events] == ["full", "crop", "full"]      # ends with a whole picture
    x, y, w, h = session.events[1].box
    assert x <= 900 and x + w >= 975 and y <= 245 and y + h >= 272
    assert session.events[1].tokens < 60


def test_faint_noise_is_ignored(tmp_path):
    rng = np.random.default_rng(1)
    pictures = [np.clip(screen().astype(int) + rng.integers(-9, 10, (H, W, 3)), 0, 255).astype(np.uint8)
                for _ in range(20)]
    assert len(play(tmp_path, pictures).events) == 1


def test_slow_fade_is_noticed(tmp_path):
    pictures = []
    for i in range(60):          # each step is far below the noise limit
        image = screen()
        image[600:760, 1200:1500] = 245 - i * 2
        pictures.append(image)
    assert any(e.kind == "crop" for e in play(tmp_path, pictures + pictures[-1:] * 24).events)


def test_new_screen_sends_whole_picture(tmp_path):
    other = np.full((H, W, 3), 30, np.uint8)
    session = play(tmp_path, [screen()] * 10 + [other] * 30)
    assert [e.kind for e in session.events] == ["full", "full"]


def test_fresh_picture_after_many_changes(tmp_path):
    pictures = []
    for i in range(12):
        pictures += [screen(str(500 + i))] * 4
    session = play(tmp_path, pictures, refresh_every_changes=5)
    fresh = [e for e in session.events if "fresh" in e.note]
    assert len(fresh) >= 1


def test_scroll_and_a_change_at_the_same_time(tmp_path):
    rng = np.random.default_rng(3)
    page = np.full((2400, W, 3), 250, np.uint8)
    for i in range(55):
        cv2.putText(page, f"Row {i}: " + "".join(rng.choice(list("abcdefghij "), 50)), (60, 45 + i * 43),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (30, 30, 30), 2, cv2.LINE_AA)
    first, second = page[:H].copy(), page[200:200 + H].copy()
    cv2.rectangle(second, (1500, 500), (1800, 600), (40, 40, 200), -1)
    session = play(tmp_path, [first] * 8 + [second] * 30)
    kinds = [e.kind for e in session.events]
    assert kinds[:2] == ["full", "scroll"]
    assert "moved up by 100 pixels" in session.events[1].note          # 200 original pixels
    boxes = [e.box for e in session.events[2:]]
    assert any(b[0] <= 1500 and b[0] + b[2] >= 1800 and b[1] <= 500 for b in boxes), "change was lost"


def test_change_right_at_the_end_is_sent(tmp_path):
    session = play(tmp_path, [screen("741")] * 10 + [screen("888")])
    assert [e.kind for e in session.events] == ["full", "crop", "full"]      # ends with a whole picture


def test_choppy_scroll_is_one_event(tmp_path):
    rng = np.random.default_rng(3)
    page = np.full((2400, W, 3), 250, np.uint8)
    for i in range(55):
        cv2.putText(page, f"Row {i}: " + "".join(rng.choice(list("abcdefghij "), 50)), (60, 45 + i * 43),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (30, 30, 30), 2, cv2.LINE_AA)
    places = [0] * 8 + [40, 40, 110, 110, 110, 180, 180] + [240] * 16      # it pauses on the way
    session = play(tmp_path, [page[p:p + H].copy() for p in places])
    assert [e.kind for e in session.events] == ["full", "scroll", "full"]
    assert "moved up by 120 pixels" in session.events[1].note

    far = play(tmp_path / "far", [page[p:p + H].copy() for p in [0] * 8 + [900] * 16])
    assert "after scrolling" in far.events[1].note or far.events[1].kind == "full"


def test_moving_area_is_not_sent_every_frame(tmp_path):
    rng = np.random.default_rng(5)
    pictures = [screen()] * 8
    for _ in range(80):                                     # ten seconds of embedded video
        image = screen()
        image[500:800, 1200:1700] = cv2.resize(rng.integers(0, 255, (6, 10, 3), np.uint8), (500, 300))
        pictures.append(image)
    assert len(play(tmp_path, pictures).events) <= 6


# ---- pattern tracker -------------------------------------------------------
def spinner_clip(after):
    return [screen()] * 8 + [spinner(screen(), i) for i in range(64)] + after


def test_spinner_becomes_started_and_stopped(tmp_path):
    session = play(tmp_path, spinner_clip([screen()] * 32), use_patterns=True)
    notes = [e.note for e in session.events if e.kind == "pattern"]
    assert len(notes) == 2 and "started" in notes[0] and "stopped" in notes[1]
    assert len(session.events) <= 4
    last = cv2.imread(str(session.folder / "images" / session.events[-1].image))
    assert last.std() < 5, "the final crop should show the spinner gone"


def test_uneven_spinner_is_still_recognised(tmp_path):
    rng = np.random.default_rng(2)
    turns = np.cumsum(rng.uniform(0.6, 1.5, 72))            # never the same angle twice
    pictures = [screen()] * 8 + [spinner(screen(), a) for a in turns] + [screen()] * 24
    notes = [e.note for e in play(tmp_path, pictures, use_patterns=True).events if e.kind == "pattern"]
    assert len(notes) == 2 and "started" in notes[0]


def test_second_pattern_is_found_while_another_runs(tmp_path):
    def picture(i, both):
        image = spinner(screen(), i)
        if both:
            spinner(image, -i, x=1500, y=800)
        return image
    pictures = [picture(i, False) for i in range(60)] + [picture(i, True) for i in range(56)]
    notes = [e.note for e in play(tmp_path, pictures, use_patterns=True).events if e.kind == "pattern"]
    assert sum("started" in n for n in notes) == 2


def test_scroll_distance_in_a_repetitive_list(tmp_path):
    page = np.full((2400, W, 3), 250, np.uint8)
    for i in range(40):                                      # rows differ only in their numbers
        cv2.rectangle(page, (50, 10 + i * 60), (1200, 58 + i * 60), (255, 255, 255), -1)
        cv2.rectangle(page, (50, 10 + i * 60), (1200, 58 + i * 60), (210, 210, 210), 1)
        cv2.putText(page, f"Invoice {1000 + i * 37}", (70, 45 + i * 60),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (30, 30, 30), 2, cv2.LINE_AA)
    session = play(tmp_path, [page[:H].copy()] * 8 + [page[210:210 + H].copy()] * 16)
    assert "moved up by 105 pixels" in session.events[1].note


def test_interrupted_pattern_is_reported(tmp_path):
    def error(image):
        cv2.rectangle(image, (1440, 340), (1560, 460), (30, 30, 200), -1)
        return image
    session = play(tmp_path, spinner_clip([error(screen()) for _ in range(24)]), use_patterns=True)
    assert any("interrupted" in e.note for e in session.events)


def test_change_beside_a_spinner_is_still_sent(tmp_path):
    def beside(image):
        cv2.putText(image, "FAILED", (1580, 410), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 180), 2, cv2.LINE_AA)
        return image
    pictures = [screen()] * 8 + [spinner(screen(), i) for i in range(48)]
    pictures += [beside(spinner(screen(), i)) for i in range(40)]
    session = play(tmp_path, pictures, use_patterns=True)
    assert any(e.kind == "crop" and e.box[0] <= 1580 and e.box[0] + e.box[2] > 1678
               for e in session.events)


def test_new_content_is_not_called_repeating(tmp_path):
    rng = np.random.default_rng(5)
    pictures = [screen()] * 8
    for _ in range(64):
        image = screen()
        image[500:800, 1200:1700] = cv2.resize(rng.integers(0, 255, (6, 10, 3), np.uint8), (500, 300))
        pictures.append(image)
    session = play(tmp_path, pictures, use_patterns=True)
    assert not [e for e in session.events if e.kind == "pattern"]


def test_progress_bar_is_not_called_repeating(tmp_path):
    pictures = [screen()] * 8
    for i in range(64):
        image = screen()
        cv2.rectangle(image, (1200, 600), (1200 + i * 9, 630), (180, 120, 20), -1)
        pictures.append(image)
    session = play(tmp_path, pictures, use_patterns=True)
    assert not [e for e in session.events if e.kind == "pattern"]


# ---- whole system from a video file ----------------------------------------
def save_video(path, pictures):
    process_ = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
         "-pix_fmt", "yuv420p", str(path)], stdin=subprocess.PIPE)
    for image in pictures:
        process_.stdin.write(image.tobytes())
    process_.stdin.close()
    assert process_.wait() == 0


@pytest.fixture(scope="module")
def session_folder(tmp_path_factory):
    folder = tmp_path_factory.mktemp("video")
    small = screen("741")
    cv2.putText(small, "Build 48213 ready", (1300, 900), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (40, 40, 40), 1,
                cv2.LINE_AA)
    later = small.copy()
    cv2.rectangle(later, (1250, 200), (1800, 300), (60, 60, 200), -1)
    cv2.putText(later, "Error E-4471", (1280, 265), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (255, 255, 255), 3, cv2.LINE_AA)
    save_video(folder / "clip.mp4", [small] * 32 + [later] * 48)
    (folder / "talk.srt").write_text("1\n00:00:02,500 --> 00:00:04,000\nNow I click save\n")
    process(folder / "clip.mp4", folder / "s", Config(), folder / "talk.srt")
    return folder / "s"


@needs.ffmpeg
def test_session_from_video(session_folder):
    session = Session.load(session_folder)
    assert [e.kind for e in session.events] == ["full", "crop", "full"]      # ends with a whole picture
    assert 3.9 <= session.events[1].t <= 4.6
    costs = session.token_comparison()
    assert costs["ChangeView"] < costs["Every second, 960 wide"] < costs["Every second, original size"]
    assert "ChangeView" in write_report(session_folder).read_text(encoding="utf-8")


@needs.ffmpeg
@needs_reader
def test_text_is_read_and_searchable(session_folder):
    session = Session.load(session_folder)
    assert "4471" in session.events[1].words
    assert "48213" in session.events[0].words, "small text should be passed on as words"
    store = BackupStore(session_folder / "backup")
    assert any("4471" in r["text"] for r in store.search("4471"))
    assert store.search("click save")[0]["t"] == 2.5
    assert store.search('" * (') == []                      # odd input must not crash
    store.close()


@needs.ffmpeg
def test_backup_returns_the_right_moment(session_folder):
    store = BackupStore(session_folder / "backup")
    before, after = store.frame_at(3.5), store.frame_at(4.5)
    assert before.shape == (H, W, 3)
    assert before[210, 1260].min() > 200 and after[210, 1260][2] > 150 > after[210, 1260][0]
    assert store.crop_at(999, (1900, 1070, 500, 500)).size > 0
    store.close()


class Script:
    """A stand-in model that asks for a fixed list of tools, then answers."""
    def __init__(self, calls=()):
        self.calls, self.seen, self.blocks = list(calls), [], None

    def ask(self, system, blocks, tools=(), run_tool=None, max_rounds=6, max_tokens=0):
        from changeview.models import Reply
        self.system, self.blocks, self.tools = system, blocks, tools
        self.seen = [run_tool(name, given) for name, given in self.calls]
        return Reply("done")


@needs.ffmpeg
def test_zoom_gives_full_resolution_from_small_coordinates(session_folder):
    model = Script([("zoom", {"seconds": 5, "x": 625, "y": 100, "width": 275, "height": 50}),
                    ("zoom", {"seconds": 5, "x": 1, "y": 1, "width": 0, "height": 5}),
                    ("look_back", {"image_number": 2}), ("look_back", {"image_number": 99}),
                    ("zoom", {}), ("nonsense", {})])
    assistant = Assistant(session_folder, model)
    assistant.ask("What was the error?")
    assistant.close()
    crop = cv2.imdecode(np.frombuffer(model.seen[0][1]["data"], np.uint8), 1)
    assert crop.shape[:2] == (100, 550)                    # twice the small-picture size
    assert crop[10, 10][2] > 150 > crop[10, 10][0]         # the red box
    assert model.seen[2][1]["type"] == "image"
    for i in (1, 3, 4, 5):
        assert "did not work" in model.seen[i][0]["text"]


def test_old_pictures_become_notes(tmp_path):
    pictures = []
    for i in range(30):
        pictures += [screen(str(300 + i))] * 4
    session = play(tmp_path, pictures, refresh_every_changes=5, image_token_budget=1500)
    model = Script()
    assistant = Assistant(session.folder, model)
    assistant.ask("What is the price?")
    shown = sum(b["type"] == "image" for b in model.blocks)
    text = "\n".join(b.get("text", "") for b in model.blocks)
    assert shown < len(session.events) / 2
    assert "notes only" in text and all(f"[IMG {e.mark}," in text for e in session.events)
    first_picture = next(i for i, b in enumerate(model.blocks) if b["type"] == "image")
    assert "Whole screen" in model.blocks[first_picture - 1]["text"], "crops need a screen to sit on"


def test_switches_turn_parts_off(tmp_path):
    video = [screen("741")] * 8 + [screen("888")] * 16
    session = play(tmp_path, video, use_small_picture=False, use_crops=False)
    assert [e.kind for e in session.events] == ["full", "full"]
    assert session.events[0].size == [W, H]
    assistant = Assistant(session.folder, Script())
    assert [t["name"] for t in assistant.tools()] == ["look_back"]     # no backup, so no zoom


def test_settings():
    config = Config()
    config.set("use_patterns=on")
    config.set("small_width=854")
    assert config.use_patterns is True and config.small_width == 854
    for bad in ("nope=1", "use_zoom=maybe", "small_width"):
        with pytest.raises(ValueError):
            config.set(bad)


def test_token_rule_matches_published_examples():
    published = {(200, 200): (64, 64), (1000, 1000): (1296, 1296), (1920, 1080): (2691, 1560),
                 (2000, 1500): (3888, 1564), (3840, 2160): (4784, 1560)}
    for (w, h), (high, standard) in published.items():
        assert abs(image_tokens(w, h, "high") - high) <= high * 0.02
        assert abs(image_tokens(w, h, "standard") - standard) <= standard * 0.04


# ---- real provider libraries against a local stand-in server -----------------
@pytest.fixture
def server():
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append(body)
            first = len(received) == 1
            call = {"seconds": 5, "x": 10, "y": 10, "width": 50, "height": 50}
            if "messages" in self.path:
                content = [{"type": "tool_use", "id": "t1", "name": "zoom", "input": call}] if first \
                    else [{"type": "text", "text": "Error E-4471"}]
                out = {"id": "m", "type": "message", "role": "assistant", "model": "x", "content": content,
                       "stop_reason": "end_turn", "stop_sequence": None,
                       "usage": {"input_tokens": 10, "output_tokens": 5}}
            else:
                message = {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "t1", "type": "function", "function": {
                        "name": "zoom", "arguments": json.dumps(call)}}]} if first else \
                    {"role": "assistant", "content": "Error E-4471"}
                out = {"id": "c", "object": "chat.completion", "created": 0, "model": "x",
                       "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                       "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    web = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=web.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{web.server_port}", received
    web.shutdown()


@needs.ffmpeg
@pytest.mark.parametrize("provider,package,key", [("claude", "anthropic", "ANTHROPIC_API_KEY"),
                                                  ("openai", "openai", "OPENAI_API_KEY")])
def test_provider_round_trip(provider, package, key, server, session_folder, monkeypatch):
    pytest.importorskip(package)
    from changeview.models import connect
    address, received = server
    monkeypatch.setenv(key, "test")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    assistant = Assistant(session_folder, connect(provider, "x", address))
    reply = assistant.ask("What was the error?")
    assistant.close()
    assert reply.text == "Error E-4471" and reply.input_tokens == 20
    assert reply.tool_calls[0]["name"] == "zoom"
    assert len(received) == 2 and "image" in json.dumps(received[1]["messages"][2:])


# ---- experiment --------------------------------------------------------------
@pytest.mark.parametrize("kind", KINDS)
def test_applying_the_crops_rebuilds_the_true_screen(kind):
    """If this holds, the changes really do contain everything needed to answer."""
    sequence = make_sequence(kind, 0, 50, 7)
    canvas = np.array(draw(sequence.states[0]))
    for change in sequence.changes:
        after = np.array(draw(sequence.states[change.step]))
        assert change.boxes
        for x, y, w, h in change.boxes:
            canvas[y:y + h, x:x + w] = after[y:y + h, x:x + w]
    assert np.abs(canvas.astype(int) - after).max() <= 8


@pytest.mark.parametrize("kind", KINDS)
def test_questions_are_fair(kind):
    sequence = make_sequence(kind, 1, 50, 7)
    for step in (5, 10, 20, 50):
        questions = make_questions(sequence, step, 6, 7)
        assert len(questions) == 6
        assert sum(q.times_changed > 0 for q in questions) == 4
        for q in questions:
            assert q.answer not in q.outdated
            assert experiment.grade(q, q.answer) == "right"
            for old in q.outdated:
                assert experiment.grade(q, old) == "outdated"


def test_fresh_screen_never_lands_on_a_checkpoint():
    plan = experiment.Plan(["replace"])
    for step in plan.checkpoints:
        assert all(step - s >= plan.refresh_gap for s in experiment.refresh_steps(plan, step))
    assert experiment.refresh_steps(plan, 50) == [7, 17, 27, 37, 47]


def test_grading_details():
    q = lambda about, truth, old=(): type("Q", (), dict(about=about, answer=truth, outdated=list(old)))()
    assert experiment.grade(q("price", "741"), "$741.00") == "right"
    assert experiment.grade(q("where", "R2 C5"), "Row 2, Column 5") == "right"
    assert experiment.grade(q("price", "741", ["300"]), "300") == "outdated"
    assert experiment.grade(q("price", "741"), "unknown") == "unknown"
    assert experiment.parse_answers('Here:\n["a", "b"]', 2) == ["a", "b"]
    assert experiment.parse_answers('["a"]', 2) == ["(unreadable reply)"] * 2


def test_experiment_resumes_and_keeps_failures_out(tmp_path):
    class Flaky:
        name, count = "flaky", 0

        def ask(self, system, blocks):
            from changeview.models import Reply
            Flaky.count += 1
            if Flaky.count == 2:
                raise RuntimeError("network")
            return Reply('["unknown", "unknown"]')
    plan = experiment.Plan(["add"], 1, (5, 10), 2, ("current", "changes"))
    assert len(experiment.run(plan, Flaky(), tmp_path / "r", workers=1)) == 6
    assert len(experiment.run(plan, Flaky(), tmp_path / "r", workers=1)) == 8
    assert Flaky.count == 5
    with pytest.raises(ValueError):
        experiment.run(experiment.Plan(["move"], 1), Flaky(), tmp_path / "r")
