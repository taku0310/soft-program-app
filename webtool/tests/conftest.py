# SPDX-License-Identifier: Apache-2.0
import json
import os
import sys
from pathlib import Path

import pytest


def pytest_runtest_setup(item):
    # A skip would look like a pass where the build was forgotten.
    if item.get_closest_marker("plc") and not os.environ.get("SOFTPLC_BUILD_DIR"):
        pytest.fail("set SOFTPLC_BUILD_DIR to the folder of a built softplc", pytrace=False)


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
