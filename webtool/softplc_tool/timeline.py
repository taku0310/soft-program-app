# SPDX-License-Identifier: Apache-2.0
"""Rebuilds the values at any recorded scan from the changes softplc-watch writes."""

from bisect import bisect_left, bisect_right
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from operator import itemgetter

# The numbers "state" events carry for the names "state" lines carry.
_STATE_NUMBERS = {"none": 0, "wait_link": 1, "running": 2, "stopped": 3}
_IMAGE_BYTES_MAX = 65536  # an offset has 16 bits
_BYTE_VALUES = 256
_EVENT_FIELDS = 8
_SCAN, _US = 1, 2  # where an event has them

# State lines come ten times a second for hours. For the time of a scan without changes, one a second is enough.
_MARK_SPACING_US = 1_000_000
_MARKS = 7200
_SNAPSHOT_EVENTS = 4096
_SEGMENTS = 1000

_Key = tuple[str, int]  # kind and offset
_Point = tuple[int, int]  # a scan and its time


class BadLine(ValueError):
    """A line that does not have the shape json_out.h promises. The text names the problem, without values."""


@dataclass(frozen=True)
class _Sample:
    """All values of one scan, from a state or stop line. None: a state this version does not know."""

    scan: int
    us: int
    values: dict[_Key, int | None]


def whole(value: object, name: str, limit: int | None = None) -> int:
    """value, if it is a whole number from 0, below the limit if there is one."""
    if type(value) is not int or value < 0 or (limit is not None and value >= limit):
        raise BadLine(f"bad {name}")
    return value


class _Segment:
    """Scans without a hole between them, from first to last."""

    def __init__(self, first: _Point, base: dict[_Key, int | None]) -> None:
        self.first = first
        self.last: _Point | None = None  # None: nothing is known to be complete yet
        self.proved: _Point | None = None  # up to here no event can be missing, see Timeline.prove
        self.base = base  # before events[0]; None is unknown
        self.events: list[list] = []
        self.last_event: _Point | None = None  # of any kind, also one that is not kept
        self.changed: dict[_Key, int] = {}  # the newest value of what has changed in here
        # What was unknown until a state line of that scan told it.
        self._told: dict[_Key, int] = {}
        # `changed` as it was before the first event of a scan, so that a window need not go through all events.
        self._snapshots: list[tuple[int, dict[_Key, int]]] = []
        self._since_snapshot = 0

    def reach(self, point: _Point) -> None:
        if self.last is None or point[0] > self.last[0]:
            self.last = point

    def note_event(self, point: _Point) -> None:
        if point[0] == self.first[0]:
            self.first = point  # the time of scan 0 was a guess until now
        self.last_event = point
        self.reach(point)

    def append(self, event: list) -> None:
        scan, key = event[_SCAN], (event[3], event[4])
        if self._since_snapshot >= _SNAPSHOT_EVENTS and self.events and self.events[-1][_SCAN] < scan:
            self._snapshots.append((scan, dict(self.changed)))
            self._since_snapshot = 0
        self._since_snapshot += 1
        if key not in self.changed:
            # Also over what a state line told: that line may have been newer than this event.
            self.base[key] = event[6]
            self._told.pop(key, None)
        self.changed[key] = event[7]
        self.events.append(event)

    def take(self, sample: _Sample) -> None:
        """Learns from a state line, unless it shows a change whose event has not arrived."""
        if sample.scan < self.first[0]:
            return
        if (self.last_event is None or sample.scan >= self.last_event[0]) and not self._agrees(sample):
            return
        for key, value in sample.values.items():
            if self.base[key] is None and value is not None:
                self.base[key] = value
                self._told[key] = sample.scan
        self.reach((sample.scan, sample.us))

    def _agrees(self, sample: _Sample) -> bool:
        for key, value in sample.values.items():
            now = self.changed.get(key, self.base[key])
            if now is not None and value is not None and now != value:
                return False
        return True

    def end_at(self, point: _Point) -> None:
        self.last = point
        del self.events[bisect_right(self.events, point[0], key=itemgetter(_SCAN)):]
        for key, scan in self._told.items():
            if scan > point[0]:
                self.base[key] = None

    def drop_oldest(self, count: int) -> None:
        dropped = self.events[:count]
        self.base.update(_values_after(dropped))
        del self.events[:count]
        self.first = (dropped[-1][_SCAN], dropped[-1][_US])
        # One of the first scan itself would undo the part of it that is in the base now.
        self._snapshots = [snapshot for snapshot in self._snapshots if snapshot[0] > self.first[0]]

    def cut(self, first: _Point, last: _Point) -> dict:
        """The part between two scans of this segment, both included, for the page."""
        start = bisect_left(self.events, first[0], key=itemgetter(_SCAN))
        values, done = dict(self.base), 0
        at = bisect_right(self._snapshots, first[0], key=itemgetter(0))
        if at:
            scan, changed = self._snapshots[at - 1]
            values.update(changed)
            done = bisect_left(self.events, scan, key=itemgetter(_SCAN))
        values.update(_values_after(self.events[done:start]))
        return {
            "from_scan": first[0], "to_scan": last[0], "from_us": first[1], "to_us": last[1],
            "base": {
                "i": [value for (kind, _), value in values.items() if kind == "I"],
                "q": [value for (kind, _), value in values.items() if kind == "Q"],
                "step": values["step", 0], "state": values["state", 0],
            },
            "events": self.events[start:bisect_right(self.events, last[0], key=itemgetter(_SCAN))],
        }


class Timeline:
    """The changes of one run of the PLC. What was lost in between is in no segment."""

    def __init__(self, hello: dict, max_events: int = 100_000) -> None:
        self._sizes = {
            "I": whole(hello.get("input_bytes"), "input_bytes", _IMAGE_BYTES_MAX + 1),
            "Q": whole(hello.get("output_bytes"), "output_bytes", _IMAGE_BYTES_MAX + 1),
        }
        self._max_events = max_events
        self._seq = 0  # of the newest event
        self._newest: _Sample | None = None
        self._unreadable = False  # an event since the last good one
        self._marks: deque[_Point] = deque(maxlen=_MARKS)
        # Before event 1 everything is 0. Scan 0 comes just after the start.
        start = (0, whole(hello.get("start_mono_us"), "start_mono_us"))
        self._segments = [_Segment(start, self._image(0))]

    def add_events(self, items: list[list], lost: int) -> None:
        """Adds what is new, then raises BadLine if there was a bad item, which leaves a gap.

        A gap is seen by the numbers of the events. `lost` cannot tell: after a
        new connection it also counts events that are here already.
        """
        if not isinstance(items, list):
            self._unreadable = True
            raise BadLine("bad items")
        problem = None
        for item in items:
            try:
                self._add_event(item)
            except BadLine as error:
                problem = error
                self._unreadable = True
        self._forget_oldest()
        self._take_newest()
        if problem is not None:
            raise problem

    def add_state(self, state: dict) -> None:
        """Takes a state or a stop line. It can be newer than the events so far."""
        sample = self._sample(state)
        if self._newest is not None and sample.scan < self._newest.scan:
            return
        if state.get("type") == "state":
            self.prove()
        self._newest = sample
        if not self._marks or (sample.scan > self._marks[-1][0] and
                               sample.us >= self._marks[-1][1] + _MARK_SPACING_US):
            self._marks.append((sample.scan, sample.us))
        self._take_newest()

    def close(self) -> None:
        """No more lines will come. What is not proved is dropped, as nothing can correct it any more."""
        self._end_segment()

    def _take_newest(self) -> None:
        # After an unreadable event, what a state line shows says nothing about the scans before it.
        if self._newest is not None and not self._unreadable:
            self._segments[-1].take(self._newest)

    def newest_us(self) -> int | None:
        """The time of the newest recorded scan."""
        return max((segment.last[1] for segment in self._segments if segment.last), default=None)

    def window(self, from_us: int, to_us: int) -> list[dict]:
        """The segments between two times, both included. Without changes, the scan at a time is an estimate."""
        found = []
        for segment in self._segments:
            if segment.last is None or segment.last[1] < from_us or segment.first[1] > to_us:
                continue
            first, last = segment.first, segment.last
            if from_us > first[1]:
                first = _at_time(*self._around(segment, from_us, 1, bisect_left), from_us, up=True)
            if to_us < last[1]:
                last = _at_time(*self._around(segment, to_us, 1, bisect_right), to_us, up=False)
            if first[0] <= last[0]:
                found.append(segment.cut(first, last))
        return found

    def _image(self, value: int | None) -> dict[_Key, int | None]:
        keys = [(kind, offset) for kind, size in self._sizes.items() for offset in range(size)]
        return dict.fromkeys([*keys, ("step", 0), ("state", 0)], value)

    def _add_event(self, item: object) -> None:
        if not isinstance(item, list) or len(item) < _EVENT_FIELDS:
            raise BadLine("bad event")
        seq = whole(item[0], "event number")
        if seq <= self._seq:
            return
        point = (whole(item[_SCAN], "event scan"), whole(item[_US], "event time"))
        kept = self._is_kept(item)
        segment = self._segments[-1]
        if segment.last_event is not None and (point[0] < segment.last_event[0] or point[1] < segment.last_event[1]):
            raise BadLine("event out of order")
        if seq != self._seq + 1:
            self._end_segment()
            segment = _Segment(point, self._image(None))
            self._segments.append(segment)
        self._seq = seq
        self._unreadable = False
        segment.note_event(point)
        if kept:
            segment.append(item)

    def _is_kept(self, item: list) -> bool:
        """False for a kind this version does not know."""
        kind = item[3]
        if kind in ("I", "Q"):
            whole(item[4], "event offset", self._sizes[kind])
            limit = _BYTE_VALUES
        elif kind in ("step", "state"):
            whole(item[4], "event offset", 1)
            limit = None
        else:
            return False
        whole(item[6], "event value", limit)
        whole(item[7], "event value", limit)
        return True

    def prove(self) -> None:
        """A state line, or "stalled" in its place, has come: no event is missing up to the state or stop line before it.

        In each pass softplc-watch reads the stops, then the events until there
        are no more, then the state, and the PLC publishes the events of a scan
        before its stop and its state. So the events up to a stop are in by the
        state line of the same pass, those up to a state only by that of the
        next. Whatever was overwritten shows as a gap before that line.
        """
        segment, newest = self._segments[-1], self._newest
        if newest is None or self._unreadable or segment.last is None:
            return
        # Beyond the last scan it disagreed with the events, so something is wrong with them.
        if segment.first[0] <= newest.scan <= segment.last[0]:
            segment.proved = (newest.scan, newest.us)

    def _end_segment(self) -> None:
        """Ends the newest segment before a gap, or for good."""
        segment = self._segments[-1]
        # Of the scan of the last event, some changes may be among the lost.
        end = segment.last_event[0] - 1 if segment.last_event else -1
        if segment.proved is not None and segment.proved[0] > end:
            segment.end_at(segment.proved)
            return
        if end < segment.first[0]:
            self._segments.pop()
            return
        low, high = self._around(segment, end, 0, bisect_right)
        segment.end_at((end, _time_of(low, high, end)))

    def _around(self, segment: _Segment, value: int, axis: int, find: Callable) -> tuple[_Point, _Point]:
        """The scans with a known time on both sides of a scan (axis 0) or a time (axis 1) inside the segment."""
        below, above = [], []
        ends = (segment.first, segment.last)
        for points, column in ((ends, axis), (self._marks, axis), (segment.events, axis + _SCAN)):
            at = find(points, value, key=itemgetter(column))
            scan = column - axis
            if at > 0:
                below.append(tuple(points[at - 1][scan:scan + 2]))
            if at < len(points):
                above.append(tuple(points[at][scan:scan + 2]))
        return max(below), min(above)

    def _forget_oldest(self) -> None:
        excess = sum(len(segment.events) for segment in self._segments) - self._max_events
        while excess > 0:
            oldest = self._segments[0]
            count = min(excess, len(oldest.events))
            if count == len(oldest.events) and len(self._segments) > 1:
                del self._segments[0]
            else:
                oldest.drop_oldest(count)
            excess -= count
        del self._segments[:-_SEGMENTS]

    def _sample(self, line: dict) -> _Sample:
        diag = line.get("diag")
        if not isinstance(diag, dict):
            raise BadLine("bad diag")
        values: dict[_Key, int | None] = {}
        for kind, name in (("I", "i"), ("Q", "q")):
            values.update(((kind, offset), value) for offset, value in enumerate(self._bytes(line.get(name), kind)))
        values["step", 0] = whole(diag.get("step"), "step")
        state = diag.get("state")
        if isinstance(state, str):
            values["state", 0] = _STATE_NUMBERS.get(state)
        else:  # a state without a name comes as its number
            values["state", 0] = whole(state, "state")
        return _Sample(whole(line.get("scan"), "scan"), whole(line.get("mono_us"), "mono_us"), values)

    def _bytes(self, text: object, kind: str) -> bytes:
        size = self._sizes[kind]
        if isinstance(text, str) and len(text) == 2 * size:
            try:
                found = bytes.fromhex(text)
            except ValueError:
                found = b""
            if len(found) == size:  # fromhex skips blanks
                return found
        raise BadLine(f"bad {kind} image")


def _values_after(events: Iterable[list]) -> dict[_Key, int]:
    return {(event[3], event[4]): event[7] for event in events}


def _at_time(low: _Point, high: _Point, us: int, up: bool) -> _Point:
    """The scan at a time between two known ones, or else the next (up) or the one before, and its time."""
    scans, span = high[0] - low[0], high[1] - low[1]
    if scans <= 0 or span <= 0:
        return high if up else low
    ahead = (us - low[1]) * scans
    scan = low[0] + (-(-ahead // span) if up else ahead // span)
    return scan, _time_of(low, high, scan)


def _time_of(low: _Point, high: _Point, scan: int) -> int:
    return low[1] + (scan - low[0]) * (high[1] - low[1]) // max(high[0] - low[0], 1)
