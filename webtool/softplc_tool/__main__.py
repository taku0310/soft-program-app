# SPDX-License-Identifier: Apache-2.0
"""The command: python3 -m softplc_tool [--port N] <equipment folder>."""

import argparse
import asyncio
import errno
import logging
import signal
import sys
from pathlib import Path

from aiohttp import web

from .archive import Archive, archive_folder
from .docker import Compose
from .equipment import Equipment, EquipmentError, load_equipment
from .server import make_app
from .session import Session
from .watcher import Watcher

PORT = 8100
# Ctrl+C, being stopped, and the terminal window being closed.
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
# Not below 1024: at 80 the browser leaves the port out of Host and Origin, and everything would be refused.
PORT_MIN, PORT_MAX = 1024, 65535
# There is no option for this: the tool has no authentication.
ADDRESS = "127.0.0.1"
# Ending takes 2 s at most. softplc-watch gets the first part to end by itself before it is killed,
# then come the goodbye to the pages (server.CLOSE_SECONDS) and what is left for requests.
STOP_SECONDS = 0.8
REQUEST_SECONDS = 0.3
# From being told to end until what is not saved yet is given up. A disk that hangs must not keep the tool.
SAVE_SECONDS = 1.7

_log = logging.getLogger(__name__)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.exit(2, f"引数が正しくありません。使い方を確かめてください。({message})\n{self.format_usage()}")


def _port(text: str) -> int:
    if not (text.isascii() and text.isdigit() and PORT_MIN <= int(text) <= PORT_MAX):
        raise argparse.ArgumentTypeError(f"{PORT_MIN} から {PORT_MAX} の番号にしてください")
    return int(text)


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = _Parser(prog="python3 -m softplc_tool", allow_abbrev=False,
                     description="代役PLCが止まった理由を、このPCのブラウザで見る道具です。")
    parser.add_argument("folder", type=Path, help="plc-tool.toml のある設備フォルダ")
    parser.add_argument("--port", type=_port, default=PORT, help=f"待ち受けるポート番号(初期値 {PORT})")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    arguments = _arguments(argv)
    logging.basicConfig(format="%(levelname)s %(name)s: %(message)s")
    try:
        equipment = load_equipment(arguments.folder)
    except EquipmentError as error:
        print(error, file=sys.stderr)
        return 2
    return asyncio.run(serve(equipment, arguments.port))


async def serve(equipment: Equipment, port: int) -> int:
    """Serves until one of STOP_SIGNALS. Returns the exit code."""
    session = Session(Archive(archive_folder(equipment.id)))
    loop = asyncio.get_running_loop()
    give_up_at = loop.time()  # nothing to wait for unless the PLC was watched
    runner = web.AppRunner(make_app(equipment, session, port), access_log=None, shutdown_timeout=REQUEST_SECONDS)
    await runner.setup()
    try:
        # Listening comes first, so that nothing is started if the port is taken.
        try:
            await web.TCPSite(runner, ADDRESS, port).start()
        except OSError as error:
            print(_cannot_listen(port, error), file=sys.stderr)
            return 1
        print(f"http://{ADDRESS}:{port}/", flush=True)
        watcher = Watcher(Compose(equipment.compose_dir, equipment.service), session.feed, session.set_connection)
        code, told_at = await _watch_until_told_to_stop(watcher)
        give_up_at = told_at + SAVE_SECONDS
        return code
    finally:
        session.save_unfinished()  # this goes on while the pages are told
        await runner.cleanup()
        session.close()  # only now can no page delete anything any more
        session.wait_saved(max(give_up_at - loop.time(), 0))


def _cannot_listen(port: int, error: OSError) -> str:
    reason = "はほかで使われています" if error.errno == errno.EADDRINUSE else f"で待ち受けられません({error})"
    return f"ポート {port} {reason}。--port で別の番号を指定してください。"


async def _watch_until_told_to_stop(watcher: Watcher) -> tuple[int, float]:
    """Returns the exit code, and when the end began.

    `docker` has a process group of its own, so Ctrl+C does not reach it: the Watcher has to end it.
    """
    loop = asyncio.get_running_loop()
    told = asyncio.Event()
    # What was ignored at the start stays ignored: with nohup the tool outlives its terminal.
    numbers = [number for number in STOP_SIGNALS
               if not (number == signal.SIGHUP and signal.getsignal(number) == signal.SIG_IGN)]
    for number in numbers:
        loop.add_signal_handler(number, told.set)
    watching = asyncio.create_task(watcher.run())
    stopping = asyncio.create_task(told.wait())
    try:
        await asyncio.wait([watching, stopping], return_when=asyncio.FIRST_COMPLETED)
        told_at = loop.time()
        if not watching.done():
            return 0, told_at
        # Without it the pages would go on showing what is old.
        _log.error("the watcher of softplc-watch ended", exc_info=watching.exception())
        print("PLCの記録を読み続けられなくなったため、終了します。上の記録を確かめてください。", file=sys.stderr)
        return 1, told_at
    finally:
        stopping.cancel()
        await _end(watching)
        for number in numbers:
            loop.remove_signal_handler(number)


async def _end(watching: asyncio.Task) -> None:
    """Cancels the Watcher and waits for it. A second cancel makes it kill what has not ended."""
    if watching.done():
        return
    while not watching.done():
        watching.cancel()
        await asyncio.wait([watching], timeout=STOP_SECONDS)
    if not watching.cancelled() and watching.exception() is not None:
        _log.error("the watcher of softplc-watch failed while ending", exc_info=watching.exception())


if __name__ == "__main__":
    sys.exit(main())
