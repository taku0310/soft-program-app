# SPDX-License-Identifier: Apache-2.0
import json

import pytest

from softplc_tool.timeline import BadLine, Timeline

HELLO = {"boot": "18f5f7380379207d", "start_mono_us": 1_000_000, "cycle_us": 10_000, "input_bytes": 2, "output_bytes": 1}
EVER = 10**15


def us(scan: int) -> int:
    return 1_000_000 + scan * 10_000


def event(seq: int, scan: int, kind: object, offset: int, before: int, after: int) -> list:
    return [seq, scan, us(scan), kind, offset, 1, before, after]


def state(scan: int, i: str = "0000", q: str = "00", step: int = 0, name: str = "none") -> dict:
    return {"v": 1, "type": "state", "scan": scan, "mono_us": us(scan), "wall_us": 5, "i": i, "q": q,
            "diag": {"state": name, "step": step, "conds": [], "causes": []}}


def everything(timeline: Timeline) -> list[dict]:
    return timeline.window(0, EVER)


def value(segments: list[dict], scan: int, kind: str, offset: int = 0) -> object:
    """The rule a reader of the segments follows."""
    for segment in segments:
        if segment["from_scan"] <= scan <= segment["to_scan"]:
            base = segment["base"]
            found = base[kind] if kind in ("step", "state") else base[kind.lower()][offset]
            for item in segment["events"]:
                if item[1] <= scan and item[3] == kind and item[4] == offset:
                    found = item[7]
            return found
    return "no record"


def ranges(segments: list[dict]) -> list[tuple[int, int]]:
    return [(segment["from_scan"], segment["to_scan"]) for segment in segments]


def test_value_at_scan():
    timeline = Timeline(HELLO)
    timeline.add_events([[1, 5, us(5), "I", 0, 1, 0, 1], [2, 9, us(9), "I", 0, 1, 1, 3]], 0)
    segments = everything(timeline)
    assert [value(segments, scan, "I") for scan in (4, 5, 8, 9)] == [0, 1, 1, 3]
    assert ranges(segments) == [(0, 9)]
    assert segments[0]["base"] == {"i": [0, 0], "q": [0], "step": 0, "state": 0}


def test_changes_of_one_scan_apply_in_their_order():
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 5, "I", 0, 0, 1), event(2, 5, "I", 0, 1, 2)], 0)
    assert value(everything(timeline), 5, "I") == 2


def test_state_line_newer_than_events():
    timeline = Timeline(HELLO)
    timeline.add_state(state(20, i="0700"))
    # Something changed that has not arrived yet, so nothing is said about those scans.
    assert everything(timeline) == []
    timeline.add_events([event(1, 15, "I", 0, 0, 7)], 0)
    segments = everything(timeline)
    assert [value(segments, scan, "I") for scan in (14, 15, 20, 21)] == [0, 7, 7, "no record"]


def test_state_lines_extend_the_record():
    timeline = Timeline(HELLO)
    timeline.add_state(state(10))
    assert ranges(everything(timeline)) == [(0, 10)]
    timeline.add_events([event(1, 12, "state", 0, 0, 2)], 0)
    timeline.add_state(state(20, name="running"))
    assert ranges(everything(timeline)) == [(0, 20)]
    assert value(everything(timeline), 20, "state") == 2


def test_first_event_is_not_one():
    timeline = Timeline(HELLO)
    timeline.add_events([event(500, 100, "Q", 0, 1, 2), event(501, 110, "I", 0, 7, 8)], 499)
    segments = everything(timeline)
    assert ranges(segments) == [(100, 110)]
    assert segments[0]["base"] == {"i": [7, None], "q": [1], "step": None, "state": None}
    timeline.add_state(state(120, i="0804", q="02", step=3, name="running"))
    segments = everything(timeline)
    assert segments[0]["base"] == {"i": [7, 4], "q": [1], "step": 3, "state": 2}
    assert value(segments, 100, "I", 1) == 4


def test_a_later_before_wins_over_the_state_line():
    timeline = Timeline(HELLO)
    timeline.add_events([event(500, 100, "Q", 0, 1, 2)], 499)
    timeline.add_state(state(120, i="0009", q="02"))
    timeline.add_events([event(501, 115, "I", 1, 4, 9)], 0)
    segments = everything(timeline)
    assert [value(segments, scan, "I", 1) for scan in (100, 114, 115, 120)] == [4, 4, 9, 9]


def test_gap():
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 10, "I", 0, 0, 1), event(2, 20, "I", 0, 1, 2), event(3, 30, "I", 0, 2, 3)], 0)
    timeline.add_events([event(104, 60, "I", 0, 8, 9), event(105, 70, "I", 0, 9, 1)], 100)
    segments = everything(timeline)
    assert ranges(segments) == [(0, 29), (60, 70)]
    assert [value(segments, scan, "I") for scan in (29, 30, 59, 60, 70)] == [2, "no record", "no record", 9, 1]
    assert segments[1]["base"] == {"i": [8, None], "q": [None], "step": None, "state": None}


def test_scan_cut_by_a_gap():
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 40, "I", 0, 0, 1), event(2, 50, "I", 0, 1, 2)], 0)
    timeline.add_events([event(103, 80, "I", 0, 5, 6)], 100)
    first = everything(timeline)[0]
    assert (first["to_scan"], first["to_us"]) == (49, 1_490_000)
    assert first["events"] == [event(1, 40, "I", 0, 0, 1)]


def test_gap_forgets_what_a_state_line_after_it_said():
    timeline = Timeline(HELLO)
    timeline.add_events([event(500, 100, "I", 0, 0, 1), event(501, 110, "I", 0, 1, 2)], 499)
    timeline.add_state(state(120, i="0204"))
    timeline.add_events([event(700, 200, "I", 0, 5, 6)], 198)
    # Byte 1 may have changed after scan 109 and before 120.
    assert everything(timeline)[0]["base"]["i"] == [0, None]


def test_unknown_kind_does_not_change_values():
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 5, "I", 0, 0, 1), event(2, 6, 32, 0, 0, 99), event(3, 7, "I", 1, 0, 1)], 0)
    segments = everything(timeline)
    assert ranges(segments) == [(0, 7)]
    assert value(segments, 7, "I") == 1
    assert [item[0] for item in segments[0]["events"]] == [1, 3]


def test_old_events_are_folded():
    items = [event(1, 10, "I", 0, 0, 1), event(2, 20, "Q", 0, 0, 5), event(3, 20, "I", 0, 1, 2),
             event(4, 30, "I", 1, 0, 6), event(5, 40, "I", 0, 2, 3)]
    full, short = Timeline(HELLO), Timeline(HELLO, max_events=3)
    full.add_events(items, 0)
    for item in items:
        short.add_events([item], 0)
    assert ranges(everything(short)) == [(20, 40)]
    assert len(everything(short)[0]["events"]) == 3
    assert everything(short)[0]["from_us"] == 1_200_000
    for scan, expected in ((20, [2, 0, 5]), (30, [2, 6, 5]), (40, [3, 6, 5])):
        for timeline in (full, short):
            segments = everything(timeline)
            found = [value(segments, scan, "I", 0), value(segments, scan, "I", 1), value(segments, scan, "Q")]
            assert found == expected


def test_folding_drops_a_whole_old_segment():
    timeline = Timeline(HELLO, max_events=2)
    timeline.add_events([event(1, 10, "I", 0, 0, 1), event(2, 20, "I", 0, 1, 2)], 0)
    timeline.add_events([event(10, 50, "I", 0, 5, 6), event(11, 60, "I", 0, 6, 7), event(12, 70, "I", 0, 7, 8)], 7)
    segments = everything(timeline)
    assert ranges(segments) == [(50, 70)]
    assert [value(segments, scan, "I") for scan in (50, 60, 70)] == [6, 7, 8]


def test_window_cuts_and_folds():
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 10, "I", 0, 0, 1), event(2, 20, "I", 0, 1, 2), event(3, 30, "I", 0, 2, 3)], 0)
    segment, = timeline.window(us(15), us(25))
    assert (segment["from_scan"], segment["to_scan"]) == (15, 25)
    assert (segment["from_us"], segment["to_us"]) == (1_150_000, 1_250_000)
    assert segment["base"]["i"] == [1, 0]
    assert segment["events"] == [event(2, 20, "I", 0, 1, 2)]
    # Both ends count.
    segment, = timeline.window(us(20), us(20))
    assert (segment["from_scan"], segment["to_scan"], segment["base"]["i"][0]) == (20, 20, 1)
    assert segment["events"] == [event(2, 20, "I", 0, 1, 2)]
    # Between two scans there is none.
    assert timeline.window(us(20) + 1, us(21) - 1) == []
    assert timeline.window(us(31), us(99)) == []


def test_window_far_into_many_events():
    timeline = Timeline(HELLO)
    # Every scan adds 1 to byte 0, which wraps at 256.
    timeline.add_events([event(n, n, "I", 0, (n - 1) % 256, n % 256) for n in range(1, 20_001)], 0)
    segment, = timeline.window(us(15_000), us(15_010))
    assert (segment["base"]["i"][0], segment["events"][0][0], len(segment["events"])) == (151, 15_000, 11)
    segment, = timeline.window(us(4_096), us(4_096))
    assert (segment["base"]["i"][0], segment["events"][0][7]) == (255, 0)


def test_idle_scans_get_their_time_from_state_lines():
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 0, "state", 0, 0, 2)], 0)
    # From scan 1000 on, a scan takes 20 ms.
    for scan in range(10, 1001, 10):
        timeline.add_state(state(scan, name="running"))
    for scan in range(1010, 2001, 10):
        line = state(scan, name="running")
        line["mono_us"] = us(1000) + (scan - 1000) * 20_000
        timeline.add_state(line)
    segment, = timeline.window(us(1000) + 4_000_000, us(1000) + 6_000_000)
    assert (segment["from_scan"], segment["to_scan"]) == (1200, 1300)


def test_state_lines_do_not_pile_up():
    timeline = Timeline(HELLO)
    for scan in range(0, 2_000_000, 100):
        timeline.add_state(state(scan))
    assert len(timeline._marks) == 7200
    assert ranges(everything(timeline)) == [(0, 1_999_900)]


@pytest.mark.parametrize("bad", [
    None, [], [2, 6], {}, ["2", 6, 7, "I", 0, 1, 0, 1], [True, 6, us(6), "I", 0, 1, 0, 1],
    [2, 6, us(6), "I", 2, 1, 0, 1], [2, 6, us(6), "I", -1, 1, 0, 1], [2, 6, us(6), "I", 0, 1, 0, 256],
    [2, 6, us(6), "I", 0, 1, None, 1], [2, 4, us(4), "I", 0, 1, 0, 1],
])
def test_bad_item_is_a_gap(bad):
    timeline = Timeline(HELLO)
    with pytest.raises(BadLine):
        timeline.add_events([event(1, 5, "I", 0, 0, 1), bad, event(3, 7, "I", 0, 4, 5)], 0)
    segments = everything(timeline)
    assert ranges(segments) == [(0, 4), (7, 7)]
    assert value(segments, 7, "I") == 5


def test_segments_are_json():
    timeline = Timeline(HELLO)
    timeline.add_events([event(500, 100, "Q", 0, 1, 2)], 499)
    assert json.loads(json.dumps(everything(timeline))) == [
        {"from_scan": 100, "to_scan": 100, "from_us": 2_000_000, "to_us": 2_000_000,
         "base": {"i": [None, None], "q": [1], "step": None, "state": None},
         "events": [[500, 100, 2_000_000, "Q", 0, 1, 1, 2]]}]


def stop_then_quiet() -> Timeline:
    """Stops at scan 50, the last event. The state lines after it are of scans 51, 60 and 70."""
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 40, "I", 0, 0, 1), event(2, 40, "state", 0, 0, 2)], 0)
    timeline.add_state(state(45, i="0100", name="running"))
    timeline.add_state({**state(50, i="0100", name="stopped"), "type": "stop", "serial": 1})
    timeline.add_events([event(3, 50, "state", 0, 2, 3)], 0)
    for scan in (51, 60, 70):
        timeline.add_state(state(scan, i="0100", name="stopped"))
    return timeline


def test_gap_after_a_quiet_time_keeps_what_was_proved():
    timeline = stop_then_quiet()
    timeline.add_events([event(103, 90, "I", 0, 5, 6)], 99)
    segments = everything(timeline)
    # The line of scan 70 proves that nothing was missing up to 60, but not up to 70.
    assert ranges(segments) == [(0, 60), (90, 90)]
    assert segments[0]["to_us"] == 1_600_000
    assert [value(segments, scan, "state") for scan in (49, 50, 60, 61)] == [2, 3, 3, "no record"]


def test_state_line_just_before_a_gap_is_no_proof():
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 40, "I", 0, 0, 1), event(2, 50, "I", 0, 1, 2)], 0)
    timeline.add_state(state(60, i="0200"))
    timeline.add_events([event(103, 80, "I", 0, 5, 6)], 100)
    assert ranges(everything(timeline)) == [(0, 49), (80, 80)]


def test_stop_line_is_proved_by_the_state_line_of_its_pass():
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 40, "state", 0, 0, 2)], 0)
    timeline.add_state(state(45, name="running"))
    timeline.add_state({**state(50, name="stopped"), "type": "stop", "serial": 1})
    timeline.add_events([event(2, 50, "state", 0, 2, 3)], 0)
    timeline.add_state(state(51, name="stopped"))
    timeline.add_events([event(103, 80, "I", 0, 5, 6)], 100)
    assert ranges(everything(timeline)) == [(0, 50), (80, 80)]


def test_stop_line_proves_nothing():
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 40, "state", 0, 0, 3)], 0)
    timeline.add_state(state(45, name="stopped"))
    # It is written before the events of its pass are read.
    timeline.add_state({**state(70, name="stopped"), "type": "stop", "serial": 2})
    timeline.add_events([event(103, 80, "I", 0, 5, 6)], 100)
    assert ranges(everything(timeline)) == [(0, 39), (80, 80)]


def test_no_proof_after_an_unreadable_event():
    timeline = Timeline(HELLO)
    timeline.add_events([event(1, 40, "I", 0, 0, 1)], 0)
    timeline.add_state(state(45, i="0100"))
    with pytest.raises(BadLine):
        timeline.add_events([None], 0)
    for scan in (55, 65, 75):
        timeline.add_state(state(scan, i="0100"))
    timeline.add_events([event(3, 80, "I", 0, 5, 6)], 0)
    assert ranges(everything(timeline)) == [(0, 39), (80, 80)]


@pytest.mark.parametrize("items", [[[501, 110, us(110), "I", 1, 1, 4, 999]], None])
def test_record_does_not_go_on_past_an_unreadable_event(items):
    timeline = Timeline(HELLO)
    timeline.add_events([event(500, 100, "I", 0, 0, 1)], 499)
    with pytest.raises(BadLine):
        timeline.add_events(items, 0)
    for scan in (120, 130):
        timeline.add_state(state(scan, i="0109"))
    segment, = everything(timeline)
    assert (segment["from_scan"], segment["to_scan"], segment["base"]["i"]) == (100, 100, [0, None])
    # A good event later starts a new segment.
    timeline.add_events([event(502, 140, "I", 0, 1, 2)], 0)
    timeline.add_state(state(150, i="0209"))
    assert ranges(everything(timeline)) == [(140, 150)]
    assert everything(timeline)[0]["base"]["i"] == [1, 9]


def test_state_line_ahead_of_an_unreadable_event_tells_nothing():
    timeline = Timeline(HELLO)
    timeline.add_events([event(500, 100, "I", 0, 0, 1)], 499)
    timeline.add_state(state(112, i="0209"))
    with pytest.raises(BadLine):
        timeline.add_events([event(501, 111, "I", 0, 1, 2), event(502, 112, "I", 1, 4, 999)], 0)
    segment, = everything(timeline)
    assert (segment["from_scan"], segment["to_scan"], segment["base"]["i"]) == (100, 111, [0, None])
