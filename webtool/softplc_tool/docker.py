# SPDX-License-Identifier: Apache-2.0
"""The only place that calls Docker: fixed commands, without a shell."""

import asyncio
import contextlib
import json
import os
import signal
from pathlib import Path

PS_SECONDS = 10.0
CLOSE_SECONDS = 2.0
# A hello with every name at its limit is 41 KB before the settings, well over asyncio's 64 KiB.
LINE_LIMIT = 4 * 1024 * 1024

_PIPE = asyncio.subprocess.PIPE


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
        try:
            output, errors = await asyncio.wait_for(process.communicate(), PS_SECONDS)
        except TimeoutError as error:
            raise DockerError(f"docker compose ps did not answer within {PS_SECONDS:g} s") from error
        finally:
            if process.returncode is None:
                _kill(process)
                await asyncio.wait_for(process.communicate(), CLOSE_SECONDS)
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
            _kill(process)
    if not ended:
        await asyncio.wait_for(_finish(process), CLOSE_SECONDS)


async def _finish(process: asyncio.subprocess.Process) -> None:
    # Unread output would pause the pipe, and then wait() never returns.
    while await process.stdout.read(65536):
        pass
    await process.wait()


def _kill(process: asyncio.subprocess.Process) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)


def _state(output: str) -> str | None:
    """Compose prints a line for each container; older versions print one array."""
    text = output.strip()
    if not text:
        return None
    try:
        found = json.loads(text if text.startswith("[") else text.splitlines()[0])
        if isinstance(found, list):
            if not found:
                return None
            found = found[0]
        return str(found["State"])
    except (ValueError, KeyError, TypeError) as error:
        raise DockerError(f"docker compose ps wrote something unexpected: {text[:200]}") from error
