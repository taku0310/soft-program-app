# SPDX-License-Identifier: Apache-2.0
"""The only place that calls Docker: fixed commands, without a shell."""

import asyncio
import contextlib
import json
import logging
import os
import signal
from pathlib import Path

PS_SECONDS = 10.0
CLOSE_SECONDS = 2.0
# A hello with every name at its limit is 41 KB before the settings, well over asyncio's 64 KiB.
LINE_LIMIT = 4 * 1024 * 1024

# How Compose marks what `docker compose run` leaves behind: `exec` never picks such a container.
_ONE_OFF = "com.docker.compose.oneoff=True"
# Of several containers of the service, the state to report. Any other state comes after these.
_STATE_ORDER = {"running": 0, "restarting": 1}

_PIPE = asyncio.subprocess.PIPE
_log = logging.getLogger(__name__)


class DockerError(Exception):
    """Docker did not do what was asked. The text is what Docker wrote."""


class Compose:
    def __init__(self, directory: Path, service: str) -> None:
        self.directory = directory
        self.service = service

    async def container_state(self) -> str | None:
        """The state Compose reports, such as "running", or None without a container."""
        process = await self._start(
            ("ps", "-a", "--format", "json", self.service), stdin=asyncio.subprocess.DEVNULL
        )
        finished = False
        try:
            output, errors = await asyncio.wait_for(process.communicate(), PS_SECONDS)
            finished = True
        except TimeoutError as error:
            raise DockerError(f"docker compose ps が {PS_SECONDS:g} 秒以内に応答しません") from error
        finally:
            # Even if `docker` itself has exited: a child of its group may hold the pipes.
            if not finished:
                await _kill(process)
        if process.returncode != 0:
            raise DockerError(errors.decode(errors="replace").strip())
        return _state(output.decode(errors="replace"))

    async def open_watch(self) -> asyncio.subprocess.Process:
        """Starts softplc-watch. The caller ends it with close_process()."""
        # The input stays open and unwritten: closing it is what ends the watcher inside the container.
        return await self._start(
            ("exec", "-T", self.service, "softplc-watch", "--until-stdin-closes"), stdin=_PIPE, limit=LINE_LIMIT
        )

    async def _start(self, arguments: tuple[str, ...], **options) -> asyncio.subprocess.Process:
        # The environment is inherited, so that COMPOSE_FILE keeps working. A group of its own,
        # so that killing it also takes the compose plugin that `docker` runs as a child.
        starting = asyncio.ensure_future(asyncio.create_subprocess_exec(
            "docker", "compose", *arguments, cwd=self.directory, stdout=_PIPE, stderr=_PIPE,
            start_new_session=True, **options,
        ))
        try:
            return await asyncio.shield(starting)
        except asyncio.CancelledError:
            # Cancelled while starting: wait for the process, so that it can be ended.
            with contextlib.suppress(OSError):
                await close_process(await starting)
            raise


async def close_process(process: asyncio.subprocess.Process) -> None:
    """Closes standard input, and kills the process if it has not ended 2 s later.

    Standard output is read to its end here. Standard error, if piped, is left to
    the caller, who must keep reading it for the process to be seen to end.
    A cancel is passed on only once the process is reaped. No TimeoutError is
    raised: it would take the place of that cancel.
    """
    ended = False
    try:
        if process.stdin is not None:
            process.stdin.close()
        await asyncio.wait_for(_finish(process), CLOSE_SECONDS)
        ended = True
    except TimeoutError:
        pass
    finally:
        if not ended:
            await _kill(process)


async def _finish(process: asyncio.subprocess.Process) -> None:
    # Unread output would pause the pipe, and then wait() never returns.
    while await process.stdout.read(65536):
        pass
    await process.wait()


async def _kill(process: asyncio.subprocess.Process) -> None:
    """Kills the whole group and reaps the process, even if cancelled meanwhile."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)
    reaping = asyncio.ensure_future(_reap(process))
    cancelled = False
    while not reaping.done():
        try:
            await asyncio.wait([reaping])  # which leaves the task running when cancelled
        except asyncio.CancelledError:
            cancelled = True
    reaping.result()
    if cancelled:
        raise asyncio.CancelledError


async def _reap(process: asyncio.subprocess.Process) -> None:
    # Not wait(): it also waits for the pipes to end, and a descendant that left
    # the group can hold them open for good.
    try:
        async with asyncio.timeout(CLOSE_SECONDS):
            while process.returncode is None:
                await asyncio.sleep(0.01)
    except TimeoutError:
        _log.warning("process %d did not end after SIGKILL", process.pid)
    # Closes our ends of such pipes, so that their readers finish. asyncio has no public way.
    process._transport.close()


def _state(output: str) -> str | None:
    """Compose prints a line for each container; older versions print one array."""
    text = output.strip()
    if not text:
        return None
    try:
        found = json.loads(text) if text.startswith("[") else [json.loads(line) for line in text.splitlines()]
        states = [str(one["State"]) for one in found if _ONE_OFF not in one.get("Labels", "").split(",")]
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise DockerError(f"docker compose ps の出力を読み取れません: {text[:200]}") from error
    return min(states, key=lambda state: _STATE_ORDER.get(state, len(_STATE_ORDER)), default=None)
