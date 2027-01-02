# SPDX-License-Identifier: Apache-2.0
"""What is done with a clip, the record around a stop, before it goes into a file and after. Uses no files itself."""

import json
import re
from bisect import bisect_right
from collections.abc import Iterator
from operator import itemgetter

from .timeline import BYTE_VALUES, EVENT_FIELDS, IMAGE_BYTES_MAX, SCAN, US, time_of

KEY = "[0-9a-f]{16}-[0-9]{1,20}"  # the boot and the serial of a stop

_COUNT_END = 2**64
_TIME_END = 2**63 // 1000 + 1  # whole microseconds of a time that json_out.c has in nanoseconds
_BOOT = re.compile("[0-9a-f]{16}")
_HEX_DIGITS = set("0123456789abcdefABCDEF")

# The types of the fields. A number is a count, a "time" or a "duration", which can be negative.
# A "name" comes as its number where softplc-watch knows no name.
_STEP = {"id": int, "name": str, "limit_us": "duration"}
_COND = {"id": int, "name": str, "required": str}
_CAUSE = {"id": int, "text": str, "recovery": str}
_HELLO = {"boot": str, "cycle_us": int, "input_bytes": int, "output_bytes": int,
          "steps": list, "conds": list, "causes": list}
_STOP = {"serial": int, "scan": int, "mono_us": "time", "wall_us": "time", "i": str, "q": str, "diag": dict}
_DIAG = {"state": "name", "step": int, "in_step_us": "duration", "conds": list, "causes": list}
_COND_VALUE = {"id": int, "kind": "name", "group": int, "ok": bool, "value": str}
_SEGMENT = {"from_scan": int, "to_scan": int, "from_us": "time", "to_us": "time", "base": dict, "events": list}
_NUMBERS = {int: range(_COUNT_END), "time": range(_TIME_END), "duration": range(1 - _TIME_END, _TIME_END)}


def encode(clip: dict) -> bytes:
    return json.dumps(clip, separators=(",", ":")).encode()


# --- making a clip smaller ---


def trim(clip: dict, max_events: int) -> dict:
    """The clip with the changes nearest to the stop. What it leaves out is in no segment, so it is not recorded."""
    events = [event for segment in clip["segments"] for event in segment["events"]]
    if len(events) <= max_events:
        return clip
    stop = clip["stop"]
    low, high = _nearest(events, stop["scan"], max_events)
    segments, start = [], 0
    for segment in clip["segments"]:
        count = len(segment["events"])
        low_here, high_here = (min(max(at - start, 0), count) for at in (low, high))
        segments.append(_part(segment, low_here, high_here, (stop["scan"], stop["mono_us"])))
        start += count
    return {**clip, "segments": [segment for segment in segments if segment]}


def _nearest(events: list[list], scan: int, count: int) -> tuple[int, int]:
    """Where the events nearest to the scan begin and end. Those of the scan itself come first."""
    middle = bisect_right(events, scan, key=itemgetter(SCAN))
    low = high = middle
    while high - low < count:
        if high == len(events) or (low > 0 and scan - events[low - 1][SCAN] <= events[high][SCAN] - scan):
            low -= 1
        else:
            high += 1
    # Without its last events, a scan would have wrong values. The first ones can go into the base.
    while middle < high < len(events) and events[high][SCAN] == events[high - 1][SCAN]:
        high -= 1
    return max(high - count, 0), high


def _part(segment: dict, low: int, high: int, stop: tuple[int, int]) -> dict | None:
    """The segment with only events[low:high], over all scans whose values are still known."""
    events = segment["events"]
    part = {**segment, "events": events[low:high]}
    if low:
        base = segment["base"]
        base = {**base, "i": list(base["i"]), "q": list(base["q"])}
        for _, _, _, kind, offset, _, _, after, *_ in events[:low]:
            if kind in ("I", "Q"):
                base[kind.lower()][offset] = after
            else:
                base[kind] = after
        part.update(base=base, from_scan=events[low - 1][SCAN], from_us=events[low - 1][US])
    if high < len(events):
        last = events[high][SCAN] - 1
        if last < part["from_scan"]:
            return None
        known = [(part["from_scan"], part["from_us"]), *((event[SCAN], event[US]) for event in events[low:high][-1:])]
        if part["from_scan"] <= stop[0] <= last:
            known.append(stop)
        part.update(to_scan=last, to_us=time_of(max(known), (events[high][SCAN], events[high][US]), last))
    return part


# --- comparing two clips of the same stop ---


def covered(clip: dict) -> tuple[int, int]:
    """How much a clip tells: scans, then values that are not unknown."""
    segments = clip["segments"]
    unknown = sum(value is None for segment in segments for value in _base_values(segment))
    return sum(segment["to_scan"] - segment["from_scan"] + 1 for segment in segments), -unknown


def covers(clip: dict, other: dict) -> bool:
    """Whether the clip tells all that the other does. One with images of other sizes tells nothing of the same."""
    if any(clip["hello"][name] != other["hello"][name] for name in ("input_bytes", "output_bytes")):
        return True
    # Where nothing changed, the ends of a segment are estimates and can differ by a scan.
    slack = 2 * clip["hello"]["cycle_us"]
    return all(any(_tells(segment, part, slack) for segment in clip["segments"]) for part in other["segments"])


def _tells(segment: dict, part: dict, slack: int) -> bool:
    if segment["from_us"] > part["from_us"] + slack or segment["to_us"] < part["to_us"] - slack:
        return False
    return not any(ours is None and theirs is not None
                   for ours, theirs in zip(_base_values(segment), _base_values(part), strict=True))


def _base_values(segment: dict) -> Iterator[int | None]:
    base = segment["base"]
    yield from base["i"]
    yield from base["q"]
    yield base["step"]
    yield base["state"]


def with_times_of(clip: dict, other: dict) -> dict:
    """The clip with what another of the same stop knows of the time of day.

    A tool that was opened later has not heard the lines from which the other knows it.
    """
    if "clock" not in clip:
        return clip  # it knows the time everywhere
    return {**clip, "clock": [list(point) for point in sorted({**_times(other), **_times(clip)}.items())]}


def _times(clip: dict) -> dict[int, int]:
    """The time of day at some times of the PLC's clock. Without a "clock", both went alike in the whole clip."""
    if "clock" in clip:
        return dict(clip["clock"])
    stop, segments = clip["stop"], clip["segments"]
    ends = [segments[0]["from_us"], segments[-1]["to_us"]] if segments else []
    return {us: us - stop["mono_us"] + stop["wall_us"] for us in (*ends, stop["mono_us"])}


# --- checking a clip ---


def decode(data: bytes) -> object:
    # The format has no fractions, and the page could not read an infinite number.
    return json.loads(data.decode(), parse_float=_no_fraction, parse_constant=_no_fraction)


def _no_fraction(text: str) -> None:
    raise ValueError("not a whole number")


def _require(good: bool, name: str) -> None:
    if not good:
        raise ValueError(f"bad {name}")


def _check_fields(value: object, types: dict[str, type | str], name: str) -> None:
    _require(type(value) is dict, name)
    for field, wanted in types.items():
        found = value.get(field)
        if wanted == "name":
            wanted = int if type(found) is int else str
        numbers = _NUMBERS.get(wanted)
        _require(type(found) is wanted if numbers is None else type(found) is int and found in numbers,
                 f"{name} {field}")


def check_clip(clip: object, key: str) -> None:
    """Raises ValueError for what the tool or the page could not use: anyone can have edited a file."""
    _check_fields(clip, {"v": int, "key": str, "hello": dict, "stop": dict, "segments": list}, "clip")
    _require(clip["v"] == 1, "version")
    hello, stop = clip["hello"], clip["stop"]
    _check_fields(hello, _HELLO, "hello")
    sizes = {"I": hello["input_bytes"], "Q": hello["output_bytes"]}
    _require(max(sizes.values()) <= IMAGE_BYTES_MAX and hello["cycle_us"] > 0, "hello")
    for name, types in (("steps", _STEP), ("conds", _COND), ("causes", _CAUSE)):
        for each in hello[name]:
            _check_fields(each, types, name)
    _check_stop(stop, sizes)
    _require(bool(_BOOT.fullmatch(hello["boot"])) and key == clip["key"] == f"{hello['boot']}-{stop['serial']}", "key")
    last = (-1, 0)
    for segment in clip["segments"]:
        last = _check_segment(segment, sizes, last)
    # Only there if the time of day jumped: see clock.py.
    if "clock" in clip:
        _check_clock(clip["clock"])


def _check_clock(clock: object) -> None:
    _require(type(clock) is list, "clock")
    last = -1
    for point in clock:
        _require(type(point) is list and [type(each) for each in point] == [int, int], "clock")
        _require(last < point[0] and all(each in _NUMBERS["time"] for each in point), "clock")
        last = point[0]


def _check_stop(stop: dict, sizes: dict[str, int]) -> None:
    _check_fields(stop, _STOP, "stop")
    for kind, text in (("I", stop["i"]), ("Q", stop["q"])):
        _require(len(text) == 2 * sizes[kind] and set(text) <= _HEX_DIGITS, "stop image")
    diag = stop["diag"]
    _check_fields(diag, _DIAG, "diag")
    for cond in diag["conds"]:
        _check_fields(cond, _COND_VALUE, "condition")
    _require(all(type(cause) is int and 0 <= cause < _COUNT_END for cause in diag["causes"]), "causes")


def _check_segment(segment: object, sizes: dict[str, int], last: tuple[int, int]) -> tuple[int, int]:
    """last is the end of the segment before. Returns the end of this one."""
    _check_fields(segment, _SEGMENT, "segment")
    base = segment["base"]
    for kind in ("I", "Q"):
        image = base.get(kind.lower())
        _require(type(image) is list and len(image) == sizes[kind], "base")
        _require(all(value is None or (type(value) is int and 0 <= value < BYTE_VALUES) for value in image), "base")
    for name in ("step", "state"):
        _require(base.get(name, "") is None or (type(base.get(name)) is int and 0 <= base[name] < _COUNT_END), "base")
    scan, us = segment["from_scan"], segment["from_us"]
    _require(last[0] < scan and last[1] <= us, "order of segments")
    limits = {("I", offset): BYTE_VALUES for offset in range(sizes["I"])}
    limits.update({("Q", offset): BYTE_VALUES for offset in range(sizes["Q"])})
    limits.update({("step", 0): _COUNT_END, ("state", 0): _COUNT_END})
    whole = {int}
    for event in segment["events"]:
        _require(type(event) is list and len(event) >= EVENT_FIELDS, "event")
        seq, at, at_us, kind, offset, size, before, after = event[:EVENT_FIELDS]
        # One check for all of them: there can be a million events at the start of the tool.
        if {type(seq), type(at), type(at_us), type(offset), type(size), type(before), type(after)} != whole \
                or type(kind) is not str or at < scan or at_us < us \
                or not (0 <= before < limits.get((kind, offset), 0) and 0 <= after < limits[kind, offset]):
            raise ValueError("bad event")
        scan, us = at, at_us
    end = segment["to_scan"], segment["to_us"]
    _require(scan <= end[0] and us <= end[1], "end of a segment")
    return end
