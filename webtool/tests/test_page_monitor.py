# SPDX-License-Identifier: Apache-2.0
import re
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from scenarios import CONNECTED, DEVICE_COLUMNS, RUNNING, STOPPED, cond, diag, hello


def show(tool, page) -> None:
    tool.plc.run()
    tool.start()
    page.goto(tool.url)


def rows(page, table: str) -> list[list[str]]:
    """The texts of the cells, read at one moment."""
    return page.locator(f"{table} tbody tr[data-row]").evaluate_all(
        "rows => rows.map(row => [...row.cells].filter(cell => !cell.hidden).map(cell => (cell.querySelector('.name') || cell).textContent))")


def expect_rows(page, table: str, expected: list[list[str]]) -> None:
    lines = [re.compile("^" + ".*".join(map(re.escape, row)) + "$") for row in expected]
    expect(page.locator(f"{table} tbody tr[data-row]")).to_have_text(lines)
    assert rows(page, table) == expected


def open_stop(page, at: int = 0) -> None:
    """Chooses a stop, which opens the Replay view on it, and goes back to the Monitor view with it."""
    page.locator("#history tbody tr").nth(at).click()
    expect(page.locator("#replay")).to_be_visible()
    show_monitor(page)


def show_monitor(page) -> None:
    page.locator("#modes").get_by_role("button", name="モニタ").click()
    expect(page.locator("#monitor")).to_be_visible()


def watched(page, address: str):
    return page.locator(f'#watch tr[data-address="{address}"] [data-cell="value"]')


# --- stopped ---


def test_stopped(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    expect(page.locator("#title")).to_have_text("工程「確認待ち」で止まりました")
    expect(page.locator("#which")).to_have_text("今の停止")
    expect(page.locator("#when")).to_contain_text("13:42:07.310")
    expect(page.locator("#causes li")).to_have_text(["時間切れ"])
    expect(page.locator("#together")).to_be_hidden()
    expect(page.locator("#limit")).to_have_text("制限 0.3秒、経過 0.3秒")
    expect_rows(page, "#conditions", [["確認", "ON", "OFF", "OFF"], ["リモートI/O接続", "接続中", "接続中", "接続中"]])
    expect(page.locator("#conditions tr[data-unmet]")).to_have_count(1)
    expect(page.locator("#conditions tr[data-unmet]")).to_contain_text("未成立")
    expect(page.locator("#recovery li")).to_have_text(["再起動する"])
    expect(page.locator("#status-state")).to_have_text("異常で停止")
    expect(page.locator("#status-io")).to_have_text("リモートI/O 1/1 接続")
    expect(page.locator("#status-scan")).to_have_text("スキャン 10 ms（最大 5.2 ms 使用）")
    expect(page.locator("#status-age")).to_have_text(re.compile(r"^最終更新 0\.\d秒前$"))
    expect(page.locator("#history tbody tr")).to_have_count(1)
    expect(page.locator("#history tbody tr")).to_contain_text("13:42:07.310")


def test_state_before_its_stop(tool, page):
    """Until the line of the new stop is here, the page says what the state says, and nothing of the stop before."""
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    expect(page.locator("#which")).to_have_text("今の停止")
    tool.plc.set(diag=RUNNING)
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    page.evaluate("""() => {
      window.seen = new Set();
      const look = () => {
        window.seen.add(document.getElementById("title").textContent + document.getElementById("when").textContent);
        requestAnimationFrame(look);
      };
      look();
    }""")
    line = tool.plc.stop_after_the_stops_were_read(
        diag=diag("stopped", 1, 0, [cond(3, "OFF", False), CONNECTED], [2]))
    expect(page.locator("#title")).to_have_text("工程「準備」で止まりました")
    expect(page.locator("#which")).to_have_text("今の停止")
    expect(page.locator("#when")).to_be_hidden()
    expect(page.locator("#causes li")).to_have_text(["停止ボタンが押された"])
    expect(page.locator("#wait")).to_have_text("止まった瞬間の記録はまだありません")
    expect_rows(page, "#conditions", [["停止ボタン解除", "ON", "OFF"], ["リモートI/O接続", "接続中", "接続中"]])
    page.wait_for_timeout(500)
    expect(page.locator("#history tbody tr")).to_have_count(1)
    expect(page.locator("#history tr[aria-current]")).to_have_count(0)
    tool.plc.set(diag=diag("stopped", 1, 0, [cond(3, "ON", True), CONNECTED], [2]))
    expect_rows(page, "#conditions", [["停止ボタン解除", "ON", "ON"], ["リモートI/O接続", "接続中", "接続中"]])
    tool.plc.write(line)
    expect(page.locator("#history tbody tr")).to_have_count(2)
    expect_rows(page, "#conditions", [
        ["停止ボタン解除", "ON", "OFF", "ON"], ["リモートI/O接続", "接続中", "接続中", "接続中"]])
    expect(page.locator("#wait")).to_be_hidden()
    expect(page.locator("#history tr[aria-current]")).to_contain_text("準備")
    # Never the step of one stop with the time of the other.
    assert [text for text in page.evaluate("[...window.seen]") if "確認待ち" in text and "止まりました" in text] == []


def test_two_causes(tool, page):
    tool.plc.begin()
    tool.plc.stop(41, diag={**STOPPED, "causes": [1, 2]})
    show(tool, page)
    expect(page.locator("#causes li")).to_have_text(["時間切れ", "停止ボタンが押された"])
    expect(page.locator("#together")).to_have_text("同時に起きた原因（順番はわかりません）")
    expect(page.locator("#recovery li")).to_have_text(["再起動する", "ボタンを戻してから、再起動する"])


def test_same_recovery_once(tool, page):
    causes = [{"id": 1, "text": "一", "recovery": "再起動する"}, {"id": 2, "text": "二", "recovery": "再起動する"}]
    tool.plc.begin(hello(causes=causes))
    tool.plc.stop(41, diag={**STOPPED, "causes": [1, 2]})
    show(tool, page)
    expect(page.locator("#causes li")).to_have_text(["一", "二"])
    expect(page.locator("#recovery li")).to_have_text(["再起動する"])


def test_now_changes_but_stop_does_not(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    expect_rows(page, "#conditions", [["確認", "ON", "OFF", "OFF"], ["リモートI/O接続", "接続中", "接続中", "接続中"]])
    tool.plc.set(diag={**STOPPED, "conds": [cond(1, "ON", True), CONNECTED]})
    expect_rows(page, "#conditions", [["確認", "ON", "OFF", "ON"], ["リモートI/O接続", "接続中", "接続中", "接続中"]])


def test_conditions_missing_now(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    tool.plc.set(diag={**STOPPED, "conds": [CONNECTED]})
    show(tool, page)
    expect_rows(page, "#conditions", [["確認", "ON", "OFF", "不明"], ["リモートI/O接続", "接続中", "接続中", "接続中"]])


def test_same_condition_in_two_groups(tool, page):
    conds = [{"id": number, "name": name, "required": "ON"} for number, name in ((8, "甲"), (9, "乙"), (7, "丙"))]
    at_stop = [cond(9, "A1", False, group=1), cond(8, "A2", False, group=1),
               cond(7, "B1", False, group=2), cond(9, "B2", True, group=2)]
    now = [cond(9, "D2", True, group=2), cond(7, "D1", False, group=2),
           cond(8, "C2", False, group=1), cond(9, "C1", False, group=1)]
    tool.plc.begin(hello(conds=conds))
    tool.plc.stop(41, diag={**STOPPED, "conds": at_stop})
    tool.plc.set(diag={**STOPPED, "conds": now})
    show(tool, page)
    expect_rows(page, "#conditions", [
        ["乙", "ON", "A1", "C1"], ["甲", "ON", "A2", "C2"], ["丙", "ON", "B1", "D1"], ["乙", "ON", "B2", "D2"],
    ])
    expect(page.locator("#conditions tr[data-group]")).to_have_text(
        [re.compile("^次のどれか1つ"), re.compile("^次のどれか1つ")])


def test_past_stop(tool, page):
    """A stop of the PLC before, with the names it had, beside the live state of the new one."""
    tool.plc.begin()
    tool.plc.stop(41)
    tool.plc.tick()
    show(tool, page)
    expect(page.locator("#which")).to_have_text("今の停止")
    steps = [{"id": 2, "name": "別の工程", "limit_us": 0}]
    tool.plc.boot(hello(boot="00000000000000b2", steps=steps), i=b"\x01\x01\x00", diag=RUNNING)
    expect(page.locator("#title")).to_have_text("運転中：工程「別の工程」")
    expect(page.locator("#conditions")).to_be_hidden()
    open_stop(page)
    expect(page.locator("#title")).to_have_text("工程「確認待ち」で止まりました")
    expect(page.locator("#which")).to_have_text("過去の停止")
    expect_rows(page, "#conditions", [["確認", "ON", "OFF"], ["リモートI/O接続", "接続中", "接続中"]])
    page.get_by_role("button", name="今の値に戻る").click()
    expect(page.locator("#title")).to_have_text("運転中：工程「別の工程」")


def test_past_stop_with_a_group_fills_the_table(tool, page):
    group = [cond(1, "OFF", False, group=1), cond(3, "OFF", False, group=1)]
    tool.plc.begin()
    tool.plc.stop(41, diag={**STOPPED, "conds": group})
    show(tool, page)
    heading = page.locator("#conditions tr[data-group] td")
    expect(heading).to_have_js_property("colSpan", 4)
    open_stop(page)
    tool.plc.set(diag=RUNNING)
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    open_stop(page)
    expect(page.locator("#which")).to_have_text("過去の停止")
    expect(heading).to_have_js_property("colSpan", 3)
    head, row = (page.locator(f"#conditions {part}").first.evaluate(
        "row => [...row.cells].reduce((sum, cell) => sum + cell.getBoundingClientRect().width, 0)")
        for part in ("thead tr", "tr[data-row]"))
    table = page.locator("#conditions").evaluate("table => table.getBoundingClientRect().width")
    assert abs(head - table) < 3 and abs(row - table) < 3


def test_current_stop_stays_live(tool, page):
    """Opening the stop of now is no step into the past, so there is no way back to offer."""
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    expect(page.locator("#which")).to_have_text("今の停止")
    open_stop(page)
    page.wait_for_timeout(300)
    expect(page.get_by_role("button", name="今の値に戻る")).to_be_hidden()
    tool.plc.set(diag=RUNNING)
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    # Also when an older stop was shown before.
    tool.plc.stop(diag={**STOPPED, "step": 1})
    expect(page.locator("#title")).to_have_text("工程「準備」で止まりました")
    open_stop(page, 1)
    expect(page.locator("#which")).to_have_text("過去の停止")
    open_stop(page, 0)
    expect(page.locator("#which")).to_have_text("今の停止")
    expect(page.get_by_role("button", name="今の値に戻る")).to_be_hidden()
    tool.plc.set(diag=RUNNING)
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")


def test_stop_that_ends_during_the_replay(tool, page):
    """It was the stop of now when it was opened, and is one of the past when the Monitor view comes back."""
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    open_stop(page)
    expect(page.locator("#which")).to_have_text("今の停止")
    page.locator("#history tbody tr").click()
    expect(page.locator("#replay")).to_be_visible()
    tool.plc.set(diag=RUNNING)
    expect(page.locator("#status-state")).to_have_text("運転中")
    show_monitor(page)
    expect(page.locator("#which")).to_have_text("過去の停止")
    page.get_by_role("button", name="今の値に戻る").click()
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")


def test_late_answer_is_dropped(tool, page):
    """The first answer about the stops comes after the second."""
    held = []

    def answer(route):
        if held:
            route.continue_()
        else:
            held.append((route, route.fetch()))

    page.route("**/api/stops", answer)
    tool.plc.begin()
    show(tool, page)
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    tool.plc.stop()
    expect(page.locator("#which")).to_have_text("今の停止")
    expect(page.locator("#history tbody tr")).to_have_count(1)
    route, late = held[0]
    assert late.json()["items"] == []
    with page.expect_event("requestfinished", lambda request: request.url.endswith("/api/stops")):
        route.fulfill(response=late)
    page.wait_for_timeout(300)
    expect(page.locator("#history tbody tr")).to_have_count(1)


# --- running, waiting, no diagnostics ---


def expect_running(page) -> None:
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    expect(page.locator("#elapsed")).to_have_text("経過時間 0.1秒")
    expect(page.locator("#limit")).to_have_text("制限時間 0.3秒")
    expect_rows(page, "#advance", [["確認", "ON", "OFF"]])
    expect_rows(page, "#keep", [["リモートI/O接続", "接続中", "接続中"]])
    expect(page.locator("#status-state")).to_have_text("運転中")
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    expect(watched(page, "%QX1.7")).to_have_text("OFF")


def test_running(tool, page):
    tool.plc.begin()
    show(tool, page)
    expect_running(page)
    tool.plc.set(diag=diag("running", 1, 5_000_000, [CONNECTED]))
    expect(page.locator("#title")).to_have_text("運転中：工程「準備」")
    expect(page.locator("#limit")).to_have_text("制限時間 なし")
    expect(page.locator("#elapsed")).to_have_text("経過時間 5.0秒")


def test_wait_link(tool, page):
    devices = [f"192.0.2.{number} {DEVICE_COLUMNS}" for number in (10, 11, 12)]
    tool.plc.begin(hello(devices=devices), i=b"\x01\x00\x02", diag=diag("wait_link"))
    show(tool, page)
    expect(page.locator("#title")).to_have_text("リモートI/Oの接続を待っています")
    expect_rows(page, "#devices", [["192.0.2.10", "接続中"], ["192.0.2.11", "未接続"], ["192.0.2.12", "切断"]])
    expect(page.locator("#status-state")).to_have_text("接続待ち")
    expect(page.locator("#status-io")).to_have_text("リモートI/O 1/3 接続")


def test_no_diagnostics(tool, page):
    tool.plc.begin(diag=diag("none"))
    show(tool, page)
    expect(page.locator("#title")).to_have_text("停止診断の情報がないプログラム")
    expect(watched(page, "%IX1.0")).to_have_text("ON")


def test_frozen_health_byte(tool, page):
    tool.plc.begin(io_fault_run=150)
    show(tool, page)
    expect(page.locator("#distrust")).to_contain_text("入力の値は信用できない")
    expect(page.locator("#distrust")).to_contain_text("通信プロセスが応答していません")
    expect(page.locator("#status-io")).to_have_text("リモートI/O 応答なし（全 1台）")
    expect(page.locator("#watch [data-untrusted]")).to_have_count(1)  # not the output
    marked = page.locator('#monitor [data-cell="now"][data-untrusted]')
    expect(marked).to_have_text(["OFF", "接続中"])
    tool.plc.stop()
    expect(page.locator("#which")).to_have_text("今の停止")
    expect(page.locator("#conditions [data-untrusted]")).to_have_text(["OFF", "接続中"])
    expect(page.locator("#conditions tr[data-unmet] [data-cell=now]")).to_have_css(
        "background-color", "rgb(224, 227, 231)")  # not the red of its row
    expect(page.locator("#conditions [data-cell=at-stop][data-untrusted]")).to_have_count(0)
    tool.plc.set(io_fault_run=9)
    expect(page.locator("#conditions [data-untrusted]")).to_have_count(0)
    expect(page.locator("#distrust")).to_be_hidden()
    expect(page.locator("#watch [data-untrusted]")).to_have_count(0)


# --- the watch list ---


def test_watchlist(tool, page):
    tool.plc.begin(q=b"\x00\x01")
    show(tool, page)
    signals = page.locator("#watch tbody tr")
    expect(signals).to_have_count(2)
    page.get_by_label("信号を検索").fill("in_a")
    expect(signals).to_have_count(1)
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    page.get_by_label("信号を検索").fill("")
    address = page.get_by_label("足す番地")
    address.fill("%qx1.0")
    address.press("Enter")
    expect(watched(page, "%QX1.0")).to_have_text("ON")
    address.fill("%QB1")
    address.press("Enter")
    expect(watched(page, "%QB1")).to_have_text("0x01（1）")
    page.reload()
    expect(watched(page, "%QX1.0")).to_have_text("ON")
    address.fill("%IX99.0")
    address.press("Enter")
    expect(page.locator("#watch-problem")).to_contain_text("範囲")
    expect(signals).to_have_count(4)
    address.fill("IX1")
    address.press("Enter")
    expect(page.locator("#watch-problem")).to_contain_text("読めません")
    expect(signals).to_have_count(4)
    page.get_by_role("button", name="%QX1.0 を外す").click()
    expect(signals).to_have_count(3)


def test_choose_signals(tool, page):
    tool.plc.begin()
    show(tool, page)
    signals = page.locator("#watch tbody tr")
    expect(signals).to_have_count(2)
    page.get_by_role("button", name="表示する信号を選ぶ").click()
    page.get_by_label("IN_A を表示").uncheck()
    expect(signals).to_have_count(2)
    page.get_by_role("button", name="表示する信号を選ぶ").click()
    expect(signals).to_have_count(1)
    page.reload()
    expect(watched(page, "%QX1.7")).to_have_text("OFF")
    expect(signals).to_have_count(1)


def test_signals_do_not_fit(tool, page):
    tool.plc.begin(hello(input_bytes=3, output_bytes=1), q=b"\x00")
    show(tool, page)
    expect(watched(page, "%IB0")).to_have_text("0x01（1）")
    expect(page.locator("#watch tbody tr")).to_have_count(4)
    expect(page.locator("#watch-reason")).to_contain_text("動いているPLCは入力 3 バイト・出力 1 バイトです")
    expect(page.get_by_text("IN_A")).to_have_count(0)
    expect(page.locator("#tree")).to_contain_text("信号名：今のPLCには使えません。")


def save_a_stop(tool, page, first: dict | None = None, **state) -> None:
    """And closes the tool. The PLC of the stop is gone afterwards."""
    tool.plc.begin(first, **state)
    tool.plc.stop(41)
    tool.plc.tick(600)
    tool.start()
    page.goto(tool.url)
    expect(page.locator("#history tbody tr")).to_contain_text("保存済み")
    tool.stop()


def test_names_of_a_saved_stop_without_a_plc(tool, page):
    save_a_stop(tool, page)
    tool.docker.set(container="exited")
    tool.start()
    page.reload()
    expect(page.locator("#connection")).to_have_attribute("data-kind", "stopped")
    page.locator("#history tbody tr").click()
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    expect(page.locator("#watch tbody tr")).to_have_count(2)
    expect(page.locator("#watch")).to_contain_text("IN_A")
    expect(page.locator("#watch-reason")).to_be_hidden()
    expect(page.locator('[data-track="%IX1.0"]')).to_be_visible()


def test_names_of_a_saved_stop_with_another_plc(tool, page):
    """The names fit the record, and not the PLC of now."""
    save_a_stop(tool, page)
    tool.plc.begin(hello(boot="00000000000000b2", input_bytes=4), i=b"\x01\x01\x00\x00")
    show(tool, page)
    expect(watched(page, "%IB3")).to_have_text("0x00（0）")
    expect(page.locator("#watch")).not_to_contain_text("IN_A")
    page.locator("#history tbody tr").click()
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    expect(page.locator("#watch")).to_contain_text("IN_A")
    expect(page.locator("#watch-reason")).to_be_hidden()
    page.locator("#back-to-now").click()
    expect(watched(page, "%IB3")).to_have_text("0x00（0）")
    expect(page.locator("#watch")).not_to_contain_text("IN_A")
    expect(page.locator("#watch-reason")).to_contain_text("動いているPLCは入力 4 バイト")


def test_saved_stop_the_names_do_not_fit(tool, page):
    save_a_stop(tool, page, hello(input_bytes=2), i=b"\x01\x01")
    tool.docker.set(container="exited")
    tool.start()
    page.reload()
    page.locator("#history tbody tr").click()
    expect(watched(page, "%IB1")).to_have_text("0x01（1）")
    expect(page.locator("#watch tbody tr")).to_have_count(4)
    expect(page.locator("#watch")).not_to_contain_text("IN_A")
    expect(page.locator("#watch-reason")).to_have_text(
        "この記録は入力 2 バイト・出力 2 バイトのPLCのものです。信号名ファイル（入力 3 バイト・出力 2 バイト）と違うので、"
        "信号名を使わず番地で出しています")


# --- old values and lost connections ---


def test_stale(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    value = watched(page, "%IX1.0")
    expect(value).to_have_text("ON")
    assert value.get_attribute("data-stale") is None
    expect(page.locator("#stale")).to_be_hidden()
    tool.plc.pause()
    expect(page.locator("#stale")).to_have_text(
        re.compile(r"更新が止まっています（最終更新 (\d+/\d+ )?\d\d:\d\d:\d\d\.\d{3}）"), timeout=2000)
    assert value.get_attribute("data-stale") is not None
    expect(page.locator('#conditions [data-cell="now"][data-stale]')).to_have_count(2)
    # A watcher that starts again repeats old scans: they are not news.
    with page.expect_event("websocket", timeout=5000) as sockets:
        page.reload()
    with sockets.value.expect_event("framereceived"):
        pass
    expect(page.locator("#stale")).to_be_visible()
    with sockets.value.expect_event("framereceived", timeout=2000):
        tool.plc.tick(-10)
    page.wait_for_timeout(300)
    expect(page.locator("#stale")).to_be_visible(timeout=1)
    tool.plc.run()
    expect(page.locator("#stale")).to_be_hidden()
    assert value.get_attribute("data-stale") is None


def test_tool_hangs(tool, page):
    """The WebSocket stays open, so only the page's own clock can tell."""
    closed = []
    page.on("websocket", lambda socket: socket.on("close", closed.append))
    tool.plc.begin()
    show(tool, page)
    value = watched(page, "%IX1.0")
    expect(value).to_have_text("ON")
    expect(page.locator("#stale")).to_be_hidden()
    tool.freeze()
    expect(page.locator("#stale")).to_be_visible(timeout=2500)
    expect(value).to_have_attribute("data-stale", "")
    assert closed == []
    expect(page.locator("#connection")).to_be_hidden()
    tool.plc.set(i=b"\x01\x00\x00")
    tool.thaw()
    expect(value).to_have_text("OFF")
    expect(page.locator("#stale")).to_be_hidden()


def test_one_broken_part_does_not_stop_the_others(tool, page):
    """A hello without the list of devices, which several parts need."""
    errors = []
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    tool.plc.begin(hello(devices=None))
    tool.plc.stop(41)
    show(tool, page)
    expect(page.locator("#history tbody tr")).to_have_count(1)
    expect(page.locator("#tree")).to_contain_text("試験設備")
    expect(page.locator("#watch-body")).to_have_attribute("data-broken", "")
    tool.plc.pause()
    expect(page.locator("#stale")).to_be_visible(timeout=2000)
    expect(page.locator("body")).to_have_attribute("data-stale", "")
    # Each said once, not at every drawing.
    failed = [found[1] for text in errors if (found := re.match(r"drawing (\w+) failed", text))]
    assert sorted(failed) == ["center", "status", "watchlist"]


BUILD = "docker compose up -d --build"


@pytest.mark.parametrize(("lines", "scenario", "message", "command"), [
    ([], {"watch": "hang"}, "PLCにつないでいます", None),
    ([{"v": 1, "type": "stalled", "reason": "x"}], {}, "PLCのスキャンが止まっています", None),
    ([{"v": 1, "type": "waiting", "reason": "x"}], {},
     "PLCの記録が見つかりません。起動の途中か、設定に trace = on がありません", None),
    ([{"v": 2, "type": "hello"}], {}, "ツールとPLCの版が合いません。イメージを作り直してください", BUILD),
    ([], {"watch": "missing"}, "PLCの版が古く、記録を読む道具が入っていません。イメージを作り直してください", BUILD),
    ([{"v": 1, "type": "error", "reason": "io"}, "#stderr 読めない理由", "#exit 1"], {}, "PLCの記録を読めません", None),
    ([], {"container": "restarting"}, "PLCが起動できず、再起動を繰り返しています",
     "docker compose logs --tail 20 softplc"),
    ([], {"container": "exited"}, "PLCは停止しています", "docker compose up -d"),
    ([], {"daemon": "down"}, "Dockerを使えません", None),
], ids=["connecting", "stalled", "no_trace", "incompatible", "no_watch", "unreadable", "crash_loop", "stopped",
        "docker_error"])
def test_connection_messages(tool, page, request, lines, scenario, message, command):
    tool.docker.lines(*lines)
    tool.docker.set(**scenario)
    tool.start()
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.goto(tool.url)
    kind = request.node.callspec.id
    expect(page.locator("#connection")).to_have_attribute("data-kind", kind, timeout=8000)
    expect(page.locator("#connection-message")).to_have_text(message)
    if command:
        expect(page.locator("#connection-command")).to_have_text(command)
        page.get_by_role("button", name="コマンドを写す").click()
        expect(page.get_by_text("写しました")).to_be_visible()
        assert page.evaluate("navigator.clipboard.readText()") == command
    else:
        expect(page.locator("#connection-command")).to_be_hidden()
    detail = {"unreadable": "読めない理由", "docker_error": "Cannot connect to the Docker daemon"}.get(kind)
    if detail:
        expect(page.locator("#connection-detail")).to_contain_text(detail)


def test_page_reconnects(tool, page):
    tool.plc.begin()
    show(tool, page)
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    tool.stop()
    expect(page.locator("#stale")).to_be_visible(timeout=2000)
    expect(page.locator("#connection")).to_have_attribute("data-kind", "no_tool")
    tool.plc.set(i=b"\x01\x00\x00")
    tool.start()
    expect(watched(page, "%IX1.0")).to_have_text("OFF", timeout=5000)
    expect(page.locator("#connection")).to_be_hidden()
    expect(page.locator("#stale")).to_be_hidden()
    tool.plc.stop()
    expect(page.locator("#title")).to_have_text("工程「確認待ち」で止まりました")


def test_unknown_lines(tool, page):
    tool.plc.begin()
    tool.plc.write(
        {"v": 1, "type": "future", "items": [1]},
        {"v": 1, "type": "events", "lost": 0, "items": [[1_000, 1, 50_010_000, "T9", 0, 1, 0, 1]]},
        {"v": 1, "type": "events", "lost": 0, "items": [[1_001, 1, 50_010_000, 77, 0, 1, 0, 1]]},
    )
    show(tool, page)
    expect_running(page)


# --- names, requests, layout, keyboard ---


def test_names_are_text(tool, page):
    evil, long = "<img src=x onerror=alert(1)>", "W" * 60
    tool.plc.begin(hello(
        steps=[{"id": 2, "name": evil, "limit_us": 0}, {"id": 3, "name": long, "limit_us": 0}],
        conds=[{"id": 1, "name": long, "required": long[:31]}], causes=[{"id": 1, "text": long * 3, "recovery": long}],
    ))
    (tool.folder / "signals.json").write_text(
        (tool.folder / "signals.json").read_text(encoding="utf-8").replace("IN_A", long), encoding="utf-8")
    tool.plc.stop(41)
    tool.plc.stop(diag={**STOPPED, "step": 3})
    show(tool, page)
    expect(page.locator("#title")).to_have_text(f"工程「{long}」で止まりました")
    expect(watched(page, "%IX1.0")).to_be_visible()
    for box in ("html", "#center", "#history-body", "#watch-body"):
        wide, seen = page.locator(box).evaluate("box => [box.scrollWidth, box.clientWidth]")
        assert wide <= seen, box
    open_stop(page, 1)
    expect(page.locator("#title")).to_have_text(f"工程「{evil}」で止まりました")
    expect(page.locator("#history tbody tr").nth(1)).to_contain_text(evil)
    expect(page.locator("img")).to_have_count(0)


def test_no_outside_requests(tool, page):
    asked = []
    page.on("request", lambda request: asked.append(request.url))
    page.on("websocket", lambda socket: asked.append(socket.url))
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    expect(page.locator("#title")).to_have_text("工程「確認待ち」で止まりました")
    assert {urlsplit(url).hostname for url in asked} == {"127.0.0.1"}
    assert {urlsplit(url).scheme for url in asked} == {"http", "ws"}


@pytest.mark.parametrize("name", ["確認待ち", "W" * 60], ids=["short", "long"])
def test_layout_1024(tool, page, name):
    page.set_viewport_size({"width": 1024, "height": 768})
    toml, signals = tool.folder / "plc-tool.toml", tool.folder / "signals.json"
    toml.write_text(toml.read_text(encoding="utf-8").replace("試験設備", name), encoding="utf-8")
    signals.write_text(signals.read_text(encoding="utf-8").replace("IN_A", name), encoding="utf-8")
    tool.plc.begin(hello(
        steps=[{"id": 2, "name": name, "limit_us": 300_000}], conds=[{"id": 1, "name": name, "required": "ON"}],
        causes=[{"id": 1, "text": name, "recovery": name}]))
    tool.plc.stop(41)
    show(tool, page)
    expect(page.locator("#title")).to_have_text(f"工程「{name}」で止まりました")
    expect(watched(page, "%IX1.0")).to_be_visible()
    expect(page.locator("#conditions")).to_be_visible()
    for box in ("#tree", "#center", "#history-body", "#watch-body"):
        wide, seen = page.locator(box).evaluate("box => [box.scrollWidth, box.clientWidth]")
        assert wide <= seen, box
    assert page.evaluate("document.documentElement.scrollWidth") <= 1024
    expect(page.locator("#status")).to_be_in_viewport(ratio=1)


def test_keyboard(tool, page):
    tool.plc.begin()
    tool.plc.stop(41)
    tool.plc.set(diag=diag("running", 1))
    tool.plc.stop(diag={**STOPPED, "step": 1})
    show(tool, page)
    expect(page.locator("#title")).to_have_text("工程「準備」で止まりました")
    second = page.locator("#history tbody tr").nth(1)
    expect(second).to_contain_text("確認待ち")
    for _ in range(30):
        page.keyboard.press("Tab")
        if second.evaluate("row => row.contains(document.activeElement)"):
            break
    page.keyboard.press("Enter")
    expect(page.locator("#replay")).to_be_visible()
    assert second.evaluate("row => row.contains(document.activeElement)")  # still there after the drawing
    show_monitor(page)
    expect(page.locator("#title")).to_have_text("工程「確認待ち」で止まりました")
    expect(page.locator("#which")).to_have_text("過去の停止")


# --- the saved stops ---


def files(home) -> list[str]:
    return sorted(path.name for path in home.glob("*/stops/*.json"))


def two_stops(tool) -> None:
    """The PLC goes on after both."""
    tool.plc.begin()
    tool.plc.stop(41)
    tool.plc.set(diag=RUNNING)
    tool.plc.stop(100, diag={**STOPPED, "step": 1})
    tool.plc.set(diag=RUNNING)


def test_history_buttons(tool, page, tool_home):
    two_stops(tool)
    show(tool, page)
    lines = page.locator("#history tbody tr")
    question = page.locator("#delete-question")
    cancel = question.get_by_role("button", name="キャンセル")
    yes = question.get_by_role("button", name="消す", exact=True)
    expect(lines).to_have_count(2)
    expect(lines.get_by_text("保存済み")).to_have_count(2)
    names = [f"00000000000000a1-{serial}.json" for serial in (1, 2)]
    assert files(tool_home) == names

    # Not one press deletes anything, and the row is not opened.
    lines.nth(1).get_by_role("button", name="この停止の記録を消す").click()
    expect(question).to_contain_text("13:42:07.310 の停止（確認待ち）")
    expect(question).to_contain_text("PLCにまだ残っている停止は、次にツールを開いたときに、また保存されて履歴に出ます")
    expect(cancel).to_be_focused()
    page.keyboard.press("Enter")
    expect(question).to_be_hidden()
    page.locator("#delete-all").click()
    expect(question).to_contain_text("2件すべて消します")
    expect(cancel).to_be_focused()
    page.keyboard.press("Escape")
    expect(question).to_be_hidden()
    page.wait_for_timeout(300)
    expect(lines).to_have_count(2)
    expect(page.locator("#monitor")).to_be_visible()
    assert files(tool_home) == names

    # With the keyboard only.
    lines.nth(1).get_by_role("button", name="この停止の記録を消す").focus()
    page.keyboard.press("Enter")
    expect(cancel).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(yes).to_be_focused()
    page.keyboard.press("Enter")
    expect(lines).to_have_count(1)
    expect(lines).to_contain_text("準備")
    expect(lines.get_by_role("button", name="この停止の記録を消す")).to_be_focused()
    expect(question).to_be_hidden()

    page.locator("#delete-all").click()
    yes.click()
    expect(lines).to_have_count(0)
    expect(page.locator("#history-body")).to_contain_text("停止の記録はまだありません")
    expect(page.locator("#delete-all")).to_be_disabled()
    for _ in range(50):
        if not files(tool_home):
            break
        page.wait_for_timeout(50)
    assert files(tool_home) == []


def delete(page, at: int = 0) -> None:
    page.locator("#history tbody tr").nth(at).get_by_role("button", name="この停止の記録を消す").click()
    page.locator("#delete-question").get_by_role("button", name="消す", exact=True).click()


def test_deleting_the_stop_that_is_open(tool, page):
    two_stops(tool)
    show(tool, page)
    # As a stop of the past.
    open_stop(page, 1)
    expect(page.locator("#which")).to_have_text("過去の停止")
    delete(page, 1)
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    expect(page.locator("#which")).to_have_text("今の状態")
    # In the replay.
    page.locator("#history tbody tr").click()
    expect(page.locator("#replay")).to_be_visible()
    delete(page)
    expect(page.locator("#monitor")).to_be_visible()
    expect(page.locator("#which")).to_have_text("今の状態")


def test_deleting_in_another_window(tool, page):
    two_stops(tool)
    show(tool, page)
    other = page.context.new_page()
    other.goto(tool.url)
    page.locator("#history tbody tr").nth(1).click()
    expect(page.locator("#replay")).to_be_visible()
    delete(other, 0)
    expect(page.locator("#history tbody tr")).to_have_count(1)
    expect(page.locator("#replay")).to_be_visible()  # this one is still there
    delete(other, 0)
    expect(page.locator("#monitor")).to_be_visible()
    expect(page.locator("#which")).to_have_text("今の状態")


def test_deleting_the_stop_of_now(tool, page):
    """It leaves the history, and the page still says why the PLC stands."""
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    expect(page.locator("#history tbody tr")).to_contain_text("保存済み")
    page.locator("#history tbody tr").click()
    expect(page.locator("#replay")).to_be_visible()
    delete(page)
    expect(page.locator("#history tbody tr")).to_have_count(0)
    expect(page.locator("#monitor")).to_be_visible()
    expect(page.locator("#which")).to_have_text("今の停止")
    expect(page.locator("#causes li")).to_have_text(["時間切れ"])
    expect(page.locator("#conditions tr[data-unmet]")).to_contain_text("未成立")
    page.reload()
    expect(page.locator("#conditions tr[data-unmet]")).to_contain_text("未成立")
    expect(page.locator("#history tbody tr")).to_have_count(0)


def test_deleting_without_the_tool(tool, page):
    two_stops(tool)
    show(tool, page)
    expect(page.locator("#history tbody tr")).to_have_count(2)
    page.route("**/api/stops/**", lambda route: route.abort())
    delete(page)
    question = page.locator("#delete-question")
    expect(question.get_by_role("alert")).to_contain_text("消せませんでした")
    expect(page.locator("#history tbody tr")).to_have_count(2)
    page.unroute("**/api/stops/**")
    question.get_by_role("button", name="消す", exact=True).click()
    expect(page.locator("#history tbody tr")).to_have_count(1)
    expect(question).to_be_hidden()


def test_stop_of_an_earlier_day_is_opened(tool, page):
    """The tool was closed and the PLC started again since."""
    tool.plc.begin()
    tool.plc.stop(41, i=b"\x01\x00\x00")
    tool.plc.tick(600)
    tool.start()
    page.goto(tool.url)
    expect(page.locator("#history tbody tr")).to_contain_text("保存済み")
    tool.stop()
    tool.plc.begin(hello(boot="00000000000000b2", steps=[{"id": 2, "name": "別の工程", "limit_us": 0}]))
    show(tool, page)
    expect(page.locator("#title")).to_have_text("運転中：工程「別の工程」")
    row = page.locator("#history tbody tr")
    expect(row).to_contain_text("確認待ち")
    expect(row).to_contain_text("保存済み")
    row.click()
    expect(page.locator("#moment")).to_have_text("止まった瞬間")
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    page.locator("#scan-back").click()
    expect(watched(page, "%IX1.0")).to_have_text("ON")
    expect(page.locator("#new-stop")).to_be_hidden()
    show_monitor(page)
    expect(page.locator("#which")).to_have_text("過去の停止")
    expect(page.locator("#conditions tr[data-unmet]")).to_contain_text("確認")


def test_delete_all_waits_for_the_files(tool, page):
    """While they are being read, nobody can say how many there are."""
    loading = [True]

    def answer(route):
        real = route.fetch()
        told = real.json()
        told["archive"]["loading"] = loading[0]
        route.fulfill(response=real, json=told)

    page.route("**/api/stops", answer)
    tool.plc.begin()
    tool.plc.stop(41)
    show(tool, page)
    expect(page.locator("#history tbody tr")).to_have_count(1)
    expect(page.locator("#delete-all")).to_be_disabled()
    loading[0] = False
    tool.plc.set(diag=RUNNING)
    tool.plc.stop()
    expect(page.locator("#delete-all")).to_be_enabled()


def test_strange_numbers_of_a_saved_stop(tool, page):
    """What the PLC writes for names it does not know, and negative times."""
    tool.plc.begin(hello(steps=[{"id": 2, "name": "確認待ち", "limit_us": -1}]))
    tool.plc.stop(41, diag={"state": 7, "step": 2, "in_step_us": -500_000,
                            "conds": [cond(1, "OFF", False, kind=5)], "causes": [1]})
    tool.plc.set(diag=RUNNING)
    show(tool, page)
    expect(page.locator("#history tbody tr")).to_contain_text("保存済み")
    tool.stop()
    tool.plc.begin(hello(boot="00000000000000b2"))
    tool.start()
    page.reload()
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    page.locator("#history tbody tr").click()
    expect(page.locator("#step-state")).to_have_text("わからない状態（番号 7）")
    expect(page.locator("#step-time")).to_have_text("不明")
    expect(page.locator("#step-limit")).to_have_text("なし")
    expect(page.locator("#replay-conditions tr[data-row]")).to_contain_text("確認")
    show_monitor(page)
    expect(page.locator("#title")).to_have_text("工程「確認待ち」で止まりました")
    expect(page.locator("#limit")).to_be_hidden()
    expect(page.locator("#conditions tr[data-unmet]")).to_contain_text("確認")
    expect(page.locator("[data-broken]")).to_have_count(0)


def test_files_that_cannot_be_used(tool, page, tool_home):
    """A folder that is a file, and then a damaged file: the history says so, and the Monitor view goes on."""
    tool.plc.begin()
    show(tool, page)
    expect(page.locator("#history-body")).to_contain_text("停止の記録はまだありません")
    expect(page.locator("#history-body .notice")).to_be_hidden()
    tool_home.write_text("no folder")
    tool.plc.stop(41)
    expect(page.locator("#archive-problem")).to_contain_text("停止の記録を保存できません")
    expect(page.locator("#which")).to_have_text("今の停止")
    expect(page.locator("#history tbody tr")).to_have_count(1)
    expect(page.locator("#history tbody tr")).not_to_contain_text("保存済み")
    tool_home.unlink()
    tool.plc.set(diag=RUNNING)
    tool.plc.stop()
    expect(page.locator("#history tbody tr", has_text="保存済み")).to_have_count(2)
    expect(page.locator("#archive-problem")).to_be_hidden()
    tool.stop()
    [folder] = tool_home.glob("*/stops")
    (folder / "00000000000000c3-1.json").write_text("{")
    tool.start()
    expect(page.locator("#archive-damaged")).to_have_text(f"壊れていて読めない停止の記録が 1件あります（{folder}）")


def test_saving_does_not_disturb_the_stop_of_now(tool, page):
    """The page asks for the history again when a stop was saved. What it shows of the stop must stay meanwhile."""
    tool.plc.begin()
    show(tool, page)
    expect(page.locator("#title")).to_have_text("運転中：工程「確認待ち」")
    page.evaluate("""() => {
      window.seen = [];
      const look = () => {
        const text = document.getElementById("wait").hidden ? "" : document.getElementById("wait").textContent;
        const shown = !document.getElementById("conditions").hidden;
        const last = window.seen.at(-1);
        if (!last || last[0] !== shown || last[1] !== text) window.seen.push([shown, text]);
        requestAnimationFrame(look);
      };
      look();
    }""")
    tool.plc.stop(100)
    expect(page.locator("#history tbody tr")).to_contain_text("保存済み")
    page.wait_for_timeout(500)
    shown = [each[0] for each in page.evaluate("window.seen")]
    assert shown == [False] * shown.index(True) + [True]


def test_typing_is_not_disturbed(tool, page):
    """Views arrive all the time: they must not take the focus, the text or the place in a list."""
    tool.plc.begin()
    for _ in range(30):
        tool.plc.set(diag=RUNNING)
        tool.plc.stop()
    show(tool, page)
    expect(page.locator("#history tbody tr")).to_have_count(30)
    page.locator("#history-body").evaluate("box => box.scrollTop = 200")
    page.get_by_label("足す番地").click()
    page.keyboard.type("%QX1", delay=100)
    tool.plc.set(i=b"\x01\x00\x00")
    expect(watched(page, "%IX1.0")).to_have_text("OFF")
    page.keyboard.type(".0")
    expect(page.get_by_label("足す番地")).to_have_value("%QX1.0")
    assert page.locator("#history-body").evaluate("box => box.scrollTop") == 200
