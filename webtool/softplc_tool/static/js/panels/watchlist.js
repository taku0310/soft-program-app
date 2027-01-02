// SPDX-License-Identifier: Apache-2.0
// The values of the signals someone wants to see. What is chosen stays in this browser.

import { drawList, drawValue, el, setAttribute, setNote, setText } from "../dom.js";
import { NO_RECORD, READING, formatAddress, formatValue, parseAddress, readValue, trust } from "../model.js";

let parts;
let latest;  // the store, for what is typed or clicked between two drawings
let picking = false;
let chosen = { hidden: [], added: [] };
let chosenOf = null;  // the id of the equipment it was read for
let drawnSource = null;  // whose values the rows have: null for those of now, else the recording

export function mount(root, store) {
  latest = store;
  const search = el("input", { type: "search", placeholder: "検索", "aria-label": "信号を検索" });
  const pick = el("button", { type: "button", className: "btn", "aria-pressed": "false",
    "aria-label": "表示する信号を選ぶ" }, "選ぶ");
  const address = el("input", { type: "text", placeholder: "%IX0.0 か %QB0", "aria-label": "足す番地" });
  const form = el("form", {}, address, el("button", { type: "submit", className: "btn" }, "番地を足す"));
  const problem = el("p", { id: "watch-problem", role: "alert", hidden: true });
  const reason = el("p", { id: "watch-reason", className: "sub", hidden: true });
  const rows = el("tbody");
  const caption = el("div", { className: "cap", id: "watch-cap" }, "登録モニタ（今の値）");
  const head = el("tr", {}, el("th", {}, "信号"), el("th", {}, "番地"), el("th", {}, "値"));
  root.append(caption, el("div", { className: "wtool" }, el("div", {}, search, pick), form, problem, reason),
    el("div", { className: "body", id: "watch-body" }, el("table", { id: "watch" }, el("thead", {}, head), rows)));
  parts = { caption, search, pick, address, problem, reason, rows };

  search.addEventListener("input", () => store.changed());
  pick.addEventListener("click", () => {
    picking = !picking;
    setAttribute(pick, "aria-pressed", String(picking));
    store.changed();
  });
  address.addEventListener("input", () => setNote(problem, null));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = add(address.value);
    setNote(problem, text);
    if (!text) address.value = "";
  });
}

export function update(store) {
  if (store.machine && chosenOf !== store.machine.id) {
    chosenOf = store.machine.id;
    chosen = readChosen();
  }
  const source = sourceOf(store);
  if (drawnSource !== source.recording) {
    // Should drawing fail half way, no value may be left under the heading of the other.
    for (const row of parts.rows.rows) clearCell(row.lastElementChild);
    drawnSource = source.recording;
  }
  setText(parts.caption, `登録モニタ（${source.recording ? replayLabel(source.recording) : "今の値"}）`);
  setAttribute(parts.caption, "data-replay", source.recording !== null);
  setNote(parts.reason, reasonForAddresses(store, source));
  drawList(parts.rows, visible(signalsOf(store, source)), (signal) => signal.key, makeRow,
    (row, signal) => drawRow(row, signal, source));
}

function replayLabel(recording) {
  return recording.clip ? `リプレイ中 ${recording.moment.label}` : "リプレイ中";
}

/** Where the values come from: {recording, hello, image, unknown, stale, inputsOk}. Either all of now, or none. */
function sourceOf(store) {
  if (store.view !== "replay") {
    return { recording: null, hello: store.hello, image: store.image, unknown: undefined, stale: store.stale,
      inputsOk: !store.state || trust(store.state, store.hello).ok };
  }
  const { recording } = store;
  return { recording, hello: recording.clip?.hello ?? null, image: recording.image, stale: false, inputsOk: true,
    unknown: !recording.clip || recording.pending ? READING : NO_RECORD };
}

/** The signals someone chose to see, whatever is searched for at the moment. */
export function chosenSignals(store) {
  return signalsOf(store, sourceOf(store)).filter(isChosen);
}

function isChosen(signal) {
  return signal.added || !chosen.hidden.includes(signal.address);
}

/** The named signals, or without names every byte in use, and then the addresses that were added. */
function signalsOf({ machine }, source) {
  if (!machine) return [];
  const plc = plcOf(machine, source);
  const names = namesFit(machine, plc) ? machine.signals : [];
  const named = names.map((signal, at) => ({ ...signal, address: formatAddress(signal), at }));
  const listed = named.length ? named : everyByte(plc);
  const added = chosen.added.map((address) => ({ ...parseAddress(address), address, name: "番地指定", desc: "", added: true }));
  // Two names can share an address, and a program can get its names while the page is open.
  return [...listed, ...added].map((signal) => ({ ...signal,
    key: `${signal.address}/${signal.name}/${signal.added ? "added" : signal.at}` }));
}

/** The hello of the PLC the signals are of: that of the record, else the connected one. null if there is none. */
function plcOf(machine, { recording, hello }) {
  return recording?.clip ? hello : machine.hello;
}

/** With other sizes the names may mean something else. Without a PLC there is no value that could be the wrong one. */
function namesFit({ signals_sizes: sizes }, plc) {
  return !plc || (sizes !== null && sizes.input_bytes === plc.input_bytes && sizes.output_bytes === plc.output_bytes);
}

function everyByte(hello) {
  if (!hello) return [];
  const bytes = (area, count) => Array.from({ length: count }, (_, byte) => ({
    area, byte, bit: null, address: formatAddress({ area, byte, bit: null }),
    name: `${area === "I" ? "入力" : "出力"} ${byte}バイト目`, desc: "", at: byte,
  }));
  return [...bytes("I", hello.input_bytes), ...bytes("Q", hello.output_bytes)];
}

function reasonForAddresses({ machine }, source) {
  if (!machine) return null;
  const { signals, signals_sizes: sizes, signals_problem: problem } = machine;
  const none = "信号名がないので、番地で出しています";
  if (!sizes) return problem ?? none;
  if (namesFit(machine, plcOf(machine, source))) return signals.length ? null : none;
  if (!source.recording?.clip) return problem;
  const text = (of) => `入力 ${of.input_bytes} バイト・出力 ${of.output_bytes} バイト`;
  return `この記録は${text(source.hello)}のPLCのものです。信号名ファイル（${text(sizes)}）と違うので、` +
    "信号名を使わず番地で出しています";
}

function visible(signals) {
  const wanted = parts.search.value.normalize("NFKC").trim().toLowerCase();
  return signals.filter((signal) => (picking || isChosen(signal))
    && [signal.name, signal.desc, signal.address].some((text) => text.normalize("NFKC").toLowerCase().includes(wanted)));
}

function makeRow(signal) {
  const name = el("span", { className: "name", title: signal.desc }, signal.name);
  const address = el("td", { "data-cell": "address" }, el("code", {}, signal.address));
  const row = el("tr", { "data-row": "", "data-address": signal.address });
  if (signal.added) {
    const remove = el("button", { type: "button", className: "remove", "aria-label": `${signal.address} を外す` }, "×");
    remove.addEventListener("click", () => change((now) => {
      now.added = now.added.filter((each) => each !== signal.address);
    }));
    address.append(remove);
    row.append(el("td", { "data-cell": "name" }, name));
  } else {
    const box = el("input", { type: "checkbox", "aria-label": `${signal.name} を表示` });
    box.addEventListener("change", () => change((now) => {
      now.hidden = now.hidden.filter((each) => each !== signal.address);
      if (!box.checked) now.hidden.push(signal.address);
    }));
    row.append(el("td", { "data-cell": "name" }, el("label", {}, box, name)));
  }
  row.append(address, el("td", { "data-cell": "value" }));
  return row;
}

function drawRow(row, signal, { recording, hello, image, unknown, stale, inputsOk }) {
  const box = row.querySelector("input");
  if (box) {
    box.hidden = !picking;
    box.checked = !chosen.hidden.includes(signal.address);
  }
  const cell = row.lastElementChild;
  // Without the hello of this very PLC nobody knows what is at the address.
  const bytes = hello && (signal.area === "I" ? image?.i : image?.q);
  const text = hello && outside(signal, hello) ? "範囲外" : formatValue(readValue(bytes, signal), unknown);
  drawValue(cell, text, stale);
  setAttribute(cell, "data-untrusted", signal.area === "I" && !inputsOk);
  // A record does not get old.
  setAttribute(cell, "data-recorded", recording !== null);
}

function clearCell(cell) {
  drawValue(cell, "", false);
  for (const mark of ["data-untrusted", "data-recorded"]) setAttribute(cell, mark, false);
}

function outside({ area, byte }, hello) {
  return byte >= (area === "I" ? hello.input_bytes : hello.output_bytes);
}

/** Adds what was typed. Returns why it cannot be added, or null. */
function add(text) {
  const parsed = parseAddress(text);
  if (!parsed) return "番地が読めません。%IX1.3 か %QB0 の形で書いてください";
  const source = sourceOf(latest);
  const { hello } = source;
  if (!hello) return "PLCにつながってから足してください。番地の範囲がまだわかりません";
  const address = formatAddress(parsed);
  if (outside(parsed, hello)) {
    const count = parsed.area === "I" ? hello.input_bytes : hello.output_bytes;
    const range = count ? `0 から ${count - 1} バイトです` : "ありません";
    return `${address} は範囲の外です。${parsed.area === "I" ? "入力" : "出力"}は ${range}`;
  }
  const same = signalsOf(latest, source).find((signal) => signal.address === address);
  if (same && !chosen.hidden.includes(address)) return `${address} はもう出ています`;
  change((now) => {
    if (same) now.hidden = now.hidden.filter((each) => each !== address);
    else now.added.push(address);
  });
  return null;
}

/** Changes what is stored, not what was read long ago: another page may have changed it since. */
function change(edit) {
  chosen = readChosen();
  edit(chosen);
  try {
    localStorage.setItem(storageKey(), JSON.stringify(chosen));
  } catch {
    // Storage is off or full: the choice lasts as long as the page.
  }
  latest.changed();
}

function readChosen() {
  let stored;
  try {
    stored = JSON.parse(localStorage.getItem(storageKey()));
  } catch {
    return chosen;
  }
  const addresses = (list) => (Array.isArray(list) ? list : [])
    .filter((text) => typeof text === "string" && parseAddress(text));
  return { hidden: addresses(stored?.hidden), added: [...new Set(addresses(stored?.added))] };
}

function storageKey() {
  return `softplc-tool:${chosenOf}:watch`;
}
