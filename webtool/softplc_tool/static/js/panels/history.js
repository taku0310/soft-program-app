// SPDX-License-Identifier: Apache-2.0
// The stops, newest first. One is opened with a click, or with Tab and Enter. Deleting asks first.

import { drawList, el, setAttribute, setNote, setText } from "../dom.js";
import { formatTime } from "../model.js";

const KEPT_BY_PLC = "PLCにまだ残っている停止は、次にツールを開いたときに、また保存されて履歴に出ます。";

let parts;
let question;

export function mount(root, store) {
  const [problem, damaged] = ["archive-problem", "archive-damaged"].map((id) => el("p", { id, hidden: true }));
  const notice = el("div", { className: "notice", role: "status", hidden: true }, problem, damaged);
  const rows = el("tbody");
  const empty = el("p", { className: "in sub", hidden: true });
  const deleteAll = el("button", { type: "button", id: "delete-all", className: "delete" }, "すべて消す");
  const table = el("table", { id: "history" },
    el("thead", {}, el("tr", {}, el("th", { className: "time-col" }, "時刻"),
      el("th", { className: "step-col" }, "工程"), el("th", {}, "理由"),
      el("th", { className: "saved-col" }, "保存"), el("th", { className: "delete-col" }, deleteAll))), rows);
  question = makeQuestion();
  root.append(notice, table, empty, question.dialog);
  parts = { notice, problem, damaged, rows, empty, deleteAll };
  deleteAll.addEventListener("click", () => askForAll(store));
  rows.addEventListener("click", (event) => {
    const row = event.target.closest("tr");
    if (!row) return;
    if (event.target.closest(".delete")) askForOne(store, row);
    else store.open(row.dataset.key);
  });
}

export function update(store) {
  const { listed, archive } = store;
  const shown = store.view === "replay" ? store.recording.key : store.shownStop()?.key;
  setNote(parts.problem, archive?.problem);
  setNote(parts.damaged, archive?.damaged
    ? `壊れていて読めない停止の記録が ${archive.damaged}件あります（${archive.folder}）` : null);
  parts.notice.hidden = parts.problem.hidden && parts.damaged.hidden;
  drawList(parts.rows, listed, (item) => item.key, makeRow, (row, item) => {
    const [time, step, causes, saved] = row.cells;
    setText(time.firstChild, formatTime(item.wall_us / 1000));
    setText(step, item.step);
    setText(causes, item.causes.join("、") || "記録なし");
    setText(saved, item.saved ? "保存済み" : "");
    setAttribute(row, "aria-current", item.key === shown ? "true" : null);
  });
  // Before all files are read, the question could not say how many there are.
  parts.deleteAll.disabled = Boolean(archive?.loading) || (!listed.length && !archive?.damaged);
  const none = archive?.loading ? "保存した停止を読み込んでいます" : "停止の記録はまだありません";
  setNote(parts.empty, listed.length ? null : none);
}

function makeRow(item) {
  return el("tr", { "data-key": item.key },
    el("td", {}, el("button", { type: "button", title: "この停止を開く" })), el("td"), el("td"), el("td"),
    el("td", {}, el("button", { type: "button", className: "delete", "aria-label": "この停止の記録を消す" }, "消す")));
}

// --- the question ---

function makeQuestion() {
  const title = el("div", { className: "cap", id: "delete-title" }, "停止の記録を消す");
  const [what, kept, failed] = [el("p", { id: "delete-what" }), el("p", {}, KEPT_BY_PLC),
    el("p", { role: "alert", hidden: true })];
  const yes = el("button", { type: "button", className: "btn primary" }, "消す");
  const no = el("button", { type: "button", className: "btn" }, "キャンセル");
  const dialog = el("dialog", { id: "delete-question", "aria-labelledby": "delete-title", "aria-describedby": "delete-what" },
    title, el("div", { className: "in" }, what, kept, failed, yes, no));
  const made = { dialog, what, failed, yes, no, act: null };
  no.addEventListener("click", () => dialog.close());
  yes.addEventListener("click", () => answer(made));
  return made;
}

function ask(what, act) {
  setText(question.what, what);
  setNote(question.failed, null);
  question.yes.disabled = false;
  question.act = act;
  question.dialog.showModal();
  question.no.focus();
}

async function answer(made) {
  const { act, yes, failed, dialog } = made;
  yes.disabled = true;
  setNote(failed, null);
  try {
    await act();
    if (made.act === act) dialog.close();
  } catch {
    if (made.act === act) setNote(failed, "消せませんでした。ツールが動いているか確かめて、もう一度押してください");
  }
  if (made.act === act) yes.disabled = false;
}

function askForOne(store, row) {
  const { key } = row.dataset;
  const { wall_us: wallUs, step } = store.listed.find((item) => item.key === key);
  // The button that was pressed goes away with its row.
  const next = (row.nextElementSibling ?? row.previousElementSibling)?.querySelector(".delete");
  ask(`${formatTime(wallUs / 1000)} の停止（${step}）の記録を消します。元には戻せません。`, async () => {
    await store.deleteStops(key);
    question.dialog.addEventListener("close", () => next?.focus(), { once: true });
  });
}

function askForAll(store) {
  const { damaged = 0 } = store.archive ?? {};
  const files = damaged ? `壊れていて読めない ${damaged}件のファイルも消します。` : "";
  ask(`停止の記録を、${store.listed.length}件すべて消します。${files}元には戻せません。`, () => store.deleteStops(null));
}
