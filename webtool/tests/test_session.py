# SPDX-License-Identifier: Apache-2.0
import copy
import itertools
import json
import logging

import pytest

from softplc_tool.session import Session
from softplc_tool.watcher import Connection

A, B = "18f5f7380379207d", "18f5f7380379207e"
START = 100_000_000


def us(scan: int) -> int:
    return START + scan * 10_000


def hello(boot: str = A, step: str = "移動") -> dict:
    return {
        "v": 1, "type": "hello", "instance": "probe", "boot": boot, "start_mono_us": START, "start_wall_us": 7_000_000,
        "cycle_us": 10_000, "input_bytes": 2, "output_bytes": 1, "vars": [],
        "steps": [{"id": 3, "name": step, "limit_us": 0}],
        "conds": [{"id": 1, "name": "確認", "required": "ON"}],
        "causes": [{"id": 1, "text": "時間切れ", "recovery": "再起動する"}],
        "settings": [{"key": "SOFTPLC_ROLE", "value": "none", "source": "default"}], "devices": ["probe-device"],
    }


def scan_line(scan: int, i: str, step: int, name: str, causes: list[int]) -> dict:
    return {"scan": scan, "mono_us": us(scan), "wall_us": 7_000_000 + scan * 10_000, "i": i, "q": "00", "io_fault_run": 0,
            "stats": {}, "diag": {"state": name, "step": step, "in_step_us": 0, "conds": [], "causes": causes}}


def state(scan: int, i: str = "0000", step: int = 3, name: str = "running") -> dict:
    return {"v": 1, "type": "state", **scan_line(scan, i, step, name, [])}


def stop(serial: int, scan: int, i: str = "0000", step: int = 3, causes: tuple = (1,)) -> dict:
    return {"v": 1, "type": "stop", "serial": serial, **scan_line(scan, i, step, "stopped", list(causes))}


def events(*items: list, lost: int = 0) -> dict:
    return {"v": 1, "type": "events", "lost": lost, "items": list(items)}


def event(seq: int, scan: int, kind: object, offset: int, before: int, after: int) -> list:
    return [seq, scan, us(scan), kind, offset, 1, before, after]


def asleep(*lines: dict, hours: float = 2) -> list[dict]:
    """The same after the computer slept: the PLC's clock stood still, and the time of day went on."""
    return [{**line, "wall_us": line["wall_us"] + int(hours * 3_600_000_000)} if "wall_us" in line else line
            for line in lines]


# Runs from scan 0, stops at 2000, and is watched up to 3000.
RUN = [
    hello(),
    events(event(1, 0, "step", 0, 0, 3), event(2, 0, "state", 0, 0, 2), event(3, 500, "I", 0, 0, 1)),
    state(1900, "0100"),
    stop(1, 2000, "0300"),
    events(event(4, 2000, "I", 0, 1, 3), event(5, 2000, "state", 0, 2, 3)),
    state(2010, "0300", name="stopped"),
    state(3000, "0300", name="stopped"),
]
KEY = f"{A}-1"


def fed(*lines: dict) -> Session:
    session = Session()
    for line in lines:
        session.feed(copy.deepcopy(line))
    return session


def ranges(clip: dict) -> list[tuple[int, int]]:
    return [(segment["from_scan"], segment["to_scan"]) for segment in clip["segments"]]


def test_stops_and_clip():
    session = fed(*RUN)
    assert session.stops() == [
        {"key": KEY, "wall_us": 27_000_000, "step": "移動", "causes": ["時間切れ"], "boot": A, "current": True,
         "saved": False, "deleted": False}]
    clip = session.clip(KEY, 10_000_000, 5_000_000)
    assert list(clip) == ["v", "key", "hello", "stop", "segments"]
    assert (clip["v"], clip["key"], clip["stop"]) == (1, KEY, stop(1, 2000, "0300"))
    assert clip["segments"] == [
        {"from_scan": 1000, "to_scan": 2500, "from_us": 110_000_000, "to_us": 125_000_000,
         "base": {"i": [1, 0], "q": [0], "step": 3, "state": 2},
         "events": [event(4, 2000, "I", 0, 1, 3), event(5, 2000, "state", 0, 2, 3)]}]
    assert ranges(session.clip(KEY, 3_600_000_000, 3_600_000_000)) == [(0, 3000)]
    assert ranges(session.clip(KEY, 0, 0)) == [(2000, 2000)]
    assert session.clip(f"{A}-2", 0, 0) is None


def test_stop_line_before_its_events():
    session = fed(*RUN[:4])
    assert ranges(session.clip(KEY, 10_000_000, 5_000_000)) == [(1000, 1900)]
    session.feed(RUN[4])
    clip = session.clip(KEY, 10_000_000, 5_000_000)
    assert ranges(clip) == [(1000, 2000)]
    assert [item[0] for item in clip["segments"][0]["events"]] == [4, 5]


def test_names_that_are_not_in_the_hello():
    session = fed(hello(), stop(1, 10, step=9, causes=(1, 8)))
    assert session.stops()[0]["step"] == "番号9"
    assert session.stops()[0]["causes"] == ["時間切れ", "番号8"]


def test_unknown_kind_and_type(caplog):
    session = fed(*RUN)
    before = (session.stops(), session.revision, session.clip(KEY, 10**9, 10**9)["segments"][0]["base"])
    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            session.feed({"v": 1, "type": "vars"})
            session.feed({"v": 2, "type": "stop"})
        session.feed(events(event(6, 2500, 32, 0, 0, 9)))
    clip = session.clip(KEY, 10**9, 10**9)
    assert (session.stops(), session.revision, clip["segments"][0]["base"]) == before
    assert [item[0] for item in clip["segments"][0]["events"]] == [1, 2, 3, 4, 5]
    assert len(caplog.records) == 2


def test_reconnect_does_not_duplicate():
    session = fed(*RUN)
    before = (session.stops(), session.revision, session.clip(KEY, 10**9, 10**9))
    for line in RUN:
        session.feed(copy.deepcopy(line))
    assert (session.stops(), session.revision, session.clip(KEY, 10**9, 10**9)) == before


def test_reconnect_after_the_plc_dropped_old_events():
    session = fed(*RUN, hello(), events(event(4, 2000, "I", 0, 1, 3), event(5, 2000, "state", 0, 2, 3),
                                       event(6, 3100, "I", 0, 3, 4), lost=3))
    # "lost" counts what this session already has.
    assert ranges(session.clip(KEY, 10**9, 10**9)) == [(0, 3100)]


def test_restart_starts_a_new_run():
    # The last line proves the record up to 3000.
    session = fed(*RUN, state(3010, "0300", name="stopped"))
    old = session.clip(KEY, 10_000_000, 5_000_000)
    revision = session.revision
    session.feed(hello(B, "別の工程"))
    assert (session.revision, session.state, session.state_received) == (revision + 1, None, None)
    session.feed(events(event(1, 1500, "I", 1, 0, 9)))
    session.feed(stop(1, 1600, "0009"))
    assert [(item["key"], item["step"], item["current"]) for item in session.stops()] == [
        (f"{B}-1", "別の工程", True), (KEY, "移動", False)]
    # The range of the old one is fixed.
    assert session.clip(KEY, 3_600_000_000, 3_600_000_000) == old
    assert old["hello"]["steps"] == [{"id": 3, "name": "移動", "limit_us": 0}]
    assert session.clip(f"{B}-1", 10**9, 10**9)["segments"][0]["events"] == [event(1, 1500, "I", 1, 0, 9)]


def test_clip_has_no_settings():
    session = fed(*RUN)
    for clip in (session.clip(KEY, 10**9, 10**9), session.recent(10**9)):
        text = json.dumps(clip)
        assert "settings" not in text and "SOFTPLC_" not in text and "probe-device" not in text
        assert list(clip["hello"]) == ["boot", "cycle_us", "input_bytes", "output_bytes", "steps", "conds", "causes"]


def test_recent():
    assert Session().recent(15_000_000) is None
    clip = fed(*RUN).recent(5_000_000)
    assert (clip["key"], clip["stop"], ranges(clip)) == (None, None, [(2500, 3000)])
    assert fed(hello()).recent(15_000_000)["segments"] == []


def test_revision_moves_only_with_the_history():
    session = Session()
    seen = []
    for line in (*RUN, state(3010, "0300", name="stopped"), hello(B), hello("18f5f7380379207f")):
        session.feed(line)
        seen.append(session.revision)
    assert seen == [0, 0, 0, 1, 1, 1, 1, 1, 2, 2]


def test_history_is_limited():
    session = fed(hello(), *(stop(serial, serial * 10) for serial in range(1, 203)))
    keys = [item["key"] for item in session.stops()]
    assert (len(keys), keys[0], keys[-1]) == (200, f"{A}-202", f"{A}-3")
    assert session.clip(f"{A}-2", 0, 0) is None


def test_state_and_connection():
    session = Session()
    assert (session.connection.kind, session.hello, session.state) == ("connecting", None, None)
    session.set_connection(Connection("live", ""))
    session.feed(hello())
    session.feed(state(10))
    assert (session.connection.kind, session.hello, session.state) == ("live", hello(), state(10))
    assert isinstance(session.state_received, float)


def changed(line: dict, **changes) -> dict:
    return {**line, **changes}


@pytest.mark.parametrize("bad", [
    {}, {"v": 1}, {"v": 1, "type": ["state"]}, {"v": 1, "type": "events"}, {"v": 1, "type": "state"},
    {"v": 1, "type": "stop"}, {"v": 1, "type": "events", "items": 5}, {"v": 1, "type": "events", "items": [7, []]},
    changed(state(3010), scan="3010"), changed(state(3010), mono_us=1.5), changed(state(3010), i="zz00"),
    changed(state(3010), i="00"), changed(state(3010), q=None), changed(state(3010), diag=None),
    changed(state(3010), diag={"state": [], "step": 1, "conds": [], "causes": []}),
    changed(state(3010), diag={"state": "running", "step": None, "conds": [], "causes": []}),
    changed(stop(2, 3010), serial=None), changed(stop(2, 3010), wall_us="x"),
    changed(stop(2, 3010), diag={"state": "stopped", "step": 1, "conds": [], "causes": [[]]}),
])
def test_bad_line_is_skipped_and_logged_once(bad, caplog):
    session = fed(*RUN)
    before = (session.stops(), session.state, session.clip(KEY, 10**9, 10**9))
    with caplog.at_level(logging.WARNING):
        session.feed(bad)
        session.feed(bad)
    assert (session.stops(), session.state, session.clip(KEY, 10**9, 10**9)) == before
    assert len(caplog.records) == 1


@pytest.mark.parametrize("change", [
    {"boot": None}, {"boot": ""}, {"start_mono_us": None}, {"input_bytes": "2"}, {"output_bytes": 10**9},
    {"cycle_us": 0}, {"steps": None}, {"causes": 5},
])
def test_bad_hello_does_not_mix_runs(change, caplog):
    session = fed(*RUN, state(3010, "0300", name="stopped"))
    session.feed(changed(hello(B), **change))
    session.feed(events(event(6, 2600, "I", 1, 0, 9)))
    assert (session.hello, session.state, len(session.stops())) == (None, None, 1)
    assert session.stops()[0]["current"] is False
    assert ranges(session.clip(KEY, 0, 0)) == [(1000, 2500)]


def test_names_of_a_strange_shape():
    line = changed(hello(), steps=[None, {"id": 3}, {"id": 3, "name": 5}], causes=["x"])
    session = fed(line, stop(1, 10))
    assert (session.stops()[0]["step"], session.stops()[0]["causes"]) == ("番号3", ["番号1"])


def test_real_output():
    path = __file__.replace("test_session.py", "data/watch.jsonl")
    with open(path, encoding="utf-8") as lines:
        session = fed(*(json.loads(line) for line in lines))
    stopped, = session.stops()
    assert (stopped["key"], stopped["step"], stopped["causes"]) == ("18f86b7a61d58649-1", "確認待ち", ["時間切れ"])
    segment, = session.clip(stopped["key"], 10_000_000, 5_000_000)["segments"]
    assert (segment["from_scan"], segment["from_us"], segment["base"]["step"]) == (0, 93_610_939, 0)
    assert [item[0] for item in segment["events"]] == [1, 2, 3, 4]


def test_stop_stays_in_the_record_when_the_computer_slept():
    # The PLC went on while nobody read, and has dropped all it did since.
    session = fed(*RUN, state(3010, "0300", name="stopped"), hello(), stop(1, 2000, "0300"),
                  events(event(900, 9000, "I", 0, 7, 8), lost=899), state(9001, "0800"))
    clip = session.clip(KEY, 10_000_000, 3_600_000_000)
    assert ranges(clip) == [(1000, 3000), (9000, 9001)]
    assert ranges(session.clip(KEY, 0, 0)) == [(2000, 2000)]


@pytest.mark.parametrize("next_line", [hello(B), changed(hello(B), steps=None)])
def test_closed_run_ends_where_it_is_proved(next_line):
    # Byte 1 was 9 for a moment before scan 2100, and those events never came.
    session = fed(*RUN[:6], state(2100, "0300", name="stopped"))
    assert ranges(session.clip(KEY, 0, 5_000_000)) == [(2000, 2100)]
    session.feed(next_line)
    assert ranges(session.clip(KEY, 0, 0)) == [(1000, 2010)]


@pytest.mark.parametrize("end", [state(2001, "0300", name="stopped"), {"v": 1, "type": "stalled", "reason": "no_scan"}])
def test_closed_run_has_the_stop_of_a_complete_pass(end):
    # What softplc-watch writes of a PLC that was killed ends with "stalled" instead of a state.
    session = fed(*RUN[:5], end, hello(B))
    clip = session.clip(KEY, 0, 0)
    assert ranges(clip) == [(1000, 2000)]
    assert [item[0] for item in clip["segments"][0]["events"]] == [4, 5]


def test_closed_run_leaves_out_the_stop_of_a_broken_pass():
    # Another change of scan 2000 may have been on its way.
    session = fed(*RUN[:5], hello(B))
    assert ranges(session.clip(KEY, 0, 0)) == [(1000, 1999)]


def test_waiting_proves_nothing():
    # A new softplc-watch says it too, after a pass of the one before broke off.
    session = fed(*RUN[:5], {"v": 1, "type": "waiting", "reason": "not_found"}, hello(B))
    assert ranges(session.clip(KEY, 0, 0)) == [(1000, 1999)]


def test_stop_without_a_step():
    session = fed(hello(), stop(1, 10, step=0))
    assert session.stops()[0]["step"] == "工程なし"


# --- the stop the PLC is standing in ---


def standing_after(*lines: dict) -> list[str | None]:
    session, seen = Session(), []
    for line in lines:
        session.feed(copy.deepcopy(line))
        seen.append(session.standing)
    return seen


def test_standing():
    assert standing_after(*RUN) == [None, None, None, KEY, KEY, KEY, KEY]
    assert standing_after(*RUN, state(3010, "0300"), state(3050, "0300", name="stopped"), stop(2, 3040, "0300"),
                          state(3060, "0300", name="stopped"))[7:] == [None, None, f"{A}-2", f"{A}-2"]
    # The same lines again after a new connection, and then another PLC.
    assert standing_after(*RUN, state(3010, "0300"), *RUN[:4], state(3020, "0300", name="stopped"), hello(B))[7:] == [
        None, None, None, None, None, None, None]
    assert standing_after(*RUN, *RUN[:6], hello(B))[7:] == [KEY, KEY, KEY, KEY, KEY, KEY, None]


def test_stop_that_was_over_before_its_line_came():
    assert standing_after(*RUN, state(3010, "0300"), stop(2, 3005, "0300"))[7:] == [None, None]


def test_only_the_events_show_that_the_plc_went_on():
    """It ran for less than the time between two states."""
    went_on = events(event(6, 3003, "state", 0, 3, 2), event(7, 3006, "state", 0, 2, 3))
    assert standing_after(*RUN, went_on, state(3007, "0300", name="stopped"), stop(2, 3006, "0300"))[7:] == [
        None, None, f"{A}-2"]


def test_deleted_stop_does_not_come_back_with_the_next():
    """The state of the next stop is here before its line."""
    session = fed(*RUN)
    session.delete(KEY)
    session.feed(state(3010, "0300"))
    assert session.stops() == []
    session.feed(state(3050, "0300", name="stopped"))
    assert (session.stops(), session.clip(KEY, 0, 0)) == ([], None)


# --- the time of day ---


def test_clock_that_was_moved_inside_a_record():
    session = fed(*RUN[:6], *asleep(state(2100, "0300", name="stopped"), state(3000, "0300", name="stopped")))
    clock = [[100_000_000, 7_000_000], [120_100_000, 27_100_000], [121_000_000, 7_228_000_000]]
    clip = session.clip(KEY, 10_000_000, 5_000_000)
    assert list(clip) == ["v", "key", "hello", "stop", "segments", "clock"]
    assert clip["clock"] == clock
    assert session.recent(15_000_000)["clock"] == clock
    # Not where it was steady.
    assert "clock" not in session.clip(KEY, 10_000_000, 0)
    assert "clock" not in session.recent(5_000_000)


def test_clock_that_was_moved_back():
    session = fed(*RUN[:6], *asleep(state(2100, "0300", name="stopped"), hours=-0.001))
    assert session.clip(KEY, 0, 5_000_000)["clock"][1:] == [[120_100_000, 27_100_000], [121_000_000, 24_400_000]]


def test_sleep_before_the_first_line():
    """The tool was opened later: only the start of the PLC tells that something is wrong before the stop."""
    session = fed(hello(), *asleep(stop(1, 2000)))
    assert session.clip(KEY, 10_000_000, 0)["clock"] == [[100_000_000, 7_000_000], [120_000_000, 7_227_000_000]]


BEGIN = [hello(), events(event(1, 0, "step", 0, 0, 3), event(2, 0, "state", 0, 0, 2))]


def test_slow_drift_is_no_jump():
    """0.1 s in each second, 6 s in all."""
    lines = [changed(state(number * 100), wall_us=7_000_000 + number * 1_100_000) for number in range(1, 61)]
    clock = fed(*BEGIN, *lines).recent(60_000_000)["clock"]
    apart = [wall - mono for mono, wall in clock]
    assert 5_000_000 < apart[-1] - apart[0]
    assert max(after - before for before, after in itertools.pairwise(apart)) <= 1_000_000


def test_points_of_the_clock_are_limited():
    lines = [line for number in range(1, 1500) for line in asleep(state(number * 10), hours=number % 2)]
    clock = fed(*BEGIN, *lines).recent(3_600_000_000)["clock"]
    assert len(clock) == 1000
    assert clock[-1] == [us(14_990), 3_756_900_000]
    assert clock[0][0] > us(0)


@pytest.mark.parametrize("wall_us", [None, "1", -5])
def test_start_without_a_time_of_day(wall_us):
    session = fed(changed(hello(), start_wall_us=wall_us), *RUN[1:])
    assert "clock" not in session.clip(KEY, 10_000_000, 5_000_000)
