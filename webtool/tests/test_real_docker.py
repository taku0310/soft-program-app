# SPDX-License-Identifier: Apache-2.0
"""The tool with the real Docker and the real image, softplc/all-in-one:ci. No page is opened."""

import asyncio
import json
import subprocess
import time
import uuid
from collections.abc import Callable
from pathlib import Path

import aiohttp
import pytest

from conftest import ToolProcess

pytestmark = pytest.mark.docker

COMMAND_SECONDS = 60
# For what has no limit of its own: starting containers takes long on a busy machine.
WAIT_SECONDS = 30
LIMIT_SECONDS = 5

COMPOSE = """\
name: {project}
services:
  softplc:
    image: softplc/all-in-one:ci
    pull_policy: never
    network_mode: none
    restart: unless-stopped
    volumes:
      - ./machines/test-line/softplc.conf:/etc/softplc/softplc.conf:ro
"""
GOOD = "[core]\nrole = none\ntrace = on\n"
BAD = "[core]\nrole = nonsense\ntrace = on\n"


class Project:
    """A compose project that only this test uses."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.config = folder / "machines" / "test-line" / "softplc.conf"

    def compose(self, *arguments: str) -> str:
        done = subprocess.run(["docker", "compose", *arguments], cwd=self.folder, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, timeout=COMMAND_SECONDS)
        assert done.returncode == 0, done.stderr
        return done.stdout

    def configure(self, text: str) -> None:
        # Written in place: a container goes on seeing the old file if a new one takes its name.
        self.config.write_text(text)
        self.config.chmod(0o644)  # the PLC is another user

    def watchers(self) -> int:
        return self.compose("top").count("softplc-watch")


@pytest.fixture
def project(equipment_folder, monkeypatch):
    for name in ("COMPOSE_FILE", "COMPOSE_PROJECT_NAME", "COMPOSE_PROFILES"):
        monkeypatch.delenv(name, raising=False)
    folder = equipment_folder.parents[1]
    (folder / "compose.yml").write_text(COMPOSE.format(project=f"webtool-test-{uuid.uuid4().hex[:12]}"))
    project = Project(folder)
    project.configure(GOOD)
    try:
        project.compose("up", "-d")
        yield project
    finally:
        project.compose("down", "--volumes", "--timeout", "5")


@pytest.fixture
def docker_tool(project, equipment_folder):
    tool = ToolProcess(equipment_folder)
    tool.start()
    yield tool
    tool.stop()


async def _view_with(tool: ToolProcess, wanted: Callable[[dict], bool], seconds: float) -> dict:
    kinds = []
    try:
        async with asyncio.timeout(seconds), aiohttp.ClientSession() as client, \
                client.ws_connect(f"{tool.url}ws", origin=tool.url.rstrip("/")) as ws:
            async for message in ws:
                view = json.loads(message.data)
                kinds.append(view["connection"]["kind"])
                if wanted(view):
                    return view
    except TimeoutError:
        pytest.fail(f"not seen within {seconds:.1f} s, only {list(dict.fromkeys(kinds))}")
    pytest.fail("the tool closed the connection")


def view_with(tool: ToolProcess, wanted: Callable[[dict], bool], seconds: float = WAIT_SECONDS) -> dict:
    """The first view the tool sends to a page that is as wanted."""
    return asyncio.run(_view_with(tool, wanted, seconds))


def of_kind(kind: str) -> Callable[[dict], bool]:
    return lambda view: view["connection"]["kind"] == kind


def is_live(view: dict) -> bool:
    return view["connection"]["kind"] == "live" and view["state"] is not None


def test_live(docker_tool):
    """The demo program in the image changes nothing without inputs, so what moves is the scan."""
    first = view_with(docker_tool, is_live)
    later = view_with(docker_tool, lambda view: is_live(view) and view["state"]["scan"] >= first["state"]["scan"] + 100)
    assert later["boot"] == first["boot"]
    assert later["state"]["mono_us"] > first["state"]["mono_us"]
    assert later["age_ms"] < 1000


def test_stop_and_start(docker_tool, project):
    before = view_with(docker_tool, is_live)
    project.compose("stop")
    stopped = view_with(docker_tool, of_kind("stopped"))
    assert stopped["connection"]["message"] == "PLCは停止しています"
    assert stopped["connection"]["command"] == "docker compose up -d"
    end = time.monotonic() + LIMIT_SECONDS
    project.compose("start")
    view_with(docker_tool, lambda view: is_live(view) and view["boot"] != before["boot"],
              end - time.monotonic())


def test_killed_tool_leaves_nothing(docker_tool, project):
    view_with(docker_tool, is_live)
    assert project.watchers() == 1
    docker_tool.kill()
    end = time.monotonic() + LIMIT_SECONDS
    while left := project.watchers():
        assert time.monotonic() < end, f"{left} softplc-watch left in the container"
        time.sleep(0.1)


def test_crash_loop(docker_tool, project):
    view_with(docker_tool, is_live)
    project.configure(BAD)
    project.compose("restart")
    looping = view_with(docker_tool, of_kind("crash_loop"))
    assert looping["connection"]["message"] == "PLCが起動できず、再起動を繰り返しています"
    assert looping["connection"]["command"] == "docker compose logs --tail 20 softplc"
