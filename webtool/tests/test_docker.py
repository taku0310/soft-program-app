# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
import os
from pathlib import Path

import pytest

from softplc_tool import docker
from softplc_tool.docker import Compose, DockerError, close_process

pytestmark = pytest.mark.asyncio


def alive(pid: int) -> bool:
    """A zombie counts as ended: its parent may not have reaped it yet."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except FileNotFoundError:
        return not Path("/proc").is_dir()  # macOS has no /proc, and init reaps at once
    return stat.rsplit(") ", 1)[1][0] != "Z"


@pytest.mark.parametrize("state", ["running", "exited", "restarting", None])
async def test_container_state(fake_docker, tmp_path, state):
    fake_docker.set(container=state)
    assert await Compose(tmp_path, "plc").container_state() == state


async def test_container_state_reads_an_array(fake_docker, tmp_path):
    # Older Compose prints one array instead of a line for each container.
    program = fake_docker.folder / "docker"
    program.write_text('#!/bin/sh\necho \'[{"State":"running"}]\'\n')
    assert await Compose(tmp_path, "plc").container_state() == "running"


def answer_ps(fake_docker, *containers: tuple[str, str, str]) -> None:
    """`ps` lists these (name, state, oneoff), with labels as Compose 5.8.1 writes them."""
    lines = [
        json.dumps({"Name": name, "State": state, "Labels": "com.docker.compose.project=proj,"
                    f"com.docker.compose.oneoff={oneoff},com.docker.compose.service=plc"})
        for name, state, oneoff in containers
    ]
    (fake_docker.folder / "ps.jsonl").write_text("".join(line + "\n" for line in lines))
    (fake_docker.folder / "docker").write_text('#!/bin/sh\ncat "$(dirname "$0")/ps.jsonl"\n')


@pytest.mark.parametrize(("containers", "state"), [
    ([("proj-plc-run-1", "exited", "True"), ("proj-plc-1", "running", "False")], "running"),
    ([("proj-plc-run-1", "running", "True"), ("proj-plc-1", "exited", "False")], "exited"),
    ([("proj-plc-run-1", "running", "True")], None),
    ([("proj-plc-1", "exited", "False"), ("proj-plc-2", "running", "False")], "running"),
    ([("proj-plc-1", "exited", "False"), ("proj-plc-2", "restarting", "False")], "restarting"),
    ([("proj-plc-1", "restarting", "False"), ("proj-plc-2", "running", "False")], "running"),
])
async def test_container_state_picks_the_service_container(fake_docker, tmp_path, containers, state):
    answer_ps(fake_docker, *containers)
    assert await Compose(tmp_path, "plc").container_state() == state


async def test_container_state_failure_is_dockers_text(fake_docker, tmp_path):
    fake_docker.set(daemon="down")
    with pytest.raises(DockerError) as error:
        await Compose(tmp_path, "plc").container_state()
    assert str(error.value) == (
        "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?"
    )


async def test_ps_that_times_out_is_killed(fake_docker, tmp_path, monkeypatch):
    fake_docker.set(ps="hang")
    monkeypatch.setattr(docker, "PS_SECONDS", 1.0)
    with pytest.raises(DockerError) as error:
        await Compose(tmp_path, "plc").container_state()
    assert str(error.value) == "docker compose ps が 1 秒以内に応答しません"
    [call] = fake_docker.calls("ps")
    # Reaped, not only killed.
    with pytest.raises(ProcessLookupError):
        os.kill(call["pid"], 0)


async def test_close_kills_what_ignores_stdin(fake_docker, tmp_path):
    fake_docker.set(watch="hang")
    process = await Compose(tmp_path, "plc").open_watch()
    async with asyncio.timeout(5):
        while not any("child" in record for record in fake_docker.records()):
            await asyncio.sleep(0.02)
    child = next(record["child"] for record in fake_docker.records() if "child" in record)
    async with asyncio.timeout(5):
        await close_process(process)
        while alive(child):
            await asyncio.sleep(0.02)
    assert process.returncode == -9


async def test_ps_timeout_kills_a_child_that_outlived_docker(fake_docker, tmp_path, monkeypatch):
    fake_docker.set(ps="orphan")
    monkeypatch.setattr(docker, "PS_SECONDS", 1.0)
    with pytest.raises(DockerError):
        await Compose(tmp_path, "plc").container_state()
    [child] = [record["child"] for record in fake_docker.records() if "child" in record]
    async with asyncio.timeout(5):
        while alive(child):
            await asyncio.sleep(0.02)
