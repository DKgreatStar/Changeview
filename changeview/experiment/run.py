"""Runs the experiment: same recordings, several ways of showing them, then questions."""

from __future__ import annotations

import io
import json
import random
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from ..models import Reply
from ..tokens import image_tokens, text_tokens
from .screens import HEIGHT, KINDS, WIDTH, Question, Sequence, make_questions, make_sequence

CONDITIONS = {
    "current": "Current screen only",
    "all": "Every full screen",
    "changes": "First screen + changes",
    "refresh": "Changes + fresh screens",
}

SYSTEM = """You will see a screen that is {width}x{height} pixels. {how}
Answer every question about the screen as it is NOW, after everything you were shown.
Reply with only a JSON list of strings, one answer per question, in order.
If you cannot tell, use "unknown" for that answer."""

HOW = {
    "current": "You get one picture of the current screen.",
    "all": "You get a picture of the whole screen after every change, in order. The last is current.",
    "changes": "You get the first whole screen, then only the areas that changed, in order. "
               "Each crop replaces what was at that position. Everything else stayed the same.",
    "refresh": "You get the first whole screen, then only the areas that changed, in order, with a new "
               "whole screen now and then. Each crop replaces what was at that position. "
               "Everything else stayed the same.",
}


@dataclass
class Plan:
    kinds: list[str]
    sequences: int = 4               # recordings of each kind
    checkpoints: tuple[int, ...] = (5, 10, 20, 50)
    questions: int = 6
    conditions: tuple[str, ...] = tuple(CONDITIONS)
    refresh_every: int = 10
    refresh_gap: int = 3             # a checkpoint never lands right after a fresh screen
    # context = what the software sends; tight = only the changed word; card = exactly one card
    crop_style: str = "context"
    seed: int = 1
    tier: str = "high"

    def __post_init__(self) -> None:
        unknown = set(self.kinds) - set(KINDS) | set(self.conditions) - set(CONDITIONS)
        if unknown:
            raise ValueError(f"Unknown: {', '.join(sorted(unknown))}")
        if max(self.checkpoints) > 50 or min(self.checkpoints) < 1:
            raise ValueError("Checkpoints must be between 1 and 50")
        if self.refresh_every and self.refresh_every <= self.refresh_gap:
            raise ValueError("refresh_every must be larger than 3")


def _png(image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


class Recordings:
    """Builds each generated recording once and hands out its pictures."""

    def __init__(self, plan: Plan):
        self.plan = plan
        steps = max(plan.checkpoints)
        self.all: dict[str, Sequence] = {}
        for kind in plan.kinds:
            for n in range(plan.sequences):
                s = make_sequence(kind, n, steps, plan.seed, crop_style=plan.crop_style)
                self.all[s.id] = s
        self.full = lru_cache(maxsize=160)(self._full)

    def _full(self, sequence_id: str, step: int) -> bytes:
        return _png(self.all[sequence_id].picture(step))

    def crop(self, sequence_id: str, step: int, box) -> bytes:
        x, y, w, h = box
        return _png(self.all[sequence_id].picture(step).crop((x, y, x + w, y + h)))


def refresh_steps(plan: Plan, step: int) -> list[int]:
    if not plan.refresh_every:
        return []
    return list(range(plan.refresh_every - plan.refresh_gap, step - plan.refresh_gap + 1,
                      plan.refresh_every))


def build(recordings: Recordings, sequence: Sequence, step: int, condition: str,
          questions: list[Question], pictures: bool = True) -> tuple[str, list[dict], int]:
    """(system text, message, estimated tokens). pictures=False only estimates."""
    plan = recordings.plan
    system = SYSTEM.format(width=WIDTH, height=HEIGHT, how=HOW[condition])
    blocks: list[dict] = []
    cost = 0

    def text(value: str) -> None:
        blocks.append({"type": "text", "text": value})

    def full(at: int, label: str) -> None:
        nonlocal cost
        text(label)
        cost += image_tokens(WIDTH, HEIGHT, plan.tier)
        if pictures:
            blocks.append({"type": "image", "data": recordings.full(sequence.id, at)})

    if condition == "current":
        full(step, "The current screen:")
    elif condition == "all":
        full(0, "The screen at the start:")
        for i in range(1, step + 1):
            full(i, f"The screen after change {i}:")
    else:
        fresh = set(refresh_steps(plan, step)) if condition == "refresh" else set()
        full(0, "The whole screen at the start:")
        for change in sequence.changes[:step]:
            for box in change.boxes:
                x, y, w, h = box
                text(f"Change {change.step}, the area at x={x}, y={y}, width={w}, height={h} is now:")
                cost += image_tokens(w, h, plan.tier)
                if pictures:
                    blocks.append({"type": "image",
                                   "data": recordings.crop(sequence.id, change.step, box)})
            if change.step in fresh:
                full(change.step, f"Fresh picture of the whole screen after change {change.step}:")
    text("Questions:\n" + "\n".join(f"{i}. {q.text}" for i, q in enumerate(questions, 1)))
    cost += text_tokens(system + "".join(b.get("text", "") for b in blocks))
    return system, blocks, cost


# ---- scoring ---------------------------------------------------------------
def parse_answers(reply: str, count: int) -> list[str]:
    found = re.search(r"\[.*\]", reply, re.S)
    try:
        answers = json.loads(found.group(0)) if found else []
    except json.JSONDecodeError:
        answers = []
    if not isinstance(answers, list) or len(answers) != count:
        return ["(unreadable reply)"] * count
    return [str(a) for a in answers]


def tidy(value: str, about: str) -> str:
    value = value.strip().lower().strip(".\"'")
    if about == "price":
        return re.sub(r"[^\d]", "", value.split(".")[0])
    if about == "where":
        numbers = re.findall(r"\d+", value)
        return " ".join(numbers[:2])
    return value


def grade(question: Question, answer: str) -> str:
    """right, outdated (used to be right), unknown, unreadable or wrong"""
    if answer == "(unreadable reply)":
        return "unreadable"
    given = tidy(answer, question.about)
    if given == tidy(question.answer, question.about):
        return "right"
    if "unknown" in answer.lower():
        return "unknown"
    if given in {tidy(o, question.about) for o in question.outdated}:
        return "outdated"
    return "wrong"


# ---- a stand-in model, only for testing that the software works -----------
class PretendModel:
    """NOT an AI. Knows the truth and makes mistakes on purpose, to test scoring and charts."""
    name = "pretend"

    def answer(self, questions: list[Question], condition: str, step: int, key: str) -> Reply:
        rng = random.Random(key)
        slip = {"current": 0.01, "all": 0.03, "changes": 0.01 * step, "refresh": 0.05}[condition]
        out = []
        for q in questions:
            if rng.random() < slip:
                out.append(rng.choice(q.outdated) if q.outdated else "unknown")
            else:
                out.append(q.answer)
        return Reply(json.dumps(out))


# ---- running ---------------------------------------------------------------
def jobs_for(plan: Plan, recordings: Recordings):
    for sequence in recordings.all.values():
        for step in plan.checkpoints:
            questions = make_questions(sequence, step, plan.questions, plan.seed)
            for condition in plan.conditions:
                yield f"{sequence.id}|{step}|{condition}", sequence, step, condition, questions


def estimate(plan: Plan) -> dict[str, tuple[int, int]]:
    recordings = Recordings(plan)
    totals = {c: (0, 0) for c in plan.conditions}
    for _, sequence, step, condition, questions in jobs_for(plan, recordings):
        cost = build(recordings, sequence, step, condition, questions, pictures=False)[2]
        requests, tokens = totals[condition]
        totals[condition] = (requests + 1, tokens + cost)
    return totals


def run(plan: Plan, model, folder: Path, workers: int = 3) -> list[dict]:
    """Run every request, saving as it goes. Running it again continues where it stopped."""
    folder.mkdir(parents=True, exist_ok=True)
    setup = {"plan": asdict(plan), "model": model.name}
    setup_file = folder / "setup.json"
    if setup_file.exists():
        if json.loads(setup_file.read_text(encoding="utf-8")) != json.loads(json.dumps(setup)):
            raise ValueError(f"{folder} holds a different experiment. Choose a new folder.")
    setup_file.write_text(json.dumps(setup, indent=1), encoding="utf-8")
    log = folder / "answers.jsonl"
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] \
        if log.exists() else []
    done = {r["job"] for r in rows}
    recordings = Recordings(plan)
    todo = [j for j in jobs_for(plan, recordings) if j[0] not in done]

    def one(job) -> list[dict]:
        key, sequence, step, condition, questions = job
        if isinstance(model, PretendModel):
            reply = model.answer(questions, condition, step, f"{plan.seed}|{key}")
        else:
            system, blocks, _ = build(recordings, sequence, step, condition, questions)
            reply = model.ask(system, blocks)
        answers = parse_answers(reply.text, len(questions))
        return [{"job": key, "sequence": sequence.id, "kind": sequence.kind, "changes": step,
                 "condition": condition, "question": q.text, "about": q.about, "truth": q.answer,
                 "answer": a, "result": grade(q, a), "times_changed": q.times_changed,
                 "steps_since": q.steps_since, "input_tokens": reply.input_tokens,
                 "output_tokens": reply.output_tokens} for q, a in zip(questions, answers)]

    failures = []
    with ThreadPoolExecutor(workers) as pool, log.open("a", encoding="utf-8") as out:
        waiting = {pool.submit(one, job): job[0] for job in todo}
        for i, finished in enumerate(as_completed(waiting), 1):
            try:
                new = finished.result()
            except Exception as problem:           # keep going; a rerun retries these
                failures.append(f"{waiting[finished]}: {problem}")
                if len(failures) >= 5 and len(failures) == i:
                    for job in waiting:
                        job.cancel()
                    raise RuntimeError("The first requests all failed. " + failures[0]) from problem
                continue
            rows += new
            out.writelines(json.dumps(r) + "\n" for r in new)
            out.flush()
            if i % 10 == 0 or i == len(todo):
                print(f"{i}/{len(todo)} requests done", flush=True)
    if failures:
        print(f"{len(failures)} requests failed. Run the same command again to retry them.")
        print("First problem:", failures[0])
    return rows


# ---- command line ----------------------------------------------------------
def add_commands(commands, add_model_options) -> None:
    p = commands.add_parser("experiment", help="test whether an AI can follow changes alone")
    p.add_argument("--out", required=True, help="folder for results")
    p.add_argument("--kinds", default="replace,mixed", help=f"any of: {', '.join(KINDS)}")
    p.add_argument("--sequences", type=int, default=5, help="recordings of each kind")
    p.add_argument("--checkpoints", default="5,10,20,50")
    p.add_argument("--conditions", default=",".join(CONDITIONS))
    p.add_argument("--questions", type=int, default=6)
    p.add_argument("--refresh-every", type=int, default=10)
    p.add_argument("--crop-style", choices=["context", "tight", "card"], default="context",
                   help="context = changed words plus surroundings; tight = changed words only")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--input-price", type=float, default=4.0, help="dollars per million input tokens")
    p.add_argument("--yes", action="store_true", help="really send the requests, which costs money")
    p.add_argument("--pretend", action="store_true", help="test the software with made-up answers")
    add_model_options(p)
    p = commands.add_parser("samples", help="save example pictures and questions from the experiment")
    p.add_argument("out")
    p.add_argument("--kind", default="replace", choices=KINDS)
    p.add_argument("--crop-style", choices=["context", "tight", "card"], default="context")


def run_command(args, model_from) -> None:
    from .results import summarize
    if args.command == "samples":
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        sequence = make_sequence(args.kind, 0, 20, 1, args.crop_style)
        for step in (0, 10, 20):
            sequence.picture(step).save(out / f"screen_after_{step:02d}.png")
        for change in sequence.changes[:5]:
            for i, (x, y, w, h) in enumerate(change.boxes):
                sequence.picture(change.step).crop((x, y, x + w, y + h)).save(
                    out / f"change_{change.step:02d}_{i}.png")
        lines = [f"{q.text}  ->  {q.answer}" for q in make_questions(sequence, 20, 6, 1)]
        (out / "questions_after_20.txt").write_text("\n".join(lines), encoding="utf-8")
        print("Saved examples in", out)
        return
    plan = Plan(args.kinds.split(","), args.sequences,
                tuple(int(v) for v in args.checkpoints.split(",")), args.questions,
                tuple(args.conditions.split(",")), args.refresh_every, crop_style=args.crop_style,
                seed=args.seed)
    if not args.pretend:
        totals = estimate(plan)
        for name, (requests, tokens) in totals.items():
            print(f"{CONDITIONS[name]:<26}{requests:>5} requests{tokens:>12,} input tokens")
        tokens = sum(t for _, t in totals.values())
        print(f"Estimated input cost: ${tokens / 1e6 * args.input_price:.2f} at "
              f"${args.input_price:g} per million. Output is extra.")
        if not args.yes:
            print("Nothing was sent. Add --yes to run it.")
            return
    model = PretendModel() if args.pretend else model_from(args)
    rows = run(plan, model, Path(args.out), workers=3)
    summarize(rows, Path(args.out), model.name, args.pretend)
