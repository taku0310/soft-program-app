# SPDX-License-Identifier: Apache-2.0
import asyncio
import contextlib
import json
import logging
import os
import signal

import pytest

from softplc_tool import docker, watcher
from softplc_tool.docker import Compose, DockerError
from softplc_tool.watcher import Connection, Watcher, explain_exit

pytestmark = pytest.mark.asyncio

HELLO = {"v": 1, "type": "hello", "instance": "probe"}
STATE = {"v": 1, "type": "state", "scan": 19}
WAITING = {"v": 1, "type": "waiting", "reason": "not_found"}
STALLED = {"v": 1, "type": "stalled", "reason": "no_scan"}
BUILD = "docker compose up -d --build"


class Running:
    """A Watcher at work, and everything it has told."""

    def __init__(self, directory) -> None:
        self.lines: list[dict] = []
        self.connections: list[Connection] = []
        self.watcher = Watcher(Compose(directory, "plc"), self.lines.append, self.connections.append)
        self.task = asyncio.create_task(self.watcher.run())

    @property
    def kind(self) -> str | None:
        return self.connections[-1].kind if self.connections else None

    async def until(self, condition, seconds: float = 8.0) -> None:
        async with asyncio.timeout(seconds):
            while not condition():
                assert not self.task.done(), self.task
                await asyncio.sleep(0.02)

    async def stop(self) -> None:
        self.task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            async with asyncio.timeout(10):
                await self.task


@contextlib.asynccontextmanager
async def running(directory):
    run = Running(directory)
    try:
        yield run
    finally:
        await run.stop()


@pytest.fixture
def spawned(monkeypatch) -> list:
    """Every process the code under test starts."""
    processes = []
    original = asyncio.create_subprocess_exec

    async def recording(*args, **kwargs):
        process = await original(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", recording)
    return processes


async def test_exact_commands(fake_docker, tmp_path, monkeypatch):
    monkeypatch.setenv("COMPOSE_FILE", "compose.yml:compose.mac.yml")
    fake_docker.lines(STATE, "#exit 137")
    async with running(tmp_path) as run:
        await run.until(lambda: fake_docker.calls("ps"))
    [watch, *_] = fake_docker.calls("exec")
    [ps, *_] = fake_docker.calls("ps")
    assert watch["args"] == ["compose", "exec", "-T", "plc", "softplc-watch", "--until-stdin-closes"]
    assert ps["args"] == ["compose", "ps", "-a", "--format", "json", "plc"]
    for call in (watch, ps):
        assert call["cwd"] == str(tmp_path)
        assert call["compose_file"] == "compose.yml:compose.mac.yml"


ROWS = {
    "hello": ({}, [HELLO], "live", "", None),
    "events": ({}, [{"v": 1, "type": "events", "lost": 0, "items": []}], "live", "", None),
    "stop": ({}, [{"v": 1, "type": "stop", "serial": 1}], "live", "", None),
    "state": ({}, [STATE], "live", "", None),
    "stalled": ({}, [HELLO, STALLED], "stalled", "PLCのスキャンが止まっています", None),
    "waiting": (
        {}, [WAITING], "no_trace",
        "PLCの記録が見つかりません。起動の途中か、設定に trace = on がありません", None,
    ),
    "no_watch": (
        {"watch": "missing"}, [], "no_watch",
        "PLCの版が古く、記録を読む道具が入っていません。イメージを作り直してください", BUILD,
    ),
    "incompatible": (
        {}, [{"v": 1, "type": "error", "reason": "incompatible"}, "#exit 5"], "incompatible",
        "ツールとPLCの版が合いません。イメージを作り直してください", BUILD,
    ),
    "unreadable": (
        {}, [{"v": 1, "type": "error", "reason": "io"}, "#exit 1"], "unreadable", "PLCの記録を読めません", None,
    ),
    "crash_loop": (
        {"container": "restarting"}, [], "crash_loop",
        "PLCが起動できず、再起動を繰り返しています", "docker compose logs --tail 20 plc",
    ),
    "no_container": ({"container": None}, [], "stopped", "PLCは停止しています", "docker compose up -d"),
    "exited": ({"container": "exited"}, [], "stopped", "PLCは停止しています", "docker compose up -d"),
    "killed": ({}, ["#exit 137"], "connecting", "PLCにつなぎ直しています", None),
    "exit_0": ({}, ["#exit 0"], "connecting", "PLCにつなぎ直しています", None),
    "daemon_down": ({"daemon": "down"}, [], "docker_error", "Dockerを使えません", None),
}


@pytest.mark.parametrize("row", [*ROWS, "no_docker"])
async def test_connection_kinds(fake_docker, tmp_path, monkeypatch, row):
    if row == "no_docker":
        monkeypatch.setenv("PATH", str(tmp_path))
        expected = ("docker_error", "docker コマンドが見つかりません", None)
    else:
        scenario, lines, *expected = ROWS[row]
        fake_docker.set(**scenario)
        fake_docker.lines(*lines)
    kind, message, command = expected

    def found():
        return [c for c in run.connections if c.kind == kind]

    async with running(tmp_path) as run:
        await run.until(found)
    assert (found()[0].message, found()[0].command) == (message, command)


@pytest.mark.parametrize(("scenario", "lines", "kind", "detail"), [
    ({}, [{"v": 1, "type": "error", "reason": "io"}, "#stderr permission denied", "#exit 1"],
     "unreadable", "permission denied"),
    ({}, ["#stderr something odd", "#exit 0"], "connecting", "something odd"),
    ({"daemon": "down"}, [], "docker_error",
     "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?"),
])
async def test_detail_is_standard_error(fake_docker, tmp_path, scenario, lines, kind, detail):
    fake_docker.set(**scenario)
    fake_docker.lines(*lines)
    async with running(tmp_path) as run:
        await run.until(lambda: run.kind == kind)
    assert run.connections[-1].detail == detail


async def test_missing_folder_is_not_a_missing_docker(fake_docker, tmp_path):
    async with running(tmp_path / "gone") as run:
        await run.until(lambda: run.kind == "docker_error")
    assert run.connections[-1].message == "Dockerを使えません"
    assert "gone" in run.connections[-1].detail


@pytest.mark.parametrize(("code", "stderr", "reason", "container", "kind"), [
    (127, "", None, "exited", "connecting"),
    (5, "", None, "running", "connecting"),
    (1, "", None, "running", "connecting"),
    (1, 'service "plc" is not running', None, "running", "connecting"),
    (137, "", None, "exited", "connecting"),
    (1, "is restarting", None, "running", "connecting"),
    (137, "", None, "running", "connecting"),
])
async def test_exits_the_table_does_not_name(code, stderr, reason, container, kind):
    assert explain_exit(code, stderr, reason, container).kind == kind


async def test_long_line(fake_docker, tmp_path):
    empty = len(json.dumps(HELLO | {"pad": ""}))
    hello = HELLO | {"pad": "a" * (100_000 - empty)}
    assert len(json.dumps(hello)) == 100_000
    fake_docker.lines(hello)
    async with running(tmp_path) as run:
        await run.until(lambda: run.lines)
    assert run.lines == [hello]


async def test_broken_line_is_skipped(fake_docker, tmp_path, caplog):
    fake_docker.lines('{"v":1,', "[1]", '{"v":1,', STATE)
    with caplog.at_level(logging.WARNING, logger="softplc_tool.watcher"):
        async with running(tmp_path) as run:
            await run.until(lambda: run.lines)
    assert run.lines == [STATE]
    assert len([r for r in caplog.records if r.name == "softplc_tool.watcher"]) == 1


async def test_unknown_type_keeps_the_kind(fake_docker, tmp_path):
    unknown = {"v": 1, "type": "weather"}
    fake_docker.lines(STALLED, unknown, "#sleep 0.2", STATE, unknown, STATE)
    async with running(tmp_path) as run:
        await run.until(lambda: len(run.lines) == 5)
    assert run.lines == [STALLED, unknown, STATE, unknown, STATE]
    assert [c.kind for c in run.connections] == ["stalled", "live"]


async def test_connection_is_told_only_when_it_changes(fake_docker, tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "RETRY_SECONDS", 0.05)
    fake_docker.set(container=None)
    async with running(tmp_path) as run:
        await run.until(lambda: len(fake_docker.calls("exec")) >= 3)
    assert [c.kind for c in run.connections] == ["stopped"]


async def test_full_standard_error_does_not_block(fake_docker, tmp_path):
    fake_docker.lines("#flood 20000000", STATE, "#stderr the end", "#exit 0")
    async with running(tmp_path) as run:
        await run.until(lambda: run.connections and run.connections[-1].detail)
    assert run.lines[0] == STATE
    detail = run.connections[-1].detail
    assert detail.endswith("the end")
    assert len(detail) <= 8192


@pytest.mark.parametrize("last", [STATE, HELLO, {"v": 1, "type": "events", "lost": 0, "items": []}])
async def test_silent_watch_is_restarted(fake_docker, tmp_path, last):
    fake_docker.lines(last)
    async with running(tmp_path) as run:
        await run.until(lambda: run.lines)
        await run.until(lambda: len(fake_docker.calls("exec")) >= 2, seconds=7)


async def test_watch_that_says_nothing_is_restarted(fake_docker, tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "FIRST_LINE_SECONDS", 0.5)
    fake_docker.set(watch="hang")
    async with running(tmp_path) as run:
        await run.until(lambda: len(fake_docker.calls("exec")) >= 2)
        assert run.connections[0].kind == "connecting"


@pytest.mark.parametrize(("line", "kind"), [(WAITING, "no_trace"), (STALLED, "stalled")])
async def test_waiting_is_not_restarted(fake_docker, tmp_path, line, kind):
    fake_docker.lines(line)
    async with running(tmp_path) as run:
        await run.until(lambda: run.lines)
        await asyncio.sleep(7)
        assert len(fake_docker.calls("exec")) == 1
        assert run.kind == kind


@pytest.mark.parametrize(("lines", "kinds"), [
    ([WAITING], ["no_trace"]), ([STALLED], ["stalled"]), ([HELLO, STALLED], ["live", "stalled"]),
], ids=["waiting", "stalled", "hello_stalled"])
async def test_long_silence_is_tried_again(fake_docker, tmp_path, monkeypatch, lines, kinds):
    """The connection can be dead without an end. What is shown stays, as the new exec says the same."""
    monkeypatch.setattr(watcher, "QUIET_SECONDS", 0.6, raising=False)
    monkeypatch.setattr(watcher, "NO_TRACE_SECONDS", 0.2)
    monkeypatch.setattr(watcher, "RETRY_SECONDS", 0.05)
    fake_docker.lines(*lines)
    async with running(tmp_path) as run:
        await run.until(lambda: len(fake_docker.calls("exec")) >= 4)
        assert run.lines[:2 * len(lines)] == 2 * lines
    assert [c.kind for c in run.connections] == kinds


@pytest.mark.parametrize("first", [WAITING, STALLED])
@pytest.mark.parametrize(("container", "kind"), [("running", "live"), ("exited", "stopped")])
async def test_news_after_a_long_silence(fake_docker, tmp_path, monkeypatch, first, container, kind):
    monkeypatch.setattr(watcher, "QUIET_SECONDS", 0.6, raising=False)
    monkeypatch.setattr(watcher, "NO_TRACE_SECONDS", 0.2)
    fake_docker.lines(first)
    async with running(tmp_path) as run:
        await run.until(lambda: run.connections)
        fake_docker.set(container=container)
        fake_docker.lines(HELLO, STATE)
        await run.until(lambda: run.kind == kind)
    assert [c.kind for c in run.connections] == ["no_trace" if first is WAITING else "stalled", kind]


async def test_length_of_the_long_silence():
    assert watcher.QUIET_SECONDS == 60


async def test_waiting_that_ends_soon_is_not_told(fake_docker, tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "NO_TRACE_SECONDS", 0.5)
    fake_docker.lines(WAITING, STATE)
    async with running(tmp_path) as run:
        await run.until(lambda: run.lines)
        await asyncio.sleep(1)
    assert [c.kind for c in run.connections] == ["live"]


async def test_comes_back(fake_docker, tmp_path):
    fake_docker.set(container=None)
    fake_docker.lines(HELLO, STATE)
    async with running(tmp_path) as run:
        await run.until(lambda: run.kind == "stopped")
        fake_docker.set(container="running")
        await run.until(lambda: run.kind == "live", seconds=3)


async def test_ends_with_the_tool(fake_docker, tmp_path, spawned):
    fake_docker.lines(STATE)
    async with running(tmp_path) as run:
        await run.until(lambda: run.lines)
        run.task.cancel()
        async with asyncio.timeout(2):
            await asyncio.wait([run.task])
    # Ended by itself when its input closed, not killed.
    assert [process.returncode for process in spawned] == [0]


async def test_cancel_during_ps_leaves_nothing(fake_docker, tmp_path, spawned):
    fake_docker.set(container=None, ps="hang")
    async with running(tmp_path) as run:
        await run.until(lambda: fake_docker.calls("ps"))
    assert len(spawned) == 2
    assert all(process.returncode is not None for process in spawned)


async def test_cancel_during_the_pause_leaves_nothing(fake_docker, tmp_path, spawned):
    fake_docker.set(container=None)
    async with running(tmp_path) as run:
        await run.until(lambda: run.kind == "stopped")
    assert all(process.returncode is not None for process in spawned)


@pytest.mark.parametrize("turns", range(8))
async def test_cancel_during_exec_start_leaves_nothing(fake_docker, tmp_path, monkeypatch, turns):
    fake_docker.lines(STATE)
    entered = asyncio.Event()
    starts, processes = [], []
    original = asyncio.create_subprocess_exec

    async def recording(*args, **kwargs):
        starts.append(args)
        entered.set()
        processes.append(await original(*args, **kwargs))
        return processes[-1]

    monkeypatch.setattr(asyncio, "create_subprocess_exec", recording)
    async with running(tmp_path):
        await entered.wait()
        for _ in range(turns):
            await asyncio.sleep(0)
    # A start that was abandoned half way would have no process here.
    assert len(processes) == len(starts) == 1
    assert processes[0].returncode is not None


@pytest.fixture
def escaped(fake_docker):
    """Ends the descendants that left the process group, which the tool cannot reach."""
    yield fake_docker
    for record in fake_docker.records():
        if "child" in record:
            with contextlib.suppress(ProcessLookupError):
                os.kill(record["child"], signal.SIGKILL)


def children(fake_docker) -> list[int]:
    return [record["child"] for record in fake_docker.records() if "child" in record]


@pytest.mark.parametrize("call", ["watch", "ps"])
async def test_cancel_ends_run_while_a_descendant_holds_the_output(escaped, tmp_path, monkeypatch, spawned, call):
    monkeypatch.setattr(docker, "CLOSE_SECONDS", 0.2)
    escaped.set(**({"watch": "escape"} if call == "watch" else {"container": None, "ps": "escape"}))
    async with running(tmp_path) as run:
        await run.until(lambda: children(escaped))
        run.task.cancel()
        done, _ = await asyncio.wait([run.task], timeout=3)
        assert done and run.task.cancelled()
    assert len(escaped.calls("exec")) == 1
    assert all(process.returncode is not None for process in spawned)
    assert asyncio.all_tasks() == {asyncio.current_task()}


async def test_held_output_does_not_look_like_a_docker_failure(escaped, tmp_path, monkeypatch):
    monkeypatch.setattr(docker, "CLOSE_SECONDS", 0.2)
    monkeypatch.setattr(watcher, "FIRST_LINE_SECONDS", 0.5)
    escaped.set(watch="escape")
    async with running(tmp_path) as run:
        await run.until(lambda: len(escaped.calls("exec")) >= 2)
    assert [c.kind for c in run.connections] == ["connecting"]


async def test_cancel_during_the_close_reaps_first(fake_docker, tmp_path, monkeypatch, spawned):
    monkeypatch.setattr(watcher, "FIRST_LINE_SECONDS", 0.5)
    fake_docker.set(watch="hang")
    async with running(tmp_path) as run:
        await run.until(lambda: spawned and spawned[0].stdin.is_closing())
        run.task.cancel()
        await asyncio.wait([run.task], timeout=3)
        assert run.task.cancelled()
        assert spawned[0].returncode == -9
        assert asyncio.all_tasks() == {asyncio.current_task()}


@pytest.mark.parametrize("error", [OSError, TimeoutError, DockerError])
@pytest.mark.parametrize(("callback", "line"), [("line", STATE), ("connection", STATE), ("connection", WAITING)])
async def test_error_in_a_callback_ends_run(fake_docker, tmp_path, monkeypatch, spawned, error, callback, line):
    monkeypatch.setattr(watcher, "NO_TRACE_SECONDS", 0.2)
    fake_docker.lines(line)

    def fail(_):
        raise error("from the callback")

    def ignore(_):
        pass

    callbacks = (fail, ignore) if callback == "line" else (ignore, fail)
    async with asyncio.timeout(5):
        with pytest.raises(error, match="from the callback"):
            await Watcher(Compose(tmp_path, "plc"), *callbacks).run()
    assert [process.returncode for process in spawned] == [0]


@pytest.mark.parametrize("first", [HELLO, STATE, STALLED, WAITING])
async def test_another_version_is_incompatible(fake_docker, tmp_path, monkeypatch, first):
    monkeypatch.setattr(watcher, "NO_TRACE_SECONDS", 0.2)
    other = first | {"v": 2}
    fake_docker.lines(other, STATE | {"v": 2}, "#sleep 0.5", STATE, STALLED)
    async with running(tmp_path) as run:
        await run.until(lambda: len(run.lines) == 4)
    assert run.lines[0] == other
    assert run.connections == [
        Connection("incompatible", "ツールとPLCの版が合いません。イメージを作り直してください", BUILD),
    ]


async def test_another_version_after_live_stays_incompatible(fake_docker, tmp_path):
    fake_docker.lines(STATE, STATE | {"v": 2}, STATE, STATE | {"v": 2})
    async with running(tmp_path) as run:
        await run.until(lambda: len(run.lines) == 4)
    assert [c.kind for c in run.connections] == ["live", "incompatible"]


@pytest.mark.parametrize("end", [[], ["#exit 0"]], ids=["silence", "exit_0"])
async def test_another_version_stays_incompatible_across_execs(fake_docker, tmp_path, monkeypatch, end):
    monkeypatch.setattr(watcher, "SILENCE_SECONDS", 0.5)
    monkeypatch.setattr(watcher, "RETRY_SECONDS", 0.1)
    fake_docker.lines(STATE | {"v": 2}, *end)
    async with running(tmp_path) as run:
        await run.until(lambda: len(fake_docker.calls("exec")) >= 4)
    assert [c.kind for c in run.connections] == ["incompatible"]


async def test_another_version_does_not_hide_a_stopped_plc(fake_docker, tmp_path):
    fake_docker.lines(STATE | {"v": 2}, "#sleep 0.3", "#exit 137")
    async with running(tmp_path) as run:
        await run.until(lambda: run.lines)
        fake_docker.set(container="exited")
        await run.until(lambda: run.kind == "stopped")
    assert [c.kind for c in run.connections] == ["incompatible", "connecting", "stopped"]


async def test_detail_keeps_the_error_of_ps(fake_docker, tmp_path):
    fake_docker.set(ps="fail")
    fake_docker.lines("#stderr exec said this", "#exit 1")
    async with running(tmp_path) as run:
        await run.until(lambda: run.kind == "docker_error")
    assert run.connections[-1].detail == "ps went wrong\nexec said this"


@pytest.mark.parametrize(("line", "kind", "end"), [
    (STATE, "live", "exit"), (STATE, "live", "silence"), (STALLED, "stalled", "exit"),
])
async def test_connecting_is_told_before_ps_answers(fake_docker, tmp_path, monkeypatch, line, kind, end):
    monkeypatch.setattr(watcher, "SILENCE_SECONDS", 0.5)
    fake_docker.set(ps="hang")
    fake_docker.lines(line, *(["#exit 137"] if end == "exit" else []))
    async with running(tmp_path) as run:
        await run.until(lambda: run.kind == "connecting", seconds=4)
    assert [c.kind for c in run.connections] == [kind, "connecting"]


async def test_the_reason_replaces_connecting(fake_docker, tmp_path):
    fake_docker.lines(STATE, "#sleep 0.3", "#exit 137")
    async with running(tmp_path) as run:
        await run.until(lambda: run.lines)
        fake_docker.set(container="exited")
        await run.until(lambda: run.kind == "stopped")
    assert [c.kind for c in run.connections] == ["live", "connecting", "stopped"]
