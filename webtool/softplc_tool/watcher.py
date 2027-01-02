# SPDX-License-Identifier: Apache-2.0
"""Keeps softplc-watch running, and says why when it is not."""

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace

from .docker import Compose, DockerError, close_process

# How long softplc-watch may say nothing before it is started again.
FIRST_LINE_SECONDS = 10.0
SILENCE_SECONDS = 5.0
# After "waiting" or "stalled" it is silent until something changes. But so is a connection that has died.
QUIET_SECONDS = 60.0
NO_TRACE_SECONDS = 3.0
RETRY_SECONDS = 1.0
STDERR_BYTES = 8192

# Exit codes: the shell's "no such command", and softplc-watch's for a trace of another version.
_EXIT_NOT_FOUND = 127
_EXIT_INCOMPATIBLE = 5
_LIVE_TYPES = ("hello", "events", "stop", "state")
_QUIET_TYPES = ("waiting", "stalled")
# The "v" of the lines this tool understands.
_LINE_VERSION = 1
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
_INCOMPATIBLE = Connection("incompatible", "ツールとPLCの版が合いません。イメージを作り直してください", _BUILD)
_CONNECTING = Connection("connecting", "PLCにつなぎ直しています")


def explain_exit(code: int, stderr: str, error_reason: str | None, container: str | None) -> Connection:
    """Why `exec` ended, from its exit, its last error line and the container's state.

    "<service>" in a command is for the caller to fill in.
    """
    detail = stderr.strip() or None
    running = container == "running"
    if running and code == _EXIT_NOT_FOUND:
        return Connection("no_watch", "PLCの版が古く、記録を読む道具が入っていません。イメージを作り直してください", _BUILD)
    if running and code == _EXIT_INCOMPATIBLE and error_reason == "incompatible":
        return _INCOMPATIBLE
    if running and code == 1 and error_reason == "io":
        return Connection("unreadable", "PLCの記録を読めません", detail=detail)
    if code != 0 and container == "restarting" and "is restarting" in stderr:
        return Connection("crash_loop", "PLCが起動できず、再起動を繰り返しています",
                          "docker compose logs --tail 20 <service>")
    if code == 1 and container not in ("running", "restarting") and "is not running" in stderr:
        return Connection("stopped", "PLCは停止しています", "docker compose up -d")
    return replace(_CONNECTING, detail=detail)


def _said_by(kind: object, other_version: bool, was_stalled: bool) -> Connection | None:
    """What a line says about the connection at once, if anything."""
    if other_version:
        return _INCOMPATIBLE
    if kind == "stalled":
        return _STALLED
    # Of a PLC that does not scan, a new softplc-watch still tells what there is before it says "stalled" again.
    if was_stalled and kind != "state":
        return None
    return _LIVE if kind in _LIVE_TYPES else None


@dataclass
class _Heard:
    """What one softplc-watch said, up to its end or until it was given up."""

    error_reason: str | None = None
    other_version: bool = False  # in any of its lines
    spoke: bool = False
    quiet: bool = False  # it was given up after a silence that may have been right


class _Deadlines:
    """When to give up on a silent softplc-watch, and when "waiting" has lasted."""

    def __init__(self) -> None:
        self._clock = asyncio.get_running_loop().time
        self._silence = FIRST_LINE_SECONDS
        self.quiet = False  # nothing need be written now
        self.no_trace_at: float | None = None
        self.restart()

    def restart(self) -> None:
        """Something was written: the silence starts again."""
        self.silent_at = self._clock() + self._silence

    def heard(self, kind: object, other_version: bool) -> None:
        self.quiet = kind in _QUIET_TYPES
        self._silence = QUIET_SECONDS if self.quiet else SILENCE_SECONDS
        self.restart()
        if other_version or kind in _LIVE_TYPES or kind == "stalled":
            self.no_trace_at = None
        elif kind == "waiting" and self.no_trace_at is None:
            # A PLC that is just starting says so too, so not at once.
            self.no_trace_at = self._clock() + NO_TRACE_SECONDS

    def next(self) -> float:
        return self.silent_at if self.no_trace_at is None else min(self.silent_at, self.no_trace_at)

    def no_trace_is_next(self) -> bool:
        return self.no_trace_at is not None and self.no_trace_at == self.next()


class Watcher:
    def __init__(self, compose: Compose, on_line: Callable[[dict], None],
                 on_connection: Callable[[Connection], None]) -> None:
        self._compose = compose
        self._on_line = on_line
        self._on_connection = on_connection
        self._connection: Connection | None = None
        self._warned = False

    async def run(self) -> None:
        """Runs until cancelled, or until a callback raises."""
        while True:
            self._tell(await self._attempt())
            await asyncio.sleep(RETRY_SECONDS)

    async def _attempt(self) -> Connection:
        """One `exec` from start to end, and why it ended."""
        # Only the calls to Docker are guarded: an error of a callback must not pass for one of Docker's.
        try:
            process = await self._compose.open_watch()
        except OSError as error:
            return _cannot_start(error)
        code, stderr, heard = await self._follow(process)
        try:
            container = await self._compose.container_state()
        except DockerError as error:
            # Both, unless exec only repeats what ps said.
            said = dict.fromkeys(filter(None, (str(error), stderr.strip())))
            return Connection("docker_error", "Dockerを使えません", detail="\n".join(said) or None)
        except OSError as error:
            return _cannot_start(error)
        connection = explain_exit(code, stderr, heard.error_reason, container)
        # The same PLC will write the same again: "connecting" in between would only make the page flicker.
        if heard.other_version and container == "running" and connection.kind == "connecting":
            return _INCOMPATIBLE
        if heard.quiet and connection.kind == "connecting":
            return self._connection or connection  # until the next one says something else
        if connection.command is None:
            return connection
        return replace(connection, command=connection.command.replace("<service>", self._compose.service))

    async def _follow(self, process: asyncio.subprocess.Process) -> tuple[int, str, _Heard]:
        tail = bytearray()
        # Read all along: a full pipe would block softplc-watch.
        draining = asyncio.create_task(_keep_tail(process.stderr, tail))
        try:
            heard = await self._read(process.stdout)
            # Closing and asking `ps` can take seconds, in which nothing on the page is current.
            # But what is shown since a long silence stays until there is something else to say.
            if self._connection in (_LIVE, _STALLED) and heard.spoke and not heard.quiet:
                self._tell(_CONNECTING)
        finally:
            try:
                await close_process(process)
            finally:
                # Its pipe has ended by now, unless something is badly wrong.
                await asyncio.wait([draining], timeout=1.0)
                draining.cancel()
        return process.returncode, tail.decode(errors="replace"), heard

    async def _read(self, stdout: asyncio.StreamReader) -> _Heard:
        """Passes lines on until the output ends or goes silent."""
        deadlines = _Deadlines()
        heard = _Heard()
        while True:
            try:
                async with asyncio.timeout_at(deadlines.next()):
                    raw = await stdout.readline()
                if not raw:
                    return heard
                line = json.loads(raw)
                if not isinstance(line, dict):
                    raise ValueError("not an object")
            except TimeoutError:
                if not deadlines.no_trace_is_next():
                    heard.quiet = deadlines.quiet
                    return heard
                deadlines.no_trace_at = None
                self._tell(_NO_TRACE)
                continue
            except OSError:  # the pipe broke
                return heard
            except (ValueError, RecursionError) as error:  # also a line over the limit
                self._warn(error)
                deadlines.restart()
                continue
            heard.spoke = True
            kind = line.get("type")
            if kind == "error":
                heard.error_reason = line.get("reason")
            # Once seen, nothing else this exec writes can be taken at its word.
            heard.other_version = heard.other_version or line.get("v") != _LINE_VERSION
            deadlines.heard(kind, heard.other_version)
            if said := _said_by(kind, heard.other_version, self._connection == _STALLED):
                self._tell(said)
            self._on_line(line)

    def _tell(self, connection: Connection) -> None:
        if connection != self._connection:
            self._connection = connection
            self._on_connection(connection)

    def _warn(self, error: Exception) -> None:
        if not self._warned:
            self._warned = True
            _log.warning("skipping a line from softplc-watch that is not a JSON object: %s", error)


def _cannot_start(error: OSError) -> Connection:
    # A missing working folder raises the same type, with the folder as the file name.
    if isinstance(error, FileNotFoundError) and error.filename == "docker":
        return Connection("docker_error", "docker コマンドが見つかりません")
    return Connection("docker_error", "Dockerを使えません", detail=str(error))


async def _keep_tail(stream: asyncio.StreamReader, tail: bytearray) -> None:
    while chunk := await stream.read(65536):
        tail += chunk
        del tail[:-STDERR_BYTES]
