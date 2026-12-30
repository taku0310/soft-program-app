// SPDX-License-Identifier: Apache-2.0
// Starts the page: what it knows (the store), the connection to the tool, and the frame around the views.

import { drawList, el, setAttribute, setText } from "./dom.js";
import { bytesOf, formatTime } from "./model.js";
import * as history from "./panels/history.js";
import * as statusbar from "./panels/statusbar.js";
import * as watchlist from "./panels/watchlist.js";
import { Recording } from "./recording.js";
import { monitor } from "./views/monitor.js";
import { replay } from "./views/replay.js";

const STALE_MS = 1000;
const RETRY_MS = 1000;
const ANSWER_MS = 5000;
// How often the age is looked at when nothing arrives.
const LOOK_MS = 200;
const NO_TOOL = {
  kind: "no_tool", message: "ツールとの通信が切れています。ツールが動いているか確かめてください。自動でつなぎ直します",
  command: null, detail: null,
};

const VIEWS = { monitor, replay };
const MODES = [{ label: "モニタ", view: "monitor" }, { label: "リプレイ", view: "replay" }];
const TABS = { monitor: () => "停止診断", replay: replayTab };

function replayTab({ recording }) {
  if (recording.key === null) return "運転記録 直近";
  return recording.clip ? `運転記録 ${formatTime(recording.clip.stop.wall_us / 1000)} の停止` : "運転記録";
}

/** The tree. An item without a view is only text; one that is disabled comes in a later stage. */
function treeItems({ machine }) {
  return [
    { label: machine?.name ?? "", view: null, disabled: false },
    { label: "停止診断", view: "monitor", disabled: false },
    { label: "運転記録／リプレイ", view: "replay", disabled: false },
    { label: signalsLabel(machine), view: null, disabled: false },
    { label: "ST（段階2で追加）", view: null, disabled: true },
    { label: "ラダー（段階4で追加）", view: null, disabled: true },
  ];
}

function signalsLabel(machine) {
  if (!machine) return "信号名";
  if (machine.signals_problem) return `信号名：使えません。${machine.signals_problem}`;
  return machine.signals.length ? `信号名 ${machine.signals.length}件` : "信号名：なし";
}

async function getJson(path) {
  const answer = await fetch(path, { signal: AbortSignal.timeout(ANSWER_MS) });
  if (!answer.ok) throw Object.assign(new Error(`${path}: ${answer.status}`), { status: answer.status });
  return answer.json();
}

/** Asks again and again until there is an answer, and drops every answer but that to the newest question. */
class Question {
  #asked = 0;

  constructor(path, take, wanted) {
    Object.assign(this, { path, take, wanted });
  }

  async ask() {
    const mine = ++this.#asked;
    try {
      const answer = await getJson(this.path);
      if (mine === this.#asked) this.take(answer);
    } catch {
      setTimeout(() => {
        if (mine === this.#asked && this.wanted()) this.ask();
      }, RETRY_MS);
    }
  }
}

class Store {
  view = "monitor";
  connection = { kind: "connecting", message: "ツールにつないでいます", command: null, detail: null };
  boot = null;
  state = null;     // the newest state line
  image = null;     // its bytes: {i, q}
  machine = null;   // /api/machine
  stops = [];       // the items of /api/stops, also the stop of now if it was deleted
  archive = null;   // {folder, problem, damaged, loading}: how it is with the files
  chosen = null;    // the key of the stop someone opened, or null for what is now
  recording = null; // what the Replay view looks at; it stays while the Monitor view shows the same stop
  #following = false;  // the chosen stop was seen as that of now, so the Monitor view goes on when the PLC does
  #known = null;       // the keys of the stops that were there when the recording was opened
  #records = new Map();  // by key: {status: "loading" | "ready" | "missing", stop, hello}
  #connected = false;
  #revision = null;       // of the history, as the newest view says
  #stopsRevision = null;  // that of `stops`
  #savedRevision = null;  // of what is saved, as the newest view says
  #machineBoot;           // the boot the machine was last asked for
  #newest = null;         // {boot, scan} of the newest scan so far, and when it arrived by both clocks
  #askMachine = new Question("/api/machine", (answer) => {
    this.machine = answer;
    this.changed();
  }, () => this.#connected);
  #askStops = new Question("/api/stops", (answer) => this.#takeStops(answer), () => this.#connected);

  constructor(draw) {
    this.draw = draw;
  }

  /** Has the page drawn once, however often this is called before the next frame. */
  changed() {
    if (this.view === "monitor" && this.chosen !== null && this.chosen === this.currentKey) this.#following = true;
    this.#loadRecord(this.shownStop()?.key);
    this.draw();
  }

  /** What /ws sent. */
  take(view) {
    if (view.type !== "view") return;
    const reconnected = !this.#connected;
    this.#connected = true;
    this.connection = view.connection;
    this.boot = view.boot;
    this.#takeState(view);
    if (reconnected || this.#machineBoot !== view.boot) {
      this.#machineBoot = view.boot;
      this.#askMachine.ask();
    }
    // A tool that was started again counts from 0 again.
    if (reconnected) {
      this.#stopsRevision = null;
      for (const [key, { status }] of this.#records) if (status === "missing") this.#records.delete(key);
    }
    if (reconnected || this.#revision !== view.stops || this.#savedRevision !== view.saved) this.#askStops.ask();
    this.#revision = view.stops;
    this.#savedRevision = view.saved;
    this.changed();
  }

  #takeStops({ items, revision, deleted, archive }) {
    this.stops = items;
    this.archive = archive;
    this.#stopsRevision = revision;
    // One that was not there may have been read from its file since.
    for (const { key } of items) if (this.#records.get(key)?.status === "missing") this.#records.delete(key);
    // Also if it was deleted in another window.
    const isOpen = deleted.includes(this.chosen) || (this.view === "replay" && deleted.includes(this.recording.key));
    if (isOpen) this.backToNow();
    this.changed();
  }

  /** The stops of the history. */
  get listed() {
    return this.stops.filter((item) => !item.deleted);
  }

  /** Deletes a stop, or all for null. Throws if the tool did not do it. */
  async deleteStops(key) {
    const path = key === null ? "/api/stops/delete-all" : `/api/stops/${key}/delete`;
    const answer = await fetch(path, { method: "POST", signal: AbortSignal.timeout(ANSWER_MS) });
    // 404: it is gone already.
    if (!answer.ok && answer.status !== 404) throw new Error(`${path}: ${answer.status}`);
    await this.#askStops.ask();
  }

  disconnected() {
    this.#connected = false;
    this.connection = NO_TOOL;
    this.changed();
  }

  #takeState({ state, age_ms: age }) {
    this.state = state;
    this.image = state && { i: bytesOf(state.i), q: bytesOf(state.q) };
    if (!state) return;
    // The same scan can be sent again, and a watcher that starts again repeats old ones.
    const last = this.#newest;
    if (last && last.boot === this.boot && state.scan <= last.scan) return;
    this.#newest = { boot: this.boot, scan: state.scan, ticks: performance.now() - age, clock: Date.now() - age };
  }

  /** Milliseconds since the last new scan, or null if there was none. */
  get age() {
    if (!this.#newest) return null;
    // Some browsers stop the first clock while the computer sleeps, and the second can be set back.
    return Math.max(performance.now() - this.#newest.ticks, Date.now() - this.#newest.clock, 0);
  }

  /** The time of day at which the last new scan arrived. */
  get arrivedAt() {
    return this.#newest?.clock ?? null;
  }

  get stale() {
    return this.age !== null && this.age >= STALE_MS;
  }

  /** The hello of the PLC the state is from, or null until it is known. */
  get hello() {
    return this.machine && this.machine.boot === this.boot ? this.machine.hello : null;
  }

  /** Whether `stops` is older than the state. */
  get stopsPending() {
    return this.#stopsRevision !== this.#revision;
  }

  /** The stop the Monitor view shows: the chosen one, else that of now, else null.
   *
   * {key, item, record, current}: item is from the history and record from its clip, each null until it is there.
   * Only the newest stop of a PLC that is still stopped is current.
   */
  shownStop() {
    const now = this.#currentStop();
    if (this.chosen !== null && !this.#following) {
      const item = this.stops.find((each) => each.key === this.chosen) ?? null;
      return { key: this.chosen, item, record: this.#records.get(this.chosen) ?? null, current: now?.key === this.chosen };
    }
    if (this.state?.diag.state !== "stopped") return null;
    return { key: now?.key ?? null, item: now, record: this.#records.get(now?.key) ?? null, current: true };
  }

  /** The key of the stop the PLC is in now, whatever the page shows. */
  get currentKey() {
    return this.#currentStop()?.key ?? null;
  }

  #currentStop() {
    const [item] = this.stops;
    const isNow = this.state?.diag.state === "stopped" && !this.stopsPending && item?.current && item.boot === this.boot;
    return isNow ? item : null;
  }

  /** Opens a stop in the Replay view, at the moment of the stop. */
  open(key) {
    this.chosen = key;
    this.#following = false;
    this.#record(key);
    this.show("replay");
  }

  /** Goes back to what is now. */
  backToNow() {
    this.chosen = null;
    this.#following = false;
    this.show("monitor");
  }

  /** Changes the view in the centre. */
  show(view) {
    // The newest scans are other ones each time. A chosen stop is still where it was left.
    if (view === "replay" && this.view !== "replay" && (this.chosen === null || this.recording?.key !== this.chosen)) {
      this.#record(this.chosen);
    }
    // Whether the stop is that of now is looked at anew.
    if (view !== this.view) this.#following = false;
    this.view = view;
    this.changed();
  }

  #record(key) {
    this.recording?.drop();
    this.#known = this.#stopKeys();
    this.recording = new Recording(key, {
      getJson, changed: () => this.changed(), boot: () => this.boot, clock: (boot) => this.#clockOf(boot),
    });
  }

  /** null before all are there. */
  #stopKeys() {
    if (this.#stopsRevision === null || this.archive.loading) return null;
    return new Set(this.stops.map((item) => item.key));
  }

  /** Whether the PLC has stopped again since the recording was opened. */
  get hasNewStop() {
    this.#known ??= this.#stopKeys();
    const [newest] = this.listed;
    return newest !== undefined && this.#known !== null && !this.#known.has(newest.key);
  }

  /** One moment by the clock of a PLC and as time of day: {us, wallUs}, or null if that PLC is gone. */
  #clockOf(boot) {
    if (boot !== this.boot) return null;
    if (this.state) return { us: this.state.mono_us, wallUs: this.state.wall_us };
    return this.hello && { us: this.hello.start_mono_us, wallUs: this.hello.start_wall_us };
  }

  /** Gets what the stop line says. It never changes, so once is enough. */
  async #loadRecord(key) {
    if (!key || this.#records.has(key)) return;
    this.#records.set(key, { status: "loading" });
    try {
      const { stop, hello } = await getJson(`/api/clips/${key}?before_ms=0&after_ms=0`);
      this.#records.set(key, { status: "ready", stop, hello });
    } catch (error) {
      if (error.status === 404) this.#records.set(key, { status: "missing" });
      else setTimeout(() => this.#records.delete(key), RETRY_MS);  // and the next change asks again
    }
    this.changed();
  }
}

// --- the connection ---

function connect(store) {
  const socket = new WebSocket(`ws://${location.host}/ws`);
  socket.addEventListener("message", (event) => store.take(JSON.parse(event.data)));
  // Also after an attempt that failed.
  socket.addEventListener("close", () => {
    store.disconnected();
    setTimeout(() => connect(store), RETRY_MS);
  });
}

// --- the frame ---

const $ = (id) => document.getElementById(id);
let mounted = null;

function drawFrame(store) {
  const mode = MODES.find((each) => each.view === store.view).label;
  setText($("window-title"), `PLCツール − [${mode}: ${store.machine?.name ?? ""}]`);
  drawList($("modes"), MODES, (item) => item.view, (item) => viewButton(store, item),
    (button, item) => setAttribute(button, "aria-pressed", String(item.view === store.view)));
  drawList($("tree"), treeItems(store).map((item, at) => ({ ...item, at })), (item) => item.at,
    (item) => makeTreeItem(store, item), (element, item) => {
      setText(element, item.label);
      setAttribute(element, "aria-current", item.view === store.view ? "true" : null);
    });
  setText($("tab"), TABS[store.view](store));
}

function viewButton(store, { label, view }) {
  const button = el("button", { type: "button" }, label);
  button.addEventListener("click", () => store.show(view));
  return button;
}

function makeTreeItem(store, item) {
  const element = item.view ? viewButton(store, item) : el("div");
  element.className = [item.at ? "l1" : "", item.disabled ? "off" : ""].join(" ").trim();
  if (item.disabled) element.setAttribute("aria-disabled", "true");
  return element;
}

function drawCenter(store) {
  if (mounted !== store.view) {
    if (mounted) VIEWS[mounted].unmount();
    $("center").replaceChildren();
    VIEWS[store.view].mount($("center"), store);
    mounted = store.view;
  }
  VIEWS[store.view].update(store);
}

const said = new Set();

/** One part that cannot be drawn must not keep the others from it. What it still shows is marked as old. */
function drawPart({ name, draw, root }, store) {
  let broken = false;
  try {
    draw(store);
  } catch (error) {
    broken = true;
    const problem = `drawing ${name} failed: ${error}`;
    if (!said.has(problem)) console.error(problem, error);
    said.add(problem);
  }
  setAttribute(root, "data-broken", broken);
}

function start() {
  let waiting = false;
  const store = new Store(() => {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => {
      waiting = false;
      for (const part of parts) drawPart(part, store);
    });
  });
  statusbar.mount($("status"), $("notices"));
  history.mount($("history-body"), store);
  watchlist.mount($("right"), store);
  // First what says that values are old: it needs nothing from the PLC that could be wrong.
  const parts = [
    { name: "stale", draw: statusbar.updateStale, root: $("notices") },
    { name: "frame", draw: drawFrame, root: $("tree") },
    { name: "center", draw: drawCenter, root: $("center") },
    { name: "history", draw: history.update, root: $("history-body") },
    { name: "watchlist", draw: watchlist.update, root: $("watch-body") },
    { name: "status", draw: statusbar.update, root: $("status") },
  ];
  connect(store);
  setInterval(() => store.changed(), LOOK_MS);
  store.changed();
}

start();
