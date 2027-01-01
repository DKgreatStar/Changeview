"""`changeview setup`: checks what is on this computer and adds ChangeView to AI apps.

It installs nothing by itself. It changes only the ChangeView entries in an app's settings file, keeps
everything else, and saves a dated copy of the file first. It never shows what else is in that file,
which can hold passwords and keys. Only the standard library is loaded here, so that it can also say
what is missing.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

APPS = {"claude-desktop": "Claude Desktop", "claude-code": "Claude Code", "cursor": "Cursor"}
BY_SETUP = ("changeview", "changeview-web", "changeview-video")       # what `entries` can add
ENTRY_NAMES = ("changeview", "changeview-web", "changeview-desktop", "changeview-video")
PACKAGES = {"numpy": "numpy", "cv2": "opencv-python-headless", "pytesseract": "pytesseract", "mss": "mss",
            "mcp": "mcp"}
WEB_WARNING = ("Web pages means the AI can look, click and type in the browser window you open for it, so it could "
               "press any button there, including Buy, Send and Delete.")
SENTENCES = {
    "videos": ["What happens in the video demo.mp4 in my Downloads folder?",
               "What changed between before.png and after.png on my Desktop?",
               "In meeting.mp4 in my Videos folder, when did the error message appear?"],
    "web": ["Use the changeview-web tools. What does the open page say about prices?",
            "Use the changeview-web tools. In the open tab, find when this was last updated.",
            "Use the changeview-web tools. Fill in the form on this page with test data, but do not send it."],
}
SENTENCES["both"] = [SENTENCES["videos"][0], "Use the changeview-video tools. What is the video in my YouTube tab about?", SENTENCES["web"][0]]


class SettingsProblem(Exception):
    """A settings file that must be left alone, said in plain words."""


@dataclass
class App:
    key: str
    title: str
    files: list[Path]          # every settings file the app may read
    found: bool


# ---- where the apps keep their settings ----------------------------------
def places(system: str | None = None, home: Path | None = None, env: dict | None = None) -> list[App]:
    system = system or sys.platform
    env = os.environ if env is None else env
    home = Path(home) if home else Path.home()
    return [claude_desktop(system, home, env), claude_code(home, env), cursor(home)]


def claude_desktop(system: str, home: Path, env: dict) -> App:
    name = "claude_desktop_config.json"
    packaged: list[Path] = []
    if system == "win32":
        usual = Path(env.get("APPDATA") or home / "AppData" / "Roaming") / "Claude"
        local = Path(env.get("LOCALAPPDATA") or home / "AppData" / "Local")
        # The Microsoft Store kind of install keeps its own copy of AppData
        packaged = [p / "LocalCache" / "Roaming" / "Claude" for p in sorted(local.glob("Packages/Claude_*"))]
    elif system == "darwin":
        usual = home / "Library" / "Application Support" / "Claude"
    else:
        usual = Path(env.get("XDG_CONFIG_HOME") or home / ".config") / "Claude"
    files = [f / name for f in packaged]
    if not packaged or (usual / name).exists():
        files.append(usual / name)
    found = bool(packaged) or usual.is_dir()
    return App("claude-desktop", APPS["claude-desktop"], files, found)


def claude_code(home: Path, env: dict) -> App:
    moved = env.get("CLAUDE_CONFIG_DIR")
    file = (Path(moved) if moved else home) / ".claude.json"
    folder = Path(moved) if moved else home / ".claude"
    return App("claude-code", APPS["claude-code"], [file], file.exists() or folder.is_dir())


def cursor(home: Path) -> App:
    return App("cursor", APPS["cursor"], [home / ".cursor" / "mcp.json"], (home / ".cursor").is_dir())


# ---- reading and writing a settings file ---------------------------------
def no_repeats(pairs: list) -> dict:
    found = dict(pairs)
    if len(found) != len(pairs):
        raise SettingsProblem("lists the same name twice, so rewriting it would lose one of them")
    return found


def read_settings(path: Path) -> dict | None:
    """The file's contents, {} when it is empty, None when there is no file. Messages never quote the file."""
    try:
        text = path.read_bytes().decode("utf-8-sig")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        raise SettingsProblem("is not saved as normal (UTF-8) text") from None
    except OSError as problem:
        raise SettingsProblem(f"could not be opened ({problem.strerror})") from None
    if not text.strip():
        return {}
    try:
        data = json.loads(text, object_pairs_hook=no_repeats)
    except json.JSONDecodeError as problem:
        raise SettingsProblem(f"is not valid JSON (line {problem.lineno}, column {problem.colno}). A missing or "
                              "extra comma is the usual reason") from None
    except RecursionError:
        raise SettingsProblem("is nested too deeply to read") from None
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise SettingsProblem("does not have the usual layout")
    return data


def backup(path: Path) -> Path:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    copy = path.with_name(f"{path.name}.backup-{stamp}")
    number = 1
    while copy.exists():
        number += 1
        copy = path.with_name(f"{path.name}.backup-{stamp}-{number}")
    shutil.copy2(path, copy)
    return copy


def save(path: Path, data: dict) -> Path | None:
    """Keep a dated copy, then replace the file in one go. Returns the copy, if there was a file."""
    path = path.resolve()                      # a linked settings file stays linked
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = backup(path) if path.exists() else None
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    try:
        raw = text.encode("utf-8")
    except UnicodeEncodeError:                 # half a character somewhere: write it as a code instead
        raw = (json.dumps(data, indent=2) + "\n").encode("ascii")
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".changeview-")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        if kept:
            shutil.copymode(path, temporary)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return kept


# ---- what gets added -----------------------------------------------------
def entries(use: str, python: str, app: str) -> dict:
    """The entries for one app. -P keeps Python from running files that lie in the folder it starts in."""
    wanted = {}
    if use in ("videos", "both"):
        wanted["changeview"] = ["-P", "-m", "changeview", "mcp"]
    if use in ("web", "both"):
        wanted["changeview-web"] = ["-P", "-m", "changeview", "mcp", "--web"]
    if use == "both":                          # it reads tabs of the browser, so only when web pages are allowed too
        wanted["changeview-video"] = ["-P", "-m", "changeview", "mcp", "--video"]
    kind = {} if app == "claude-desktop" else {"type": "stdio"}
    return {name: {**kind, "command": python, "args": args} for name, args in wanted.items()}


def with_entries(data: dict, wanted: dict, keep: bool = False) -> dict:
    """Exactly what was chosen: an entry of an earlier, wider choice goes, so that web pages are really off again.
    `keep` is for an update without questions, where nobody chose less."""
    servers = {n: e for n, e in data.get("mcpServers", {}).items() if keep or n in wanted or n not in BY_SETUP}
    for name, entry in wanted.items():
        old = servers.get(name)
        # Extras someone added, such as "env", stay. Command and options are replaced.
        servers[name] = {**(old if isinstance(old, dict) else {}), **entry}
    return {**data, "mcpServers": servers}


def without_entries(data: dict) -> dict:
    if "mcpServers" not in data:
        return data
    return {**data, "mcpServers": {n: e for n, e in data["mcpServers"].items() if n not in ENTRY_NAMES}}


def plan(app: App, wanted: dict | None, keep: bool = False) -> list[tuple[Path, dict]]:
    """(file, new contents) for every file of this app that would change. `wanted` is None to take out."""
    read = {path: read_settings(path) for path in app.files}
    changes = []
    for path, data in read.items():
        if wanted is None:
            if data is None:
                continue
            new = without_entries(data)
        else:
            # A copy that does not exist yet starts as the other one, so that nothing in it gets hidden
            start = data if data is not None else next((d for d in read.values() if d is not None), {})
            new = with_entries(start, wanted, keep)
        if new != data:
            changes.append((path, new))
    return changes


# ---- what this computer has ----------------------------------------------
def missing_packages() -> list[str]:
    return [name for module, name in PACKAGES.items() if importlib.util.find_spec(module) is None]


def how_to_get(thing: str, system: str) -> str:
    if system == "win32":
        return {"tesseract": "winget install -e --id UB-Mannheim.TesseractOCR",
                "ffmpeg": "winget install -e --id Gyan.FFmpeg",
                "browser": "winget install -e --id Google.Chrome"}[thing]
    if system == "darwin":
        return {"tesseract": "brew install tesseract", "ffmpeg": "brew install ffmpeg",
                "browser": "brew install --cask google-chrome"}[thing] + "   (brew comes from https://brew.sh)"
    command = {"tesseract": "sudo apt install tesseract-ocr", "ffmpeg": "sudo apt install ffmpeg",
               "browser": "sudo apt install chromium"}[thing]
    return command + "   (on systems without apt, use your own software installer)"


def found_programs() -> dict[str, bool]:
    """Which of the optional programs are here. Only called when the packages are."""
    from .browser import find_browser
    from .textreader import TextReader
    return {"tesseract": TextReader().tesseract, "ffmpeg": bool(shutil.which("ffmpeg")),
            "browser": bool(find_browser())}


NEEDS = {
    "tesseract": ("Tesseract", "reads captions and blurry text in videos",
                  "Everything else works, and Windows itself reads sharp text."),
    "ffmpeg": ("ffmpeg", "records your screen with 'changeview record'",
               "Opening and watching videos works without it."),
    "browser": ("Chrome, Edge or Brave", "lets the AI use web pages",
                "Videos and pictures work without it."),
}


def report_computer(system: str, programs: dict[str, bool] | None, say) -> bool:
    """Say what is here and how to get the rest. False when ChangeView cannot run at all."""
    say("Checking this computer\n")
    version = ".".join(map(str, sys.version_info[:3]))
    if sys.version_info < (3, 12):
        say(f"  MISSING  Python 3.12 or newer (this is {version}). Get it from https://www.python.org/downloads/")
        return False
    say(f"  OK       Python {version}")
    if system == "win32" and "WindowsApps" in sys.base_prefix:
        say("  NOTE     This is Python from the Microsoft Store, which hides files from other apps. If an AI app\n"
            "           cannot find ChangeView, install Python from https://www.python.org/downloads/ instead.")
    absent = missing_packages()
    if absent:
        say(f"  MISSING  Python packages: {', '.join(absent)}. ChangeView cannot run without them.\n"
            f'           Run: "{sys.executable}" -P -m pip install {" ".join(absent)}')
        return False
    say("  OK       Python packages")
    for thing, here in (found_programs() if programs is None else programs).items():
        name, purpose, without = NEEDS[thing]
        if here:
            say(f"  OK       {name}")
        else:
            say(f"  MISSING  {name}, optional. It {purpose}. {without}\n"
                f"           To add it: {how_to_get(thing, system)}")
    say("")
    return True


def is_installed(python: str) -> bool:
    """Whether an AI app, starting this Python from any folder, would find ChangeView."""
    try:
        return subprocess.run([python, "-P", "-c", "import changeview"], capture_output=True, timeout=60,
                              cwd=tempfile.gettempdir()).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


# ---- the command ----------------------------------------------------------
def yes_or_no(question: str, ask, usual: bool) -> bool:
    """Enter means the usual answer. No answer at all, as in a script, means no."""
    try:
        answer = ask(f"{question} [{'Y/n' if usual else 'y/N'}] ").strip().lower()
    except EOFError:
        return False
    return usual if not answer else answer in ("y", "yes")


def choose_use(use: str | None, yes: bool, ask, say) -> str | None:
    """'videos', 'web', 'both', or None for nothing. Web pages need an explicit yes."""
    if use is None and yes:
        use = "videos"
    elif use is None:
        say("What should the AI be able to use?\n"
            "  1  Web pages\n"
            "  2  Videos, recordings and screenshots in your own folders\n"
            "  3  Both")
        try:
            answer = ask("Type 1, 2 or 3 and press Enter [2] ").strip()
        except EOFError:
            return None
        use = {"1": "web", "2": "videos", "3": "both", "": "videos"}.get(answer)
        if use is None:
            say("That is not 1, 2 or 3, so nothing was changed.")
            return None
    if use != "videos":
        say("\n" + WEB_WARNING)
        if not yes and not yes_or_no("Allow that?", ask, usual=False):
            use = "videos" if use == "both" else None
            say("Web pages are left out." if use else "Nothing was changed.")
    return use


def change_app(app: App, wanted: dict | None, yes: bool, dry_run: bool, ask, say, keep: bool = False) -> str:
    """One app. Returns 'changed', 'same', 'skipped' or 'problem'."""
    say(f"\n{app.title}")
    try:
        changes = plan(app, wanted, keep)
    except SettingsProblem as problem:
        say(f"  Left alone: its settings file {problem}.\n  File: {', '.join(map(str, app.files))}\n"
            "  Fix the file (or ask someone to), then run setup again.")
        return "problem"
    if not changes:
        say("  Already set up, nothing to change." if wanted else "  ChangeView is not in its settings.")
        return "same"
    for path, _ in changes:
        if wanted is None:
            say(f"  Will take ChangeView out of {path}")
        else:
            gone = [n for n in BY_SETUP if not keep and n not in wanted and n in ((read_settings(path) or {}).get("mcpServers") or {})]
            if gone:
                say(f"  Will take {' and '.join(gone)} out, because you did not choose that now")
            say(f"  Will add {' and '.join(wanted)} to {path}\n"
                f"  It runs: {next(iter(wanted.values()))['command']} -P -m changeview mcp")
    if dry_run:
        say("  Dry run: nothing was written.")
        return "skipped"
    if not yes and not yes_or_no(f"  Do this for {app.title}?", ask, usual=True):
        say("  Skipped.")
        return "skipped"
    try:
        for path, new in plan(app, wanted, keep):    # read again: the app may have written meanwhile
            kept = save(path, new)
            say(f"  Done. A copy of the old file is at {kept}\n"
                "  It can hold keys of other apps, like the file itself. Delete it once everything works." if kept else "  Done. Made a new settings file.")
    except SettingsProblem as problem:
        say(f"  Left alone: its settings file {problem}.")
        return "problem"
    except OSError as problem:
        say(f"  Could not write the file ({problem.strerror}). Close {app.title} and run setup again.")
        return "problem"
    return "changed"


def what_next(use: str, python: str, apps: list[str], say) -> None:
    say(f"\nNext: close {', '.join(apps)} completely and open it again. (Closing the window may not be enough: "
        "use Quit.)")
    if use != "videos":
        say("\nFor web pages, first open the separate browser window: double-click 'Open ChangeView browser'\n"
            f'in the ChangeView folder, or run: "{python}" -P -m changeview browser https://example.com')
    say("\nThen try asking:")
    for sentence in SENTENCES[use]:
        say(f'  - "{sentence}"')
    if use != "web":
        say("\nThe AI can open files only in your Desktop, Documents, Downloads, Pictures and Videos folders.")


def run(use: str | None = None, app: str | None = None, yes: bool = False, remove: bool = False,
        dry_run: bool = False, system: str | None = None, home: Path | None = None, env: dict | None = None,
        python: str | None = None, ask=input, say=print, programs: dict[str, bool] | None = None,
        installed=is_installed) -> int:
    system, python = system or sys.platform, python or sys.executable
    if not remove:
        if not report_computer(system, programs, say):
            return 1
        if not dry_run and not installed(python):
            say("ChangeView is not installed for this Python, so an AI app could not start it. Use the\n"
                "'Setup ChangeView' file in the project folder, or run: pip install .")
            return 1
    everything = places(system, home, env)
    chosen = [a for a in everything if (a.key == app if app else a.found)]
    if not chosen:
        say("No supported AI app was found. Install and open one of these once, then run setup again:\n  "
            + ", ".join(APPS.values()) + "\nOr name it, by adding this to the setup command: --app " + "|".join(APPS))
        return 0 if remove else 1
    say("AI apps found: " + ", ".join(a.title for a in chosen if a.found) if any(a.found for a in chosen)
        else f"{chosen[0].title} was not found, so its settings file will be made new.")
    keep = yes and use is None                 # nobody was asked, so nothing that works now is taken away
    if not remove:
        use = choose_use(use, yes, ask, say)
        if use is None:
            return 0
    if not dry_run:
        say("\nIf one of these apps is open, close it now, because it may overwrite changes to its settings.")
    results = {a.title: change_app(a, None if remove else entries(use, python, a.key), yes, dry_run, ask, say, keep)
               for a in chosen}
    ready = [title for title, result in results.items() if result in ("changed", "same")]
    if remove:
        if "changed" in results.values():
            say("\nDone. Close the app completely and open it again.")
    elif ready:
        what_next(use, python, ready, say)
    return 1 if "problem" in results.values() else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="changeview setup", description="Add ChangeView to your AI apps.")
    parser.add_argument("--app", choices=list(APPS), help="only this app, also when it was not found")
    parser.add_argument("--use", choices=["web", "videos", "both"],
                        help="what to add. 'web' lets the AI click and type in the browser window you open for it")
    parser.add_argument("--yes", action="store_true", help="ask no questions (adds videos unless --use says more)")
    parser.add_argument("--remove", action="store_true", help="take ChangeView out again")
    parser.add_argument("--dry-run", action="store_true", help="show what would change, write nothing")
    args = parser.parse_args(argv)
    try:
        return run(args.use, args.app, args.yes, args.remove, args.dry_run)
    except KeyboardInterrupt:
        print("\nStopped. Nothing more was changed.")
        return 1
