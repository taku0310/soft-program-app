# SPDX-License-Identifier: Apache-2.0
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from scenarios import Plc


def pytest_runtest_setup(item):
    # A skip would look like a pass where the build was forgotten.
    if item.get_closest_marker("plc") and not os.environ.get("SOFTPLC_BUILD_DIR"):
        pytest.fail("set SOFTPLC_BUILD_DIR to the folder of a built softplc", pytrace=False)


MEASURED = pytest.StashKey[list[str]]()


@pytest.fixture
def measured(request) -> list[str]:
    """Lines for the end of the test run, which are shown also when all is well."""
    return request.config.stash.setdefault(MEASURED, [])


def pytest_terminal_summary(terminalreporter, config):
    if lines := config.stash.get(MEASURED, []):
        terminalreporter.section("measured")
        for line in lines:
            terminalreporter.write_line(line)


@pytest.fixture(autouse=True)
def tool_home(tmp_path, monkeypatch) -> Path:
    """Where the tool saves stops, also when it is started as a process: never in the real home folder."""
    home = tmp_path / "tool-home"
    monkeypatch.setenv("SOFTPLC_TOOL_HOME", str(home))
    return home


class FakeDocker:
    """The folder of the fake `docker` command and what the test tells it to do."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.scenario = {"container": "running", "watch": "lines", "daemon": "up"}
        self.set()
        self.lines()

    def set(self, **changes) -> None:
        self.scenario.update(changes)
        # Replaced in one step, so that a call never reads half a file.
        draft = self.folder / "scenario.tmp"
        draft.write_text(json.dumps(self.scenario))
        draft.replace(self.folder / "scenario.json")

    def lines(self, *lines: str | dict) -> None:
        texts = [line if isinstance(line, str) else json.dumps(line) for line in lines]
        (self.folder / "lines.jsonl").write_text("".join(text + "\n" for text in texts))

    def records(self) -> list[dict]:
        path = self.folder / "calls.jsonl"
        if not path.exists():
            return []
        # The last piece is empty, or a line still being written.
        return [json.loads(line) for line in path.read_text().split("\n")[:-1]]

    def calls(self, command: str) -> list[dict]:
        return [record for record in self.records() if record.get("args", ["", ""])[1] == command]


@pytest.fixture
def fake_docker(tmp_path, monkeypatch) -> FakeDocker:
    folder = tmp_path / "fake-docker"
    folder.mkdir()
    program = folder / "docker"
    source = (Path(__file__).parent / "fake_docker.py").read_text()
    program.write_text(f"#!{sys.executable}\n{source}")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    return FakeDocker(folder)


class ToolProcess:
    """The tool as a process of its own."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}/"
        self._process: subprocess.Popen | None = None

    def start(self) -> None:
        self._process = subprocess.Popen(
            [sys.executable, "-m", "softplc_tool", "--port", str(self.port), str(self.folder)],
            stdout=subprocess.PIPE, text=True,
        )
        assert self._process.stdout.readline() == f"http://127.0.0.1:{self.port}/\n"

    def freeze(self) -> None:
        """It hangs with its connections open."""
        self._process.send_signal(signal.SIGSTOP)

    def thaw(self) -> None:
        self._process.send_signal(signal.SIGCONT)

    def kill(self) -> None:
        """It gets no chance to end anything it started."""
        self._process.kill()
        self._process.communicate(timeout=10)
        self._process = None

    def stop(self) -> None:
        if self._process:
            self.thaw()  # frozen, it could not end
            self._process.terminate()
            self._process.communicate(timeout=10)
            self._process = None


class Tool(ToolProcess):
    """With the fake `docker`, and a fake PLC behind it unless the test sets up another."""

    def __init__(self, folder: Path, docker: FakeDocker) -> None:
        super().__init__(folder)
        self.docker = docker
        self.plc = Plc(docker.folder / "lines.jsonl")


@pytest.fixture
def equipment_folder(tmp_path) -> Path:
    """Its compose_dir is tmp_path / "repo"."""
    folder = tmp_path / "repo" / "machines" / "test-line"
    shutil.copytree(Path(__file__).parent / "data" / "equipment", folder)
    return folder


@pytest.fixture
def tool(equipment_folder, fake_docker):
    """Not started yet: the test first says what the PLC does."""
    tool = Tool(equipment_folder, fake_docker)
    yield tool
    tool.plc.pause()
    tool.stop()


@pytest.fixture(scope="module")
def chromium():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("SOFTPLC_TOOL_CHROMIUM"))
        yield browser
        browser.close()


@pytest.fixture
def page(chromium):
    """An empty page. What the page's own code does wrong fails the test."""
    context = chromium.new_context(viewport={"width": 1440, "height": 900}, locale="ja-JP", timezone_id="Asia/Tokyo")
    page = context.new_page()
    page.set_default_timeout(5000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if "Content Security Policy" in message.text else None)
    yield page
    context.close()
    assert errors == []
