// SPDX-License-Identifier: Apache-2.0
// The line at the bottom, and above the centre what is wrong with the connection.

import { el, setAttribute, setClass, setNote, setText } from "../dom.js";
import { formatAge, formatTime, trust } from "../model.js";

const STATES = {
  none: "停止診断なし", wait_link: "接続待ち", running: "運転中", stopped: "異常で停止",
};
const KINDS = {
  connecting: "接続中です", stalled: "スキャン停止", no_trace: "記録なし", incompatible: "版が合いません",
  no_watch: "版が古い", unreadable: "読み取り不可", crash_loop: "起動できません", stopped: "PLC停止",
  docker_error: "Dockerエラー", no_tool: "ツールと切断",
};
const COPIED_MS = 2000;

let parts;

export function mount(bar, notices) {
  parts = { ...makeBar(bar), ...makeNotices(notices) };
}

/** Says that the values are old, in the notices and to the style sheet. */
export function updateStale(store) {
  setAttribute(document.body, "data-stale", store.stale);
  setNote(parts.staleNote, store.stale ? `更新が止まっています（最終更新 ${formatTime(store.arrivedAt)}）` : null);
}

export function update(store) {
  drawConnection(store);
  const { reason } = trust(store.state, store.hello);
  // Beside a replay it has to be clear that this is not about the values shown there.
  const now = store.view === "replay" ? "今の" : "";
  setNote(parts.distrust, reason && `${now}入力の値は信用できない：${reason}`);
  drawBar(store);
}

function makeBar(bar) {
  const [state, io, scan, age] = ["state", "io", "scan", "age"].map((name) => el("span", { id: `status-${name}` }));
  bar.append(state, io, scan, age);
  return { state, io, scan, age };
}

function drawBar(store) {
  const { state, connection, stale } = store;
  const live = connection.kind === "live" && !stale;
  setText(parts.state, stateText(store));
  setClass(parts.state, live && state?.diag.state === "stopped" ? "err" : "");
  setText(parts.io, ioText(trust(state, store.hello)));
  setText(parts.scan, scanText(state, store.hello));
  for (const part of [parts.io, parts.scan]) setAttribute(part, "data-stale", stale);
  setText(parts.age, store.age === null ? "最終更新 なし" : `最終更新 ${formatAge(store.age)}`);
}

function stateText({ state, connection, stale }) {
  if (connection.kind !== "live") return KINDS[connection.kind] ?? "接続していません";
  if (stale) return "更新停止";
  return state ? STATES[state.diag.state] ?? "状態不明" : "値を待っています";
}

function ioText({ answering, online, total }) {
  if (total === null) return "リモートI/O 不明";
  if (total === 0) return "リモートI/O なし";
  return answering ? `リモートI/O ${online}/${total} 接続` : `リモートI/O 応答なし（全 ${total}台）`;
}

function scanText(state, hello) {
  if (!hello) return "スキャン 不明";
  const cycle = `スキャン ${hello.cycle_us / 1000} ms`;
  return state ? `${cycle}（最大 ${(state.stats.max_scan_us / 1000).toFixed(1)} ms 使用）` : cycle;
}

function makeNotices(notices) {
  const message = el("p", { id: "connection-message" });
  const command = el("code", { id: "connection-command" });
  const copy = el("button", { type: "button", className: "btn", "aria-label": "コマンドを写す" }, "写す");
  const copied = el("span");
  const line = el("p", {}, command, " ", copy, " ", copied);
  const detail = el("pre", { id: "connection-detail" });
  const connection = el("div", { id: "connection", className: "notice", hidden: true }, message, line, detail);
  const staleNote = el("div", { id: "stale", className: "notice", hidden: true });
  const distrust = el("div", { id: "distrust", className: "notice", hidden: true });
  copy.addEventListener("click", () => copyCommand(command, copied));
  notices.append(connection, staleNote, distrust);
  return { connection, message, line, command, detail, staleNote, distrust };
}

async function copyCommand(command, copied) {
  try {
    await navigator.clipboard.writeText(command.textContent);
    copied.textContent = "写しました";
  } catch {
    getSelection().selectAllChildren(command);
    copied.textContent = "写せません。選んだ文字をコピーしてください";
  }
  setTimeout(() => { copied.textContent = ""; }, COPIED_MS);
}

function drawConnection(store) {
  const { kind, message, command, detail } = store.connection;
  parts.connection.hidden = kind === "live";
  setAttribute(parts.connection, "data-kind", kind);
  setText(parts.message, message);
  parts.line.hidden = !command;
  setText(parts.command, command ?? "");
  setNote(parts.detail, detail);
}
