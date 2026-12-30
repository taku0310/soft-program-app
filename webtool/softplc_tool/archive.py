# SPDX-License-Identifier: Apache-2.0
"""Keeps the record of each stop in a file, so that it outlives the PLC and the tool."""

import errno
import json
import os
import re
import secrets
import stat
import threading
import time
import zlib
from bisect import bisect_right
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from functools import partial
from itertools import takewhile
from operator import itemgetter
from pathlib import Path

from .timeline import time_of

HOME_VARIABLE = "SOFTPLC_TOOL_HOME"
KEY = "[0-9a-f]{16}-[0-9]{1,20}"  # the boot and the serial of a stop
_KEY = re.compile(KEY)
_FILE = re.compile(rf"({KEY})\.json")
_DRAFT = re.compile(rf"\.{KEY}\.[0-9a-f]{{8}}\.tmp")
_DRAFT_SECONDS = 3600  # older than this, it was left behind by a tool that was killed
_FILE_BYTES = 8_000_000  # about 0.3 MB is usual

# A link in the place of a folder or a file must not lead the tool elsewhere.
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_WRITE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
_READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK  # a pipe would block without the last

_NUMBER_END = 2**53  # the page reads whole numbers exactly only below this
_SERIAL_END = 10**20
_BYTE_VALUES = 256
_IMAGE_BYTES_MAX = 65536
_EVENT_FIELDS = 8
_SCAN, _US = 1, 2  # where an event has them
_BOOT = re.compile("[0-9a-f]{16}")
_HEX_DIGITS = set("0123456789abcdefABCDEF")
_STEP = {"id": int, "name": str, "limit_us": int}
_COND = {"id": int, "name": str, "required": str}
_CAUSE = {"id": int, "text": str, "recovery": str}
_HELLO = {"boot": str, "cycle_us": int, "input_bytes": int, "output_bytes": int,
          "steps": list, "conds": list, "causes": list}
_STOP = {"scan": int, "mono_us": int, "wall_us": int, "i": str, "q": str, "diag": dict}
_DIAG = {"state": str, "step": int, "in_step_us": int, "conds": list, "causes": list}
_COND_VALUE = {"id": int, "kind": str, "group": int, "ok": bool, "value": str}
_SEGMENT = {"from_scan": int, "to_scan": int, "from_us": int, "to_us": int, "base": dict, "events": list}


def archive_folder(equipment_id: str) -> Path:
    home = os.environ.get(HOME_VARIABLE)
    return (Path(home) if home else Path.home() / ".softplc-tool") / equipment_id / "stops"


class Archive:
    """The files of one machine, <key>.json each. Every method can raise OSError, and can take long."""

    def __init__(self, folder: Path, max_files: int = 200, max_events: int = 5000) -> None:
        self.folder = folder
        self.max_events = max_events
        self._max_files = max_files
        self._times: dict[str, int | None] = {}  # of the stop in each file that was read or written; None: damaged

    def save(self, clip: dict) -> None:
        """Writes the clip in place of any with the same key, then deletes the oldest stops beyond the limit."""
        name = _file_name(clip["key"])
        data = encode(trim(clip, self.max_events))
        if len(data) > _FILE_BYTES:
            raise OSError(errno.EFBIG, os.strerror(errno.EFBIG))
        for each in reversed(list(takewhile(lambda path: not os.path.lexists(path),
                                            (self.folder, *self.folder.parents)))):
            each.mkdir(0o700, exist_ok=True)
        with self._opened() as folder:
            draft = f".{clip['key']}.{secrets.token_hex(4)}.tmp"
            file = os.open(draft, _WRITE_FLAGS, 0o600, dir_fd=folder)
            try:
                with open(file, "wb") as stream:
                    stream.write(data)
                    stream.flush()
                    os.fsync(file)
                os.replace(draft, name, src_dir_fd=folder, dst_dir_fd=folder)
            except OSError:
                with suppress(OSError):
                    os.unlink(draft, dir_fd=folder)
                raise
        self._times[clip["key"]] = clip["stop"]["wall_us"]
        self._delete_oldest()

    def load(self) -> tuple[list[dict], int]:
        """The clips, newest stop first, and how many files are damaged."""
        clips, damaged = [], 0
        for key in self.keys():
            with suppress(FileNotFoundError):
                clip = self.read(key)
                if clip is None:
                    damaged += 1
                else:
                    clips.append(clip)
        return sorted(clips, key=lambda clip: clip["stop"]["wall_us"], reverse=True), damaged

    def keys(self) -> list[str]:
        """Those there is a file for, the one written last first."""
        found = []
        try:
            with self._opened() as folder, os.scandir(folder) as entries:
                for entry in entries:
                    if name := _FILE.fullmatch(entry.name):
                        with suppress(FileNotFoundError):
                            found.append((entry.stat(follow_symlinks=False).st_mtime_ns, name[1]))
        except FileNotFoundError:
            return []
        return [key for _, key in sorted(found, reverse=True)]

    def read(self, key: str) -> dict | None:
        """The clip in a file, or None if it is damaged. FileNotFoundError if there is no file."""
        try:
            clip = _decode(self._bytes_of(key))
            _check_clip(clip, key)
        except FileNotFoundError:
            raise
        except (OSError, ValueError, RecursionError):
            self._times[key] = None
            return None
        self._times[key] = clip["stop"]["wall_us"]
        return clip

    def delete(self, key: str) -> None:
        name = _file_name(key)
        with suppress(FileNotFoundError), self._opened() as folder:
            os.unlink(name, dir_fd=folder)
        self._times.pop(key, None)

    def delete_all(self) -> int:
        """Deletes the files of stops, also damaged ones, and nothing else in the folder. Returns how many."""
        deleted, problem = 0, None
        for key in self.keys():
            try:
                self.delete(key)
                deleted += 1
            except OSError as error:
                problem = error
        if problem is not None:
            raise problem
        return deleted

    def delete_drafts(self) -> None:
        """What a tool that was killed while writing has left behind."""
        with suppress(FileNotFoundError), self._opened() as folder:
            for name in os.listdir(folder):
                if _DRAFT.fullmatch(name) and \
                        os.stat(name, dir_fd=folder, follow_symlinks=False).st_mtime < time.time() - _DRAFT_SECONDS:
                    os.unlink(name, dir_fd=folder)

    @contextmanager
    def _opened(self) -> Iterator[int]:
        """The folder as a descriptor: what is done in it cannot be led elsewhere by a link."""
        parent = os.open(self.folder.parent, _FOLDER_FLAGS)
        try:
            folder = os.open(self.folder.name, _FOLDER_FLAGS, dir_fd=parent)
        finally:
            os.close(parent)
        try:
            yield folder
        finally:
            os.close(folder)

    def _bytes_of(self, key: str) -> bytes:
        with self._opened() as folder:
            file = os.open(_file_name(key), _READ_FLAGS, dir_fd=folder)
        with open(file, "rb") as stream:
            if not stat.S_ISREG(os.fstat(file).st_mode):
                raise ValueError("not a file")
            data = stream.read(_FILE_BYTES + 1)
        if len(data) > _FILE_BYTES:
            raise ValueError("too large")
        return data

    def _delete_oldest(self) -> None:
        keys = self.keys()
        if len(keys) <= self._max_files:
            return
        for key in keys:
            if key not in self._times:
                with suppress(FileNotFoundError):
                    self.read(key)
        # A damaged one has no time, and is left for someone to look at.
        dated = sorted((self._times[key], key) for key in keys if self._times.get(key) is not None)
        for _, key in dated[:max(len(dated) - self._max_files, 0)]:
            self.delete(key)


def _file_name(key: str) -> str:
    if not _KEY.fullmatch(key):
        raise ValueError("bad key")
    return f"{key}.json"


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
    middle = bisect_right(events, scan, key=itemgetter(_SCAN))
    low = high = middle
    while high - low < count:
        if high == len(events) or (low > 0 and scan - events[low - 1][_SCAN] <= events[high][_SCAN] - scan):
            low -= 1
        else:
            high += 1
    # Without its last events, a scan would have wrong values. The first ones can go into the base.
    while middle < high < len(events) and events[high][_SCAN] == events[high - 1][_SCAN]:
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
        part.update(base=base, from_scan=events[low - 1][_SCAN], from_us=events[low - 1][_US])
    if high < len(events):
        last = events[high][_SCAN] - 1
        if last < part["from_scan"]:
            return None
        known = [(part["from_scan"], part["from_us"]), *((event[_SCAN], event[_US]) for event in events[low:high][-1:])]
        if part["from_scan"] <= stop[0] <= last:
            known.append(stop)
        part.update(to_scan=last, to_us=time_of(max(known), (events[high][_SCAN], events[high][_US]), last))
    return part


def covered(clip: dict) -> tuple[int, int]:
    """How much a clip tells, to compare two of the same stop: scans, then values that are not unknown."""
    segments = clip["segments"]
    unknown = sum(base["i"].count(None) + base["q"].count(None) + (base["step"], base["state"]).count(None)
                  for base in (segment["base"] for segment in segments))
    return sum(segment["to_scan"] - segment["from_scan"] + 1 for segment in segments), -unknown


# --- checking what is in a file ---


def _decode(data: bytes) -> object:
    # The format has no fractions, and the page could not read an infinite number.
    return json.loads(data.decode(), parse_float=_no_fraction, parse_constant=_no_fraction)


def _no_fraction(text: str) -> None:
    raise ValueError("not a whole number")


def _require(good: bool, name: str) -> None:
    if not good:
        raise ValueError(f"bad {name}")


def _check_fields(value: object, types: dict[str, type], name: str) -> None:
    _require(type(value) is dict, name)
    for field, wanted in types.items():
        found = value.get(field)
        _require(type(found) is wanted and (wanted is not int or 0 <= found < _NUMBER_END), f"{name} {field}")


def _check_clip(clip: object, key: str) -> None:
    """Raises ValueError for what the tool or the page could not use: anyone can have edited the file."""
    _check_fields(clip, {"v": int, "key": str, "hello": dict, "stop": dict, "segments": list}, "clip")
    _require(clip["v"] == 1, "version")
    hello, stop = clip["hello"], clip["stop"]
    _check_fields(hello, _HELLO, "hello")
    sizes = {"I": hello["input_bytes"], "Q": hello["output_bytes"]}
    _require(max(sizes.values()) <= _IMAGE_BYTES_MAX and hello["cycle_us"] > 0, "hello")
    for name, types in (("steps", _STEP), ("conds", _COND), ("causes", _CAUSE)):
        for each in hello[name]:
            _check_fields(each, types, name)
    serial = stop.get("serial")
    _require(type(serial) is int and 0 <= serial < _SERIAL_END, "serial")
    _require(bool(_BOOT.fullmatch(hello["boot"])) and key == clip["key"] == f"{hello['boot']}-{serial}", "key")
    _check_stop(stop, sizes)
    last = (-1, 0)
    for segment in clip["segments"]:
        last = _check_segment(segment, sizes, last)


def _check_stop(stop: dict, sizes: dict[str, int]) -> None:
    _check_fields(stop, _STOP, "stop")
    for kind, text in (("I", stop["i"]), ("Q", stop["q"])):
        _require(len(text) == 2 * sizes[kind] and set(text) <= _HEX_DIGITS, "stop image")
    diag = stop["diag"]
    _check_fields(diag, _DIAG, "diag")
    for cond in diag["conds"]:
        _check_fields(cond, _COND_VALUE, "condition")
    _require(all(type(cause) is int and 0 <= cause < _NUMBER_END for cause in diag["causes"]), "causes")


def _check_segment(segment: object, sizes: dict[str, int], last: tuple[int, int]) -> tuple[int, int]:
    """last is the end of the segment before. Returns the end of this one."""
    _check_fields(segment, _SEGMENT, "segment")
    base = segment["base"]
    for kind in ("I", "Q"):
        image = base.get(kind.lower())
        _require(type(image) is list and len(image) == sizes[kind], "base")
        _require(all(value is None or (type(value) is int and 0 <= value < _BYTE_VALUES) for value in image), "base")
    for name in ("step", "state"):
        _require(base.get(name, "") is None or (type(base.get(name)) is int and 0 <= base[name] < _NUMBER_END), "base")
    scan, us = segment["from_scan"], segment["from_us"]
    _require(last[0] < scan and last[1] <= us, "order of segments")
    limits = {("I", offset): _BYTE_VALUES for offset in range(sizes["I"])}
    limits.update({("Q", offset): _BYTE_VALUES for offset in range(sizes["Q"])})
    limits.update({("step", 0): _NUMBER_END, ("state", 0): _NUMBER_END})
    whole = {int}
    for event in segment["events"]:
        _require(type(event) is list and len(event) >= _EVENT_FIELDS, "event")
        seq, at, at_us, kind, offset, size, before, after = event[:_EVENT_FIELDS]
        # One check for all of them: there can be a million events at the start of the tool.
        if {type(seq), type(at), type(at_us), type(offset), type(size), type(before), type(after)} != whole \
                or type(kind) is not str or at < scan or at_us < us \
                or not (0 <= before < limits.get((kind, offset), 0) and 0 <= after < limits[kind, offset]):
            raise ValueError("bad event")
        scan, us = at, at_us
    end = segment["to_scan"], segment["to_us"]
    _require(scan <= end[0] and us <= end[1], "end of a segment")
    return end


# --- on a thread of its own ---


@dataclass(frozen=True)
class _Stored:
    """What is in a file. Packed, since 200 of them with all their changes would take 300 MB."""

    item: dict  # for the history
    covers: tuple[int, int]
    packed: bytes


class Keeper:
    """Uses the Archive on a thread, as a disk can be slow or hang. What is known is there without waiting.

    Without an archive nothing is saved, but deleting still hides a stop.
    """

    def __init__(self, archive: Archive | None, describe: Callable[[dict, dict], dict]) -> None:
        """describe makes the item for the history from the hello and the stop of a clip."""
        self._archive = archive
        self._describe = describe
        self._wake = threading.Condition()  # held for all that is below, but never while the disk is used
        self._stored: dict[str, _Stored] = {}
        self._damaged: set[str] = set()
        self._deleted: set[str] = set()  # until the tool ends
        self._problems: dict[str, str] = {}
        self._loading = archive is not None
        self._to_load: list[str] | None = None  # None: the folder was not looked at yet
        self._to_save: dict[str, dict] = {}
        self._failed: dict[str, dict] = {}  # tried again with the next one
        self._to_delete: list[str] = []
        self._deleting_all = False
        self._closing = False
        self._revision = 0
        self._published: tuple | None = None
        self._publish()
        # A daemon, so that a disk that hangs does not keep the tool from ending.
        self._thread = threading.Thread(target=self._run, name="archive", daemon=True)
        if archive is not None:
            self._thread.start()

    # What the session asks. None of this waits for the disk.

    @property
    def revision(self) -> int:
        """Changes with anything items() or status() tells."""
        return self._revision

    def items(self) -> tuple[dict[str, dict], set[str]]:
        """Those that are saved by their keys, and the keys that were deleted."""
        with self._wake:
            return {key: stored.item for key, stored in self._stored.items()}, set(self._deleted)

    def status(self) -> dict:
        with self._wake:
            return {"folder": str(self._archive.folder) if self._archive else None,
                    "problem": "。".join(self._problems.values()) or None,
                    "damaged": len(self._damaged), "loading": self._loading}

    def fuller(self, key: str, clip: dict | None) -> dict | None:
        """The saved clip if it tells more than the one given, else that one."""
        with self._wake:
            stored = self._stored.get(key)
        if stored is None or (clip is not None and covered(clip) >= stored.covers):
            return clip
        return json.loads(zlib.decompress(stored.packed))

    def save(self, clip: dict) -> None:
        with self._wake:
            if self._archive is not None and clip["key"] not in self._deleted:
                self._to_save = {**self._failed, **self._to_save, clip["key"]: clip}
                self._failed = {}
                self._wake.notify()

    def delete(self, key: str) -> None:
        with self._wake:
            self._forget({key})
            self._to_delete.append(key)
            self._publish()

    def delete_all(self, keys: set[str]) -> None:
        """All files, and the stops with these keys."""
        with self._wake:
            self._forget(keys | self._stored.keys())
            self._deleting_all = True
            self._publish()

    def close(self) -> None:
        """Nothing more will come. What is waiting is still saved."""
        with self._wake:
            self._to_save = {**self._failed, **self._to_save}
            self._failed = {}
            self._closing = True
            self._wake.notify()

    def wait(self, seconds: float) -> None:
        """After close(): until all is saved, or for this long."""
        if self._archive is not None:
            self._thread.join(seconds)

    def _forget(self, keys: set[str]) -> None:
        self._deleted |= keys
        for waiting in (self._to_save, self._failed):
            for key in keys & waiting.keys():
                del waiting[key]
        self._wake.notify()

    def _publish(self) -> None:
        shown = (set(self._stored), len(self._damaged), set(self._deleted), dict(self._problems), self._loading)
        if shown != self._published:
            self._published = shown
            self._revision += 1

    # What the thread does.

    def _run(self) -> None:
        ended = False
        try:
            while job := self._next_job():
                job()
            ended = True
        finally:
            if not ended:  # a mistake in here: Python logs it, and the page must not go on as if all was well
                with self._wake:
                    self._loading = False
                    self._problems = {"save": "停止の記録の保存が止まりました。ツールを起動し直してください"}
                    self._publish()

    def _next_job(self) -> Callable[[], None] | None:
        with self._wake:
            while True:
                if self._deleting_all:
                    return self._delete_files
                if self._to_delete:
                    return partial(self._delete_file, self._to_delete.pop(0))
                if self._to_save:
                    return partial(self._save_file, self._to_save.pop(next(iter(self._to_save))))
                if self._closing:
                    return None
                if self._loading:
                    return self._load_next
                self._wake.wait()

    def _load_next(self) -> None:
        """One file, so that a new stop need not wait for all."""
        if not self._to_load:
            self._look_for_files()
            return
        key = self._to_load.pop(0)
        with self._wake:
            if key in self._stored or key in self._deleted:
                return
        with suppress(FileNotFoundError):
            stored = self._read(key)
            with self._wake:
                if stored is None:
                    self._damaged.add(key)
                elif not self._deleting_all:
                    self._stored[key] = stored
                self._publish()

    def _look_for_files(self) -> None:
        """The first time. The second time, all of them have been read."""
        problem = None
        if self._to_load is None:
            try:
                self._to_load = self._archive.keys()
                self._archive.delete_drafts()
            except OSError as error:
                problem = f"保存した停止を読めません：{_reason(error)}"
        with self._wake:
            if problem:
                self._problems["load"] = problem
            self._loading = bool(self._to_load)
            self._publish()

    def _save_file(self, clip: dict) -> None:
        key = clip["key"]
        with self._wake:
            stored = self._stored.get(key)
        try:
            if stored is None:  # it may not have been loaded yet
                with suppress(FileNotFoundError):
                    stored = self._read(key)
            clip = trim(clip, self._archive.max_events)
            new = self._pack(clip)
            # The tool may have been opened again when the PLC had already dropped the changes around the stop.
            if stored is None or (new.covers >= stored.covers and new.packed != stored.packed):
                self._archive.save(clip)
                stored = new
            there = set(self._archive.keys())
        except (OSError, ValueError) as error:
            with self._wake:
                if key not in self._to_save and key not in self._deleted:
                    self._failed[key] = clip
                self._problems["save"] = f"停止の記録を保存できません：{_reason(error)}。監視は続けています。次の停止でまた試します"
                self._publish()
            return
        with self._wake:
            self._stored[key] = stored
            self._keep_only(there)
            if not self._failed:
                self._problems.pop("save", None)
            self._publish()

    def _delete_file(self, key: str) -> None:
        self._deleted_from_disk(partial(self._archive.delete, key), {key})

    def _delete_files(self) -> None:
        self._deleted_from_disk(self._archive.delete_all, None)

    def _deleted_from_disk(self, delete: Callable[[], object], keys: set[str] | None) -> None:
        """Deletes these, or all. What cannot be deleted is shown again, as its file is still there."""
        problem, left = None, set()
        try:
            delete()
        except OSError as error:
            problem = f"停止の記録を消せません：{_reason(error)}"
            left = self._files_left()
        with self._wake:
            gone = (self._stored.keys() | self._damaged if keys is None else keys) - left
            self._keep_only((self._stored.keys() | self._damaged) - gone)
            self._deleted -= left if keys is None else left & keys
            if problem:
                self._problems["delete"] = problem
            else:
                self._problems.pop("delete", None)
            if keys is None:
                self._to_load = [key for key in left if key not in self._stored and key not in self._damaged]
                self._loading = bool(self._to_load)
                self._deleting_all = False
            self._publish()

    def _files_left(self) -> set[str]:
        try:
            return set(self._archive.keys())
        except OSError:
            with self._wake:
                return self._stored.keys() | self._damaged

    def _keep_only(self, keys: set[str]) -> None:
        self._stored = {key: stored for key, stored in self._stored.items() if key in keys}
        self._damaged = (self._damaged & keys) - self._stored.keys()

    def _read(self, key: str) -> _Stored | None:
        clip = self._archive.read(key)
        return None if clip is None else self._pack(clip)

    def _pack(self, clip: dict) -> _Stored:
        return _Stored(self._describe(clip["hello"], clip["stop"]), covered(clip), zlib.compress(encode(clip), 1))


def _reason(error: Exception) -> str:
    """For the user."""
    number = getattr(error, "errno", None)
    if number in (errno.ENOSPC, errno.EDQUOT):
        return "ディスクの空きがありません"
    if number in (errno.EACCES, errno.EPERM, errno.EROFS):
        return "フォルダを使う権限がありません"
    if number in (errno.ENOTDIR, errno.ELOOP):
        return "保存する場所がフォルダではありません（リンクは使えません）"
    return getattr(error, "strerror", None) or str(error)
