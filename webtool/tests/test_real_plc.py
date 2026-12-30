# SPDX-License-Identifier: Apache-2.0
"""The tool with a real PLC and the real softplc-watch. Only `docker` is a fake."""

import itertools
import json
import os
import statistics
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.plc

LIMIT_MS = 500
CHANGES = 100
WAIT_SECONDS = 10
# As in test_softplc_watch.c: chance alone does not fail them all.
ATTEMPTS = 10


class RealPlcs:
    """PLC processes of this test, each with a trace of its own."""

    def __init__(self, folder: Path, docker) -> None:
        self.build = Path(os.environ["SOFTPLC_BUILD_DIR"]).resolve()
        self.watch = str(self.build / "softplc-watch")
        self._folder = folder
        self._docker = docker
        self._running: dict[str, subprocess.Popen] = {}
        self._numbers = itertools.count()

    def new_name(self) -> str:
        return f"webtool{os.getpid()}n{next(self._numbers)}"

    def start(self, program: str, name: str | None = None, **settings) -> str:
        """Returns the name of the instance."""
        name = name or self.new_name()
        config = self._folder / "empty.conf"  # so that no file of the machine's own is read
        config.touch()
        env = {key: value for key, value in os.environ.items() if not key.startswith("SOFTPLC_")}
        env.update(SOFTPLC_CONFIG=str(config), SOFTPLC_INSTANCE=name, SOFTPLC_TRACE="on")
        env.update({f"SOFTPLC_{key.upper()}": str(value) for key, value in settings.items()})
        with (self._folder / f"{name}.log").open("w") as log:
            self._running[name] = subprocess.Popen([self.build / "tests" / program], env=env, stdout=log, stderr=log)
        return name

    def connect(self, name: str, **options) -> None:
        """What the tool's `docker compose exec` leads to from now on."""
        self._docker.set(watch="real", program=self.watch, instance=name, **options)

    def stop(self, name: str) -> None:
        process = self._running.pop(name)
        process.terminate()
        try:
            process.wait(WAIT_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(WAIT_SECONDS)
            raise

    def stop_all(self) -> None:
        """All of them, also after one that did not end in time."""
        late = []
        for name in list(self._running):
            try:
                self.stop(name)
            except subprocess.TimeoutExpired as error:
                late.append(error)
        if late:
            raise late[0]

    def once(self, name: str) -> list[dict]:
        """hello, the stops and the state of now. Fails if the PLC does not scan."""
        done = subprocess.run([self.watch, "--once", name], capture_output=True, check=True, timeout=WAIT_SECONDS)
        return [json.loads(line) for line in done.stdout.splitlines()]

    def state(self, name: str) -> dict:
        return self.once(name)[-1]

    def wait_scanning(self, name: str) -> dict:
        end = time.monotonic() + WAIT_SECONDS
        while True:
            try:
                return self.state(name)
            except subprocess.CalledProcessError:
                if time.monotonic() > end:
                    raise
                time.sleep(0.05)


@pytest.fixture
def plcs(tmp_path, fake_docker):
    plcs = RealPlcs(tmp_path, fake_docker)
    yield plcs
    plcs.stop_all()


def get(tool, path: str) -> dict:
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with direct.open(tool.url + path, timeout=WAIT_SECONDS) as answer:
        return json.load(answer)


def wait_for(what, seconds: float = WAIT_SECONDS):
    """The first answer that is not None."""
    end = time.monotonic() + seconds
    while (found := what()) is None:
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.05)
    return found


def watched(page, address: str):
    return page.locator(f'#watch tr[data-address="{address}"] [data-cell="value"]')


# --- what is shown is what the PLC has ---


def test_real_stop(tool, plcs, page):
    name = plcs.start("softplc_watch_fixture")
    plcs.connect(name)
    tool.start()
    page.goto(tool.url)
    expect(page.locator("#title")).to_have_text("工程「確認待ち」で止まりました")
    expect(page.locator("#causes li")).to_have_text(["時間切れ"])
    [stop] = [line for line in plcs.once(name) if line["type"] == "stop"]
    page.locator("#history tbody tr").click()
    expect(page.locator("#moment")).to_have_text("止まった瞬間")
    expect(page.locator("#moment-scan")).to_have_text(f"スキャン {stop['scan']}")
    for area, image in (("I", stop["i"]), ("Q", stop["q"])):
        for offset, value in enumerate(bytes.fromhex(image)):
            expect(watched(page, f"%{area}B{offset}")).to_have_text(f"0x{value:02X}（{value}）")
    # The page takes those from the stop line. What the changes add up to has to be the same.
    clip = get(tool, f"api/clips/{get(tool, 'api/stops')['items'][0]['key']}")
    [rebuilt] = images_at(page, clip, [stop["scan"]])
    assert rebuilt == {"i": list(bytes.fromhex(stop["i"])), "q": list(bytes.fromhex(stop["q"])), "step": 2, "state": 3}


def images_at(page, clip: dict, scans: list[int]) -> list[dict | None]:
    """The values at these scans, by the code of the page itself."""
    return page.evaluate("""async ([clip, scans]) => {
      const { imageAt } = await import("/static/js/model.js");
      return scans.map(scan => imageAt(clip, scan));
    }""", [clip, scans])


def test_replay_matches_the_plc(tool, plcs, page, tmp_path):
    """Every state line that arrives is compared with the record at its scan."""
    copy = tmp_path / "lines"
    name = plcs.new_name()
    plcs.connect(name, copy=str(copy))
    tool.start()
    page.goto(tool.url)
    plcs.start("softplc_toggle_fixture", name, cycle_us=1000, max_scans=5000)

    def lines() -> list[dict]:
        return [json.loads(line) for line in copy.read_text().split("\n")[:-1]] if copy.exists() else []

    def until_the_end() -> list[dict] | None:
        found = lines()
        seen = any(line["type"] == "hello" for line in found)
        return found if seen and found[-1]["type"] == "waiting" else None

    states = [line for line in wait_for(until_the_end, 30) if line["type"] == "state"]
    assert len(states) >= 40
    assert len({state["q"] for state in states}) >= 40  # or there would be little to compare

    def whole_clip() -> dict | None:
        clip = get(tool, "api/recent?before_ms=60000")
        return clip if clip["segments"][-1]["to_scan"] >= states[-1]["scan"] else None

    clip = wait_for(whole_clip)
    assert len(clip["segments"]) == 1
    images = images_at(page, clip, [state["scan"] for state in states])
    assert images == [{"i": list(bytes.fromhex(state["i"])), "q": list(bytes.fromhex(state["q"])),
                       "step": 0, "state": 0} for state in states]


# --- how fast ---

# Date.now() is the clock of the PLC's wall_us, as both are on this machine.
WATCH_THE_VALUE = """() => {
  const shown = window.shown = [];
  const look = () => {
    const cell = document.querySelector('#watch tr[data-address="%QB0"] [data-cell="value"]');
    const found = /（(\\d+)）/.exec(cell?.textContent ?? "");
    if (found && shown.at(-1)?.[1] !== Number(found[1])) shown.push([Date.now(), Number(found[1])]);
  };
  new MutationObserver(look).observe(document.getElementById("watch"),
    { subtree: true, childList: true, characterData: true });
  look();
}"""


def delays_ms(events: list[list], to_wall_us: int, shown: list[list], until_ms: float) -> list[float]:
    """From each change in the PLC to the first moment the page shows it, or a later one.

    One that the page did not show in time counts with the time it has been missing.
    """
    delays = []
    for _, _, us, kind, offset, _, _, after in events:
        changed_ms = (us + to_wall_us) / 1000
        # Before the first look, nobody knows. The newest ones may still be on their way.
        if (kind, offset) != ("Q", 0) or changed_ms < shown[0][0] or changed_ms > until_ms - LIMIT_MS:
            continue
        delays.append(next((at for at, value in shown if value >= after), until_ms) - changed_ms)
    return delays


def measure_delays(tool, plcs, page) -> list[float]:
    """The program counts up from 0, and does not come round within the time this takes."""
    name = plcs.start("softplc_toggle_fixture")
    plcs.connect(name)
    tool.start()
    page.goto(tool.url)
    expect(watched(page, "%QB0")).to_contain_text("（")
    page.evaluate(WATCH_THE_VALUE)
    delays = []
    for seconds in (50, 10, 10, 10):  # the later ones only if there are not enough changes yet
        page.wait_for_timeout(seconds * 1000)
        state = plcs.state(name)
        shown, until_ms = page.evaluate("() => [window.shown, Date.now()]")
        events = [event for segment in get(tool, "api/recent?before_ms=3600000")["segments"]
                  for event in segment["events"]]
        delays = delays_ms(events, state["wall_us"] - state["mono_us"], shown, until_ms)
        if len(delays) >= CHANGES:
            break
    tool.stop()
    plcs.stop(name)
    assert len(delays) >= CHANGES
    assert min(delays) >= 0, "the clocks do not fit together"
    return delays


def test_change_reaches_the_page(tool, plcs, page, measured):
    for attempt in range(1, 4):  # a shared machine can get in the way, but not every time
        delays = measure_delays(tool, plcs, page)
        measured.append(f"PLC to page, attempt {attempt}: {len(delays)} changes, "
                        f"median {statistics.median(delays):.0f} ms, maximum {max(delays):.0f} ms (limit {LIMIT_MS} ms)")
        if max(delays) <= LIMIT_MS:
            return
    pytest.fail("\n".join(measured))


# --- the PLC does not notice the tool ---


def freeze_and_kill(tool, plcs, name: str) -> None:
    """Starts the tool, hangs it for 3 s and kills it. The PLC has to go on scanning all the time."""
    plcs.connect(name)
    tool.start()
    wait_for(lambda: get(tool, "api/machine")["hello"])
    tool.freeze()
    scan = plcs.state(name)["scan"]
    for step in range(8):  # 3 s, and 1 s after the kill
        time.sleep(0.5)
        now = plcs.state(name)["scan"]
        assert now > scan
        scan = now
        if step == 5:
            tool.kill()


def test_tool_does_not_disturb_the_plc(tool, plcs, measured):
    """Compared with another PLC beside it, see test_stuck_reader_does_not_slow_the_core in test_softplc_watch.c."""
    for attempt in range(1, ATTEMPTS + 1):
        names = [plcs.start("softplc_toggle_fixture") for _ in range(2)]
        # Which of them started first alternates, so as not to favour one.
        watched_one, alone = names if attempt % 2 else reversed(names)
        before = {name: plcs.wait_scanning(name) for name in (alone, watched_one)}
        freeze_and_kill(tool, plcs, watched_one)
        after = {name: plcs.state(name) for name in (alone, watched_one)}
        scans = {name: after[name]["scan"] - before[name]["scan"] for name in names}
        overruns = {name: after[name]["stats"]["overruns"] - before[name]["stats"]["overruns"] for name in names}
        plcs.stop_all()
        measured.append(f"PLC with the tool, attempt {attempt}: {overruns[watched_one]} overruns in "
                        f"{scans[watched_one]} scans; alone: {overruns[alone]} in {scans[alone]}")
        # Time lost between two scans is not an overrun, so the scans count as well. 2 % are 9 scans here.
        if overruns[watched_one] <= overruns[alone] and scans[watched_one] * 100 >= scans[alone] * 98:
            return
    pytest.fail("\n".join(measured))
