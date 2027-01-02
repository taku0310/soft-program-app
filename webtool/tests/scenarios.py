# SPDX-License-Identifier: Apache-2.0
"""Makes the lines of softplc-watch for the tests of the pages: a PLC that goes on scanning."""

import json
import threading
from pathlib import Path

BOOT = "00000000000000a1"
CYCLE_US = 10_000
START_MONO_US = 50_000_000
# Scan 41 is at 2026-12-30 13:42:07.310 in Japan.
START_WALL_US = 1_798_605_727_310_000 - 41 * CYCLE_US

# As in the configuration file, columns single-spaced.
DEVICE_COLUMNS = "151 150 100 2 2 10000 2 hold"
STEPS = [{"id": 1, "name": "準備", "limit_us": 0}, {"id": 2, "name": "確認待ち", "limit_us": 300_000}]
CONDS = [
    {"id": 1, "name": "確認", "required": "ON"},
    {"id": 2, "name": "リモートI/O接続", "required": "接続中"},
    {"id": 3, "name": "停止ボタン解除", "required": "ON"},
]
CAUSES = [
    {"id": 1, "text": "時間切れ", "recovery": "再起動する"},
    {"id": 2, "text": "停止ボタンが押された", "recovery": "ボタンを戻してから、再起動する"},
]
_STATE_NUMBERS = {"none": 0, "wait_link": 1, "running": 2, "stopped": 3}


def _number(state: str | int) -> int:
    """softplc-watch writes a state without a name as its number."""
    return _STATE_NUMBERS.get(state, state)


def hello(**changes) -> dict:
    return {
        "v": 1, "type": "hello", "instance": "test", "boot": BOOT, "start_mono_us": START_MONO_US,
        "start_wall_us": START_WALL_US, "cycle_us": CYCLE_US, "input_bytes": 3, "output_bytes": 2, "vars": [],
        "steps": STEPS, "conds": CONDS, "causes": CAUSES, "settings": [],
        "devices": [f"192.0.2.10 {DEVICE_COLUMNS}"], **changes,
    }


def cond(number: int, value: str, ok: bool, kind: str = "advance", group: int = 0) -> dict:
    return {"id": number, "kind": kind, "group": group, "ok": ok, "value": value}


def diag(state: str, step: int = 0, in_step_us: int = 0, conds=(), causes=()) -> dict:
    return {"state": state, "step": step, "in_step_us": in_step_us, "conds": list(conds), "causes": list(causes)}


CONNECTED = cond(2, "接続中", True, "keep")
WAITING = [cond(1, "OFF", False), CONNECTED]
RUNNING = diag("running", 2, 120_000, WAITING)
STOPPED = diag("stopped", 2, 310_007, WAITING, [1])


class Plc:
    """Appends to the file the fake `docker` follows. The events always match the state and stop lines."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.RLock()
        self._ended = threading.Event()
        self._thread: threading.Thread | None = None
        self.boot(None)

    def boot(self, first: dict | None, **state) -> None:
        """A new start of the PLC, with this hello."""
        with self._lock:
            self.scan = 0
            self._seq = self._serial = 0
            self._moved_us = 0
            self.now = {"i": bytes(3), "q": bytes(2), "io_fault_run": 0, "diag": diag("none"), **state}
            self._told = {"I": bytes(len(self.now["i"])), "Q": bytes(len(self.now["q"])), "step": 0, "state": 0}
            if first:
                self.write(first)

    def begin(self, first: dict | None = None, **state) -> None:
        """What the file starts with."""
        with self._lock:
            self._path.write_text("#follow\n")
            self.boot(first or hello(), **{"i": b"\x01\x01\x00", "diag": RUNNING, **state})
            self.tick(0)

    def write(self, *lines: dict) -> None:
        with self._lock, self._path.open("a") as file:
            file.write("".join(json.dumps(line) + "\n" for line in lines))

    def set(self, **state) -> None:
        with self._lock:
            self.now.update(state)
            self.tick(1)

    def tick(self, scans: int = 10) -> None:
        """The events and the state of a later scan."""
        with self._lock:
            self.scan += scans
            self.write(*self._events(), self._line("state"))

    def stop(self, scan: int | None = None, **state) -> None:
        """Stops at a scan, one after the last unless given. In the order softplc-watch writes: the stop first."""
        with self._lock:
            self.scan = self.scan + 1 if scan is None else scan
            self.now.update({"diag": STOPPED, **state})
            self.write(self._stop_line(), *self._events(), self._line("state"))

    def stop_after_the_stops_were_read(self, **state) -> dict:
        """Stops while softplc-watch is between reading the stops and the state. Returns the line that is still to come."""
        with self._lock:
            self.scan += 1
            self.now.update({"diag": STOPPED, **state})
            self.write(*self._events(), self._line("state"))
            return self._stop_line()

    def move_clock(self, hours: float) -> None:
        """The time of day jumps, as after the computer slept. The PLC's own clock does not."""
        with self._lock:
            self._moved_us += int(hours * 3_600_000_000)

    def lose(self, scans: int, events: int = 5, **state) -> None:
        """Changes that are overwritten before anyone reads them. The next event shows the hole."""
        with self._lock:
            self.scan += scans
            self._seq += events
            self.now.update(state)
            self._told = {"I": self.now["i"], "Q": self.now["q"], "step": self.now["diag"]["step"],
                          "state": _number(self.now["diag"]["state"])}

    def run(self) -> None:
        """Goes on scanning, with a state every 100 ms as softplc-watch writes it."""
        self._ended.clear()
        self._thread = threading.Thread(target=self._go_on, daemon=True)
        self._thread.start()

    def pause(self) -> None:
        self._ended.set()
        if self._thread:
            self._thread.join()

    def _go_on(self) -> None:
        while not self._ended.wait(0.1):
            self.tick()

    def _stop_line(self) -> dict:
        self._serial += 1
        return {**self._line("stop"), "serial": self._serial}

    def _line(self, kind: str) -> dict:
        at = self.scan * CYCLE_US
        return {
            "v": 1, "type": kind, "scan": self.scan, "mono_us": START_MONO_US + at,
            "wall_us": START_WALL_US + at + self._moved_us,
            **self.now, "i": self.now["i"].hex(), "q": self.now["q"].hex(),
            "stats": {"scans": self.scan + 1, "overruns": 0, "io_faults": 0, "last_scan_us": 900,
                      "max_scan_us": 5200, "last_jitter_us": 57, "max_jitter_us": 121},
        }

    def _events(self) -> list[dict]:
        """One line with what has changed since the last call, or none."""
        items = []
        for kind in ("I", "Q"):
            new = self.now[kind.lower()]
            for offset, (before, after) in enumerate(zip(self._told[kind], new, strict=True)):
                if before != after:
                    items.append(self._event(kind, offset, 1, before, after))
            self._told[kind] = new
        for kind, new in (("step", self.now["diag"]["step"]), ("state", _number(self.now["diag"]["state"]))):
            if self._told[kind] != new:
                items.append(self._event(kind, 0, 2 if kind == "step" else 4, self._told[kind], new))
            self._told[kind] = new
        return [{"v": 1, "type": "events", "lost": 0, "items": items}] if items else []

    def _event(self, kind: str, offset: int, size: int, before: int, after: int) -> list:
        self._seq += 1
        return [self._seq, self.scan, START_MONO_US + self.scan * CYCLE_US, kind, offset, size, before, after]
