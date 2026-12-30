# SPDX-License-Identifier: Apache-2.0
import copy
import errno
import itertools
import json
import os
import stat
import threading
import time
from pathlib import Path

import pytest

from softplc_tool.archive import Archive, archive_folder
from softplc_tool.clips import trim
from softplc_tool.session import Session
from test_session import KEY, RUN, A, B, asleep, event, events, hello, ranges, state, stop, us

BEFORE_US, AFTER_US = 10_000_000, 5_000_000


def until(condition, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "this did not happen in time"
        time.sleep(0.005)


@pytest.fixture
def folder(tmp_path) -> Path:
    return tmp_path / "home" / "test-line" / "stops"


@pytest.fixture
def opened(folder):
    """Opens the tool's part that is tested here on the folder, as often as needed."""
    sessions = []

    def open_session(*lines: dict, archive: Archive | None = None) -> Session:
        session = Session(archive or Archive(folder))
        sessions.append(session)
        until(lambda: not session.archive_status()["loading"])
        feed(session, *lines)
        return session

    yield open_session
    for session in sessions:
        close(session)


def feed(session: Session, *lines: dict) -> None:
    for line in lines:
        session.feed(copy.deepcopy(line))


def close(session: Session) -> None:
    session.close()
    session.wait_saved(5)


def saved(folder: Path, key: str = KEY) -> dict | None:
    try:
        return json.loads((folder / f"{key}.json").read_text())
    except FileNotFoundError:
        return None


def saved_ranges(folder: Path) -> list[tuple[int, int]]:
    clip = saved(folder)
    return ranges(clip) if clip else []


def keys(session: Session) -> list[str]:
    return [each["key"] for each in session.stops()]


def small_clip(serial: int = 1, scan: int = 2000, changes: list | None = None, scans: tuple = (1000, 2500)) -> dict:
    line = hello()
    return {
        "v": 1, "key": f"{A}-{serial}",
        "hello": {name: line[name] for name in
                  ("boot", "cycle_us", "input_bytes", "output_bytes", "steps", "conds", "causes")},
        "stop": stop(serial, scan),
        "segments": [{"from_scan": scans[0], "to_scan": scans[1], "from_us": us(scans[0]), "to_us": us(scans[1]),
                      "base": {"i": [0, None], "q": [0], "step": 3, "state": 2}, "events": changes or []}],
    }


def value_at(clip: dict, scan: int, kind: str = "I", offset: int = 0) -> int | str | None:
    """By the clip semantics. "no record" where the scan is in no segment."""
    for segment in clip["segments"]:
        if segment["from_scan"] <= scan <= segment["to_scan"]:
            value = segment["base"][kind.lower()][offset]
            for each in segment["events"]:
                if each[1] <= scan and (each[3], each[4]) == (kind, offset):
                    value = each[7]
            return value
    return "no record"


# --- saving ---


def test_saved_at_once_and_again(folder, opened):
    session = opened(*RUN[:4])
    until(lambda: saved(folder))
    assert saved(folder)["stop"] == stop(1, 2000, "0300")
    feed(session, *RUN[4:6], state(2499, "0300", name="stopped"))
    assert saved(folder)["segments"][0]["to_us"] < us(2000)
    feed(session, state(2500, "0300", name="stopped"))
    until(lambda: saved_ranges(folder) == [(1000, 2500)])
    clip = saved(folder)
    assert clip["segments"][0]["to_us"] == us(2500)
    assert clip == session.clip(KEY, BEFORE_US, AFTER_US)
    assert stat.S_IMODE((folder / f"{KEY}.json").stat().st_mode) == 0o600
    for each in (folder, folder.parent, folder.parent.parent):
        assert stat.S_IMODE(each.stat().st_mode) == 0o700
    assert [each["saved"] for each in session.stops()] == [True]


def test_change_that_comes_after_the_last_state_is_saved(folder, opened):
    """A pulse just before that state: its events come only after it."""
    session = opened(*RUN[:6], state(2505, "0300", name="stopped"))
    until(lambda: saved_ranges(folder) == [(1000, 2500)])
    feed(session, events(event(6, 2490, "I", 0, 3, 7), event(7, 2492, "I", 0, 7, 3)),
         state(2515, "0300", name="stopped"))
    until(lambda: value_at(saved(folder), 2491) == 7)


def test_saved_when_the_plc_restarts(folder, opened):
    session = opened(*RUN[:6], state(2100, "0300", name="stopped"), hello(B))
    until(lambda: saved_ranges(folder) == [(1000, 2010)])
    assert session.stops()[0]["current"] is False


def busy(first_seq: int, scans: range, changes: int, value: int = 0) -> dict:
    """An events line with this many changes of one byte in each scan. It starts and ends at the value."""
    seq, items = first_seq, []
    for scan in scans:
        for at in range(changes):
            before, after = (value + 1 if at else value), (value if at == changes - 1 else value + 1)
            items.append(event(seq, scan, "I", 0, before if at else value, after))
            seq += 1
    return events(*items)


def busier_after_the_stop(last: int) -> list[dict]:
    """3 changes in each scan up to the stop at 2000, 12 in each after it, so less time fits into the limit."""
    return [
        hello(), events(event(1, 0, "step", 0, 0, 3), event(2, 0, "state", 0, 0, 2)), busy(3, range(1, 2000), 3),
        state(1999), stop(1, 2000), events(event(6000, 2000, "state", 0, 2, 3)),
        busy(6001, range(2001, last + 1), 12), state(last, name="stopped"),
    ]


def test_later_save_replaces_the_first_with_more_changes_after_the_stop(folder, opened):
    session = opened(*busier_after_the_stop(2600)[:5])
    until(lambda: saved_ranges(folder) == [(1000, 1999)])
    feed(session, *busier_after_the_stop(2600)[5:])
    close(session)
    # 5,000 changes: 1 at the stop, 12 in each of the 333 scans after it (3,996), and of the 3 in each scan before it
    # the last 1,003, which are those of 1666 to 1999 and one of 1665.
    assert saved_ranges(folder) == [(1665, 2333)]
    assert session.stops()[0]["saved"] is True


def test_closing_save_replaces_the_first_with_more_changes_after_the_stop(folder, opened):
    lines = busier_after_the_stop(2450)
    session = opened(*lines[:5])
    until(lambda: saved_ranges(folder) == [(1000, 1999)])
    feed(session, *lines[5:], state(2451, name="stopped"), hello(B))
    close(session)
    assert saved_ranges(folder) == [(1665, 2333)]


def test_proved_record_replaces_a_longer_one(folder, opened):
    """The pass of the stop broke off: what is proved ends before what was saved at once."""
    session = opened(*RUN[:2], state(1890, "0100"), state(1900, "0100"), stop(1, 2000, "0300"))
    until(lambda: saved_ranges(folder) == [(1000, 1900)])
    feed(session, hello(B))
    close(session)
    assert saved_ranges(folder) == [(1000, 1890)]


def test_file_of_an_earlier_run_is_compared_before_trimming(folder, opened):
    """It was saved at once, and the tool was killed. Now the whole record is there, but not all fits into a file."""
    session = opened(*busier_after_the_stop(2600)[:5])
    until(lambda: saved_ranges(folder) == [(1000, 1999)])
    before = (folder / f"{KEY}.json").read_bytes()
    session.delete(KEY)
    close(session)
    (folder / f"{KEY}.json").write_bytes(before)
    close(opened(*busier_after_the_stop(2600)))
    assert saved_ranges(folder) == [(1665, 2333)]


def with_strange_numbers(line: dict) -> dict:
    """What json_out.c writes for names it does not know, and for a program that sets negative times."""
    line = copy.deepcopy(line)
    if line["type"] == "hello":
        line["steps"][0]["limit_us"] = -1
    elif line["type"] == "stop":
        line["diag"].update(state=7, in_step_us=-9_223_372_036_854_775,
                            conds=[{"id": 65535, "kind": 5, "group": 255, "ok": False, "value": "\ufffd"}])
        line["stats"] = {"scans": 2**64 - 1}
    return line


@pytest.mark.parametrize("only", ["hello", "stop", "all"])
def test_what_the_plc_can_write_can_be_read_again(folder, opened, only):
    lines = [with_strange_numbers(line) if only in (line["type"], "all") else line for line in RUN]
    session = opened(*lines)
    clip = session.clip(KEY, BEFORE_US, AFTER_US)
    close(session)
    assert session.stops()[0]["saved"] is True
    assert Archive(folder).load() == ([clip], 0)


def test_what_could_not_be_read_again_is_not_saved(folder, opened):
    odd = stop(2, 3020, "0300")
    odd["diag"]["conds"] = [{"id": 1, "kind": "advance", "group": 0, "ok": "yes", "value": "OFF"}]
    session = opened(*RUN)
    until(lambda: session.stops()[0]["saved"])
    feed(session, odd)
    until(lambda: session.archive_status()["problem"])
    assert session.archive_status()["problem"] == (
        "停止の記録を保存できません：記録の形が正しくありません（bad condition ok）。監視は続けています")
    assert [each["saved"] for each in session.stops()] == [False, True]
    assert os.listdir(folder) == [f"{KEY}.json"]


def test_saved_when_the_tool_ends(folder, opened):
    close(opened(*RUN[:6]))
    assert ranges(saved(folder)) == [(1000, 2010)]


def test_no_settings_in_the_file(folder, opened):
    close(opened(*RUN))
    text = (folder / f"{KEY}.json").read_text()
    assert "SOFTPLC_" not in text and "settings" not in text and "probe-device" not in text


def test_history_survives_the_tool(folder, opened):
    first = opened(*RUN)
    clip = first.clip(KEY, BEFORE_US, AFTER_US)
    close(first)
    session = opened()
    assert session.stops() == [{"key": KEY, "wall_us": 27_000_000, "step": "移動", "causes": ["時間切れ"], "boot": A,
                                "current": False, "saved": True, "deleted": False}]
    assert session.clip(KEY, BEFORE_US, AFTER_US) == clip
    assert session.clip(KEY, 0, 0) == clip
    assert session.clip(f"{A}-2", 0, 0) is None


def test_no_duplicates(folder, opened):
    close(opened(*RUN))
    session = opened(*RUN)
    assert [(each["key"], each["current"]) for each in session.stops()] == [(KEY, True)]
    close(session)
    assert os.listdir(folder) == [f"{KEY}.json"]


def test_fuller_file_is_kept(folder, opened):
    """The tool is opened again when the PLC still tells of the stop, but has dropped the changes around it."""
    close(opened(*RUN))
    before = saved(folder)
    session = opened(hello(), stop(1, 2000, "0300"),
                     events(event(900, 2400, "I", 1, 0, 8), lost=899), state(2600, "0308", name="stopped"),
                     state(2610, "0308", name="stopped"))
    assert ranges(session.clip(KEY, BEFORE_US, AFTER_US)) == [(1000, 2500)]
    assert session.clip(KEY, BEFORE_US, AFTER_US) == before
    # A wider range comes from what the PLC tells now.
    assert ranges(session.clip(KEY, 30_000_000, AFTER_US)) == [(2400, 2500)]
    close(session)
    assert saved(folder) == before


def test_fuller_file_is_kept_before_it_was_loaded(folder, opened, monkeypatch):
    close(opened(*RUN))
    before = saved(folder)
    look = Archive.keys
    release = threading.Event()

    def slow(self):
        release.wait(5)
        return look(self)

    monkeypatch.setattr(Archive, "keys", slow)
    session = Session(Archive(folder))
    feed(session, hello(), stop(1, 2000, "0300"))
    session.close()
    release.set()
    session.wait_saved(5)
    assert saved(folder) == before


def test_fuller_live_record_replaces_the_file(folder, opened):
    Archive(folder).save(small_clip(scans=(1990, 2005)))
    session = opened(*RUN)
    assert ranges(session.clip(KEY, BEFORE_US, AFTER_US)) == [(1000, 2500)]
    until(lambda: saved_ranges(folder) == [(1000, 2500)])


def test_file_of_other_sizes_is_replaced(folder, opened):
    """Nothing is wrong with it, but it says nothing about the images of this PLC."""
    other = small_clip()
    other["hello"]["input_bytes"] = 3
    other["stop"]["i"] = "000000"
    other["segments"][0]["base"]["i"] = [0, 0, 0]
    Archive(folder).save(other)
    session = opened(*RUN)
    close(session)
    assert session.archive_status()["problem"] is None
    assert saved(folder)["hello"]["input_bytes"] == 2
    assert saved_ranges(folder) == [(1000, 2500)]


# The computer slept between the scans 2010 and 2100.
SLEPT = [*RUN[:6], *asleep(state(2100, "0300", name="stopped"), state(2600, "0300", name="stopped"),
                           state(2610, "0300", name="stopped"))]
CLOCK = [[100_000_000, 7_000_000], [120_100_000, 27_100_000], [121_000_000, 7_228_000_000]]


def test_clock_is_saved(folder, opened):
    session = opened(*SLEPT)
    clip = session.clip(KEY, BEFORE_US, AFTER_US)
    assert clip["clock"] == CLOCK
    close(session)
    assert saved(folder)["clock"] == CLOCK
    assert opened().clip(KEY, 0, 0) == clip


def test_file_without_a_clock_can_be_read(folder):
    Archive(folder).save(small_clip())
    [clip], damaged = Archive(folder).load()
    assert ("clock" in clip, damaged) == (False, 0)


def test_what_the_file_knows_of_the_clock_is_kept(folder, opened):
    """The tool is opened again, and all it hears of now is the start, the stop and what came after the sleep."""
    close(opened(*SLEPT))
    later = asleep(state(2600, "0300", name="stopped"), state(2610, "0300", name="stopped"))
    session = opened(*RUN[:2], *RUN[3:5], *later)
    until(lambda: session.stops()[0]["saved"])
    for before_us in (BEFORE_US, 30_000_000):
        assert [each for each in CLOCK if each not in session.clip(KEY, before_us, AFTER_US)["clock"]] == []
    close(session)
    assert [each for each in CLOCK if each not in saved(folder)["clock"]] == []


def test_file_of_before_a_sleep_tells_that_its_clock_was_steady(folder, opened):
    """It has no clock of its own, as nothing had happened. Only the start, long before, is on the other side."""
    lines = [hello(), *asleep(*RUN[1:])]
    lines[0]["start_wall_us"] = 7_207_000_000
    close(opened(*lines))
    assert "clock" not in saved(folder)
    lines[0]["start_wall_us"] = 7_000_000
    session = opened(*lines[:2], *lines[3:])
    until(lambda: session.stops()[0]["saved"])
    # From the start of the record on, the time is known.
    assert [110_000_000, 7_217_000_000] in session.clip(KEY, BEFORE_US, AFTER_US)["clock"]


def test_same_record_is_not_written_again(folder, opened, monkeypatch):
    close(opened(*RUN))
    written = []
    monkeypatch.setattr(Archive, "save", lambda self, clip: written.append(clip["key"]))
    close(opened(*RUN))
    assert written == []


def test_stop_of_now_is_first(folder, opened):
    """Whatever the clock of the PLC says: the page takes the first for the stop of now."""
    other = small_clip(7)
    other["stop"]["wall_us"] = 9_999_999_999
    Archive(folder).save(other)
    session = opened(hello(B), stop(9, 100), stop(10, 200))
    assert keys(session) == [f"{B}-10", f"{B}-9", f"{A}-7"]


# --- limits ---


def test_limit(folder):
    archive = Archive(folder)
    # Not in the order of the stops, and the oldest is not the one written first.
    for serial in [2, 1, *range(3, 202)]:
        archive.save(small_clip(serial, 10 * serial))
    assert set(os.listdir(folder)) == {f"{A}-{serial}.json" for serial in range(2, 202)}


def test_limit_counts_files_of_before(folder, opened):
    for serial in (1, 2):
        Archive(folder).save(small_clip(serial, 10 * serial))
    session = opened(archive=Archive(folder, max_files=2))
    feed(session, hello(), stop(3, 30))
    until(lambda: saved(folder, f"{A}-3"))
    until(lambda: keys(session) == [f"{A}-3", f"{A}-2"])
    assert set(os.listdir(folder)) == {f"{A}-2.json", f"{A}-3.json"}


def one_a_scan(count: int, first: int = 1001) -> list[list]:
    return [event(number, first + number, "I", 0, number % 256, (number + 1) % 256) for number in range(count)]


def test_many_events_are_trimmed(folder):
    clip = small_clip(scan=5000, changes=one_a_scan(6000), scans=(1000, 8000))
    original = copy.deepcopy(clip)
    archive = Archive(folder)
    archive.save(clip)
    [loaded], damaged = archive.load()
    assert (clip, damaged) == (original, 0)
    [segment] = loaded["segments"]
    assert len(segment["events"]) == 5000
    # The 2,000 after the stop are all nearer than what is left out.
    assert (segment["from_scan"], segment["to_scan"]) == (2000, 8000)
    assert value_at(clip, 5000) == value_at(loaded, 5000) == 160
    assert [value_at(loaded, scan) for scan in (1999, 2000, 8000)] == ["no record", 232, 112]
    assert (segment["from_us"], segment["to_us"]) == (us(2000), us(8000))


def test_trimmed_on_both_sides(folder):
    clip = small_clip(scan=4000, changes=one_a_scan(6000), scans=(1000, 8000))
    archive = Archive(folder, max_events=1000)
    archive.save(clip)
    [loaded], _ = archive.load()
    [segment] = loaded["segments"]
    assert (segment["from_scan"], segment["to_scan"], len(segment["events"])) == (3499, 4499, 1000)
    assert (segment["from_us"], segment["to_us"]) == (us(3499), us(4499))
    for scan in (3499, 3500, 4000, 4499):
        assert value_at(loaded, scan) == value_at(clip, scan) != "no record"


def test_trimming_keeps_whole_scans():
    """Ten changes in each scan: a scan without its last change would show a value it never had."""
    changes = [event(10 * scan + at, scan, "I", 0, at, at + 1) for scan in range(1, 101) for at in range(10)]
    clip = small_clip(scan=50, changes=changes, scans=(0, 120))
    for limit in (1, 9, 10, 11, 25, 333, 999):
        small = trim(clip, limit)
        assert limit - 10 < sum(len(segment["events"]) for segment in small["segments"]) <= limit
        assert value_at(small, 50) == 10
        assert {value_at(small, scan) for scan in range(0, 121)} <= {"no record", 0, 10}


def test_trimming_over_a_hole(folder):
    clip = small_clip(scan=60, changes=one_a_scan(20, 1), scans=(0, 30))
    second = copy.deepcopy(clip["segments"][0])
    second.update(from_scan=50, to_scan=90, from_us=us(50), to_us=us(90),
                  events=[event(100 + at, 51 + at, "I", 0, at, at + 1) for at in range(20)])
    clip["segments"].append(second)
    archive = Archive(folder, max_events=15)
    archive.save(clip)
    [loaded], damaged = archive.load()
    assert damaged == 0
    # Of the first part, only what came after its last change is still known.
    assert ranges(loaded) == [(20, 30), (52, 67)]
    for scan in (20, 30, 52, 53, 60, 67):
        assert value_at(loaded, scan) == value_at(clip, scan)


# --- files that are damaged ---


def test_damaged_file(folder, opened):
    archive = Archive(folder)
    for serial in (1, 2, 3):
        archive.save(small_clip(serial, 1000 + serial))
    whole = (folder / f"{A}-1.json").read_text()
    (folder / f"{A}-1.json").write_text(whole[:len(whole) // 2])
    (folder / f"{A}-2.json").write_text(json.dumps({**small_clip(2), "v": 2}))
    clips, damaged = Archive(folder).load()
    assert ([clip["key"] for clip in clips], damaged) == ([f"{A}-3"], 2)
    session = opened()
    assert keys(session) == [f"{A}-3"]
    assert session.archive_status() == {"folder": str(folder), "problem": None, "damaged": 2, "loading": False}


def damage(change) -> str:
    clip = small_clip(changes=[event(5, 1500, "I", 0, 0, 1)])
    change(clip)
    return json.dumps(clip)


@pytest.mark.parametrize("text", [
    "", "null", "[]", "5", "[" * 100_000, "\udcff",
    damage(lambda clip: clip.update(key=f"{A}-2")),
    damage(lambda clip: clip["stop"].update(serial=2)),
    damage(lambda clip: clip["hello"].update(boot=B)),
    damage(lambda clip: clip["hello"].update(steps=[None])),
    damage(lambda clip: clip["hello"].update(causes=[{"id": 1, "text": 5, "recovery": ""}])),
    damage(lambda clip: clip["hello"].update(input_bytes=10**9)),
    damage(lambda clip: clip["hello"].update(cycle_us=0)),
    damage(lambda clip: clip.update(stop=None)),
    damage(lambda clip: clip["stop"].update(wall_us=1.5)),
    damage(lambda clip: clip["stop"].update(wall_us=2**60)),
    damage(lambda clip: clip["stop"].update(stats=float("inf"))),
    damage(lambda clip: clip["stop"].update(stats="big")).replace('"big"', "1e999"),
    damage(lambda clip: clip["stop"].update(i="zz00")),
    damage(lambda clip: clip["stop"].update(i="00")),
    damage(lambda clip: clip["stop"]["diag"].update(causes=["1"])),
    damage(lambda clip: clip["stop"]["diag"].update(conds=[{}])),
    damage(lambda clip: clip.update(segments={})),
    damage(lambda clip: clip["segments"][0].pop("base")),
    damage(lambda clip: clip["segments"][0]["base"].update(i=[0])),
    damage(lambda clip: clip["segments"][0]["base"].update(i=[0, 256])),
    damage(lambda clip: clip["segments"][0]["base"].pop("step")),
    damage(lambda clip: clip["segments"][0].update(to_scan=1400)),
    damage(lambda clip: clip["segments"].append(clip["segments"][0])),
    damage(lambda clip: clip["segments"][0]["events"].append(event(6, 1499, "I", 0, 1, 0))),
    damage(lambda clip: clip["segments"][0]["events"].append(event(6, 1501, "I", 2, 1, 0))),
    damage(lambda clip: clip["segments"][0]["events"].append(event(6, 1501, "I", 0, 1, 256))),
    damage(lambda clip: clip["segments"][0]["events"].append(event(6, 1501, "x", 0, 1, 0))),
    damage(lambda clip: clip["segments"][0]["events"].append([6, 1501])),
    damage(lambda clip: clip["segments"][0]["events"].append(event(6, 1501, [], 0, 1, 0))),
    damage(lambda clip: clip.update(clock=None)),
    damage(lambda clip: clip.update(clock=[5])),
    damage(lambda clip: clip.update(clock=[[1, 2, 3]])),
    damage(lambda clip: clip.update(clock=[[1, -2]])),
    damage(lambda clip: clip.update(clock=[[1, "2"]])),
    damage(lambda clip: clip.update(clock=[[5, 2], [5, 3]])),
], ids=map(str, itertools.count()))
def test_file_of_a_strange_shape(folder, text):
    folder.mkdir(parents=True)
    path = folder / f"{A}-1.json"
    path.write_bytes(damage(lambda clip: None).encode())
    assert Archive(folder).load()[1] == 0
    path.write_bytes(text.encode(errors="surrogateescape"))
    assert Archive(folder).load() == ([], 1)


def test_file_that_is_no_file(folder, tmp_path):
    folder.mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_text(json.dumps(small_clip(1)))
    (folder / f"{A}-1.json").symlink_to(elsewhere)
    os.mkfifo(folder / f"{A}-2.json")
    (folder / f"{A}-3.json").mkdir()
    with (folder / f"{A}-4.json").open("wb") as file:
        file.truncate(10**9)
    assert Archive(folder).load() == ([], 4)


def test_damaged_file_is_written_again(folder, opened):
    folder.mkdir(parents=True)
    (folder / f"{KEY}.json").write_text("{")
    session = opened(*RUN)
    until(lambda: session.archive_status()["damaged"] == 0)
    assert ranges(json.loads((folder / f"{KEY}.json").read_text())) == [(1000, 2500)]


# --- links, and names ---


def test_links_are_not_followed(folder, tmp_path):
    folder.mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.write_text("mine")
    link = folder / f"{A}-1.json"
    link.symlink_to(elsewhere)
    archive = Archive(folder)
    archive.save(small_clip(1))
    assert not link.is_symlink() and elsewhere.read_text() == "mine"
    link.unlink()
    link.symlink_to(elsewhere)
    assert archive.delete_all() == 1
    assert elsewhere.read_text() == "mine" and os.listdir(folder) == []


@pytest.mark.parametrize("level", [0, 1])
def test_folder_that_is_a_link(folder, tmp_path, level):
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "stops").mkdir(parents=True)
    place = [folder, folder.parent][level]
    place.parent.mkdir(parents=True)
    place.symlink_to(elsewhere)
    for call in (lambda: Archive(folder).save(small_clip(1)), lambda: Archive(folder).delete_all()):
        with pytest.raises(OSError):
            call()
    assert list(elsewhere.rglob("*")) == [elsewhere / "stops"]


@pytest.mark.parametrize("key", ["../../x", f"{A}-1/../../x", f"{A}-1\n", f"{A.upper()}-1", f"{A}-", ""])
def test_key_is_checked(folder, key):
    archive = Archive(folder)
    archive.save(small_clip(1))
    with pytest.raises(ValueError):
        archive.save({**small_clip(1), "key": key})
    with pytest.raises(ValueError):
        archive.delete(key)
    assert os.listdir(folder) == [f"{A}-1.json"]


def test_place(monkeypatch, tmp_path):
    monkeypatch.setenv("SOFTPLC_TOOL_HOME", str(tmp_path))
    assert archive_folder("line-1a2b3c4d") == tmp_path / "line-1a2b3c4d" / "stops"
    monkeypatch.delenv("SOFTPLC_TOOL_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert archive_folder("line-1a2b3c4d") == tmp_path / ".softplc-tool" / "line-1a2b3c4d" / "stops"


# --- a disk that does not do it ---


@pytest.mark.parametrize("name", ["fsync", "open", "replace"])
def test_disk_full(folder, opened, monkeypatch, name):
    session = opened(*RUN[:3])
    real = getattr(os, name)

    def full(*args, **options):
        if name == "open" and not args[1] & os.O_CREAT:
            return real(*args, **options)
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(os, name, full)
        feed(session, *RUN[3:])
        until(lambda: session.archive_status()["problem"])
        assert session.archive_status()["problem"] == (
            "停止の記録を保存できません：ディスクの空きがありません。監視は続けています。次の停止でまた試します")
        feed(session, state(3010, "0300", name="stopped"))
        assert session.state["scan"] == 3010
        assert [(each["key"], each["saved"]) for each in session.stops()] == [(KEY, False)]
        assert ranges(session.clip(KEY, BEFORE_US, AFTER_US)) == [(1000, 2500)]
        time.sleep(0.1)
        assert os.listdir(folder) == []
    feed(session, stop(2, 3020, "0300"))
    until(lambda: all(each["saved"] for each in session.stops()))
    assert session.archive_status()["problem"] is None
    assert set(os.listdir(folder)) == {f"{KEY}.json", f"{A}-2.json"}


def test_only_the_newest_are_tried_again(folder, opened, monkeypatch):
    session = opened(hello(), archive=Archive(folder, max_files=3))
    with monkeypatch.context() as patch:
        tried = []

        def full(self, clip):
            tried.append(clip["stop"]["serial"])
            raise OSError(errno.ENOSPC, "No space left on device")

        patch.setattr(Archive, "save", full)
        for serial in range(1, 7):
            feed(session, stop(serial, 10 * serial))
            # Not only tried: until it waits with the others, the next one would not take it along.
            until(lambda number=serial: f"{A}-{number}" in session._keeper._failed)
        tried.clear()
        feed(session, stop(7, 70))
        until(lambda: 7 in tried)
        time.sleep(0.05)
        assert sorted(tried) == [5, 6, 7]


def test_too_large_is_not_tried_again(folder, opened, monkeypatch):
    session = opened(hello())
    with monkeypatch.context() as patch:
        tried = []

        def refuse(self, clip):
            tried.append(clip["stop"]["serial"])
            raise OSError(errno.EFBIG, "File too large")

        patch.setattr(Archive, "save", refuse)
        feed(session, stop(1, 10))
        until(lambda: session.archive_status()["problem"])
        assert "次の停止でまた試します" not in session.archive_status()["problem"]
        feed(session, stop(2, 20))
        until(lambda: 2 in tried)
        time.sleep(0.05)
        assert tried == [1, 2]


def test_waiting_saves_are_limited(folder, opened, monkeypatch):
    """The disk hangs, and the PLC goes on stopping."""
    release = threading.Event()
    save, tried = Archive.save, []

    def slow(self, clip):
        tried.append(clip["stop"]["serial"])
        release.wait(5)
        save(self, clip)

    monkeypatch.setattr(Archive, "save", slow)
    session = opened(hello(), stop(1, 10), archive=Archive(folder, max_files=3))
    until(lambda: tried == [1])
    feed(session, *(stop(serial, 10 * serial) for serial in range(2, 8)))
    release.set()
    until(lambda: 7 in tried)
    assert tried == [1, 5, 6, 7]


def test_load_problem_goes_away(folder, monkeypatch):
    Archive(folder).save(small_clip(7))
    look = Archive.keys

    def refused(self):
        raise PermissionError(errno.EACCES, "Permission denied")

    with monkeypatch.context() as patch:
        patch.setattr(Archive, "keys", refused)
        session = Session(Archive(folder))
        until(lambda: session.archive_status()["problem"])
        assert session.archive_status()["problem"] == "保存した停止を読めません：フォルダを使う権限がありません"
    assert Archive.keys is look
    feed(session, hello(B), stop(1, 10))
    until(lambda: session.archive_status()["problem"] is None)
    until(lambda: keys(session) == [f"{B}-1", f"{A}-7"])
    close(session)


def test_drafts_that_cannot_be_deleted_do_not_matter(folder, opened, monkeypatch):
    Archive(folder).save(small_clip(7))

    def refused(self):
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(Archive, "delete_drafts", refused)
    session = opened()
    assert (keys(session), session.archive_status()["problem"]) == ([f"{A}-7"], None)


def test_disk_that_hangs(folder, opened, monkeypatch):
    release = threading.Event()
    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", lambda file: release.wait(20))
        session = opened(*RUN[:4])
        until(lambda: folder.exists() and os.listdir(folder))
        started = time.monotonic()
        feed(session, *RUN[4:], stop(2, 3020, "0300"))
        assert len(session.stops()) == 2 and session.delete(KEY) and session.archive_status()["problem"] is None
        session.close()
        assert time.monotonic() - started < 0.5
        session.wait_saved(0.2)
        assert time.monotonic() - started < 1
        release.set()


def test_mistake_in_the_thread_is_told(opened, monkeypatch):
    def broken(self, clip):
        raise RuntimeError("broken on purpose")

    monkeypatch.setattr(threading, "excepthook", lambda problem: None)
    monkeypatch.setattr(Archive, "save", broken)
    session = opened(*RUN)
    until(lambda: session.archive_status()["problem"])
    assert "保存が止まりました" in session.archive_status()["problem"]


def test_old_draft_is_deleted(folder, opened):
    folder.mkdir(parents=True)
    names = [f".{A}-1.0123abcd.tmp", f".{A}-2.0123abcd.tmp", "mine.tmp"]
    for name in names:
        (folder / name).write_text("{")
    for name in (names[0], names[2]):
        os.utime(folder / name, (1, 1))
    opened()
    assert set(os.listdir(folder)) == {names[1], "mine.tmp"}


# --- deleting ---


def test_delete_all_leaves_other_files(folder, opened):
    archive = Archive(folder)
    for serial in (1, 2):
        archive.save(small_clip(serial, 1000 + serial))
    others = {"memo.txt", "18f5f7380379207d.json", f"copy of {A}-1.json", f"{A}-1.json.bak"}
    for name in others:
        (folder / name).write_text("mine")
    (folder / f"{A}-3.json").write_text("damaged")
    session = opened()
    assert (len(session.stops()), session.archive_status()["damaged"]) == (2, 1)
    session.delete_all()
    assert session.stops() == []
    until(lambda: set(os.listdir(folder)) == others)
    until(lambda: session.archive_status()["damaged"] == 0)
    assert Archive(folder).delete_all() == 0


def test_deleted_stop_does_not_come_back(folder, opened):
    session = opened(*RUN, state(3010, "0300"), stop(2, 3020, "0300"), state(3030, "0300", name="stopped"))
    until(lambda: saved(folder) and saved(folder, f"{A}-2"))
    revision = session.saved_revision
    assert session.delete(KEY) is True
    assert session.saved_revision > revision
    assert (keys(session), session.deleted()) == ([f"{A}-2"], [KEY])
    assert session.clip(KEY, 0, 0) is None
    assert session.delete(KEY) is False
    until(lambda: not saved(folder))
    # The PLC tells of it again after each new connection, and the last part of its record is saved with others.
    feed(session, hello(), stop(1, 2000, "0300"), stop(2, 3020, "0300"), state(3600, "0300", name="stopped"),
         hello(B), stop(1, 10))
    close(session)
    assert keys(session) == [f"{B}-1", f"{A}-2"]
    assert set(os.listdir(folder)) == {f"{A}-2.json", f"{B}-1.json"}
    # Until the tool is closed.
    assert KEY in keys(opened(*RUN))


def test_deleted_stop_of_now_is_still_told(folder, opened):
    """The Monitor view needs it for as long as the PLC stands there."""
    session = opened(*RUN)
    until(lambda: saved(folder))
    session.delete_all()
    until(lambda: not saved(folder))
    assert [(each["key"], each["deleted"], each["saved"]) for each in session.stops()] == [(KEY, True, False)]
    assert ranges(session.clip(KEY, 0, 0)) == [(2000, 2000)]
    assert session.delete(KEY) is False
    feed(session, state(3010, "0300"))
    assert (session.stops(), session.clip(KEY, 0, 0)) == ([], None)


def test_deleted_before_the_state_shows_the_stop(opened):
    session = opened(*RUN[:4])
    session.delete(KEY)
    assert [each["deleted"] for each in session.stops()] == [True]


def test_delete_while_it_is_being_saved(folder, opened, monkeypatch):
    writing, release = threading.Event(), threading.Event()

    def slow(file):
        writing.set()
        release.wait(5)

    monkeypatch.setattr(os, "fsync", slow)
    session = opened(*RUN)
    assert writing.wait(5)
    session.delete_all()
    release.set()
    close(session)
    assert os.listdir(folder) == []


def test_delete_while_loading(folder, monkeypatch):
    for serial in (1, 2, 3):
        Archive(folder).save(small_clip(serial, 1000 + serial))
    reading, release = threading.Event(), threading.Event()
    read = Archive.read

    def slow(self, key):
        reading.set()
        release.wait(5)
        return read(self, key)

    monkeypatch.setattr(Archive, "read", slow)
    session = Session(Archive(folder))
    assert session.archive_status()["loading"] is True
    assert reading.wait(5)
    session.delete_all()
    release.set()
    until(lambda: not session.archive_status()["loading"])
    until(lambda: os.listdir(folder) == [])
    close(session)
    assert session.stops() == []


@pytest.mark.parametrize("damaged", [True, False])
def test_all_that_was_deleted_stays_deleted(folder, monkeypatch, damaged):
    """Also what was not read yet, and what could not be read."""
    Archive(folder).save(small_clip(1))
    if damaged:
        (folder / f"{KEY}.json").write_text("{")
    started, release = threading.Event(), threading.Event()
    look = Archive.keys

    def slow(self):
        started.set()
        release.wait(5)
        return look(self)

    if not damaged:
        monkeypatch.setattr(Archive, "keys", slow)
    session = Session(Archive(folder))
    if damaged:
        until(lambda: session.archive_status()["damaged"] == 1)
    else:
        assert started.wait(5)
    session.delete_all()
    release.set()
    until(lambda: os.listdir(folder) == [])
    until(lambda: not session.archive_status()["loading"])
    feed(session, *RUN, state(3010, "0300"))
    close(session)
    assert (os.listdir(folder), keys(session), session.deleted()) == ([], [], [KEY])


@pytest.mark.parametrize("delete", [lambda session: session.delete(KEY), lambda session: session.delete_all()])
def test_what_cannot_be_deleted_is_shown_again(folder, opened, monkeypatch, delete):
    close(opened(*RUN))
    session = opened()

    def refused(*args, **options):
        raise PermissionError(errno.EACCES, "Permission denied")

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", refused)
        delete(session)
        until(lambda: session.archive_status()["problem"])
        assert session.archive_status()["problem"] == "停止の記録を消せません：フォルダを使う権限がありません"
        assert (keys(session), session.deleted()) == ([KEY], [])
    delete(session)
    until(lambda: not saved(folder))
    until(lambda: session.archive_status()["problem"] is None)
    assert session.stops() == []


def test_without_an_archive():
    session = Session()
    feed(session, *RUN)
    assert session.archive_status() == {"folder": None, "problem": None, "damaged": 0, "loading": False}
    assert session.delete(KEY) is True
    feed(session, hello(B))
    assert session.stops() == []
    close(session)
