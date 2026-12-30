// SPDX-License-Identifier: Apache-2.0
// The stops, newest first. One is opened with a click, or with Tab and Enter.

import { drawList, el, setAttribute, setNote, setText } from "../dom.js";
import { formatTime } from "../model.js";

let rows;
let empty;

export function mount(root, store) {
  rows = el("tbody");
  empty = el("p", { className: "in sub", hidden: true });
  root.append(el("table", { id: "history" },
    el("thead", {}, el("tr", {}, el("th", { className: "time-col" }, "時刻"),
      el("th", { className: "step-col" }, "工程"), el("th", {}, "理由"))), rows), empty);
  rows.addEventListener("click", (event) => {
    const row = event.target.closest("tr");
    if (!row) return;
    // The stop of now is what the live view shows, and that goes on when the PLC does.
    const shown = store.shownStop();
    store.choose(shown?.current && shown.key === row.dataset.key ? null : row.dataset.key);
    store.show("monitor");
  });
}

export function update(store) {
  const shown = store.shownStop()?.key;
  drawList(rows, store.stops, (item) => item.key, makeRow, (row, item) => {
    const [time, step, causes] = row.cells;
    setText(time.firstChild, formatTime(item.wall_us / 1000));
    setText(step, item.step);
    setText(causes, item.causes.join("、") || "記録なし");
    setAttribute(row, "aria-current", item.key === shown ? "true" : null);
  });
  setNote(empty, store.stops.length ? null : "停止の記録はまだありません");
}

function makeRow(item) {
  return el("tr", { "data-key": item.key },
    el("td", {}, el("button", { type: "button", title: "この停止を開く" })), el("td"), el("td"));
}
