"""Command line: python -m changeview <command>"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Config


def add_model_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--provider", choices=["claude", "openai"], default="claude",
                        help="'openai' also covers services and local programs with the same format")
    parser.add_argument("--model", default=None, help="model name (default for claude: claude-opus-5-6)")
    parser.add_argument("--base-url", default=None, help="address of a compatible service")


def add_desktop_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--desktop", action="store_true",
                        help="desktop mode: only the four tools for looking at desktop apps and screenshots, sharp enough for small "
                             "print. The AI can see your live screen when it asks, but cannot click or type")


def add_video_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--video", action="store_true",
                        help="video mode: only the three tools for long videos, in a tab of a browser opened with "
                             "'changeview browser' or in a file. Costs the least for questions about a video")


def add_browser_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--web", action="store_true",
                        help="web mode: only the four tools for using web pages, in as few steps as possible. "
                             "The AI can look, click and type in tabs of a browser opened with 'changeview browser'")
    parser.add_argument("--check", action="store_true",
                        help="with --web: the checking mode, for finding problems in a site or app. Each step also says when it did "
                             "nothing, and what can be measured is reported as a fact. It costs more than the plain web mode")
    parser.add_argument("--allow-browser", action="store_true",
                        help="also let the AI look at tabs of a browser opened with 'changeview browser' "
                             "or with a debugging port")
    parser.add_argument("--allow-control", action="store_true",
                        help="also let the AI click and type in those tabs")
    parser.add_argument("--browser-port", type=int, default=9222, help="that browser's debugging port")


def model_from(args):
    from .models import connect
    name = args.model or ("claude-opus-5-6" if args.provider == "claude" else None)
    if not name:
        raise ValueError("Add --model with the model name.")
    return connect(args.provider, name, args.base_url)


def build_config(args) -> Config:
    config = Config.load(args.config) if args.config else Config()
    for item in args.set or []:
        config.set(item)
    return config


def compact_one(source: str, out: str) -> int:
    from .compact import compact
    from .frames import read_image, write_image
    from .tokens import image_tokens
    image = read_image(Path(source))
    height, width = image.shape[:2]
    small = min(width, Config().small_width)
    print(f"Original size: {image_tokens(width, height):,} tokens")
    print(f"Small picture: {image_tokens(small, round(height * small / width)):,} tokens")
    packed = compact(image, small)
    if packed is None:
        print("Taking the empty space out would not save enough here, or would lose something. "
              "The small picture is the better choice.")
        return 0
    write_image(Path(out), packed.image)
    print(f"Empty space removed: {packed.tokens:,} tokens, {packed.pieces} pieces, saved as {out}")
    print("\nThe notes that go with it:\n" + packed.notes)
    return 0


def mcp_config(folders: list[str] | None, allow_screen: bool, allow_browser: bool = False,
               browser_port: int = 9222, allow_control: bool = False, web: bool = False,
               desktop: bool = False, video: bool = False, check: bool = False) -> str:
    """Settings text with this computer's real paths filled in."""
    if web:                # under its own name, so that both can be connected
        args = ["-P", "-m", "changeview", "mcp", "--web"] + (["--check"] if check else []) + (["--browser-port", str(browser_port)] if browser_port != 9222 else [])
        return json.dumps({"mcpServers": {"changeview-web": {"command": sys.executable, "args": args}}}, indent=2)
    # -P: Python would otherwise run files such as cv2.py from the folder the AI app happens to start it in
    args = ["-P", "-m", "changeview", "mcp"]
    for folder in folders or []:
        args += ["--folder", str(Path(folder).expanduser().resolve())]
    if video:
        args += ["--video"] + (["--browser-port", str(browser_port)] if browser_port != 9222 else [])
        return json.dumps({"mcpServers": {"changeview-video": {"command": sys.executable, "args": args}}}, indent=2)
    if desktop:
        return json.dumps({"mcpServers": {"changeview-desktop": {"command": sys.executable, "args": args + ["--desktop"]}}}, indent=2)
    if allow_screen:
        args.append("--allow-screen")
    if allow_browser or allow_control:
        args += ["--allow-browser"] + ["--allow-control"] * allow_control
        if browser_port != 9222:
            args += ["--browser-port", str(browser_port)]
    return json.dumps({"mcpServers": {"changeview": {"command": sys.executable, "args": args}}}, indent=2)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="changeview", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("process", help="turn a video or folder of screenshots into a session")
    p.add_argument("source")
    p.add_argument("--out", required=True, help="new folder for the session")
    p.add_argument("--transcript", help="optional .srt or .vtt subtitles")
    p.add_argument("--config", help="settings file (.json)")
    p.add_argument("--set", action="append", metavar="NAME=VALUE",
                   help="change one setting, such as use_patterns=on (repeatable)")

    p = commands.add_parser("ask", help="ask an AI model about a session")
    p.add_argument("session")
    p.add_argument("question")
    p.add_argument("--show-steps", action="store_true", help="show when the AI zoomed or searched")
    add_model_options(p)

    p = commands.add_parser("summarize", help="have the AI condense older parts into a summary")
    p.add_argument("session")
    add_model_options(p)

    p = commands.add_parser("record", help="record this computer's screen")
    p.add_argument("out")
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--monitor", type=int, default=1)

    p = commands.add_parser("report", help="rebuild the web page for a session")
    p.add_argument("session")

    p = commands.add_parser("settings", help="save the default settings to a file")
    p.add_argument("out")

    p = commands.add_parser("compact", help="take the empty space out of one screenshot")
    p.add_argument("screenshot")
    p.add_argument("--out", required=True, help="where to save the packed picture (.png)")

    p = commands.add_parser("mcp", help="run as an MCP server, so AI apps can use ChangeView directly")
    p.add_argument("--folder", action="append", metavar="FOLDER",
                   help="a folder the AI may open files from (repeatable). "
                        "Default: Desktop, Documents, Downloads, Pictures and Videos")
    p.add_argument("--allow-screen", action="store_true",
                   help="also let the AI look at your live screen when it asks")
    add_desktop_option(p)
    add_video_option(p)
    add_browser_options(p)
    p.add_argument("--sessions", help="where processed recordings are kept (default: ~/.changeview)")
    p.add_argument("--set", action="append", metavar="NAME=VALUE", help="change one setting (repeatable)")

    p = commands.add_parser("mcp-config", help="print the settings that connect an AI app to ChangeView")
    p.add_argument("--folder", action="append", metavar="FOLDER")
    p.add_argument("--allow-screen", action="store_true")
    add_desktop_option(p)
    add_video_option(p)
    add_browser_options(p)

    p = commands.add_parser("browser", help="open a separate browser window that the AI can look at")
    p.add_argument("address", nargs="?", default="", help="web page to open, starting with https://")
    p.add_argument("--port", type=int, default=9222)

    # These two read their own options, and must run even when a package is missing
    commands.add_parser("setup", help="check this computer and add ChangeView to your AI apps")
    commands.add_parser("check", help="test that ChangeView works, without using any AI")
    words = sys.argv[1:] if argv is None else argv
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):     # older Windows text formats lack many characters
            stream.reconfigure(errors="replace")
    if words[:1] == ["setup"]:
        from .easy_setup import main as setup
        return setup(words[1:])
    if words == ["check"]:
        from .selfcheck import run
        return run()

    from .experiment.run import add_commands, run_command
    add_commands(commands, add_model_options)

    args = parser.parse_args(argv)
    try:
        if args.command == "process":
            from .pipeline import process
            from .report import write_report
            session = process(args.source, args.out, build_config(args), args.transcript)
            for warning in session.warnings:
                print("Note:", warning)
            for name, tokens in session.token_comparison().items():
                print(f"{name:<30}{tokens:>12,} tokens")
            print("Open this page to see what the AI gets:", write_report(args.out))
        elif args.command == "ask":
            from .ask import Assistant
            assistant = Assistant(args.session, model_from(args))
            reply = assistant.ask(args.question)
            assistant.close()
            if args.show_steps:
                for call in reply.tool_calls:
                    print(f"  [{call['name']}] {call['input']}")
            print(reply.text)
            print(f"\n({reply.input_tokens:,} tokens in, {reply.output_tokens:,} out)")
        elif args.command == "summarize":
            from .ask import Assistant
            assistant = Assistant(args.session, model_from(args))
            while assistant.update_summary():
                pass
            print(assistant.memory.summary or "Nothing is old enough to need a summary yet.")
            assistant.close()
        elif args.command == "record":
            from .frames import record_screen
            print("Recording. Press Ctrl+C to stop early.")
            record_screen(Path(args.out), args.seconds, monitor=args.monitor)
            print("Saved", args.out)
        elif args.command == "report":
            from .report import write_report
            print(write_report(args.session))
        elif args.command == "compact":
            return compact_one(args.screenshot, args.out)
        elif args.command in ("mcp", "mcp-config") and args.video and (args.web or args.desktop or args.allow_browser
                                                                       or args.allow_control or args.allow_screen):
            raise ValueError("--video is a mode of its own. Connect ChangeView a second time without --video for the "
                             "other tools.")
        elif args.command in ("mcp", "mcp-config") and args.desktop and (args.web or args.allow_browser or args.allow_control):
            raise ValueError("--desktop is a mode of its own, without the browser. Connect ChangeView a second time without "
                             "--desktop for that.")
        elif args.command in ("mcp", "mcp-config") and args.check and not args.web:
            raise ValueError("--check is a part of the web mode: use --web --check.")
        elif args.command in ("mcp", "mcp-config") and args.web and (args.folder or args.allow_screen):
            raise ValueError("--web is a mode of its own, without files or the live screen. Connect ChangeView a second "
                             "time without --web for those.")
        elif args.command == "mcp":
            from .mcp_server import serve
            config = Config()
            for item in args.set or []:
                config.set(item)
            if args.web:
                from .web import serve_web
                serve_web(args.browser_port, config, args.check)
                return 0
            if args.video:
                from .video import serve_video
                serve_video(args.folder, args.sessions, config, args.browser_port)
                return 0
            if args.desktop:
                from .desktop import serve_desktop
                serve_desktop(args.folder, config)
                return 0
            serve(args.folder, args.allow_screen, args.sessions, config, args.allow_browser, args.browser_port,
                  args.allow_control)
        elif args.command == "mcp-config":
            print(mcp_config(args.folder, args.allow_screen, args.allow_browser, args.browser_port, args.allow_control,
                             args.web, args.desktop, args.video, args.check))
        elif args.command == "browser":
            from .browser import open_browser
            open_browser(args.address, args.port)
            print("The browser is ready, with a profile of its own. An AI app connected with --allow-browser "
                  "can now see every\nweb page you open in this window. Other programs on this computer could "
                  "control it too, so do not use it for banking\nor other private accounts, and close it when "
                  "you are done.")
        elif args.command == "settings":
            Config().save(args.out)
            print("Saved", args.out)
        else:
            run_command(args, model_from)
    except (ValueError, RuntimeError, OSError) as problem:
        print(f"Error: {problem}", file=sys.stderr)
        return 1
    except Exception as problem:
        # Bad keys, no connection, usage limits: say what happened without a page of code
        if type(problem).__module__.split(".")[0] not in ("anthropic", "openai", "cv2"):
            raise
        print(f"Error: {problem}", file=sys.stderr)
        return 1
    return 0
