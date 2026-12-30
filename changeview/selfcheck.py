"""`changeview check`: starts ChangeView the way an AI app does and tries it, without any AI."""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

from . import easy_setup

SECONDS = 45                   # a busy computer can need 20 to start; a quiet one answers in 5


class CheckFailed(Exception):
    """What went wrong, in plain words."""


def make_samples(folder: Path) -> None:
    """A tiny picture and a two-second video with a number that changes."""
    import cv2
    import numpy as np
    video = cv2.VideoWriter(str(folder / "test.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 5, (320, 240))
    if not video.isOpened():
        raise CheckFailed("A test video could not be made. Install ChangeView again.")
    for number in range(10):
        picture = np.full((240, 320, 3), 255, np.uint8)
        cv2.putText(picture, f"Total {100 + number // 5}", (40, 130), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 2)
        video.write(picture)
    video.release()
    cv2.imwrite(str(folder / "test.png"), picture)


async def talk(python: str, arguments: list[str], env: dict | None, folder: Path, errors, read: bool) -> int:
    """Start a server, list its tools and, for the ordinary one, read the samples. Returns the number of tools."""
    from mcp import Client, StdioServerParameters
    from mcp.client.stdio import stdio_client
    server = StdioServerParameters(command=python, args=["-P", "-m", "changeview", "mcp", *arguments],
                                   env=env, cwd=str(folder))
    async with Client(stdio_client(server, errlog=errors)) as client:
        tools = (await client.list_tools()).tools
        if read:
            for name, path in (("view_screenshot", "test.png"), ("open_recording", "test.mp4")):
                reply = await client.call_tool(name, {"path": path})
                text = " ".join(c.text for c in reply.content if c.type == "text")
                if reply.is_error or (name == "open_recording" and "Recording name" not in text):
                    raise CheckFailed(f"ChangeView started, but could not read a test file: {text[:300]}")
    return len(tools)


def try_server(python: str, env: dict | None, web: bool) -> list[int]:
    """The ordinary server with real files, and the web one when an app uses it. Returns their numbers of tools."""
    with tempfile.TemporaryDirectory(prefix="changeview-check-", ignore_cleanup_errors=True) as name:
        folder = Path(name)
        make_samples(folder)
        ordinary = ["--folder", str(folder), "--sessions", str(folder / "sessions")]

        async def both() -> list[int]:                 # at the same time, to save seconds
            servers = [talk(python, ordinary, env, folder, errors, True)]
            if web:
                servers.append(talk(python, ["--web"], env, folder, errors, False))
            return await asyncio.wait_for(asyncio.gather(*servers), SECONDS)

        with open(folder / "errors.txt", "w+", encoding="utf-8", errors="replace") as errors:
            try:
                return asyncio.run(both())
            except CheckFailed:
                raise
            except TimeoutError:
                raise CheckFailed(f"ChangeView did not answer within {SECONDS} seconds. This can happen the first "
                                  "time, while virus protection looks through the new files. Run the check again.") from None
            except Exception as problem:
                errors.seek(0)
                said = [line for line in errors.read().splitlines() if line.strip()]
                raise CheckFailed("ChangeView could not be started. " + (said[-1] if said else str(problem)) +
                                  "\nRun the 'Setup ChangeView' file again to install it anew.") from None


def uses_web(apps: list) -> bool:
    for app in apps:
        for path in app.files:
            try:
                if "changeview-web" in (easy_setup.read_settings(path) or {}).get("mcpServers", {}):
                    return True
            except easy_setup.SettingsProblem:
                pass                                    # check_apps reports it
    return False


def check_apps(apps: list, say) -> bool:
    """Whether the AI apps that have ChangeView point to a Python that is still there."""
    fine, added = True, False
    for app in apps:
        for path in app.files:
            try:
                data = easy_setup.read_settings(path) or {}
            except easy_setup.SettingsProblem as problem:
                say(f"  PROBLEM  {app.title}: its settings file {problem}. File: {path}")
                fine = False
                continue
            for name in easy_setup.ENTRY_NAMES:
                entry = data.get("mcpServers", {}).get(name)
                if not isinstance(entry, dict):
                    continue
                added = True
                command = str(entry.get("command", ""))
                if Path(command).is_absolute() and not Path(command).exists():
                    say(f"  PROBLEM  {app.title} starts {name} with a Python that is no longer there. "
                        "Run setup again.")
                    fine = False
                else:
                    say(f"  OK       {app.title} has {name}")
    if not added:
        say("  NOTE     No AI app has ChangeView yet. Run the 'Setup ChangeView' file, or: changeview setup")
    return fine


def run(python: str | None = None, env: dict | None = None, apps: list | None = None, say=print) -> int:
    say("Testing ChangeView, this takes a few seconds...")
    absent = easy_setup.missing_packages()
    if absent:
        say(f"  PROBLEM  Python packages are missing: {', '.join(absent)}. Run the 'Setup ChangeView' file again.")
        return 1
    try:
        apps = easy_setup.places() if apps is None else apps
        tools = try_server(python or sys.executable, env, uses_web(apps))
    except CheckFailed as problem:
        say(f"  PROBLEM  {problem}")
        return 1
    web = f", {tools[1]} for web pages" if len(tools) > 1 else ""
    say(f"  OK       ChangeView starts ({tools[0]} tools for files{web})")
    say("  OK       A test picture and a test video were read")
    programs = easy_setup.found_programs()
    if not programs["tesseract"]:
        say(f"  NOTE     Tesseract is missing, so captions and blurry text are not read well. To add it: "
            f"{easy_setup.how_to_get('tesseract', sys.platform)}")
    if not programs["browser"]:
        say(f"  NOTE     No Chrome, Edge or Brave was found, so web pages will not work. To add one: "
            f"{easy_setup.how_to_get('browser', sys.platform)}")
    if not check_apps(apps, say):
        say("\nSomething needs attention: see PROBLEM above.")
        return 1
    say("\nEverything works.")
    return 0
