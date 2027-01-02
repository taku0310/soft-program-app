# SPDX-License-Identifier: Apache-2.0
import asyncio
import contextlib
import json
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web

from softplc_tool import __main__ as tool
from softplc_tool import server as server_module
from softplc_tool.archive import Archive
from softplc_tool.equipment import load_equipment
from softplc_tool.server import make_app
from softplc_tool.session import Session

pytestmark = pytest.mark.asyncio

DATA = Path(__file__).parent / "data"
RECORDED = [json.loads(text) for text in (DATA / "watch.jsonl").read_text().splitlines()]
HELLO = next(line for line in RECORDED if line["type"] == "hello")
STATE = next(line for line in RECORDED if line["type"] == "state")
KEY = "18f86b7a61d58649-1"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def folder_of_machine(tmp_path: Path) -> Path:
    folder = tmp_path / "repo" / "machines" / "test-line"
    shutil.copytree(DATA / "equipment", folder)
    return folder


def state(number: int, **extra) -> dict:
    return {**STATE, "scan": STATE["scan"] + number, "mono_us": STATE["mono_us"] + number * 10_000, **extra}


def recorded_session() -> Session:
    session = Session()
    for line in RECORDED:
        session.feed(line)
    return session


class Server:
    def __init__(self, port: int, session: Session) -> None:
        self.port = port
        self.session = session
        self.url = f"http://127.0.0.1:{port}"
        self.client: aiohttp.ClientSession

    def ws(self, origin: str | None = "", **options):
        """With the right Origin unless another, or None for no Origin, is given."""
        if origin == "":
            origin = self.url
        return self.client.ws_connect(f"{self.url}/ws", origin=origin, **options)

    async def get(self, path: str, **options) -> tuple[int, object]:
        async with self.client.get(self.url + path, **options) as response:
            is_json = response.content_type == "application/json"
            return response.status, await response.json() if is_json else await response.text()


@contextlib.asynccontextmanager
async def serving(folder: Path, session: Session | None = None, prepare=None):
    server = Server(free_port(), session or Session())
    app = make_app(load_equipment(folder), server.session, server.port)
    if prepare:
        prepare(app)
    runner = web.AppRunner(app, access_log=None, shutdown_timeout=0.5)
    await runner.setup()
    try:
        await web.TCPSite(runner, "127.0.0.1", server.port).start()
        async with aiohttp.ClientSession() as server.client:
            yield server
    finally:
        await runner.cleanup()


async def next_view(ws, seconds: float = 2.0) -> dict:
    return await ws.receive_json(timeout=seconds)


async def until(condition, seconds: float = 5.0) -> None:
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.02)


async def raw_exchange(port: int, request: str) -> bytes:
    """What a client that does not tidy up paths gets."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(request.encode())
    async with asyncio.timeout(5):
        answer = await reader.read()
    writer.close()
    return answer


# --- routes ---


async def test_machine_before_and_after_hello(tmp_path):
    async with serving(folder_of_machine(tmp_path)) as server:
        status, before = await server.get("/api/machine")
        assert status == 200
        assert before["name"] == "試験設備"
        assert before["id"].startswith("test-line-")
        assert (before["boot"], before["hello"], before["signals_problem"]) == (None, None, None)
        assert before["signals_sizes"] == {"input_bytes": 3, "output_bytes": 2}
        assert before["signals"] == [
            {"area": "I", "byte": 1, "bit": 0, "name": "IN_A", "desc": "入力A"},
            {"area": "Q", "byte": 1, "bit": 7, "name": "OUT_B", "desc": "出力B"},
        ]
        server.session.feed({**HELLO, "input_bytes": 3, "output_bytes": 2})
        _, after = await server.get("/api/machine")
        assert after["boot"] == "18f86b7a61d58649"
        assert after["hello"]["cycle_us"] == 10000
        assert len(after["signals"]) == 2 and after["signals_problem"] is None


async def test_signals_problem(tmp_path):
    """The names are still told, as they may fit a record. By the sizes the page keeps them from the values of now."""
    folder = folder_of_machine(tmp_path)
    async with serving(folder, recorded_session()) as server:
        _, machine = await server.get("/api/machine")
    assert [signal["name"] for signal in machine["signals"]] == ["IN_A", "OUT_B"]
    assert machine["signals_sizes"] == {"input_bytes": 3, "output_bytes": 2}
    assert (machine["hello"]["input_bytes"], machine["hello"]["output_bytes"]) == (32, 32)
    assert machine["signals_problem"] == (
        "信号名ファイルは入力 3 バイト・出力 2 バイトですが、"
        "動いているPLCは入力 32 バイト・出力 32 バイトです。信号名ファイルを作り直してください。"
    )


async def test_unreadable_signal_file_is_a_problem_without_a_plc(tmp_path):
    folder = folder_of_machine(tmp_path)
    (folder / "signals.json").write_text("{")
    async with serving(folder) as server:
        _, machine = await server.get("/api/machine")
    assert (machine["signals"], machine["signals_sizes"]) == ([], None)
    assert "JSON として読めません" in machine["signals_problem"]


async def test_machine_without_a_signal_file(tmp_path):
    folder = folder_of_machine(tmp_path)
    toml = folder / "plc-tool.toml"
    toml.write_text("".join(line for line in toml.read_text().splitlines(True) if not line.startswith("signals")))
    async with serving(folder, recorded_session()) as server:
        _, machine = await server.get("/api/machine")
    assert (machine["signals"], machine["signals_sizes"], machine["signals_problem"]) == ([], None, None)


async def test_stops_and_clips(tmp_path):
    async with serving(folder_of_machine(tmp_path)) as server:
        assert await server.get("/api/stops") == (200, {
            "revision": 0, "items": [], "deleted": [],
            "archive": {"folder": None, "problem": None, "damaged": 0, "loading": False}})
        assert (await server.get("/api/recent"))[0] == 404
        assert (await server.get(f"/api/clips/{KEY}"))[0] == 404
        for line in RECORDED:
            server.session.feed(line)
        _, stops = await server.get("/api/stops")
        assert stops["revision"] == 1
        assert [(item["key"], item["step"], item["causes"], item["current"]) for item in stops["items"]] == [
            (KEY, "確認待ち", ["時間切れ"], True)
        ]
        status, clip = await server.get(f"/api/clips/{KEY}")
        assert (status, clip["key"], clip["stop"]["serial"]) == (200, KEY, 1)
        status, narrow = await server.get(f"/api/clips/{KEY}?before_ms=0&after_ms=0")
        assert [(part["from_scan"], part["to_scan"]) for part in narrow["segments"]] == [(41, 41)]
        status, recent = await server.get("/api/recent")
        assert (status, recent["key"], recent["stop"]) == (200, None, None)
        assert recent["segments"]


async def test_delete_stops(tmp_path):
    session = Session(Archive(tmp_path / "machine" / "stops"))
    for line in RECORDED:
        session.feed(line)
    other = {**HELLO, "boot": "18f86b7a61d5864a"}
    async with serving(folder_of_machine(tmp_path), session) as server:
        async def post(path: str) -> int:
            async with server.client.post(server.url + path, headers={"Origin": server.url}) as response:
                return response.status

        await until(lambda: session.stops()[0]["saved"])
        for key in ("x", "18F86B7A61D58649-1", "18f86b7a61d58649-1%0A", "18f86b7a61d58649-2"):
            assert await post(f"/api/stops/{key}/delete") == 404, key
        assert await post(f"/api/stops/{KEY}/delete") == 204
        assert await post(f"/api/stops/{KEY}/delete") == 404
        _, stops = await server.get("/api/stops")
        # The PLC still stands there.
        assert [(item["key"], item["deleted"]) for item in stops["items"]] == [(KEY, True)]
        assert stops["deleted"] == [KEY]
        assert (await server.get(f"/api/clips/{KEY}"))[0] == 200
        session.feed(other)
        assert (await server.get(f"/api/clips/{KEY}"))[0] == 404
        session.feed({**next(line for line in RECORDED if line["type"] == "stop"), "serial": 7})
        assert await post("/api/stops/delete-all") == 204
        _, stops = await server.get("/api/stops")
        assert stops["deleted"] == [KEY, "18f86b7a61d5864a-7"]
    session.close()
    session.wait_saved(5)
    assert list((tmp_path / "machine" / "stops").iterdir()) == []


async def test_clip_arguments(tmp_path):
    async with serving(folder_of_machine(tmp_path), recorded_session()) as server:
        for bad in ("-1", "abc", "3600001", "", "1.5", "%2B1", "1_000"):
            for path in (f"/api/clips/{KEY}?before_ms={bad}", f"/api/clips/{KEY}?after_ms={bad}",
                         f"/api/recent?before_ms={bad}"):
                assert (await server.get(path))[0] == 400, path
        assert (await server.get(f"/api/clips/{KEY}?before_ms=3600000&after_ms=0"))[0] == 200
        for key in ("../x", "%2E%2E%2Fx", "18f86b7a61d58649-2", "18F86B7A61D58649-1", KEY + "0" * 20, KEY + "%0A"):
            request = f"GET /api/clips/{key} HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\nConnection: close\r\n\r\n"
            assert (await raw_exchange(server.port, request)).split()[1] == b"404", key


async def test_static_stays_inside(tmp_path):
    async with serving(folder_of_machine(tmp_path)) as server:
        status, page = await server.get("/")
        assert status == 200 and "<title>" in page
        assert (await server.get("/static/index.html"))[0] == 200
        for path in ("/static/../server.py", "/static/%2e%2e/server.py", "/static/..%2fserver.py"):
            request = f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{server.port}\r\nConnection: close\r\n\r\n"
            assert (await raw_exchange(server.port, request)).split()[1] == b"404", path


async def test_icon(tmp_path):
    async with serving(folder_of_machine(tmp_path)) as server:
        _, page = await server.get("/")
        [address] = re.findall(r'<link rel="icon" [^>]*href="([^"]+)"', page)
        async with server.client.get(server.url + address) as response:
            assert (response.status, response.content_type) == (200, "image/svg+xml")


# --- Host, Origin and headers ---


async def test_host(tmp_path):
    async with serving(folder_of_machine(tmp_path)) as server:
        for path in ("/", "/api/machine", "/ws", "/static/index.html", "/nothing"):
            for host in ("evil.example:8100", "127.0.0.1", "127.0.0.1:1", f"[::1]:{server.port}", ""):
                assert (await server.get(path, headers={"Host": host}))[0] == 403, (path, host)
        with pytest.raises(aiohttp.WSServerHandshakeError) as refused:
            async with server.ws(headers={"Host": "evil.example:8100"}):
                pass
        assert refused.value.status == 403
        assert (await server.get("/api/machine", headers={"Host": f"localhost:{server.port}"}))[0] == 200
        assert (await raw_exchange(server.port, "GET / HTTP/1.0\r\n\r\n")).split()[1] == b"403"


async def test_ws_origin(tmp_path):
    async with serving(folder_of_machine(tmp_path)) as server:
        for origin in ("http://evil.example", "null", None, f"https://127.0.0.1:{server.port}"):
            with pytest.raises(aiohttp.WSServerHandshakeError) as refused:
                async with server.ws(origin):
                    pass
            assert refused.value.status == 403, origin
        for origin in (f"http://127.0.0.1:{server.port}", f"http://localhost:{server.port}"):
            async with server.ws(origin) as ws:
                assert (await next_view(ws))["type"] == "view"


async def test_every_changing_route_checks_origin(tmp_path):
    called = []

    async def change(request):
        called.append(request.path)
        return web.Response()

    # One that did not think of it: the check must not be per route.
    def add_route(app):
        app.router.add_post("/api/added", change)

    apps = []
    async with serving(folder_of_machine(tmp_path), prepare=lambda app: (add_route(app), apps.append(app))) as server:
        changing = [(route.method, route.resource.canonical) for route in apps[0].router.routes()
                    if route.method not in ("GET", "HEAD")]
        assert set(changing) == {("POST", "/api/added"), ("POST", "/api/stops/{key}/delete"),
                                 ("POST", "/api/stops/delete-all")}
        for method, path in [*changing, ("POST", f"/api/stops/{KEY}/delete"), ("POST", "/api/stops"), ("DELETE", "/")]:
            for headers in ({}, {"Origin": "null"}, {"Origin": "http://evil.example"}):
                async with server.client.request(method, server.url + path, headers=headers) as response:
                    assert response.status == 403, (method, path, headers)
        assert called == []
        async with server.client.post(server.url + "/api/added", headers={"Origin": server.url}) as response:
            assert response.status == 200


async def test_security_headers_on_every_answer(tmp_path):
    async with serving(folder_of_machine(tmp_path)) as server:
        policy = (f"default-src 'self'; connect-src 'self' ws://127.0.0.1:{server.port} "
                  f"ws://localhost:{server.port}; frame-ancestors 'none'")
        for path, headers, status in (
            ("/", {}, 200), ("/static/index.html", {}, 200), ("/api/machine", {}, 200),
            ("/api/recent", {}, 404), ("/nothing", {}, 404), ("/api/recent?before_ms=x", {}, 400),
            ("/", {"Host": "evil.example"}, 403),
        ):
            async with server.client.get(server.url + path, headers=headers) as response:
                assert response.status == status, path
                assert response.headers["Content-Security-Policy"] == policy, path
                assert response.headers["X-Content-Type-Options"] == "nosniff", path
                assert response.headers["Cache-Control"] == "no-store", path


# --- /ws ---


async def test_first_view_and_only_changes(tmp_path):
    async with serving(folder_of_machine(tmp_path)) as server, server.ws() as ws:
        assert await next_view(ws) == {
            "type": "view",
            "connection": {"kind": "connecting", "message": "PLCにつないでいます", "command": None, "detail": None},
            "boot": None, "stops": 0, "standing": None, "saved": 1, "age_ms": None, "state": None,
        }
        with pytest.raises(TimeoutError):
            await next_view(ws, 0.6)


async def test_view_tells_the_stop_of_now(tmp_path):
    async with serving(folder_of_machine(tmp_path), recorded_session()) as server, server.ws() as ws:
        view = await next_view(ws)
        assert (view["standing"], view["state"]["diag"]["state"]) == (KEY, "stopped")
        server.session.feed(state(1000))  # running
        assert (await next_view(ws))["standing"] is None


async def test_view_rate(tmp_path):
    session = Session()
    session.feed(HELLO)
    async with serving(folder_of_machine(tmp_path), session) as server, server.ws() as ws:
        await next_view(ws)
        received = []

        async def collect():
            with contextlib.suppress(TimeoutError):
                while True:
                    received.append(await next_view(ws, 0.6))

        collecting = asyncio.create_task(collect())
        started = time.monotonic()
        for number in range(100):
            session.feed(state(number))
            # By the clock, so that the flood lasts 1 s on a busy computer too: the count below depends on it.
            await asyncio.sleep(started + (number + 1) * 0.01 - time.monotonic())
        await collecting
    assert 2 <= len(received) <= 7
    assert received[-1]["state"]["scan"] == 118
    assert received[-1]["boot"] == "18f86b7a61d58649"
    assert 0 <= received[0]["age_ms"] < 500


def jammed_page(port: int) -> socket.socket:
    """A page that asks for /ws and then never reads."""
    page = socket.socket()
    page.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
    page.connect(("127.0.0.1", port))
    page.sendall((
        f"GET /ws HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://127.0.0.1:{port}\r\n"
        "Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
        "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n\r\n"
    ).encode())
    page.setblocking(False)
    return page


async def was_cut(page: socket.socket) -> bool:
    """Reads what is left: a connection the server has cut ends."""
    loop = asyncio.get_running_loop()
    try:
        async with asyncio.timeout(5):
            while await loop.sock_recv(page, 1 << 20):
                pass
    except ConnectionError:
        pass
    except TimeoutError:
        return False
    return True


async def test_two_pages(tmp_path, caplog):
    session = Session()
    session.feed(HELLO)
    async with serving(folder_of_machine(tmp_path), session) as server:
        with jammed_page(server.port) as jammed:
            async with server.ws(max_msg_size=0) as ws:
                await next_view(ws)
                # Big lines, so that the buffers of the page that does not read are soon full.
                for number in range(12):
                    session.feed(state(number, padding="x" * 2_000_000))
                    sent = time.monotonic()
                    while (await next_view(ws))["state"]["scan"] != STATE["scan"] + number:
                        pass
                    assert time.monotonic() - sent < 1.0
                later = asyncio.create_task(next_view(ws, 5.0))
                await asyncio.sleep(2.5)
                session.feed(state(12))
                assert (await later)["state"]["scan"] == 31
                assert await was_cut(jammed)
    assert [record for record in caplog.records if record.levelname in ("WARNING", "ERROR")] == []


async def test_page_that_stops_reading_is_cut(tmp_path, caplog):
    session, apps = Session(), []
    session.feed(HELLO)
    async with serving(folder_of_machine(tmp_path), session, apps.append) as server:
        pages = apps[0][server_module._PAGES]
        async with server.ws() as ws:
            received = []

            async def collect():
                while True:  # reading is also what answers the pings
                    received.append(await ws.receive_json())

            collecting = asyncio.create_task(collect())
            with jammed_page(server.port) as jammed:
                await until(lambda: len(pages) == 2)
                started = time.monotonic()
                cut_after = None
                # Lines of the usual size, about 550 bytes, as often as a PLC writes them.
                for number in range(70):
                    session.feed(state(number))
                    await asyncio.sleep(0.1)
                    if cut_after is None and len(pages) == 1:
                        cut_after = time.monotonic() - started
                assert cut_after is not None and cut_after < 4.5
                assert await was_cut(jammed)
            # The healthy page has lived through several pings.
            assert not ws.closed and len(pages) == 1
            # The server may still be resting before it sends the newest.
            await until(lambda: received and received[-1]["state"]["scan"] == STATE["scan"] + 69)
            collecting.cancel()
    assert [record for record in caplog.records if record.levelname in ("WARNING", "ERROR")] == []


async def test_failure_while_sending_closes_the_page(tmp_path, monkeypatch, caplog):
    def broken(session):
        raise RuntimeError("broken on purpose")

    monkeypatch.setattr(server_module, "_view", broken)
    apps = []
    async with serving(folder_of_machine(tmp_path), prepare=apps.append) as server, server.ws() as ws:
        message = await ws.receive(timeout=2)
        assert (message.type, message.data) == (aiohttp.WSMsgType.CLOSE, 1011)
        await until(lambda: not apps[0][server_module._PAGES])
    assert "broken on purpose" in caplog.text


# --- the command ---


@contextlib.asynccontextmanager
async def command(*arguments: str, **options):
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "softplc_tool", *arguments,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, **options,
    )
    try:
        yield process
    finally:
        if process.returncode is None:
            process.kill()
            await process.communicate()


async def finished(process, seconds: float = 10.0) -> tuple[int, str, str]:
    async with asyncio.timeout(seconds):
        output, errors = await process.communicate()
    return process.returncode, output.decode(), errors.decode()


async def first_line(process) -> str:
    async with asyncio.timeout(10):
        return (await process.stdout.readline()).decode().strip()


def outside_address() -> str | None:
    """An address of this computer that other computers could use, if it has one."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # chooses the address; nothing is sent
        except OSError:
            return None
        address = probe.getsockname()[0]
    return None if address.startswith(("127.", "0.")) else address


async def test_listens_on_loopback_only(fake_docker, tmp_path, monkeypatch):
    folder, port = folder_of_machine(tmp_path), free_port()
    loop, servers = asyncio.get_running_loop(), []
    create_server = loop.create_server

    async def recording(*args, **options):
        servers.append(await create_server(*args, **options))
        return servers[-1]

    monkeypatch.setattr(loop, "create_server", recording)
    serving_it = asyncio.create_task(tool.serve(load_equipment(folder), port))
    try:
        async with asyncio.timeout(10):
            while not servers:
                await asyncio.sleep(0.02)
        assert [each.getsockname() for server in servers for each in server.sockets] == [("127.0.0.1", port)]
        if address := outside_address():
            with pytest.raises(OSError):  # refused, or no answer in time
                async with asyncio.timeout(2):
                    await asyncio.open_connection(address, port)
    finally:
        serving_it.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await serving_it
    async with command("--host", "0.0.0.0", str(folder)) as process:
        assert (await finished(process))[0] == 2


@pytest.mark.parametrize("arguments", [["--port", "80"], ["--port", "1023"], ["--port", "65536"], ["--port", "x"], []])
async def test_wrong_arguments(tmp_path, arguments):
    folder = [str(folder_of_machine(tmp_path))] if arguments else []
    async with command(*arguments, *folder) as process:
        code, output, errors = await finished(process)
    assert (code, output) == (2, "")
    assert "引数" in errors and "Traceback" not in errors


@pytest.mark.parametrize("port", ["1024", "65535"])
async def test_port_range(port):
    assert tool._arguments(["--port", port, "folder"]).port == int(port)


async def test_wrong_equipment_folder(tmp_path):
    async with command(str(tmp_path / "nothing")) as process:
        code, output, errors = await finished(process)
    assert (code, output) == (2, "")
    assert "plc-tool.toml がありません" in errors and "Traceback" not in errors


async def test_port_in_use(fake_docker, tmp_path):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        async with command("--port", str(port), str(folder_of_machine(tmp_path))) as process:
            code, output, errors = await finished(process)
    assert (code, output) == (1, "")
    assert "--port" in errors and "Traceback" not in errors
    assert fake_docker.records() == []


def is_gone(pid: int) -> bool:
    """Ended, though perhaps not yet reaped."""
    status = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
    return status.stdout.strip()[:1] in ("", "Z")


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
@pytest.mark.parametrize("watch", ["lines", "hang"])
async def test_ctrl_c(fake_docker, tmp_path, watch, number):
    fake_docker.set(watch=watch)
    fake_docker.lines(HELLO, STATE)
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    async with command("--port", str(port), str(folder_of_machine(tmp_path))) as process:
        await first_line(process)
        async with aiohttp.ClientSession() as client, client.ws_connect(f"{url}/ws", origin=url) as ws:
            with jammed_page(port):
                view = await next_view(ws)
                while watch == "lines" and view["state"] is None:
                    view = await next_view(ws)
                async with asyncio.timeout(5):
                    while not fake_docker.calls("exec") or (
                            watch == "hang" and not any("child" in each for each in fake_docker.records())):
                        await asyncio.sleep(0.02)
                sent = time.monotonic()
                process.send_signal(number)
                closing = await ws.receive(timeout=2)
                while closing.type == aiohttp.WSMsgType.TEXT:  # a view that was on its way
                    closing = await ws.receive(timeout=2)
                code, _, errors = await finished(process)
                assert time.monotonic() - sent < 2.0
    assert closing.type == aiohttp.WSMsgType.CLOSE and closing.data == 1001
    assert (code, errors) == (0, "")
    pids = [each.get("pid", each.get("child")) for each in fake_docker.records()]
    async with asyncio.timeout(2):
        while not all(is_gone(pid) for pid in pids):
            await asyncio.sleep(0.02)


async def test_stop_is_saved_when_the_tool_ends(fake_docker, tmp_path, tool_home):
    """The five seconds after the stop have not passed yet."""
    fake_docker.lines(*(line for line in RECORDED if line["type"] != "state" or line["scan"] < 60))
    port = free_port()
    async with command("--port", str(port), str(folder_of_machine(tmp_path))) as process:
        await first_line(process)
        async with aiohttp.ClientSession() as client:
            items = []
            while not items:
                async with client.get(f"http://127.0.0.1:{port}/api/stops") as response:
                    items = (await response.json())["items"]
        await asyncio.sleep(0.3)
        process.send_signal(signal.SIGINT)
        assert await finished(process) == (0, "", "")
    [path] = tool_home.glob("*/stops/*.json")
    assert path.name == f"{KEY}.json"
    [segment] = json.loads(path.read_text())["segments"]
    assert segment["from_scan"] <= 41 <= segment["to_scan"]


async def test_delete_while_the_tool_ends(fake_docker, tmp_path, tool_home, monkeypatch):
    """The server still answers for a moment after the last line. What it says is deleted must be."""
    fake_docker.lines(*RECORDED)
    port, answers = free_port(), []
    url = f"http://127.0.0.1:{port}"
    cleanup = web.AppRunner.cleanup

    async def late_request(self):
        await asyncio.sleep(0.3)  # the last saves are done by now
        async with aiohttp.ClientSession() as client, \
                client.post(f"{url}/api/stops/{KEY}/delete", headers={"Origin": url}) as response:
            answers.append(response.status)
        await cleanup(self)

    serving_it = asyncio.create_task(tool.serve(load_equipment(folder_of_machine(tmp_path)), port))
    await until(lambda: list(tool_home.glob("*/stops/*.json")))
    monkeypatch.setattr(web.AppRunner, "cleanup", late_request)
    signal.raise_signal(signal.SIGTERM)
    async with asyncio.timeout(5):
        assert await serving_it == 0
    assert answers == [204]
    assert list(tool_home.glob("*/stops/*.json")) == []


async def test_disk_that_hangs_does_not_keep_the_tool(fake_docker, tmp_path):
    fake_docker.lines(*RECORDED)
    script = ("import os, sys, time\n"
              "from softplc_tool.__main__ import main\n"
              "os.fsync = lambda file: time.sleep(60)\n"
              "sys.exit(main(sys.argv[1:]))\n")
    port = free_port()
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-c", script, "--port", str(port), str(folder_of_machine(tmp_path)),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        await first_line(process)
        async with aiohttp.ClientSession() as client:
            url = f"http://127.0.0.1:{port}"
            async with client.ws_connect(f"{url}/ws", origin=url) as ws:
                while (await next_view(ws))["state"] is None:
                    pass
                sent = time.monotonic()
                process.send_signal(signal.SIGINT)
                assert (await finished(process))[::2] == (0, "")
                assert time.monotonic() - sent < 2.0
    finally:
        if process.returncode is None:
            process.kill()
            await process.communicate()


async def test_ignored_sighup_stays_ignored(fake_docker, tmp_path):
    def as_nohup_does():
        signal.signal(signal.SIGHUP, signal.SIG_IGN)

    port = free_port()
    async with command("--port", str(port), str(folder_of_machine(tmp_path)), preexec_fn=as_nohup_does) as process:
        await first_line(process)
        await until(lambda: fake_docker.calls("exec"))  # the handlers are in place by now
        process.send_signal(signal.SIGHUP)
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.5):
                await process.wait()
        async with aiohttp.ClientSession() as client, client.get(f"http://127.0.0.1:{port}/api/stops") as response:
            assert response.status == 200
        process.send_signal(signal.SIGINT)
        assert (await finished(process))[0] == 0


async def test_failure_of_the_watcher_ends_the_tool(fake_docker, tmp_path, monkeypatch, caplog, capsys):
    def broken(self, line):
        raise RuntimeError("broken on purpose")

    monkeypatch.setattr(Session, "feed", broken)
    fake_docker.lines(HELLO)
    async with asyncio.timeout(10):
        code = await tool.serve(load_equipment(folder_of_machine(tmp_path)), free_port())
    assert code == 1
    assert "broken on purpose" in caplog.text
    assert "終了します" in capsys.readouterr().err
    assert all(is_gone(each["pid"]) for each in fake_docker.calls("exec"))
