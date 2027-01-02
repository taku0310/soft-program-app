# SPDX-License-Identifier: Apache-2.0
"""Keeps the record of each stop in a file, so that it outlives the PLC and the tool."""

import errno
import os
import re
import secrets
import stat
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, replace
from functools import partial
from itertools import takewhile
from pathlib import Path

from .clips import KEY, check_clip, covered, covers, decode, encode, trim, with_times_of

HOME_VARIABLE = "SOFTPLC_TOOL_HOME"
_KEY = re.compile(KEY)
_FILE = re.compile(rf"({KEY})\.json")
_DRAFT = re.compile(rf"\.{KEY}\.[0-9a-f]{{8}}\.tmp")
_DRAFT_SECONDS = 3600  # older than this, it was left behind by a tool that was killed
_FILE_BYTES = 8_000_000  # about 0.3 MB is usual

# A link in the place of a folder or a file must not lead the tool elsewhere.
_FOLDER_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_WRITE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
_READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK  # a pipe would block without the last


def archive_folder(equipment_id: str) -> Path:
    home = os.environ.get(HOME_VARIABLE)
    return (Path(home) if home else Path.home() / ".softplc-tool") / equipment_id / "stops"


class Archive:
    """The files of one machine, <key>.json each. Every method can raise OSError, and can take long."""

    def __init__(self, folder: Path, max_files: int = 200, max_events: int = 5000) -> None:
        self.folder = folder
        self.max_events = max_events
        self.max_files = max_files
        self._times: dict[str, int | None] = {}  # of the stop in each file that was read or written; None: damaged

    def save(self, clip: dict) -> None:
        """Writes the clip in place of any with the same key, then deletes the oldest stops beyond the limit.

        ValueError if it could not be read again.
        """
        name = _file_name(clip["key"])
        data = encode(trim(clip, self.max_events))
        if len(data) > _FILE_BYTES:
            raise OSError(errno.EFBIG, os.strerror(errno.EFBIG))
        check_clip(decode(data), clip["key"])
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
            clip = decode(self._bytes_of(key))
            check_clip(clip, key)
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
        if len(keys) <= self.max_files:
            return
        for key in keys:
            if key not in self._times:
                with suppress(FileNotFoundError):
                    self.read(key)
        # A damaged one has no time, and is left for someone to look at.
        dated = sorted((self._times[key], key) for key in keys if self._times.get(key) is not None)
        for _, key in dated[:max(len(dated) - self.max_files, 0)]:
            self.delete(key)


def _file_name(key: str) -> str:
    if not _KEY.fullmatch(key):
        raise ValueError("bad key")
    return f"{key}.json"


# --- on a thread of its own ---


@dataclass(frozen=True)
class _Stored:
    """What is in a file. Packed, since 200 of them with all their changes would take 300 MB."""

    item: dict  # for the history
    covers: tuple[int, int]
    packed: bytes
    own: bool = False  # saved by this run of the tool

    def clip(self) -> dict:
        return decode(zlib.decompress(self.packed))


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
        return stored.clip()

    def timed(self, key: str, clip: dict) -> dict:
        """The clip with what the file knows of the time of day."""
        with self._wake:
            stored = self._stored.get(key)
        return clip if stored is None or "clock" not in clip else with_times_of(clip, stored.clip())

    def save(self, clip: dict) -> None:
        with self._wake:
            if self._archive is not None and clip["key"] not in self._deleted:
                self._to_save = self._newest({**self._failed, **self._to_save, clip["key"]: clip})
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
            self._to_save = self._newest({**self._failed, **self._to_save})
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

    def _newest(self, clips: dict[str, dict]) -> dict[str, dict]:
        """No more than there can be files, as nobody knows when the disk works again."""
        extra = max(len(clips) - self._archive.max_files, 0) if self._archive else 0
        oldest = sorted(clips, key=lambda key: clips[key]["stop"]["wall_us"])[:extra]
        return {key: clip for key, clip in clips.items() if key not in oldest}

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
            except OSError as error:
                problem = f"保存した停止を読めません：{_reason(error)}"
            with suppress(OSError):  # they only take up room
                self._archive.delete_drafts()
        with self._wake:
            self._tell("load", problem)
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
            if stored is None or self._replaces(clip, stored):
                small = trim(clip if stored is None else with_times_of(clip, stored.clip()), self._archive.max_events)
                new = replace(self._pack(small), own=True)
                if stored is None or new.packed != stored.packed:
                    self._archive.save(small)
                stored = new
            there = set(self._archive.keys())
        except (OSError, ValueError) as error:
            self._not_saved(clip, error)
            return
        with self._wake:
            self._stored[key] = stored
            self._keep_only(there)
            if not self._failed:
                self._tell("save", None)
            # The disk works again, so what could not be read at the start may be there now.
            self._loading = self._loading or "load" in self._problems
            self._publish()

    def _replaces(self, clip: dict, stored: _Stored) -> bool:
        """What this run of the tool has saved is always replaced: what comes later is more, or is proved.

        A file of an earlier run may have changes the PLC has dropped since. The clip is not trimmed yet, as
        there can be so much after the stop that less of what was before it is kept.
        """
        return stored.own or covers(clip, stored.clip())

    def _not_saved(self, clip: dict, error: Exception) -> None:
        # Not what is wrong with the clip itself: that stays so.
        again = isinstance(error, OSError) and error.errno != errno.EFBIG
        key = clip["key"]
        with self._wake:
            if again and key not in self._to_save and key not in self._deleted:
                self._failed = self._newest({**self._failed, key: clip})
            self._tell("save", f"停止の記録を保存できません：{_reason(error)}。監視は続けています"
                       + ("。次の停止でまた試します" if again else ""))
            self._publish()

    def _delete_file(self, key: str) -> None:
        problem, left = None, set()
        try:
            self._archive.delete(key)
        except OSError as error:
            problem, left = _cannot_delete(error), self._files_left()
        with self._wake:
            self._deleted_from_disk({key}, left, problem)
            self._publish()

    def _delete_files(self) -> None:
        problem, there, left = None, set(), set()
        try:
            there = set(self._archive.keys())
            self._archive.delete_all()
        except OSError as error:
            problem, left = _cannot_delete(error), self._files_left()
        with self._wake:
            # Also those that were not read yet or are damaged: the PLC may tell of them again.
            self._forget(there)
            self._deleted_from_disk(self._deleted | there, left, problem)
            if problem is None:
                self._tell("load", None)
            self._to_load = [key for key in left if key not in self._stored and key not in self._damaged]
            self._loading = bool(self._to_load)
            self._deleting_all = False
            self._publish()

    def _deleted_from_disk(self, keys: set[str], left: set[str], problem: str | None) -> None:
        """What is left is shown again, as it could not be deleted."""
        self._keep_only((self._stored.keys() | self._damaged) - (keys - left))
        self._deleted -= keys & left
        self._tell("delete", problem)

    def _tell(self, kind: str, problem: str | None) -> None:
        if problem is None:
            self._problems.pop(kind, None)
        else:
            self._problems[kind] = problem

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


def _cannot_delete(error: Exception) -> str:
    return f"停止の記録を消せません：{_reason(error)}"


def _reason(error: Exception) -> str:
    """For the user."""
    if not isinstance(error, OSError):
        return f"記録の形が正しくありません（{error}）"
    number = error.errno
    if number in (errno.ENOSPC, errno.EDQUOT):
        return "ディスクの空きがありません"
    if number in (errno.EACCES, errno.EPERM, errno.EROFS):
        return "フォルダを使う権限がありません"
    if number in (errno.ENOTDIR, errno.ELOOP):
        return "保存する場所がフォルダではありません（リンクは使えません）"
    if number == errno.EFBIG:
        return "記録が大きすぎます"
    return error.strerror or str(error)
