// SPDX-License-Identifier: Apache-2.0
// The record someone looks back at: gets it from the tool, and knows which scan is looked at.

import {
  changeFrom, formatDistance, formatTime, imageAt, imageOfStop, isRecorded, timeOfScan,
} from "./model.js";

const RETRY_MS = 1000;
// How far back before the stop, or before the newest scan. The tool gives no more than the last.
const LEVELS_MS = [10_000, 30_000, 300_000, 3_600_000];
const LEVELS_WITHOUT_STOP_MS = [15_000, ...LEVELS_MS.slice(1)];
const MAX_MS = 3_600_000;
const AFTER_MS = 5_000;
// The seconds after a stop that has just been are asked for again until they are there, or the PLC stands still.
const REFRESHES = 8;

export class Recording {
  clip = null;      // the newest answer
  scan = null;      // the one that is looked at
  problem = null;   // why there is no clip yet, for the user
  widening = false;
  noOlder = false;  // the tool has nothing before the first scan
  restarted = false;  // a record without a stop can no longer be widened, as the PLC is another one
  #level = 0;
  #levels;
  #tool;
  #dropped = false;
  #refreshes = 0;
  #clock = null;    // {us, wallUs}: the same moment by the clock of the PLC and as time of day
  #takenAt = 0;

  /** key is that of a stop, or null for the newest scans. tool is {getJson, changed, boot(), clock()}. */
  constructor(key, tool) {
    this.key = key;
    this.#tool = tool;
    this.#levels = key === null ? LEVELS_WITHOUT_STOP_MS : LEVELS_MS;
    this.#open();
  }

  /** Someone looks at something else now: answers still on their way are not wanted. */
  drop() {
    this.#dropped = true;
  }

  // --- what there is at the scan ---

  get atStop() {
    return this.clip?.stop?.scan === this.scan;
  }

  /** {i, q, step, state} at the scan that is looked at, or null where nothing is recorded. */
  get image() {
    if (!this.clip) return null;
    return this.atStop ? imageOfStop(this.clip.stop) : imageAt(this.clip, this.scan);
  }

  get recorded() {
    return this.clip !== null && isRecorded(this.clip, this.scan);
  }

  /** The first and the last scan that can be looked at. The stop is among them even if its changes are lost. */
  get range() {
    const { segments, stop, hello } = this.clip;
    if (!segments.length) {
      const scans = (ms) => Math.round(ms * 1000 / hello.cycle_us);
      return { from: Math.max(stop.scan - scans(LEVELS_MS[0]), 0), to: stop.scan + scans(AFTER_MS) };
    }
    const [from, to] = [segments[0].from_scan, segments.at(-1).to_scan];
    return stop ? { from: Math.min(from, stop.scan), to: Math.max(to, stop.scan) } : { from, to };
  }

  /** The scan distances are told from: the stop, else the newest. */
  get anchor() {
    return this.clip.stop?.scan ?? this.range.to;
  }

  /** Which moment is looked at, as text: {label, time}. */
  get moment() {
    const { clip, scan, anchor } = this;
    const { us, exact } = timeOfScan(clip, scan);
    const about = exact ? "" : "約";
    const time = this.#clock ? about + formatTime((this.#clock.wallUs + us - this.#clock.us) / 1000) : "時刻は不明";
    if (scan === anchor) return { label: clip.stop ? "止まった瞬間" : "最新の記録", time };
    const distance = formatDistance(Math.abs(us - timeOfScan(clip, anchor).us), clip.hello.cycle_us);
    return { label: `${clip.stop ? "停止" : "最新の記録"}の ${about}${distance}${scan < anchor ? "前" : "後"}`, time };
  }

  // --- moving ---

  goTo(scan) {
    const { from, to } = this.range;
    this.scan = Math.min(Math.max(scan, from), to);
    this.#tool.changed();
  }

  /** The next scan with a change (1) or the one before (-1), or null. */
  change(direction) {
    const { from, to } = this.range;
    return changeFrom(this.clip, this.scan, direction, direction > 0 ? to : from);
  }

  // --- getting it ---

  async #open() {
    while (!this.#dropped) {
      try {
        const clip = await this.#ask(this.#levels[0]);
        // A PLC that has just started has no scan yet.
        if (clip.stop || clip.segments.length) {
          this.#take(clip);
          this.#refresh();
          return;
        }
        this.problem = "PLCの記録はまだありません";
      } catch (error) {
        this.problem = this.#problemOf(error);
      }
      this.#tool.changed();
      await pause();
    }
  }

  #problemOf({ status }) {
    if (status !== 404) return "記録を読み込めません。自動で読み直します";
    return this.key === null ? "PLCの記録はまだありません" : "この停止の記録はありません";
  }

  #ask(beforeMs) {
    if (this.key !== null) {
      return this.#tool.getJson(`/api/clips/${this.key}?before_ms=${beforeMs}&after_ms=${AFTER_MS}`);
    }
    // This range counts from the newest scan, which has gone on since.
    const since = this.clip ? Math.ceil(performance.now() - this.#takenAt) : 0;
    return this.#tool.getJson(`/api/recent?before_ms=${Math.min(beforeMs + since, MAX_MS)}`);
  }

  #take(clip) {
    if (this.#dropped) return;
    const first = this.clip === null;
    this.clip = clip;
    this.problem = null;
    if (first) {
      this.scan = this.anchor;
      this.#takenAt = performance.now();
      const { stop, hello } = clip;
      this.#clock = stop ? { us: stop.mono_us, wallUs: stop.wall_us } : this.#tool.clock(hello.boot);
    }
    this.#lookForOlder();
    this.#tool.changed();
  }

  /** If the record begins later than asked, there may still be more before a hole: only the widest range can tell. */
  async #lookForOlder() {
    if (firstScan(this.clip) === 0) {
      this.noOlder = true;
      return;
    }
    if (this.noOlder || this.#reaches(this.#levels[this.#level])) return;
    try {
      const widest = await this.#ask(MAX_MS);
      if (widest.hello.boot === this.clip.hello.boot) this.noOlder = firstScan(widest) >= firstScan(this.clip);
      this.#tool.changed();
    } catch {
      // Then the button is still there.
    }
  }

  #reaches(beforeMs) {
    const { segments, hello } = this.clip;
    const [first] = segments;
    const asked = timeOfScan(this.clip, this.anchor).us - beforeMs * 1000;
    return Boolean(first) && first.from_us <= asked + hello.cycle_us;
  }

  get canWiden() {
    return !this.widening && !this.noOlder && !this.restarted && this.#level < this.#levels.length - 1;
  }

  /** The next wider range that has more in it: one that ends in a hole has not. */
  async widen() {
    if (!this.canWiden) return;
    this.widening = true;
    this.problem = null;
    this.#tool.changed();
    try {
      await this.#widen();
    } catch {
      this.problem = "範囲を広げられませんでした。もう一度押してください";
    }
    this.widening = false;
    this.#tool.changed();
  }

  async #widen() {
    for (let level = this.#level + 1; level < this.#levels.length; level++) {
      const clip = await this.#ask(this.#levels[level]);
      if (clip.hello.boot !== this.clip.hello.boot) {
        this.restarted = true;
        return;
      }
      this.#level = level;
      if (firstScan(clip) < firstScan(this.clip)) {
        this.#take(clip);
        return;
      }
    }
    this.noOlder = true;
  }

  /** Adds what comes in the seconds after a stop. */
  async #refresh() {
    while (this.key !== null && !this.#dropped && this.#refreshes++ < REFRESHES && this.#isUnfinished()) {
      await pause();
      const level = this.#level;
      try {
        const clip = await this.#ask(this.#levels[level]);
        // The record of a PLC that was started again can be shorter than what is here.
        if (level === this.#level && firstScan(clip) <= firstScan(this.clip) && lastScan(clip) > lastScan(this.clip)) {
          this.#take(clip);
        }
      } catch {
        // The next one may succeed.
      }
    }
  }

  #isUnfinished() {
    const { segments, stop, hello } = this.clip;
    const end = segments.length ? segments.at(-1).to_us : 0;
    return hello.boot === this.#tool.boot() && end < stop.mono_us + AFTER_MS * 1000 - hello.cycle_us;
  }
}

function firstScan({ segments }) {
  return segments.length ? segments[0].from_scan : Infinity;
}

function lastScan({ segments }) {
  return segments.length ? segments.at(-1).to_scan : -1;
}

function pause() {
  return new Promise((done) => { setTimeout(done, RETRY_MS); });
}
