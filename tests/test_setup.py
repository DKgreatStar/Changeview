"""`changeview setup` and `changeview check`, always in made-up home folders."""

import json
import os
from pathlib import Path

import pytest

from changeview import easy_setup, selfcheck
from changeview.cli import main

PYTHON = "/made/up/python"
SECRET = "sk-very-secret-123"
EVERYTHING = {"tesseract": True, "ffmpeg": True, "browser": True}
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def home(tmp_path):
    return tmp_path / "home"


def env_for(home):
    """Every variable that says where settings are, so that the real ones are never looked at."""
    return {"APPDATA": str(home / "Roaming"), "LOCALAPPDATA": str(home / "Local")}


def setup(home, said=None, answers=(), system="win32", **options):
    left = list(answers)

    def ask(question):
        if said is not None:
            said.append(question)
        if not left:
            raise EOFError
        return left.pop(0)

    options.setdefault("programs", EVERYTHING)
    return easy_setup.run(system=system, home=home, env=env_for(home), python=PYTHON, ask=ask,
                          say=(said.append if said is not None else lambda text: None),
                          installed=lambda python: True, **options)


def desktop_file(home, system="win32"):
    return easy_setup.places(system, home, env_for(home))[0].files[-1]


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def backups(path):
    return sorted(path.parent.glob(path.name + ".backup-*"))


OTHERS = {"theme": "dark", "mcpServers": {"mail": {"command": "mail", "env": {"KEY": SECRET}}}}


@pytest.mark.parametrize("system, parts", [
    ("win32", ("Roaming", "Claude", "claude_desktop_config.json")),
    ("darwin", ("Library", "Application Support", "Claude", "claude_desktop_config.json")),
    ("linux", (".config", "Claude", "claude_desktop_config.json"))])
def test_each_systems_paths(home, system, parts):
    desktop, code, cursor = easy_setup.places(system, home, env_for(home))
    assert desktop.files == [home.joinpath(*parts)]
    assert code.files == [home / ".claude.json"]
    assert cursor.files == [home / ".cursor" / "mcp.json"]
    assert not (desktop.found or code.found or cursor.found)


def test_moved_config_folders_are_followed(home):
    _, code, _ = easy_setup.places("linux", home, {"CLAUDE_CONFIG_DIR": str(home / "other")})
    desktop = easy_setup.places("linux", home, {"XDG_CONFIG_HOME": str(home / "xdg")})[0]
    assert code.files == [home / "other" / ".claude.json"]
    assert desktop.files == [home / "xdg" / "Claude" / "claude_desktop_config.json"]


def test_store_install_on_windows_gets_both_files_and_keeps_the_others(home):
    packaged = home / "Local" / "Packages" / "Claude_abc"
    packaged.mkdir(parents=True)
    usual = write(home / "Roaming" / "Claude" / "claude_desktop_config.json", OTHERS)
    assert setup(home, yes=True) == 0
    own = packaged / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json"
    for path in (own, usual):
        servers = json.loads(path.read_text())["mcpServers"]
        assert set(servers) == {"mail", "changeview"}
    assert backups(usual) and not backups(own)


def test_store_install_without_any_file_yet(home):
    (home / "Local" / "Packages" / "Claude_abc").mkdir(parents=True)
    desktop = easy_setup.places("win32", home, env_for(home))[0]
    assert desktop.found and len(desktop.files) == 1 and "Packages" in str(desktop.files[0])


def test_new_file_for_a_named_app(home):
    assert setup(home, app="cursor", yes=True) == 0
    path = home / ".cursor" / "mcp.json"
    assert json.loads(path.read_text()) == {"mcpServers": {"changeview": {
        "type": "stdio", "command": PYTHON, "args": ["-P", "-m", "changeview", "mcp"]}}}
    assert not backups(path)


def test_no_app_found_writes_nothing(home):
    said = []
    assert setup(home, said, yes=True) == 1
    assert not home.exists() and "No supported AI app" in "\n".join(said)


def test_existing_settings_are_kept_backed_up_and_never_shown(home):
    path = write(desktop_file(home), OTHERS)
    before = path.read_bytes()
    said = []
    assert setup(home, said, answers=["3", "y", "y"]) == 0
    data = json.loads(path.read_text())
    assert data["theme"] == "dark" and data["mcpServers"]["mail"] == OTHERS["mcpServers"]["mail"]
    assert set(data["mcpServers"]) == {"mail", "changeview", "changeview-web", "changeview-video"}
    kept, = backups(path)
    assert kept.read_bytes() == before
    text = "\n".join(said)
    assert SECRET not in text and "mail" not in text.lower().replace("email", "")
    assert not list(path.parent.glob(".changeview-*"))


def test_second_run_changes_nothing(home):
    path = write(desktop_file(home), OTHERS)
    setup(home, yes=True)
    first = path.read_bytes()
    said = []
    assert setup(home, said, yes=True) == 0
    assert path.read_bytes() == first and len(backups(path)) == 1
    assert "Already set up" in "\n".join(said)


def test_extras_on_an_older_entry_stay(home):
    path = write(desktop_file(home), {"mcpServers": {"changeview": {"command": "old", "env": {"A": "1"}}}})
    setup(home, yes=True)
    entry = json.loads(path.read_text())["mcpServers"]["changeview"]
    assert entry["command"] == PYTHON and entry["env"] == {"A": "1"}


@pytest.mark.parametrize("bad", [
    '{"mcpServers": {"mail": {"env": {"KEY": "%s"}},}}' % SECRET,     # a comma too many
    '["%s"]' % SECRET, '{"mcpServers": ["%s"]}' % SECRET,
    '{"a": "%s", "a": 2}' % SECRET, b"\xff\xfe\x00{"])
def test_broken_files_are_left_alone(home, bad):
    path = desktop_file(home)
    path.parent.mkdir(parents=True)
    path.write_bytes(bad if isinstance(bad, bytes) else bad.encode())
    before = path.read_bytes()
    for remove in (False, True):
        said = []
        assert setup(home, said, yes=True, remove=remove) == 1
        assert path.read_bytes() == before and not backups(path)
        assert "Left alone" in "\n".join(said) and SECRET not in "\n".join(said)


def test_empty_file_and_notepad_marker(home):
    path = write(desktop_file(home), "")
    assert setup(home, yes=True) == 0
    path.write_bytes(b"\xef\xbb\xbf" + b'{"theme": "dark"}')
    assert setup(home, yes=True) == 0
    assert json.loads(path.read_text("utf-8"))["theme"] == "dark"


def test_half_characters_survive(home):
    path = write(desktop_file(home), '{"history": "\\ud800 end"}')
    assert setup(home, yes=True) == 0
    assert json.loads(path.read_text())["history"] == "\ud800 end"


def test_remove_takes_out_only_changeview(home):
    path = write(desktop_file(home), OTHERS)
    setup(home, yes=True, use="both")
    assert setup(home, yes=True, remove=True) == 0
    assert json.loads(path.read_text()) == OTHERS
    said = []
    setup(home, said, yes=True, remove=True)
    assert "not in its settings" in "\n".join(said)


def test_dry_run_writes_nothing(home):
    path = write(desktop_file(home), OTHERS)
    before = path.read_bytes()
    assert setup(home, dry_run=True, yes=True, use="both") == 0
    assert path.read_bytes() == before and not backups(path)


@pytest.mark.parametrize("answers, added", [
    ([], set()),                              # nobody there to answer
    (["", ""], {"changeview"}),               # Enter, Enter
    (["1", ""], set()),                       # web pages, not allowed by Enter
    (["3", "", "y"], {"changeview"}),         # both, web not allowed
    (["1", "y", "y"], {"changeview-web"}),
    (["2", "n"], set()), (["9"], set())])
def test_web_pages_need_a_clear_yes(home, answers, added):
    path = write(desktop_file(home), {})
    said = []
    setup(home, said, answers)
    assert set(json.loads(path.read_text()).get("mcpServers", {})) == added
    if answers[:1] in (["1"], ["3"]):
        assert any("Buy, Send and Delete" in line for line in said)


def test_yes_alone_adds_only_videos_and_no_risky_options(home):
    path = write(desktop_file(home), {})
    setup(home, yes=True)
    text = path.read_text()
    assert "--web" not in text and "--allow" not in text and "--desktop" not in text


def test_missing_programs_are_explained_for_each_system(home):
    for system, word in (("win32", "winget"), ("darwin", "brew"), ("linux", "apt")):
        said = []
        setup(home, said, system=system, dry_run=True, yes=True, app="cursor",
              programs={name: False for name in EVERYTHING})
        text = "\n".join(said)
        assert text.count("To add it: ") == 3 and word in text and "works without it" in text


def test_missing_packages_stop_before_any_change(home, monkeypatch):
    monkeypatch.setattr(easy_setup, "missing_packages", lambda: ["mss"])
    said = []
    assert setup(home, said, yes=True, app="cursor") == 1
    assert not home.exists() and "pip install mss" in "\n".join(said)


def test_command_line_uses_the_home_folder_from_the_environment(home, monkeypatch, capsys):
    for name, value in {"HOME": home, "USERPROFILE": home, **env_for(home)}.items():
        monkeypatch.setenv(name, str(value))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    assert Path.home() == home
    assert main(["setup", "--app", "claude-code", "--dry-run", "--yes"]) in (0, 1)    # 1 when not installed
    assert not (home / ".claude.json").exists() and "Dry run" in capsys.readouterr().out


def test_check_really_starts_and_reads():
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    said = []
    assert selfcheck.run(env=env, apps=[], say=said.append) == 0, said
    assert said[-1].strip() == "Everything works."


def test_check_tries_the_web_server_when_an_app_uses_it(home):
    write(desktop_file(home), {"mcpServers": {"changeview-web": {"command": "python"}}})
    said = []
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    assert selfcheck.run(env=env, apps=easy_setup.places("win32", home, env_for(home)), say=said.append) == 0, said
    assert any("for web pages" in line for line in said)


def test_check_says_what_is_wrong(home):
    said = []
    assert selfcheck.run(python=str(home / "no-python"), apps=[], say=said.append) == 1
    assert "could not be started" in "\n".join(said)


def test_check_notices_an_app_that_points_nowhere(home):
    write(desktop_file(home), {"mcpServers": {"changeview": {"command": str(home / "gone" / "python")}}})
    said = []
    assert not selfcheck.check_apps(easy_setup.places("win32", home, env_for(home)), said.append)
    assert "no longer there" in said[0]


def test_choosing_less_later_takes_the_rest_away(home):
    """Videos only, chosen after web pages, left the web pages allowed (found 31 December 2026)."""
    path = write(desktop_file(home), OTHERS)
    setup(home, yes=True, use="both")
    said = []
    setup(home, said, yes=True, use="videos")
    servers = json.loads(path.read_text())["mcpServers"]
    assert "changeview" in servers and not {"changeview-web", "changeview-video"} & set(servers)
    assert set(OTHERS["mcpServers"]) <= set(servers)
    assert "changeview-web" in "\n".join(said)


def test_an_entry_someone_added_by_hand_stays(home):
    path = write(desktop_file(home), {"mcpServers": {"changeview-desktop": {"command": "python", "args": ["--desktop"]}}})
    setup(home, yes=True, use="videos")
    assert set(json.loads(path.read_text())["mcpServers"]) == {"changeview", "changeview-desktop"}


def test_an_update_without_questions_takes_nothing_away(home):
    path = write(desktop_file(home), OTHERS)
    setup(home, yes=True, use="both")
    setup(home, yes=True)
    assert {"changeview", "changeview-web", "changeview-video"} <= set(json.loads(path.read_text())["mcpServers"])
