// SPDX-License-Identifier: Apache-2.0
// Looks back at the scans around a stop, or at the newest ones.

import { drawList, el, setAttribute, setNote, setText } from "../dom.js";
import {
  NO_RECORD, formatSeconds, formatValue, limitOf, matchConditions, packRuns, runsOfAddress,
  runsOfStep, stepBegan, stepName, timeOfScan,
} from "../model.js";
import { chosenSignals } from "../panels/watchlist.js";
import { drawConditionsOfStop, makeConditionsOfStop } from "./monitor.js";

const RUNNING = 2;
const STATE_TEXTS = ["停止診断なし", "接続待ち", "運転中", "異常で停止"];
// In the band of the step, where there is less room.
const BAND_TEXTS = ["診断なし", "接続待ち", "", "停止中"];

let parts;
let drawn;  // by track: what its blocks were made from

export const replay = {
  mount(root, store) {
    parts = makeParts(store);
    drawn = new WeakMap();
    root.append(parts.root);
  },

  update(store) {
    const { recording } = store;
    const ready = recording.clip !== null;
    setNote(parts.newStop, store.hasNewStop ? "新しい停止があります" : null);
    setNote(parts.problem, recording.problem ?? (ready ? null : "記録を読み込んでいます"));
    for (const part of [parts.moment, parts.steps, parts.record]) part.hidden = !ready;
    if (!ready) return;
    drawMoment(recording);
    drawSteps(recording);
    drawTracks(store, recording);
    drawSituation(recording);
  },

  unmount() {
    parts = null;
  },
};

// --- the parts ---

function button(id, label, act) {
  const made = el("button", { type: "button", className: "btn", id }, label);
  made.addEventListener("click", act);
  return made;
}

function makeParts(store) {
  const recording = () => store.recording;
  const bar = makeBar(store, recording);
  const record = makeRecord(recording);
  const situation = makeSituation();
  const head = el("div", { className: "replay-head" }, bar.root, bar.steps, bar.newStop, bar.problem);
  // The right side is for what comes to stand beside the program.
  record.root.append(el("div", { className: "split" }, situation.root));
  return { ...bar, ...record, ...situation, record: record.root, root: el("div", { id: "replay" }, head, record.root) };
}

function makeBar(store, recording) {
  const [label, time, number] = [el("b", { id: "moment" }), el("span", { id: "moment-time" }),
    el("span", { id: "moment-scan", className: "sub" })];
  const moment = el("span", { className: "moment" }, label, time, number);
  const toStop = button("to-stop", "止まった瞬間へ", () => recording().goTo(recording().clip.stop.scan));
  const by = (id, text, delta) => button(id, text, () => recording().goTo(recording().scan + delta));
  const change = (id, text, direction) => button(id, text, () => {
    const scan = recording().change(direction);
    if (scan !== null) recording().goTo(scan);
  });
  const [scanBack, scanForward] = [by("scan-back", "◀ 1スキャン", -1), by("scan-forward", "1スキャン ▶", 1)];
  const [changeBack, changeForward] = [change("change-back", "◀ 前の変化", -1), change("change-forward", "次の変化 ▶", 1)];
  const widen = button("widen", "範囲を広げる", () => recording().widen());
  const steps = el("div", { className: "bar" }, toStop, scanBack, scanForward, changeBack, changeForward, widen);
  const root = el("div", { className: "bar now" }, el("span", { id: "replaying" }, "リプレイ中"), moment,
    button("back-to-now", "今の値に戻る", () => store.backToNow()));
  const newStop = el("div", { id: "new-stop", className: "notice", role: "status", hidden: true });
  const problem = el("p", { id: "record-problem", role: "status", hidden: true });
  return { root, moment, label, time, number, steps, toStop, scanBack, scanForward, changeBack, changeForward, widen,
    newStop, problem };
}

function makeRecord(recording) {
  const slider = el("input", { type: "range", id: "slider", step: "1", "aria-label": "見る時点" });
  slider.addEventListener("input", () => recording().goTo(Number(slider.value)));
  const [cursor, stopLine] = [el("div", { id: "cursor" }), el("div", { id: "stop-line" })];
  const rows = el("div", { id: "track-rows" });
  const place = el("div", { id: "track-place" }, stopLine, cursor);
  const all = el("div", { className: "all-tracks" }, el("div", { className: "slide" }, slider), rows, place);
  const tracks = el("div", { id: "tracks" }, all);
  const [start, noOlder, end] = ["range-start", "no-older", "range-end"].map((id) => el("span", { id }));
  const ends = el("div", { className: "ends sub" }, start, noOlder, end);
  const key = el("p", { className: "key sub" }, el("i", { "data-kind": "none" }), "記録なし",
    el("i", { "data-kind": "many" }), "細かい変化をまとめた所");
  const root = el("div", { className: "in" }, tracks, ends, key);
  return { root, slider, cursor, stopLine, rows, place, start, noOlder, end };
}

function makeSituation() {
  const facts = [["step", "工程"], ["step-state", "状態"], ["step-time", "工程に入ってから"], ["step-limit", "制限時間"]]
    .map(([id, name]) => [el("th", {}, name), el("td", { id })]);
  const [step, state, inStep, limit] = facts.map(([, value]) => value);
  const table = el("table", { className: "facts" }, el("thead", {}, el("tr", {}, ...facts.map(([name]) => name))),
    el("tbody", {}, el("tr", {}, step, state, inStep, limit)));
  const noRecord = el("p", { id: "no-record", className: "hole", hidden: true },
    "この時点は記録なしです。変化の記録が失われているため、値はわかりません");
  const onlyStop = el("p", { id: "only-stop", className: "hole", hidden: true },
    "止まった瞬間の値は、停止の記録のものです。この時点の変化は記録なしです");
  const conditions = makeConditionsOfStop("replay-conditions");
  const noConditions = el("p", { id: "no-conditions", className: "sub", hidden: true });
  const root = el("div", { className: "pane-left" }, noRecord, onlyStop, table, el("h2", {}, "条件"), conditions, noConditions);
  return { root, step, state, inStep, limit, noRecord, onlyStop, conditions, noConditions };
}

// --- the moment and the buttons ---

function drawMoment(recording) {
  const { label, time } = recording.moment;
  setText(parts.label, label);
  setText(parts.time, time);
  setText(parts.number, `スキャン ${recording.scan}`);
}

function drawSteps(recording) {
  const { scan, clip, range } = recording;
  parts.toStop.disabled = !clip.stop || recording.atStop;
  parts.scanBack.disabled = scan <= range.from;
  parts.scanForward.disabled = scan >= range.to;
  parts.changeBack.disabled = recording.change(-1) === null;
  parts.changeForward.disabled = recording.change(1) === null;
  parts.widen.disabled = !recording.canWiden;
  setText(parts.widen, recording.widening ? "広げています" : "範囲を広げる");
}

// --- the bands ---

function drawTracks(store, recording) {
  const { clip, scan, range } = recording;
  const signals = chosenSignals(store).map((signal) => ({ ...signal, runs: () => runsOfAddress(clip, signal) }));
  const step = { key: "step", name: "工程", runs: () => runsOfStep(clip), isStep: true };
  const items = [step, ...signals];
  drawList(parts.rows, items, (item) => item.key, makeTrack, () => {});
  const view = { startUs: timeOfScan(clip, range.from).us, endUs: timeOfScan(clip, range.to).us,
    width: parts.place.clientWidth };
  for (const [at, item] of items.entries()) drawTrack(parts.rows.children[at].lastElementChild, item, clip, view);

  setSlider(range, scan, recording.moment);
  const place = (line, us) => {
    const left = `${Math.min((us - view.startUs) / Math.max(view.endUs - view.startUs, 1), 1) * 100}%`;
    if (line.style.left !== left) line.style.left = left;
  };
  place(parts.cursor, timeOfScan(clip, scan).us);
  parts.stopLine.hidden = !clip.stop;
  if (clip.stop) place(parts.stopLine, clip.stop.mono_us);
  drawEnds(recording, view);
}

function setSlider({ from, to }, scan, { label, time }) {
  const { slider } = parts;
  setAttribute(slider, "min", from);
  setAttribute(slider, "max", to);
  if (slider.value !== String(scan)) slider.value = scan;
  setAttribute(slider, "aria-valuetext", `${label} ${time}`);
}

function drawEnds(recording, { startUs, endUs }) {
  const { clip, anchor } = recording;
  const from = timeOfScan(clip, anchor).us;
  const what = clip.stop ? "停止" : "最新";
  const far = (us) => formatSeconds(Math.abs(us));
  setText(parts.start, startUs === from ? what : `${what}の ${far(from - startUs)}前`);
  setText(parts.end, endUs === from ? what : `${what}の ${far(endUs - from)}後`);
  setNote(parts.noOlder, whyNotWider(recording));
}

function whyNotWider({ noOlder, restarted, widening, canWiden }) {
  if (noOlder) return "ここより前の記録はありません";
  if (restarted) return "PLCが起動し直したので、これより前は読めません";
  return canWiden || widening ? null : "広げられるのはここまでです";
}

function makeTrack(item) {
  return el("div", { className: "track-row" }, el("div", { className: "track-name", title: item.name }, item.name),
    el("div", { className: "track", "data-track": item.isStep ? "step" : item.address }));
}

/** Makes the blocks again only if the record or the width is another one: a step moves nothing but the line. */
function drawTrack(track, item, clip, view) {
  const last = drawn.get(track);
  if (last && last.clip === clip && last.width === view.width) return;
  drawn.set(track, { clip, width: view.width });
  const blocks = packRuns(item.runs(), view).filter((block) => block.value !== false);
  track.replaceChildren(...blocks.map((block) => makeBlock(block, item, clip)));
}

function makeBlock({ from, to, value, kind }, item, clip) {
  const block = el("i", { "data-kind": value === true ? "on" : kind });
  block.style.left = `${from}px`;
  block.style.width = `${to - from}px`;
  if (kind === "none") block.textContent = NO_RECORD;
  else if (kind === "value" && value !== true) {
    block.textContent = item.isStep ? bandText(value, clip.hello, block) : formatValue(value);
  }
  if (block.textContent) block.title = block.textContent;
  return block;
}

function bandText(value, hello, block) {
  const [step, state] = value.split("/").map(Number);
  setAttribute(block, "data-state", state);
  const name = stepName(hello, step);
  if (state === RUNNING) return name;
  const text = BAND_TEXTS[state] ?? `状態 ${state}`;
  return step === 0 ? text : `${text}（${name}）`;
}

// --- the step and the conditions ---

function drawSituation(recording) {
  const { clip, atStop, recorded, image } = recording;
  parts.noRecord.hidden = recorded || atStop;
  parts.onlyStop.hidden = recorded || !atStop;
  const step = image?.step ?? null;
  const state = image?.state ?? null;
  setText(parts.step, step === null ? NO_RECORD : stepName(clip.hello, step));
  setText(parts.state, state === null ? NO_RECORD : STATE_TEXTS[state] ?? `わからない状態（番号 ${state}）`);
  const limit = step === null ? 0 : limitOf(clip.hello, step);
  setText(parts.limit, limit > 0 ? formatSeconds(limit, limit) : step === null ? NO_RECORD : "なし");
  setText(parts.inStep, step === null ? NO_RECORD : timeInStep(recording, limit));
  drawConditionsOf(recording);
}

function timeInStep({ clip, scan, atStop }, limit) {
  if (atStop) return formatSeconds(clip.stop.diag.in_step_us, limit);
  const began = stepBegan(clip, scan);
  const { us, exact } = timeOfScan(clip, scan);
  const text = formatSeconds(us - began.us, limit);
  // The step can have begun before the record did.
  return `${exact && began.known ? "" : "約"}${text}${began.known ? "" : "以上"}`;
}

function drawConditionsOf({ clip, atStop }) {
  const conds = atStop ? matchConditions(clip.stop, null, clip.hello.conds) : [];
  parts.conditions.hidden = !conds.length;
  if (conds.length) drawConditionsOfStop(parts.conditions, conds, null);
  const none = atStop ? "条件の記録がありません" : "条件の値は、止まった瞬間だけ記録されています";
  setNote(parts.noConditions, conds.length ? null : none);
}
