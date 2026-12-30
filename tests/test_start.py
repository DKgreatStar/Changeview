"""Every mode, started as an AI app starts it: as a program of its own. The other tests build the servers inside the test."""

import asyncio
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")
from mcp import Client, StdioServerParameters
from mcp.client.stdio import stdio_client

HOME = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("words, expected", [
    ([], "look_closer"),
    (["--web"], "act_in_tab"),
    (["--web", "--check"], "try_controls"),
    (["--video"], "look_closer"),
    pytest.param(["--desktop"], "read_app", marks=pytest.mark.skipif(sys.platform != "win32", reason="reads apps on Windows")),
])
def test_it_starts_and_lists_its_tools(words, expected, tmp_path):
    env = dict(os.environ) | {"PYTHONPATH": os.pathsep.join([str(HOME), os.environ.get("PYTHONPATH", "")])}

    async def go():
        params = StdioServerParameters(command=sys.executable, args=["-m", "changeview", "mcp", *words], env=env, cwd=str(tmp_path))
        async with Client(stdio_client(params)) as client:
            return {t.name for t in (await client.list_tools()).tools}
    assert expected in asyncio.run(go())
