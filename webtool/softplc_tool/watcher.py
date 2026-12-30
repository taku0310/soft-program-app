# SPDX-License-Identifier: Apache-2.0
"""Keeps softplc-watch running, and says why when it is not."""

import asyncio
import contextlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace

from .docker import Compose, DockerError, close_process

# How long softplc-watch may say nothing before it is started again.
FIRST_LINE_SECONDS = 10.0
SILENCE_SECONDS = 5.0
NO_TRACE_SECONDS = 3.0
RETRY_SECONDS = 1.0
STDERR_BYTES = 8192

# Exit codes: the shell's "no such command", and softplc-watch's for a trace of another version.
_EXIT_NOT_FOUND = 127
_EXIT_INCOMPATIBLE = 5
_LIVE_TYPES = ("hello", "events", "stop", "state")
# After these it says nothing until something changes.
_QUIET_TYPES = ("waiting", "stalled")
_BUILD = "docker compose up -d --build"
_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Connection:
    """How the tool is connected to the PLC. message and command are for the page."""

    kind: str
    message: str
    command: str | None = None
    detail: str | None = None


_LIVE = Connection("live", "")
_STALLED = Connection("stalled", "PLCのスキャンが止まっています")
_NO_TRACE = Connection("no_trace", "PLCの記録が見つかりません。起動の途中か、設定に trace = on がありません")


def explain_exit(code: int, stderr: str, error_reason: str | None, container: str | None) -> Connection:
    """Why `exec` ended, from its exit, its last error line and the container's state.

    "<service>" in a command is for the caller to fill in.
    """
    detail = stderr.strip() or None
    running = container == "running"
    if running and code == _EXIT_NOT_FOUND:
        return Connection("no_watch", "PLCの版が古く、記録を読む道具が入っていません。イメージを作り直してください", _BUILD)
    if running and code == _EXIT_INCOMPATIBLE and error_reason == "incompatible":
        return Connection("incompatible", "ツールとPLCの版が合いません。イメージを作り直してください", _BUILD)
    if running and code == 1 and error_reason == "io":
        return Connection("unreadable", "PLCの記録を読めません", detail=detail)
    if code != 0 and container == "restarting" and "is restarting" in stderr:
        return Connection("crash_loop", "PLCが起動できず、再起動を繰り返しています",
                          "docker compose logs --tail 20 <service>")
    if code == 1 and container not in ("running", "restarting") and "is not running" in stderr:
        return Connection("stopped", "PLCは停止しています", "docker compose up -d")
    return Connection("connecting", "PLCにつなぎ直しています", detail=detail)


class Watcher:
    def __init__(self, compose: Compose, on_line: Callable[[dict], None],
                 on_connection: Callable[[Connection], None]) -> None:
        self._compose = compose
        self._on_line = on_line
        self._on_connection = on_connection
        self._connection: Connection | None = None
        self._no_trace: asyncio.TimerHandle | None = None
        self._warned = False

    async def run(self) -> None:
        """Runs until cancelled."""
        while True:
            self._tell(await self._attempt())
            await asyncio.sleep(RETRY_SECONDS)

    async def _attempt(self) -> Connection:
        """One `exec` from start to end, and why it ended."""
        stderr = ""
        try:
            code, stderr, error_reason = await self._exec()
            container = await self._compose.container_state()
        except DockerError as error:
            return Connection("docker_error", "Dockerを使えません", detail=stderr.strip() or str(error))
        except OSError as error:
            # A missing working folder raises the same type, with the folder as the file name.
            if isinstance(error, FileNotFoundError) and error.filename == "docker":
                return Connection("docker_error", "docker コマンドが見つかりません")
            return Connection("docker_error", "Dockerを使えません", detail=str(error))
        connection = explain_exit(code, stderr, error_reason, container)
        if connection.command is None:
            return connection
        return replace(connection, command=connection.command.replace("<service>", self._compose.service))

    async def _exec(self) -> tuple[int, str, str | None]:
        process = await self._compose.open_watch()
        tail = bytearray()
        # Read all along: a full pipe would block softplc-watch.
        draining = asyncio.create_task(_keep_tail(process.stderr, tail))
        try:
            error_reason = await self._read(process.stdout)
        finally:
            self._forget_no_trace()
            await close_process(process)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(draining, 1.0)
        return process.returncode, tail.decode(errors="replace"), error_reason

    async def _read(self, stdout: asyncio.StreamReader) -> str | None:
        """Passes lines on until the output ends or goes silent. Returns the reason of an error line."""
        silence: float | None = FIRST_LINE_SECONDS
        error_reason = None
        while True:
            try:
                raw = await asyncio.wait_for(stdout.readline(), silence)
                if not raw:
                    return error_reason
                line = json.loads(raw)
                if not isinstance(line, dict):
                    raise ValueError("not an object")
            except TimeoutError:
                return error_reason
            except (ValueError, RecursionError) as error:  # also a line over the limit
                self._warn(error)
                continue
            kind = line.get("type")
            silence = None if kind in _QUIET_TYPES else SILENCE_SECONDS
            if kind == "error":
                error_reason = line.get("reason")
            self._note(kind)
            self._on_line(line)

    def _note(self, kind: object) -> None:
        """What a line of this type says about the connection."""
        if kind in _LIVE_TYPES or kind == "stalled":
            self._forget_no_trace()
            self._tell(_STALLED if kind == "stalled" else _LIVE)
        elif kind == "waiting" and self._no_trace is None:
            # A PLC that is just starting says so too, so not at once.
            self._no_trace = asyncio.get_running_loop().call_later(NO_TRACE_SECONDS, self._tell, _NO_TRACE)

    def _forget_no_trace(self) -> None:
        if self._no_trace is not None:
            self._no_trace.cancel()
            self._no_trace = None

    def _tell(self, connection: Connection) -> None:
        if connection != self._connection:
            self._connection = connection
            self._on_connection(connection)

    def _warn(self, error: Exception) -> None:
        if not self._warned:
            self._warned = True
            _log.warning("skipping a line from softplc-watch that is not a JSON object: %s", error)


async def _keep_tail(stream: asyncio.StreamReader, tail: bytearray) -> None:
    while chunk := await stream.read(65536):
        tail += chunk
        del tail[:-STDERR_BYTES]
