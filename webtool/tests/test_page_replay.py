# SPDX-License-Identifier: Apache-2.0
import json
import re
import time
from urllib.request import urlopen

import pytest
from playwright.sync_api import expect

from scenarios import CONNECTED, RUNNING, START_MONO_US, STOPPED, cond, diag, hello

ONLY_AT_THE_STOP = "条件の値は、止まった瞬間だけ記録されています"
BEFORE = b"\x01\x01\x00"
AFTER = b"\x01\x00\x00"


def show(tool, page, run: bool = True) -> None:
    if run:
        tool.plc.run()
    tool.start()
    page.goto(tool.url)


def open_stop(page, at: int = 0) -> None:
    page.locator("#history tbody tr").nth(at).click()
    expect(page.locator("#slider")).to_be_visible()


def mode(page, name: str):
    return page.locator("#modes").get_by_role("button", name=name, exact=True)


def watched(page, address: str):
    return page.locator(f'#watch tr[data-address="{address}"] [data-cell="value"]')


def expect_scan(page, scan: int) -> None:
    expect(page.locator("#slider")).to_have_value(str(scan))
    expect(page.locator("#moment-scan")).to_have_text(f"スキャン {scan}")


def go_to(page, scan: int) -> None:
    page.locator("#slider").evaluate(
        "(slider, scan) => { slider.value = scan; slider.dispatchEvent(new Event('input')); }", scan)
    expect_scan(page, scan)


def blocks(page, track: str) -> list[list]:
    """What is drawn in a track: [kind, text, from, to], the places in 1/100 of its width."""
    return page.locator(f'[data-track="{track}"]').evaluate("""track => {
      const all = track.getBoundingClientRect();
      const part = x => Math.round((x - all.left) / all.width * 100);
      return [...track.children].map(block => {
        const box = block.getBoundingClientRect();
        return [block.dataset.kind, block.textContent, part(box.left), part(box.right)];
      });
    }""")


# --- the position ---


def test_open_from_history(tool, page):
    tool.plc.begin()
    tool.plc.stop(41, i=b"\x01\x00\x00", q=b"\x00\x80")
    show(tool, page)
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    tool.plc.set(i=b"\x01\x01\x00", q=b"\x00\x00")
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    open_stop(page)
    expect_scan(page, 41)
    expect(page.locator("#moment")).to_have_text("止まった瞬間")
    expect(page.locator("#moment-time")).to_contain_text("13:42:07.310")
    expect(page.locator("#tab")).to_contain_text("13:42:07.310 の停止")
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    expect(watched(page, "%QX1.7")).to_have_text("ON")
    expect(page.locator("#history tr[aria-current]")).to_have_count(1)
    expect(page.locator(".split > .pane-left")).to_be_visible()
    expect(page.locator(".split > *")).to_have_count(1)


def test_step_by_scan(tool, page):
    tool.plc.begin()
    tool.plc.stop(41, i=AFTER)
    show(tool, page)
    open_stop(page)
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    page.locator("#scan-back").click()
    expect_scan(page, 40)
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    page.locator("#scan-forward").click()
    page.locator("#scan-forward").click()
    expect_scan(page, 42)
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    expect(page.locator("#moment")).to_have_text("停止の 約0.01秒後")
    page.locator("#to-stop").click()
    expect_scan(page, 41)


def test_next_change(tool, page):
    tool.plc.begin()
    tool.plc.tick(16)
    tool.plc.set(q=b"\x01\x00")  # at 17, a signal that is not shown
    tool.plc.stop(41)
    show(tool, page)
    open_stop(page)
    page.locator("#change-back").click()
    expect_scan(page, 17)
    page.locator("#change-back").click()
    expect_scan(page, 0)
    expect(page.locator("#change-back")).to_be_disabled()
    expect(page.locator("#scan-back")).to_be_disabled()
    page.locator("#change-forward").click()
    expect_scan(page, 17)
    page.locator("#change-forward").click()
    expect_scan(page, 41)
    expect(page.locator("#change-forward")).to_be_disabled()


def test_keyboard_slider(tool, page):
    tool.plc.begin()
    tool.plc.stop(41, i=AFTER)
    show(tool, page)
    open_stop(page)
    page.locator("#slider").focus()
    page.keyboard.press("ArrowLeft")
    expect_scan(page, 40)
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    page.keyboard.press("ArrowLeft")
    expect_scan(page, 39)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    expect_scan(page, 41)
    expect(page.locator("#slider")).to_have_attribute("aria-valuetext", re.compile("^止まった瞬間"))


# --- what is not recorded ---


def gap(plc) -> None:
    """Recorded 0 to 19 and from 60 on, with the stop at 80."""
    plc.begin()
    plc.tick(20)
    plc.set(q=b"\x01\x00")  # at 21: the last before the hole, which may be incomplete
    plc.lose(38, i=AFTER, q=b"\x00\x00")
    plc.set(q=b"\x01\x80")  # at 60
    plc.stop(80, i=BEFORE)


def test_gap_is_no_record(tool, page):
    gap(tool.plc)
    show(tool, page)
    open_stop(page)
    page.locator("#change-back").click()
    expect_scan(page, 60)
    # Not over the hole: it stops there and says so.
    page.locator("#change-back").click()
    expect_scan(page, 59)
    for address in ("%IX1.0", "%QX1.7"):
        expect(watched(page, address)).to_have_text("記録なし")
    expect(page.locator("#no-record")).to_be_visible()
    expect(page.locator("#step")).to_have_text("記録なし")
    expect(page.locator("#watch [data-cell=value]", has_text="OFF")).to_have_count(0)
    page.locator("#scan-back").click()
    expect_scan(page, 58)
    expect(watched(page, "%IX1.0")).to_have_text("記録なし")
    page.locator("#change-back").click()
    expect_scan(page, 0)
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    expect(page.locator("#no-record")).to_be_hidden()
    page.locator("#change-forward").click()
    expect_scan(page, 21)
    expect(watched(page, "%IX1.0")).to_have_text("記録なし")
    page.locator("#change-forward").click()
    expect_scan(page, 60)
    for track in ("step", "%IX1.0", "%QX1.7"):
        assert [block[1] for block in blocks(page, track) if block[0] == "none"] == ["記録なし"], track


def test_unknown_byte_is_no_record(tool, page):
    """After a hole, an address is unknown until something tells its value. Here nothing does before the next hole."""
    tool.plc.begin()
    tool.plc.lose(20)
    tool.plc.write({"v": 1, "type": "events", "lost": 5, "items": [
        [10, 30, START_MONO_US + 300_000, "Q", 1, 1, 0, 128], [11, 34, START_MONO_US + 340_000, "Q", 1, 1, 128, 0]]})
    tool.plc.lose(20, events=20)
    tool.plc.stop(80)
    show(tool, page)
    open_stop(page)
    go_to(page, 31)
    expect(watched(page, "%QX1.7")).to_have_text("ON")
    expect(watched(page, "%IX1.0")).to_have_text("記録なし")
    expect(page.locator("#step")).to_have_text("記録なし")


def test_stop_outside_the_record(tool, page):
    """The clip has nothing, and the stop line still tells the values of its own scan."""
    def empty(route):
        answer = route.fetch()
        route.fulfill(response=answer, json={**answer.json(), "segments": []})

    page.route("**/api/clips/*", empty)
    tool.plc.begin()
    tool.plc.stop(1200, i=AFTER)
    # Of a PLC that is gone, so that nothing can still come.
    tool.plc.boot(hello(boot="00000000000000b2"), i=BEFORE, diag=RUNNING)
    show(tool, page)
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    open_stop(page)
    expect_scan(page, 1200)
    expect(page.locator("#moment")).to_have_text("止まった瞬間")
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    expect(page.locator("#only-stop")).to_be_visible()
    expect(page.locator("#replay-conditions")).to_be_visible()
    expect(page.locator("#step")).to_have_text("確認待ち")
    page.locator("#scan-back").click()
    expect_scan(page, 1199)
    expect(watched(page, "%IX1.0")).to_have_text("記録なし")
    expect(page.locator("#no-record")).to_be_visible()
    assert [block[:2] for block in blocks(page, "%IX1.0")] == [["none", "記録なし"]]


def test_estimated_time(tool, page):
    tool.plc.begin()
    tool.plc.tick(16)
    tool.plc.set(q=b"\x01\x00")  # at 17
    tool.plc.stop(41)
    show(tool, page)
    open_stop(page)
    expect(page.locator("#moment-time")).not_to_contain_text("約")
    page.locator("#scan-back").click()
    expect(page.locator("#moment")).to_have_text("停止の 約0.01秒前")
    expect(page.locator("#moment-time")).to_have_text(re.compile("^約.*13:42:07.300$"))
    page.locator("#change-back").click()
    expect_scan(page, 17)
    expect(page.locator("#moment")).to_have_text("停止の 0.24秒前")
    expect(page.locator("#moment-time")).to_have_text(re.compile("^[^約]*13:42:07.070$"))


# Of the recorded scans. The page leaves it out on that day, and the year within that year.
DATE = r"((2026/)?12/30 )?"


def expect_time(page, scan: int, time: str) -> None:
    go_to(page, scan)
    expect(page.locator("#moment-time")).to_have_text(re.compile(rf"^{time}$"))


def expect_both_sides_of_the_sleep(page) -> None:
    expect_time(page, 17, rf"{DATE}13:42:07\.070")
    expect_time(page, 41, rf"{DATE}13:42:07\.310")
    expect_time(page, 45, rf"約{DATE}13:42:07\.350")
    expect_time(page, 60, "時刻は不明")
    expect(page.locator("#moment")).to_have_text("停止の 約0.19秒後")
    expect_time(page, 72, rf"{DATE}15:42:07\.620")
    expect(page.locator("#moment")).to_have_text("停止の 0.31秒後")
    expect_time(page, 80, rf"約{DATE}15:42:07\.700")


def test_time_of_day_after_a_sleep(tool, page):
    """The PLC's clock stood still for 2 hours between the scans 51 and 71."""
    tool.plc.begin()
    tool.plc.tick(16)
    tool.plc.set(q=b"\x01\x00")  # at 17
    tool.plc.stop(41)
    tool.plc.tick(10)
    tool.plc.move_clock(2)
    tool.plc.tick(20)
    tool.plc.set(i=AFTER)  # at 72
    tool.plc.tick(10)
    show(tool, page, run=False)
    open_stop(page)
    expect(page.locator("#slider")).to_have_attribute("max", "82")
    expect_both_sides_of_the_sleep(page)
    # From the file, when the PLC is gone.
    tool.plc.tick(600)
    expect(page.locator("#slider")).to_have_attribute("max", "541")
    expect(page.locator("#history tbody tr")).to_contain_text("保存済み")
    tool.stop()
    tool.docker.set(container="exited")
    tool.start()
    page.reload()
    open_stop(page)
    expect_both_sides_of_the_sleep(page)


def test_time_of_day_after_a_sleep_without_a_stop(tool, page):
    tool.plc.begin()
    tool.plc.tick(20)
    tool.plc.move_clock(2)
    tool.plc.tick(20)
    show(tool, page, run=False)
    mode(page, "リプレイ").click()
    expect_time(page, 40, rf"約?{DATE}15:42:07\.300")
    expect_time(page, 10, rf"約{DATE}13:42:07\.000")
    expect_time(page, 30, "時刻は不明")


@pytest.mark.parametrize(("clock", "us", "expected"), [
    (None, 500, 9_500), (None, 2_000, 11_000),  # only the pair of the stop
    ([[0, 9_000], [5_000_000, 5_609_000]], 2_500_500, 2_809_500),  # a drift of 0.6 s: between its two ends
    ([[0, 9_000], [5_000_000, 9_009_000]], 1_000, 10_000),
    ([[0, 9_000], [5_000_000, 9_009_000]], 1_001, None),  # a jump: known up to the stop, and from the next line on
    ([[0, 9_000], [5_000_000, 9_009_000]], 5_000_000, 9_009_000),
    ([[0, 9_000], [5_000_000, 9_009_000]], 6_000_000, 10_009_000),
    ([[500, 9_500], [5_000_000, 9_009_000]], 499, None),  # what was before is not known any more
])
def test_time_of_day_between_two_lines(tool, page, clock, us, expected):
    """The stop is at 1,000 us, which is 10,000 us by the time of day."""
    tool.start()
    page.goto(tool.url)
    found = page.evaluate("""async ([clock, us]) => {
      const { timeOfDay } = await import("/static/js/model.js");
      return timeOfDay(clock ?? undefined, { us: 1000, wallUs: 10000 }, us);
    }""", [clock, us])
    assert found == expected


# --- not live ---


def test_replay_is_not_live(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    open_stop(page)
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    tool.plc.set(i=AFTER, diag=RUNNING)
    expect(page.locator("#status-state")).to_have_text("運転中")
    page.wait_for_timeout(300)
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    expect(page.locator("#replaying")).to_have_text("リプレイ中")
    expect(page.locator("#replaying")).to_be_in_viewport()
    expect(page.locator("#watch-cap")).to_have_text("登録モニタ（リプレイ中 止まった瞬間）")
    assert page.locator("#watch-cap").evaluate("cap => getComputedStyle(cap).backgroundColor") != "rgb(223, 228, 234)"
    page.locator("#back-to-now").click()
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    expect(page.locator("#watch-cap")).to_have_text("登録モニタ（今の値）")
    expect(watched(page, "%IX1.0")).to_have_text("OFF")


def test_never_mixed_in_one_frame(tool, page):
    """Now the signal is OFF, at the stop it was ON: heading and value must change together."""
    tool.plc.begin()
    tool.plc.stop(41)
    tool.plc.set(i=AFTER)
    show(tool, page)
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    page.evaluate("""() => {
      window.seen = new Set();
      const look = () => {
        const cap = document.getElementById("watch-cap").textContent.includes("リプレイ中") ? "replay" : "live";
        const view = document.getElementById("replay") ? "replay" : "live";
        window.seen.add([cap, view, document.querySelector('#watch [data-address="%IX1.0"] [data-cell=value]').textContent].join());
        requestAnimationFrame(look);
      };
      look();
    }""")
    for _ in range(3):
        open_stop(page)
        expect(watched(page, "%IX1.0")).to_have_text("ON")
        page.locator("#back-to-now").click()
        expect(watched(page, "%IX1.0")).to_have_text("OFF")
    seen = set(page.evaluate("[...window.seen]"))
    assert {"live,live,OFF", "replay,replay,ON"} <= seen
    assert seen <= {"live,live,OFF", "replay,replay,ON", "replay,replay,読込中"}


def test_replayed_values_are_not_grey(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    open_stop(page)
    tool.plc.pause()
    expect(page.locator("body")).to_have_attribute("data-stale", "", timeout=2500)
    expect(watched(page, "%IX1.0")).to_have_css("background-color", "rgb(10, 122, 61)")
    expect(page.locator("#replay-conditions tr[data-unmet] [data-cell=at-stop]")).to_have_css(
        "background-color", "rgb(253, 227, 225)")
    mode(page, "モニタ").click()
    expect(watched(page, "%IX1.0")).to_have_css("background-color", "rgb(224, 227, 231)")


def test_new_stop_does_not_move_the_page(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    open_stop(page)
    expect(page.locator("#new-stop")).to_be_hidden()
    tool.plc.set(diag=RUNNING)
    tool.plc.stop(i=AFTER)
    expect(page.locator("#new-stop")).to_have_text("新しい停止があります")
    expect(page.locator("#history tbody tr")).to_have_count(2)
    expect_scan(page, 41)
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    open_stop(page)
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    expect(page.locator("#new-stop")).to_be_hidden()


def test_click_before_the_next_record_is_there(tool, page):
    """The buttons of the record before are still on the page for a moment."""
    tool.plc.begin()
    tool.plc.stop(41)
    tool.plc.set(diag=RUNNING)
    tool.plc.stop(80)
    show(tool, page)
    open_stop(page)
    page.locator("#scan-back").click()
    expect_scan(page, 79)
    page.evaluate("""() => {
      document.querySelectorAll("#history tbody tr")[1].click();
      for (const id of ["to-stop", "scan-back", "change-back", "change-forward", "widen"]) document.getElementById(id).click();
      document.getElementById("slider").dispatchEvent(new Event("input"));
    }""")
    expect_scan(page, 41)


# --- the step and the conditions ---


def test_conditions_only_at_the_stop(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    open_stop(page)
    row = page.locator("#replay-conditions tr[data-unmet]")
    expect(row).to_have_count(1)
    expect(row.locator(".name")).to_have_text("確認")
    expect(row.locator("[data-cell=at-stop]")).to_have_text("OFF")
    expect(page.locator("#no-conditions")).to_be_hidden()
    page.locator("#scan-back").click()
    expect(page.locator("#no-conditions")).to_have_text(ONLY_AT_THE_STOP)
    expect(page.locator("#replay-conditions")).to_be_hidden()


def test_step_of_the_moment(tool, page):
    tool.plc.begin(diag=diag("running", 1, 0, [CONNECTED]))
    tool.plc.tick(9)
    tool.plc.set(diag=RUNNING)  # at 10
    tool.plc.stop(41)
    show(tool, page)
    open_stop(page)
    expect(page.locator("#step")).to_have_text("確認待ち")
    expect(page.locator("#step-state")).to_have_text("異常で停止")
    expect(page.locator("#step-time")).to_have_text("0.3秒")
    expect(page.locator("#step-limit")).to_have_text("0.3秒")
    page.locator("#change-back").click()
    expect_scan(page, 10)
    expect(page.locator("#step-state")).to_have_text("運転中")
    expect(page.locator("#step-time")).to_have_text("0.0秒")
    page.locator("#scan-back").click()
    expect(page.locator("#step")).to_have_text("準備")
    expect(page.locator("#step-time")).to_have_text("約0.0秒")
    expect(page.locator("#step-limit")).to_have_text("なし")


def test_time_in_step_ends_with_the_stop(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    tool.plc.tick(200)
    show(tool, page)
    open_stop(page)
    expect(page.locator("#step-time")).to_have_text("0.3秒")
    expect(page.locator("#step-time-label")).to_have_text("工程に入ってから（止まった時点）")
    go_to(page, 241)
    expect(page.locator("#step-state")).to_have_text("異常で停止")
    expect(page.locator("#step-time")).to_have_text("0.3秒")
    expect(page.locator("#step-time-label")).to_have_text("工程に入ってから（止まった時点）")
    go_to(page, 20)
    expect(page.locator("#step-time")).to_have_text("約0.2秒")
    expect(page.locator("#step-time-label")).to_have_text("工程に入ってから")


def test_time_in_step_after_a_resume(tool, page):
    """The step goes on after the stop, and nothing says from when its time counts again."""
    tool.plc.begin()
    tool.plc.stop(80)
    tool.plc.tick(100)
    tool.plc.set(diag=RUNNING)  # at 181
    tool.plc.stop(300)
    tool.plc.tick(100)
    show(tool, page)
    open_stop(page)
    expect(page.locator("#step-time")).to_have_text("0.3秒")
    go_to(page, 350)
    expect(page.locator("#step-time")).to_have_text("0.3秒")
    go_to(page, 250)
    expect(page.locator("#step-state")).to_have_text("運転中")
    expect(page.locator("#step-time")).to_have_text("不明")
    go_to(page, 181)
    expect(page.locator("#step-time")).to_have_text("不明")
    go_to(page, 120)  # after the first stop, which is not the chosen one
    expect(page.locator("#step-time")).to_have_text("0.8秒")
    open_stop(page, 1)
    expect_scan(page, 80)
    go_to(page, 350)  # after the second one, whose time is not in this record
    expect(page.locator("#step-state")).to_have_text("異常で停止")
    expect(page.locator("#step-time")).to_have_text("不明")


# --- which record ---


def test_old_run(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    tool.plc.tick()
    show(tool, page)
    expect(page.locator("#which")).to_have_text("今の停止")
    steps = [{"id": 2, "name": "別の工程", "limit_us": 0}]
    tool.plc.boot(hello(boot="00000000000000b2", steps=steps), i=AFTER, diag=RUNNING)
    expect(page.locator("#title")).to_have_text("運転中：工程「別の工程」")
    open_stop(page)
    expect_scan(page, 41)
    expect(page.locator("#step")).to_have_text("確認待ち")
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    expect(page.locator("#watch tr[data-row]").first).to_contain_text("IN_A")
    mode(page, "モニタ").click()
    expect(page.locator("#which")).to_have_text("過去の停止")
    mode(page, "リプレイ").click()
    expect_scan(page, 41)


def test_old_run_with_other_sizes(tool, page):
    """The names are those of the PLC of now, and may mean something else in this record."""
    tool.plc.begin(hello(input_bytes=2), i=b"\x01\x01")
    tool.plc.stop(41)
    tool.plc.tick()
    show(tool, page)
    expect(page.locator("#which")).to_have_text("今の停止")
    tool.plc.boot(hello(boot="00000000000000b2"), i=BEFORE, diag=RUNNING)
    expect(page.locator("#watch")).to_contain_text("IN_A")
    open_stop(page)
    expect(watched(page, "%IB1")).to_have_text("0x01（1）")
    expect(watched(page, "%IB2")).to_have_count(0)
    expect(page.locator("#watch-reason")).to_contain_text("入力 2 バイト・出力 2 バイト")
    expect(page.locator("body")).not_to_contain_text("IN_A")
    page.locator("#back-to-now").click()
    expect(page.locator("#watch")).to_contain_text("IN_A")


def test_without_a_choice(tool, page):
    tool.plc.begin()
    tool.plc.tick(30)
    tool.plc.set(i=AFTER)  # at 31
    tool.plc.tick(9)
    show(tool, page, run=False)
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    mode(page, "リプレイ").click()
    expect_scan(page, 40)
    expect(page.locator("#moment")).to_have_text("最新の記録")
    expect(page.locator("#to-stop")).to_be_disabled()
    expect(page.locator("#no-conditions")).to_have_text(ONLY_AT_THE_STOP)
    page.locator("#change-back").click()
    expect_scan(page, 31)
    expect(page.locator("#moment")).to_have_text("最新の記録の 0.09秒前")
    expect(page.locator("#moment-time")).to_contain_text("13:42:07.210")
    page.locator("#scan-back").click()
    expect(watched(page, "%IX1.0")).to_have_text("ON")


def ranges(page) -> list[str]:
    asked = []
    page.on("request", lambda request: asked.append(request.url.partition("?")[2]) if "/api/clips/" in request.url else None)
    return asked


def test_widen_the_range(tool, page):
    tool.plc.begin()
    tool.plc.stop(4000)
    show(tool, page, run=False)
    open_stop(page)
    expect(page.locator("#slider")).to_have_attribute("min", "3000")
    expect(page.locator("#no-older")).to_be_hidden()
    page.locator("#widen").click()
    expect(page.locator("#slider")).to_have_attribute("min", "1000")
    expect_scan(page, 4000)
    page.locator("#widen").click()
    expect(page.locator("#slider")).to_have_attribute("min", "0")
    expect(page.locator("#no-older")).to_have_text("ここより前の記録はありません")
    expect(page.locator("#widen")).to_be_disabled()
    note, track = (page.locator(part).evaluate("part => part.getBoundingClientRect().left")
                   for part in ("#no-older", "[data-track=step]"))
    assert abs(note - track) <= 2


def test_widen_over_a_hole(tool, page):
    """10 s and 30 s before the stop are both in the hole. There is more before it."""
    tool.plc.begin()
    tool.plc.tick(20)
    tool.plc.lose(4000)
    tool.plc.set(i=AFTER)  # at 4021
    tool.plc.stop(4100)
    show(tool, page, run=False)
    asked = ranges(page)
    open_stop(page)
    expect(page.locator("#slider")).to_have_attribute("min", "4021")
    page.wait_for_timeout(300)
    expect(page.locator("#no-older")).to_be_hidden()
    page.locator("#widen").click()
    expect(page.locator("#slider")).to_have_attribute("min", "0")
    expect(page.locator("#no-older")).to_be_visible()
    assert "before_ms=300000&after_ms=5000" in asked


def test_fixed_range_of_an_old_run(tool, page):
    tool.plc.begin()
    tool.plc.stop(4000)
    tool.plc.tick()
    show(tool, page)
    expect(page.locator("#which")).to_have_text("今の停止")
    tool.plc.boot(hello(boot="00000000000000b2"), i=BEFORE, diag=RUNNING)
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    open_stop(page)
    expect(page.locator("#slider")).to_have_attribute("min", "3000")
    page.locator("#widen").click()
    expect(page.locator("#no-older")).to_have_text("ここより前の記録はありません")
    expect(page.locator("#slider")).to_have_attribute("min", "3000")


def test_what_comes_after_a_fresh_stop(tool, page):
    """Opened at once: the seconds after the stop are added while the page is open."""
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page, run=False)
    open_stop(page)
    expect(page.locator("#slider")).to_have_attribute("max", "41")
    tool.plc.tick(100)
    tool.plc.set(i=AFTER)  # at 142
    expect(page.locator("#slider")).to_have_attribute("max", "142")
    expect_scan(page, 41)
    page.locator("#change-forward").click()
    expect_scan(page, 142)


def test_stop_that_is_listed_before_the_view_knows_the_plc(tool, page):
    """A slow start: the first view is from before the PLC was there, and the history has the stop already."""
    held, released = [], []

    def hold(socket):
        server = socket.connect_to_server()

        def pass_on(message):
            if released:
                socket.send(message)
                return
            if not held:
                socket.send(json.dumps({**json.loads(message), "boot": None, "stops": 0, "standing": None,
                                        "state": None, "age_ms": None}))
            held.append(message)

        server.on_message(pass_on)
        released_by.append(lambda: socket.send(held[-1]))

    released_by = []
    page.route_web_socket("**/ws", hold)
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page, run=False)
    open_stop(page)
    expect(page.locator("#slider")).to_have_attribute("max", "41")
    page.wait_for_timeout(300)
    released.append(True)
    released_by[0]()
    tool.plc.tick(100)
    tool.plc.set(i=AFTER)  # at 142
    expect(page.locator("#slider")).to_have_attribute("max", "142")
    expect_scan(page, 41)


def without_the_stop(answer: dict) -> dict:
    """What the tool answers while the last events are still on their way."""
    [segment] = answer["segments"]
    events = [event for event in segment["events"] if event[1] <= 30]
    return {**answer, "segments": [{**segment, "events": events, "to_scan": 30, "to_us": START_MONO_US + 300_000}]}


def test_record_of_a_fresh_stop_is_still_read(tool, page):
    late = [True]

    def answer(route):
        real = route.fetch()
        route.fulfill(response=real, json=without_the_stop(real.json()) if late[0] else real.json())

    page.route("**/api/clips/*before_ms=10000*", answer)
    tool.plc.begin()
    tool.plc.stop(41, i=AFTER)
    show(tool, page)
    open_stop(page)
    expect(page.locator("#still-reading")).to_have_text("記録を読み込んでいます")
    expect(page.locator("#only-stop")).to_be_hidden()
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    page.locator("#scan-back").click()
    expect(watched(page, "%IX1.0")).to_have_text("読込中")
    expect(page.locator("#step")).to_have_text("読込中")
    expect(page.locator("#no-record")).to_be_hidden()
    assert "none" not in [block[0] for block in blocks(page, "%IX1.0")]
    late[0] = False
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    expect(page.locator("#still-reading")).to_be_hidden()


def test_reading_ends_when_nothing_comes(tool, page):
    asked = []

    def answer(route):
        real = route.fetch()
        asked.append(route.request.url)
        route.fulfill(response=real, json=without_the_stop(real.json()))

    page.clock.install()
    page.route("**/api/clips/*before_ms=10000*", answer)
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    open_stop(page)
    expect(page.locator("#still-reading")).to_be_visible()
    for _ in range(20):
        page.clock.fast_forward(1000)
        page.wait_for_timeout(100)
    expect(page.locator("#only-stop")).to_be_visible()
    expect(page.locator("#still-reading")).to_be_hidden()
    before = len(asked)
    assert 2 <= before < 20
    page.clock.fast_forward(5000)
    page.wait_for_timeout(300)
    assert len(asked) == before


def test_failed_tries_do_not_end_the_reading(tool, page):
    page.clock.install()
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page, run=False)
    open_stop(page)
    expect(page.locator("#slider")).to_have_attribute("max", "41")
    page.route("**/api/clips/*", lambda route: route.abort())
    for _ in range(12):
        with page.expect_event("requestfailed"):
            page.clock.fast_forward(1000)
    tool.plc.tick(600)
    page.unroute("**/api/clips/*")
    expect(page.locator("#slider")).to_have_attribute("max", "541")
    expect_scan(page, 41)


# --- the bands ---


BURST = [{"from": at, "to": at + 10, "value": at // 10 % 2 == 0} for at in range(0, 500, 10)]


@pytest.mark.parametrize(("runs", "expected"), [
    ([*BURST, {"from": 500, "to": 100_000, "value": True}], [["many", None, 0, 1], ["value", True, 1, 100]]),
    ([*BURST, {"from": 500, "to": 100_000, "value": False}], [["many", None, 0, 1], ["value", False, 1, 100]]),
    ([*BURST, {"from": 500, "to": 40_000, "value": None}, {"from": 40_000, "to": 100_000, "value": True}],
     [["many", None, 0, 1], ["none", None, 1, 40], ["value", True, 40, 100]]),
    # A hole of a tenth of a pixel, in a burst and in a steady value.
    ([*BURST, {"from": 500, "to": 600, "value": None}, {"from": 600, "to": 100_000, "value": True}],
     [["none", None, 0, 1], ["value", True, 1, 100]]),
    ([{"from": 0, "to": 50_600, "value": True}, {"from": 50_600, "to": 50_700, "value": None},
      {"from": 50_700, "to": 100_000, "value": True}],
     [["value", True, 0, 50], ["none", None, 50, 51], ["value", True, 51, 100]]),
    ([{"from": 0, "to": 50_300, "value": True}, *({**run, "from": run["from"] + 50_300, "to": run["to"] + 50_300}
                                                 for run in BURST), {"from": 50_800, "to": 100_000, "value": True}],
     [["value", True, 0, 50], ["many", None, 50, 51], ["value", True, 51, 100]]),
    # What changes in the last scan.
    ([{"from": 0, "to": 100_000, "value": False}, {"from": 100_000, "to": 100_000, "value": True}],
     [["value", False, 0, 99], ["many", None, 99, 100]]),
], ids=["on", "off", "hole", "tiny_hole", "tiny_hole_in_on", "burst_in_on", "last_scan"])
def test_blocks_are_where_they_belong(tool, page, runs, expected):
    """100 pixels of 1000 us each."""
    tool.start()
    page.goto(tool.url)
    found = page.evaluate("""async (runs) => {
      const { packRuns } = await import("/static/js/model.js");
      const blocks = packRuns(runs, { startUs: 0, endUs: 100000, width: 100 });
      return blocks.map(({ kind, value, from, to }) => [kind, value, from, to]);
    }""", runs)
    assert found == expected


def test_bands(tool, page):
    tool.plc.begin()
    tool.plc.tick(19)
    tool.plc.set(q=b"\x00\x80")  # at 20
    tool.plc.stop(100, i=AFTER)
    tool.plc.tick(100)
    show(tool, page, run=False)
    open_stop(page)
    assert blocks(page, "%IX1.0") == [["on", "", 0, 50]]
    assert blocks(page, "%QX1.7") == [["on", "", 10, 100]]
    assert blocks(page, "step") == [["value", "確認待ち", 0, 50], ["value", "停止中（確認待ち）", 50, 100]]
    line, thumb = (page.evaluate("""() => {
      const track = document.querySelector("[data-track=step]").getBoundingClientRect();
      const slider = document.getElementById("slider").getBoundingClientRect();
      return [document.getElementById("cursor").getBoundingClientRect().left - track.left - track.width / 2,
              slider.left + slider.width / 2 - track.left - track.width / 2];
    }"""))
    assert abs(line) <= 2 and abs(thumb) <= 2


def test_hole_before_off_is_not_still_being_read(tool, page):
    """OFF is not drawn, so the hole is the last block, but nothing will come to fill it."""
    tool.plc.begin()
    tool.plc.tick(20)
    tool.plc.lose(39, i=AFTER)
    tool.plc.set(q=b"\x01\x80")  # at 60
    tool.plc.stop(80)
    show(tool, page, run=False)
    open_stop(page)
    assert [block[:2] for block in blocks(page, "%IX1.0")] == [["on", ""], ["none", "記録なし"]]


def test_chosen_signals_have_a_track(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    open_stop(page)
    tracks = page.locator("[data-track]")
    expect(tracks).to_have_count(3)
    page.get_by_label("信号を検索").fill("in_a")  # looks for one, and does not choose
    expect(page.locator("#watch tbody tr")).to_have_count(1)
    expect(tracks).to_have_count(3)
    page.get_by_role("button", name="表示する信号を選ぶ").click()
    page.get_by_label("IN_A を表示").uncheck()
    expect(tracks).to_have_count(2)
    page.get_by_label("足す番地").fill("%QB1")
    page.get_by_label("足す番地").press("Enter")
    expect(page.locator('[data-track="%QB1"]')).to_contain_text("0x00")


def chatter() -> list[list]:
    """Ten changes in each scan of 1 ms. OUT_B changes in every scan up to 7,999 and stays ON from there."""
    items, seq, bit = [], 5, 1
    for scan in range(1, 10_000):
        for at in range(10):
            seq += 1
            if at == 0 and scan < 8000:
                change = ["Q", 1, 1, 128 * (1 - scan % 2), 128 * (scan % 2)]
            else:
                change = ["I", 1, 1, bit, 1 - bit]
                bit = 1 - bit
            items.append([seq, scan, START_MONO_US + scan * 1000, *change])
    return items


STEP_TIME = """async (id) => {
  const frame = () => new Promise(done => requestAnimationFrame(done));
  const times = [];
  for (let count = 0; count < 20; count++) {
    const scan = document.getElementById("moment-scan").textContent;
    const began = performance.now();
    document.getElementById(id).click();
    while (document.getElementById("moment-scan").textContent === scan) await frame();
    times.push(performance.now() - began);
  }
  return Math.max(...times);
}"""


def test_many_events(tool, page):
    tool.plc.begin(hello(cycle_us=1000))
    items = chatter()
    assert len(items) == 99_990
    lines = [{"v": 1, "type": "events", "lost": 0, "items": items[at:at + 1000]} for at in range(0, len(items), 1000)]
    at_stop = {"scan": 10_000, "mono_us": START_MONO_US + 10_000_000, "wall_us": 1_798_605_737_000_000,
               "i": bytes([1, items[-1][-1], 0]).hex(), "q": "0080", "io_fault_run": 0, "diag": STOPPED,
               "stats": {"scans": 1, "overruns": 0, "io_faults": 0, "last_scan_us": 1, "max_scan_us": 1,
                         "last_jitter_us": 0, "max_jitter_us": 0}}
    last = [[items[-1][0] + 1, 10_000, START_MONO_US + 10_000_000, "state", 0, 4, 2, 3]]
    tool.plc.write(*lines, {"v": 1, "type": "stop", "serial": 1, **at_stop},
                   {"v": 1, "type": "events", "lost": 0, "items": last}, {"v": 1, "type": "state", **at_stop})
    show(tool, page, run=False)
    expect(page.locator("#history tbody tr")).to_have_count(1)
    with urlopen(f"{tool.url}api/clips/00000000000000a1-1") as answer:
        assert sum(len(segment["events"]) for segment in json.load(answer)["segments"]) > 99_000
    began = time.monotonic()
    open_stop(page)
    expect(watched(page, "%QX1.7")).to_have_text("ON")
    opened = time.monotonic() - began
    back, forward = (page.evaluate(STEP_TIME, button) for button in ("change-back", "change-forward"))
    print(f"open {opened:.2f} s, previous change {back:.0f} ms, next change {forward:.0f} ms")
    assert opened < 3
    assert back < 100
    assert forward < 100
    # The chatter ends where it ended, and does not push what follows out of the picture.
    assert blocks(page, "%QX1.7") == [["many", "", 0, 80], ["on", "", 80, 100]]


# --- the frame ---


@pytest.mark.parametrize("name", ["確認待ち", "W" * 60], ids=["short", "long"])
def test_replay_layout_1024(tool, page, name):
    page.set_viewport_size({"width": 1024, "height": 768})
    signals = tool.folder / "signals.json"
    signals.write_text(signals.read_text(encoding="utf-8").replace("IN_A", name), encoding="utf-8")
    tool.plc.begin(hello(steps=[{"id": 2, "name": name, "limit_us": 0}], conds=[{"id": 1, "name": name, "required": "ON"}]))
    tool.plc.stop(41, diag={**STOPPED, "conds": [cond(1, "OFF", False)]})
    show(tool, page)
    open_stop(page)
    expect(page.locator("#step")).to_have_text(name)
    for box in ("#center", "#tracks", "#watch-body"):
        wide, seen = page.locator(box).evaluate("box => [box.scrollWidth, box.clientWidth]")
        assert wide <= seen, box
    page.locator("#center").evaluate("box => box.scrollTop = 9999")
    expect(page.locator("#replaying")).to_be_in_viewport(ratio=1)


def test_history_shows_the_day(tool, page):
    """Stops of other days are told apart. The clock of the page is set, as the stop is on 12/30."""
    tool.plc.begin()
    tool.plc.stop(41)
    page.clock.set_fixed_time("2026-12-31T12:00:00+09:00")
    show(tool, page)
    expect(page.locator("#history tbody tr td").first).to_have_text("12/30 13:42:07.310")
    open_stop(page)
    expect(page.locator("#moment-time")).to_have_text("12/30 13:42:07.310")


@pytest.mark.parametrize("font", ["", "DejaVu Sans, Verdana", "monospace"])
def test_history_shows_another_year(tool, page, font):
    tool.plc.begin()
    tool.plc.stop(41)
    page.clock.set_fixed_time("2027-01-04T12:00:00+09:00")
    show(tool, page)
    # Fonts differ in width from one computer to the next: a time fits in all of them.
    page.evaluate("font => { document.body.style.fontFamily = font; }", font)
    expect(page.locator("#history tbody tr td").first).to_have_text("2026/12/30 13:42:07.310")
    lines = page.locator("#history tbody tr td").first.evaluate("""cell => {
      const text = document.createRange();
      text.selectNodeContents(cell.querySelector("button").firstChild);
      return new Set([...text.getClientRects()].map(box => box.top)).size;
    }""")
    assert lines == 1
