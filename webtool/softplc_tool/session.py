# SPDX-License-Identifier: Apache-2.0
"""What the tool knows about the PLC: its state now, its stops, and the record around them."""

import logging
import time
from collections.abc import Iterable
from dataclasses import dataclass

from .archive import Archive, Keeper
from .clock import Clock
from .timeline import SCAN, STATE_NUMBERS, BadLine, Timeline, whole
from .watcher import Connection

MAX_STOPS = 200
# What is saved of a stop, and kept once its PLC is gone.
KEPT_BEFORE_US = 10_000_000
KEPT_AFTER_US = 5_000_000

# Not the settings and devices: a clip may be written to a file.
_CLIP_HELLO = ("boot", "cycle_us", "input_bytes", "output_bytes", "steps", "conds", "causes")
_STATUS_TYPES = ("waiting", "error")  # these are for the Watcher
_KIND, _AFTER = 3, 7  # where an event has them
_log = logging.getLogger(__name__)


@dataclass
class _Run:
    """One start of the PLC."""

    hello: dict  # the part that goes into a clip
    timeline: Timeline
    clock: Clock
    ran_at: int = -1  # the newest scan that is known not to be of a stop

    @property
    def boot(self) -> str:
        return self.hello["boot"]

    def clip(self, key: str | None, stop: dict | None, from_us: int, to_us: int) -> dict:
        clip = {"v": 1, "key": key, "hello": self.hello, "stop": stop,
                "segments": self.timeline.window(from_us, to_us)}
        clock = self.clock.between(from_us, to_us)
        return clip if clock is None else {**clip, "clock": clock}


@dataclass
class _Stop:
    item: dict  # from _describe
    line: dict
    kept: dict | None = None  # the clip, once its PLC is gone


class Session:
    def __init__(self, archive: Archive | None = None) -> None:
        self.revision = 0  # of the stops the PLC has told of
        self.hello: dict | None = None
        self.state: dict | None = None
        self.state_received: float | None = None
        self.connection = Connection("connecting", "PLCにつないでいます")
        self._run: _Run | None = None
        self._stops: dict[str, _Stop] = {}  # oldest first
        # Those that are saved again when the record goes on, and whether all that is kept after them was there once.
        self._unfinished: dict[str, bool] = {}
        self._keeper = Keeper(archive, _describe)
        self._logged: set[str] = set()

    def set_connection(self, c: Connection) -> None:
        self.connection = c

    def feed(self, line: dict) -> None:
        """Takes one line of softplc-watch. One that cannot be used is skipped, and logged once per problem."""
        try:
            self._take(line)
        except BadLine as error:
            problem = str(error)
            if problem not in self._logged:
                self._logged.add(problem)
                _log.warning("skipping what cannot be used from softplc-watch: %s (type %.50r)",
                             problem, line.get("type"))

    def stops(self) -> list[dict]:
        """Newest first. "current": of the PLC that is connected now, stopped or not.

        "deleted": only the stop the PLC is standing in, as the page still has to explain it.
        """
        boot = self._run.boot if self._run else None
        saved, deleted = self._keeper.items()
        hidden = deleted - {self.standing}
        items = {**saved, **{key: stop.item for key, stop in self._stops.items()}}
        stops = [{**item, "current": item["boot"] == boot, "saved": key in saved, "deleted": key in deleted}
                 for key, item in items.items() if key not in hidden]
        return sorted(stops, key=_age_order, reverse=True)

    @property
    def standing(self) -> str | None:
        """The key of the stop the PLC is in now.

        None also while the state says "stopped" but the line of that stop is still to come: an older stop, after
        which the PLC went on, is not the one. The line can come before the state, too. Without any state the PLC
        does not scan, so it stands nowhere.
        """
        if self._run is None or self.state is None:
            return None
        own = [stop for stop in self._stops.values() if stop.item["boot"] == self._run.boot]
        newest = max(own, key=lambda stop: stop.line["serial"], default=None)
        return newest.item["key"] if newest and newest.line["scan"] > self._run.ran_at else None

    @property
    def saved_revision(self) -> int:
        """Changes with what is saved or deleted, and with archive_status()."""
        return self._keeper.revision

    def archive_status(self) -> dict:
        return self._keeper.status()

    def deleted(self) -> list[str]:
        """The keys of the stops deleted since the tool was started."""
        return sorted(self._keeper.items()[1])

    def clip(self, key: str, before_us: int, after_us: int) -> dict | None:
        """The record around a stop. That of an earlier PLC, or one that is only saved, has a fixed range."""
        if key in self._keeper.items()[1] and key != self.standing:
            return None
        stop = self._stops.get(key)
        if stop is None or stop.kept is not None:
            return self._keeper.fuller(key, stop and stop.kept)
        clip = self._keeper.timed(key, self._clip_now(key, stop, before_us, after_us))
        # The PLC may have dropped the changes around the stop since it was saved.
        is_saved_range = (before_us, after_us) == (KEPT_BEFORE_US, KEPT_AFTER_US)
        return self._keeper.fuller(key, clip) if is_saved_range else clip

    def delete(self, key: str) -> bool:
        """Until the tool ends, the stop is not listed or saved again. False if there is no such stop."""
        if not any(stop["key"] == key and not stop["deleted"] for stop in self.stops()):
            return False
        self._keeper.delete(key)
        return True

    def delete_all(self) -> None:
        self._keeper.delete_all(set(self._stops))

    def save_unfinished(self) -> None:
        """Saves what there is of the newest stops, as no more lines of their PLC will come."""
        for key in self._unfinished:
            self._keeper.save(self._clip_to_save(key))
        self._unfinished = {}

    def close(self) -> None:
        """Nobody will ask for anything any more. What is waiting is still saved or deleted, see wait_saved()."""
        self.save_unfinished()
        self._keeper.close()

    def wait_saved(self, seconds: float) -> None:
        """After close(), for this long at most: the disk may hang."""
        self._keeper.wait(seconds)

    def recent(self, before_us: int) -> dict | None:
        """The record up to the newest scan, or None before there is a PLC."""
        if self._run is None:
            return None
        newest = self._run.timeline.newest_us() or 0
        return self._run.clip(None, None, newest - before_us, newest)

    def _clip_now(self, key: str, stop: _Stop, before_us: int, after_us: int) -> dict:
        at = stop.line["mono_us"]
        return self._run.clip(key, stop.line, at - before_us, at + after_us)

    def _clip_to_save(self, key: str) -> dict:
        stop = self._stops[key]
        return stop.kept or self._clip_now(key, stop, KEPT_BEFORE_US, KEPT_AFTER_US)

    def _save_what_followed(self, now_us: int | None) -> None:
        """Saves the stops again once the PLC has gone on for long enough, or has ended (None).

        Then once more with the next line, as only that shows that no change is missing (see Timeline.prove).
        """
        for key, was_there in list(self._unfinished.items()):
            is_there = now_us is not None and now_us >= self._stops[key].line["mono_us"] + KEPT_AFTER_US
            if was_there:
                del self._unfinished[key]
            else:
                self._unfinished[key] = is_there
            if was_there or is_there or now_us is None:
                self._keeper.save(self._clip_to_save(key))

    def _take(self, line: dict) -> None:
        if line.get("v") != 1:
            raise BadLine("unknown version")
        kind = line.get("type")
        if kind in _STATUS_TYPES:
            return
        if kind == "hello":
            self._take_hello(line)
        elif kind not in ("events", "state", "stop", "stalled"):
            raise BadLine("unknown type")
        elif self._run is None:
            raise BadLine("no usable hello before it")
        elif kind == "events":
            self._run.timeline.add_events(line.get("items"), line.get("lost"))
            # It can have gone on for less than the time between two states.
            self._note_running(item[SCAN] for item in line["items"]
                               if item[_KIND] == "state" and item[_AFTER] != STATE_NUMBERS["stopped"])
        elif kind == "state":
            diag = _check_diag(line)
            whole(line.get("wall_us"), "wall_us")
            self._run.timeline.add_state(line)
            self._run.clock.note(line["mono_us"], line["wall_us"])
            if diag["state"] != "stopped":
                self._note_running([line["scan"]])
            self.state, self.state_received = line, time.monotonic()
            self._save_what_followed(line["mono_us"])
        elif kind == "stop":
            self._take_stop(self._run, line)
        else:  # stalled: written where the state would be, so the events before it are complete
            self._run.timeline.prove()
            self._save_what_followed(None)

    def _note_running(self, scans: Iterable[int]) -> None:
        self._run.ran_at = max((self._run.ran_at, *scans))

    def _take_hello(self, line: dict) -> None:
        try:
            run = _new_run(line)
        except BadLine:
            # What follows is of a PLC that cannot be told from the one before.
            self._change_run(None)
            self.hello = None
            raise
        if self._run is None or run.boot != self._run.boot:
            self._change_run(run)
        self.hello = line

    def _change_run(self, run: _Run | None) -> None:
        boots = {each.boot for each in (self._run, run) if each}
        if self._run is not None:
            self._run.timeline.close()
        for key, stop in self._stops.items():
            if stop.kept is None:
                stop.kept = self._clip_now(key, stop, KEPT_BEFORE_US, KEPT_AFTER_US)
        self.save_unfinished()
        if any(stop.item["boot"] in boots for stop in self._stops.values()):
            self.revision += 1  # "current" changes
        self._run = run
        self.state = self.state_received = None

    def _take_stop(self, run: _Run, line: dict) -> None:
        _check_diag(line)
        key = f"{run.boot}-{whole(line.get('serial'), 'serial')}"
        whole(line.get("wall_us"), "wall_us")
        if key in self._stops:
            return
        run.timeline.add_state(line)
        run.clock.note(line["mono_us"], line["wall_us"])
        self._stops[key] = _Stop(_describe(run.hello, line), line)
        if len(self._stops) > MAX_STOPS:
            oldest = next(iter(self._stops))
            del self._stops[oldest]
            self._unfinished.pop(oldest, None)
        self._unfinished[key] = False
        self._keeper.save(self._clip_to_save(key))
        self.revision += 1


def _new_run(hello: dict) -> _Run:
    boot = hello.get("boot")
    if not isinstance(boot, str) or not boot:
        raise BadLine("bad boot")
    if whole(hello.get("cycle_us"), "cycle_us") == 0:
        raise BadLine("bad cycle_us")
    for name in ("steps", "conds", "causes"):
        if not isinstance(hello.get(name), list):
            raise BadLine(f"bad {name}")
    return _Run({name: hello.get(name) for name in _CLIP_HELLO}, Timeline(hello), Clock(hello))


def _check_diag(line: dict) -> dict:
    """The diag of a state or stop line, with what is read from it here in the right shape."""
    diag = line.get("diag")
    if not isinstance(diag, dict) or not isinstance(diag.get("conds"), list) \
            or not isinstance(diag.get("causes"), list):
        raise BadLine("bad diag")
    whole(diag.get("step"), "step")
    for cause in diag["causes"]:
        whole(cause, "cause")
    return diag


def _describe(hello: dict, stop: dict) -> dict:
    """What the history shows of a stop."""
    diag = stop["diag"]
    return {
        "key": f"{hello['boot']}-{stop['serial']}", "wall_us": stop["wall_us"],
        "step": _step_name(hello["steps"], diag["step"]),
        "causes": [_name(hello["causes"], cause, "text") for cause in diag["causes"]], "boot": hello["boot"],
    }


def _age_order(stop: dict) -> tuple:
    """Those of the connected PLC are the newest, whatever its clock says: its last stop has to be the first."""
    serial = int(stop["key"].rpartition("-")[2])
    return (stop["current"], serial if stop["current"] else stop["wall_us"], stop["boot"], serial)


def _step_name(steps: list, number: int) -> str:
    return _name(steps, number, "name") if number else "工程なし"


def _name(defs: list, number: int, field: str) -> str:
    """The name the program gave to a number, or the number where it gave none."""
    for each in defs:
        if isinstance(each, dict) and each.get("id") == number and isinstance(each.get(field), str) and each[field]:
            return each[field]
    return f"番号{number}"
