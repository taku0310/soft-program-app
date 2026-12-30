# SPDX-License-Identifier: Apache-2.0
"""Serves the session to a browser on this computer: the pages, what they ask for, and /ws."""

import asyncio
import json
import logging
import re
import time
from dataclasses import asdict
from pathlib import Path

from aiohttp import WSCloseCode, web

from .clips import KEY
from .equipment import Equipment, EquipmentError
from .session import Session
from .signals import load_signals, mismatch

STATIC = Path(__file__).parent / "static"
# At most one view in this time, and how soon a change is seen after a longer quiet.
VIEW_SECONDS = 0.2
LOOK_SECONDS = 0.02
# How often a page is pinged. One that does not answer within half of this is cut, so about 3 s after it
# stopped reading.
PING_SECONDS = 2.0
# How long one send may be blocked, once so much is stuck that it blocks at all.
SEND_SECONDS = 2.0
# For the goodbye to a page. When the tool ends, it has 2 s in all.
CLOSE_SECONDS = 0.5
RANGE_MS_MAX = 3_600_000
_MILLISECONDS = re.compile(r"[0-9]{1,7}")

_EQUIPMENT = web.AppKey("equipment", Equipment)
_SESSION = web.AppKey("session", Session)
_PAGES = web.AppKey("pages", dict)  # each open WebSocket and its transport
_log = logging.getLogger(__name__)


def make_app(equipment: Equipment, session: Session, port: int) -> web.Application:
    app = web.Application(middlewares=[_guard(port)])
    app[_EQUIPMENT] = equipment
    app[_SESSION] = session
    app[_PAGES] = {}
    app.on_response_prepare.append(_security_headers(port))
    app.on_shutdown.append(_close_pages)
    app.router.add_get("/", _index)
    app.router.add_static("/static/", STATIC)
    app.router.add_get("/api/machine", _machine)
    app.router.add_get("/api/stops", _stops)
    app.router.add_post(f"/api/stops/{{key:{KEY}}}/delete", _delete_stop)
    app.router.add_post("/api/stops/delete-all", _delete_all_stops)
    app.router.add_get(f"/api/clips/{{key:{KEY}}}", _clip)
    app.router.add_get("/api/recent", _recent)
    app.router.add_get("/ws", _ws)
    return app


def _guard(port: int):
    """Keeps out other sites open in the same browser, also one whose name was made to point here."""
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{host}" for host in hosts}

    @web.middleware
    async def guard(request: web.Request, handler) -> web.StreamResponse:
        if request.headers.get("Host") not in hosts:
            raise web.HTTPForbidden(text="forbidden: Host")
        # A WebSocket is a GET, but the browser does not keep other sites from reading it.
        upgrade = request.headers.get("Upgrade", "").lower().strip() == "websocket"
        if (upgrade or request.method not in ("GET", "HEAD")) and request.headers.get("Origin") not in origins:
            raise web.HTTPForbidden(text="forbidden: Origin")
        return await handler(request)

    return guard


def _security_headers(port: int):
    """For every answer, errors included."""
    headers = {
        "Content-Security-Policy": f"default-src 'self'; connect-src 'self' ws://127.0.0.1:{port} "
                                   f"ws://localhost:{port}; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    }

    async def add(request: web.Request, response: web.StreamResponse) -> None:
        response.headers.update(headers)

    return add


async def _index(request: web.Request) -> web.FileResponse:
    return web.FileResponse(STATIC / "index.html")


async def _machine(request: web.Request) -> web.Response:
    equipment, hello = request.app[_EQUIPMENT], request.app[_SESSION].hello
    return web.json_response({
        "id": equipment.id, "name": equipment.name, "boot": _boot(hello), "hello": hello,
        **_signals(equipment.signals, hello),
    })


def _signals(path: Path | None, hello: dict | None) -> dict:
    """The names, the sizes they are for, and why they are of no use for the PLC of now.

    The names are told also if they do not fit it: they may fit a record. Whoever shows them has to compare the sizes.
    Read each time: the file may have been made again.
    """
    nothing = {"signals": [], "signals_sizes": None, "signals_problem": None}
    if path is None:
        return nothing
    try:
        names = load_signals(path)
    except EquipmentError as error:
        return {**nothing, "signals_problem": str(error)}
    return {
        "signals": [asdict(signal) for signal in names.signals],
        "signals_sizes": {"input_bytes": names.input_bytes, "output_bytes": names.output_bytes},
        "signals_problem": None if hello is None else mismatch(names, hello),
    }


async def _stops(request: web.Request) -> web.Response:
    session = request.app[_SESSION]
    return web.json_response({
        "revision": session.revision, "items": session.stops(), "deleted": session.deleted(),
        "archive": session.archive_status(),
    })


async def _delete_stop(request: web.Request) -> web.Response:
    if not request.app[_SESSION].delete(request.match_info["key"]):
        raise web.HTTPNotFound(text="no such stop")
    return web.Response(status=204)


async def _delete_all_stops(request: web.Request) -> web.Response:
    request.app[_SESSION].delete_all()
    return web.Response(status=204)


async def _clip(request: web.Request) -> web.Response:
    before_us, after_us = _range_us(request, "before_ms", 10_000), _range_us(request, "after_ms", 5_000)
    return _found(request.app[_SESSION].clip(request.match_info["key"], before_us, after_us))


async def _recent(request: web.Request) -> web.Response:
    return _found(request.app[_SESSION].recent(_range_us(request, "before_ms", 15_000)))


def _range_us(request: web.Request, name: str, default_ms: int) -> int:
    text = request.query.get(name, str(default_ms))
    # int() alone would also take " 1", "+1" and "1_000".
    if not _MILLISECONDS.fullmatch(text) or int(text) > RANGE_MS_MAX:
        raise web.HTTPBadRequest(text=f"{name} must be a whole number from 0 to {RANGE_MS_MAX}")
    return int(text) * 1000


def _found(clip: dict | None) -> web.Response:
    if clip is None:
        raise web.HTTPNotFound(text="no such record")
    return web.json_response(clip)


async def _ws(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse(compress=False, max_msg_size=4096, heartbeat=PING_SECONDS)
    await ws.prepare(request)
    transport = request.transport
    if transport is None:  # gone already
        return ws
    request.app[_PAGES][ws] = transport
    try:
        await _serve_page(ws, transport, request.app[_SESSION])
    finally:
        del request.app[_PAGES][ws]
    return ws


async def _serve_page(ws: web.WebSocketResponse, transport: asyncio.Transport, session: Session) -> None:
    """Reads and sends until either ends, then closes: a page must not stay open without being sent to."""
    reading = asyncio.create_task(_read_page(ws))
    sending = asyncio.create_task(_send_views(ws, transport, session))
    code = WSCloseCode.OK
    try:
        await asyncio.wait([reading, sending], return_when=asyncio.FIRST_COMPLETED)
        if sending.done() and sending.exception() is not None:
            _log.error("sending to a page failed", exc_info=sending.exception())
            code = WSCloseCode.INTERNAL_ERROR
        elif sending.done():
            # It saw the socket closed: let the reading finish the goodbye.
            await asyncio.wait([reading], timeout=CLOSE_SECONDS)
    finally:
        reading.cancel()
        sending.cancel()
        await asyncio.gather(reading, sending, return_exceptions=True)
    await _close_page(ws, transport, code)
    if ws.close_code == WSCloseCode.ABNORMAL_CLOSURE:
        transport.abort()  # the ping was not answered, and what is stuck would keep the connection


async def _read_page(ws: web.WebSocketResponse) -> None:
    # The page has nothing to say, but only reading takes its answers to the pings and its goodbye.
    async for _ in ws:
        pass


async def _send_views(ws: web.WebSocketResponse, transport: asyncio.Transport, session: Session) -> None:
    """Sends the view at once, then what is newest whenever it has changed.

    A page that stops reading gets views queued in the buffers until the unanswered ping cuts it.
    """
    sent = None
    while not ws.closed:
        # Without the age, which changes all the time. The session replaces these and never changes them.
        content = (session.connection, _boot(session.hello), session.revision, session.saved_revision, session.state,
                   session.standing)
        if content == sent:
            await asyncio.sleep(LOOK_SECONDS)
            continue
        try:
            async with asyncio.timeout(SEND_SECONDS):
                await ws.send_str(_view(session))
        except TimeoutError:
            transport.abort()  # a close would wait behind what is stuck
            return
        except ConnectionError:
            return
        sent = content
        await asyncio.sleep(VIEW_SECONDS)


def _view(session: Session) -> str:
    received = session.state_received
    return json.dumps({
        "type": "view", "connection": asdict(session.connection), "boot": _boot(session.hello),
        "stops": session.revision, "standing": session.standing, "saved": session.saved_revision,
        "age_ms": None if received is None else int((time.monotonic() - received) * 1000),
        "state": session.state,
    })


def _boot(hello: dict | None) -> str | None:
    return None if hello is None else hello["boot"]


async def _close_pages(app: web.Application) -> None:
    pages = list(app[_PAGES].items())
    await asyncio.gather(*(_close_page(ws, transport, WSCloseCode.GOING_AWAY) for ws, transport in pages))


async def _close_page(ws: web.WebSocketResponse, transport: asyncio.Transport, code: WSCloseCode) -> None:
    """Says goodbye, if that has not happened yet."""
    try:
        async with asyncio.timeout(CLOSE_SECONDS):
            await ws.close(code=code)
    except (TimeoutError, ConnectionError):
        transport.abort()
