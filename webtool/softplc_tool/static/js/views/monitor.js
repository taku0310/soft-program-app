// SPDX-License-Identifier: Apache-2.0
// Why the PLC stopped, or what it is doing now. Also shows a stop of the past.

import { drawList, drawTexts, drawValue, el, setAttribute, setNote, setText } from "../dom.js";
import {
  NO_STEP, UNKNOWN, devicesOf, formatSeconds, formatTime, limitOf, matchConditions, nameOf, stepName, trust,
} from "../model.js";

const NOTES = ["when", "together", "elapsed", "limit", "wait"];
const SECTIONS = ["conditions", "running", "devices"];

let parts;

// The parts that draw a state return what else there is to show: {notes, causes, recoveries, section}.
export const monitor = {
  mount(root, store) {
    parts = makeParts(store);
    root.append(parts.root);
  },

  update(store) {
    const stop = store.shownStop();
    const { notes = {}, causes = [], recoveries = [], section = null } = stop ? drawStop(store, stop) : drawNow(store);
    // What this state does not have is hidden, so that nothing of another one is left behind.
    for (const name of NOTES) setNote(parts[name], notes[name]);
    for (const name of SECTIONS) parts[name].hidden = name !== section;
    drawTexts(parts.causes, causes);
    drawTexts(parts.recoveries, recoveries);
    parts.recovery.hidden = !recoveries.length;
    // Without a current stop to follow, one that is shown is of the past.
    parts.back.hidden = !stop || stop.current;
  },

  unmount() {
    parts = null;
  },
};

function makeParts(store) {
  const [when, together, elapsed, limit, wait] = NOTES.map((id) => el("p", { id, hidden: true }));
  const which = el("b", { id: "which" });
  const back = el("button", { type: "button", className: "btn", hidden: true }, "今の値に戻る");
  back.addEventListener("click", () => store.backToNow());
  const title = el("h1", { id: "title" });
  const causes = el("ul", { id: "causes" });
  const headline = el("div", { className: "stop", id: "headline" }, title, when, together, causes, elapsed, limit);
  const conditions = makeConditionsOfStop("conditions");
  const advance = makeTable("advance", ["条件", "必要", "今"]);
  const keep = makeTable("keep", ["条件", "必要", "今"]);
  const devices = makeTable("devices", ["機器", "状態"]);
  const noAdvance = el("p", { className: "sub" }, "なし");
  const noKeep = el("p", { className: "sub" }, "なし");
  const running = el("div", {}, el("h2", {}, "待っている条件"), advance, noAdvance,
    el("h2", {}, "続けるための条件"), keep, noKeep);
  const recoveries = el("ul");
  const recovery = el("div", { id: "recovery" }, el("h2", {}, "復帰のしかた"), recoveries);
  const root = el("div", { className: "in", id: "monitor" }, el("div", { className: "bar" }, which, back),
    headline, conditions, wait, running, devices, recovery);
  return { root, which, back, headline, title, when, together, causes, elapsed, limit, conditions, wait, running,
    advance, keep, noAdvance, noKeep, devices, recovery, recoveries };
}

function makeTable(id, titles) {
  const heads = titles.map((title, at) => el("th", at ? {} : { className: "name-col" }, title));
  return el("table", { id, className: "conds" }, el("thead", {}, el("tr", {}, ...heads)), el("tbody"));
}

function drawHeadline(kind, which, title, stale) {
  setAttribute(parts.headline, "data-state", kind);
  setAttribute(parts.headline, "data-stale", stale);
  setNote(parts.which, which);
  setText(parts.title, title);
}

// --- a stop ---

function drawStop(store, stop) {
  const { key, record, current } = stop;
  const { step, causes, wallUs } = summary(store, stop);
  const label = store.stale ? "最後に届いた状態" : "今の停止";
  const title = step === NO_STEP ? "止まりました（工程なし）" : `工程「${step}」で止まりました`;
  drawHeadline("stopped", current ? label : "過去の停止", step === null ? "停止の記録" : title, current && store.stale);
  const notes = {
    when: wallUs === null ? null : formatTime(wallUs / 1000),
    together: causes.length > 1 ? "同時に起きた原因（順番はわかりません）" : null,
  };
  if (record?.status === "ready") return { causes, ...drawRecord(store, record, current, notes) };
  if (key === null) {
    notes.wait = "止まった瞬間の記録はまだありません";
    return { notes, causes, section: drawConditionsOfNow(store) };
  }
  notes.wait = record?.status === "missing" ? "止まった瞬間の記録はありません" : "停止の記録を読み込んでいます";
  return { notes, causes };
}

/** The conditions as the state tells them, while nothing is known of the moment of the stop. */
function drawConditionsOfNow(store) {
  const { state, hello } = store;
  const conds = hello ? matchConditions(state, null, hello.conds) : [];
  const heads = parts.conditions.tHead.rows[0].cells;
  [heads[2].hidden, heads[3].hidden] = [true, false];
  // They are not marked: what keeps the PLC from going on now need not be what stopped it.
  drawConditions(parts.conditions, conds, false, (row, { atStop: now }) => {
    clearCell(row.cells[2]);
    [row.cells[2].hidden, row.cells[3].hidden] = [true, false];
    drawCell(row.cells[3], now, marksOf(store));
  });
  return conds.length ? "conditions" : null;
}

/** What is known of a stop at once: from its record, else from the history, else from the state of now. */
function summary({ state, hello }, { item, record }) {
  // The line of a stop can come before the state that shows it.
  const stopped = state?.diag.state === "stopped" ? state : null;
  const line = record?.status === "ready" ? record.stop : item ? null : stopped;
  const names = record?.status === "ready" ? record.hello : hello;
  if (line && names) {
    return { step: stepName(names, line.diag.step), wallUs: line === state ? null : line.wall_us,
      causes: line.diag.causes.map((id) => nameOf(names.causes, id, "text")) };
  }
  return { step: item?.step ?? null, wallUs: item?.wall_us ?? null, causes: item?.causes ?? [] };
}

function drawRecord(store, { stop, hello }, current, notes) {
  const { step, in_step_us: inStep, causes } = stop.diag;
  const limit = limitOf(hello, step);
  if (limit > 0 && inStep >= limit) {
    notes.limit = `制限 ${formatSeconds(limit, limit)}、経過 ${formatSeconds(inStep, limit)}`;
  }
  if (!causes.length) notes.wait = "原因の記録がありません";
  const conds = matchConditions(stop, current ? store.state : null, hello.conds);
  drawConditionsOfStop(parts.conditions, conds, current ? marksOf(store) : null);
  const ways = causes.map((id) => hello.causes.find((cause) => cause.id === id)?.recovery).filter(Boolean);
  return { notes, recoveries: [...new Set(ways)], section: conds.length ? "conditions" : null };
}

// --- the state of now ---

function drawNow(store) {
  const { state, hello, stale } = store;
  const which = stale ? "最後に届いた状態" : "今の状態";
  if (!state || !hello) {
    drawHeadline("unknown", null, "PLCの値を待っています", false);
    return {};
  }
  const kind = state.diag.state;
  if (kind === "running") {
    drawHeadline(kind, which, runningTitle(hello, state.diag.step), stale);
    return drawRunning(state, hello, marksOf(store));
  }
  if (kind === "wait_link") {
    drawHeadline(kind, which, "リモートI/Oの接続を待っています", stale);
    drawDevices(state, hello, stale);
    return { section: "devices" };
  }
  if (kind === "none") {
    drawHeadline(kind, which, "停止診断の情報がないプログラム", stale);
  } else {
    drawHeadline("unknown", which, `わからない状態です（番号 ${kind}）`, stale);
  }
  return {};
}

function runningTitle(hello, step) {
  return step === 0 ? "運転中（工程なし）" : `運転中：工程「${stepName(hello, step)}」`;
}

function drawRunning(state, hello, marks) {
  const limit = limitOf(hello, state.diag.step);
  const conds = matchConditions(state, null, hello.conds);
  for (const [table, none, kind] of [[parts.advance, parts.noAdvance, "advance"], [parts.keep, parts.noKeep, "keep"]]) {
    const wanted = conds.filter((cond) => cond.kind === kind);
    table.hidden = !wanted.length;
    none.hidden = wanted.length > 0;
    // Waiting is not a fault, so only what is needed to go on is marked.
    drawConditions(table, wanted, kind === "keep", (row, cond) => drawCell(row.cells[2], cond.atStop, marks));
  }
  return { section: "running", notes: {
    elapsed: `経過時間 ${formatSeconds(state.diag.in_step_us, limit)}`,
    limit: `制限時間 ${limit > 0 ? formatSeconds(limit, limit) : "なし"}`,
  } };
}

function drawDevices(state, hello, stale) {
  drawList(parts.devices.tBodies[0], devicesOf(state, hello).map((device, at) => ({ ...device, at })),
    (device) => device.at, () => el("tr", { "data-row": "" }, el("td"), el("td")), (row, device) => {
      setText(row.cells[0], device.address);
      drawValue(row.cells[1], device.health, stale);
      setAttribute(row, "data-unmet", device.health !== "接続中");
    });
}

// --- tables of conditions ---

export function makeConditionsOfStop(id) {
  return makeTable(id, ["条件", "必要", "止まった瞬間", "今"]);
}

/** marks are those of the values of now, or null to leave these out. */
export function drawConditionsOfStop(table, conds, marks) {
  const heads = table.tHead.rows[0].cells;
  [heads[2].hidden, heads[3].hidden] = [false, !marks];
  drawConditions(table, conds, true, (row, cond) => {
    row.cells[2].hidden = false;
    drawCell(row.cells[2], cond.atStop);
    row.cells[3].hidden = !marks;
    if (marks) drawCell(row.cells[3], cond.now, marks);
    else clearCell(row.cells[3]);
  });
}

/** Those that were not met come first. A group is met by any one of its conditions, and stays together. */
function drawConditions(table, conds, mark, drawValues) {
  const groups = new Map();
  for (const cond of conds) {
    const key = cond.group || `alone ${groups.size}`;
    groups.set(key, [...groups.get(key) ?? [], cond]);
  }
  const unmetFirst = (metOf) => (a, b) => metOf(a) - metOf(b);
  const lines = [...groups.values()].sort(unmetFirst((group) => group.some((cond) => cond.atStop.ok))).flatMap((group) => {
    const met = group.some((cond) => cond.atStop.ok);
    const members = group.sort(unmetFirst((cond) => cond.atStop.ok)).map((cond) => ({ cond, met }));
    return group[0].group ? [{ heading: `次のどれか1つ（${met ? "成立" : "未成立"}）` }, ...members] : members;
  });
  const heads = [...table.tHead.rows[0].cells];
  const width = heads.length;
  drawList(table.tBodies[0], lines.map((line, at) => ({ ...line, at })), (line) => `${line.at} ${line.heading ? "head" : ""}`,
    (line) => (line.heading ? el("tr", { "data-group": "" }, el("td")) : makeCondition(width)),
    (row, line) => {
      if (line.heading) {
        setText(row.cells[0], line.heading);
        // One more than are visible would add a column to the table.
        row.cells[0].colSpan = heads.filter((head) => !head.hidden).length;
      } else {
        drawCondition(row, line, mark, drawValues);
      }
    });
}

function makeCondition(width) {
  const row = el("tr", { "data-row": "" }, el("td", {}, el("span", { className: "name" }),
    el("span", { className: "unmet" })), el("td"));
  for (let at = 2; at < width; at++) row.append(el("td", { "data-cell": width === 4 && at === 2 ? "at-stop" : "now" }));
  return row;
}

function drawCondition(row, { cond, met }, mark, drawValues) {
  const [name, unmet] = row.cells[0].children;
  setText(name, cond.name);
  setNote(unmet, cond.atStop.ok ? null : "未成立");
  setText(row.cells[1], cond.required);
  setAttribute(row, "data-id", cond.id);
  setAttribute(row, "data-member", cond.group || null);
  // In a group that is met, the others are not what stopped the PLC.
  setAttribute(row, "data-unmet", mark && !cond.atStop.ok && !met);
  drawValues(row, cond);
}

/** What keeps the values of now from being good. Which conditions depend on inputs only the program knows. */
function marksOf({ stale, state, hello }) {
  return { stale, untrusted: !trust(state, hello).ok };
}

/** For a cell that is hidden: it must not keep a value or a mark. */
function clearCell(cell) {
  drawValue(cell, "", false);
  setAttribute(cell, "data-untrusted", false);
}

function drawCell(cell, reported, { stale, untrusted } = { stale: false, untrusted: false }) {
  drawValue(cell, reported ? reported.value || "空" : UNKNOWN, stale);
  setAttribute(cell, "data-untrusted", untrusted);
}
