// SPDX-License-Identifier: Apache-2.0
// The values of the signals someone wants to see. What is chosen stays in this browser.

import { drawList, drawValue, el, setAttribute, setNote, setText } from "../dom.js";
import { formatAddress, formatValue, parseAddress, readValue, trust } from "../model.js";

let parts;
let latest;  // the store, for what is typed or clicked between two drawings
let picking = false;
let chosen = { hidden: [], added: [] };
let chosenOf = null;  // the id of the equipment it was read for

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
  parts = { search, pick, address, problem, reason, rows };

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
  setNote(parts.reason, reasonForAddresses(store));
  const inputs = trust(store.state, store.hello);
  drawList(parts.rows, visible(signalsOf(store)), (signal) => signal.key, makeRow,
    (row, signal) => drawRow(row, signal, store, inputs));
}

/** The named signals, or without names every byte in use, and then the addresses that were added. */
function signalsOf({ machine }) {
  if (!machine) return [];
  const named = machine.signals.map((signal, at) => ({ ...signal, address: formatAddress(signal), at }));
  const listed = named.length ? named : everyByte(machine.hello);
  const added = chosen.added.map((address) => ({ ...parseAddress(address), address, name: "番地指定", desc: "", added: true }));
  // Two names can share an address, and a program can get its names while the page is open.
  return [...listed, ...added].map((signal) => ({ ...signal,
    key: `${signal.address}/${signal.name}/${signal.added ? "added" : signal.at}` }));
}

function everyByte(hello) {
  if (!hello) return [];
  const bytes = (area, count) => Array.from({ length: count }, (_, byte) => ({
    area, byte, bit: null, address: formatAddress({ area, byte, bit: null }),
    name: `${area === "I" ? "入力" : "出力"} ${byte}バイト目`, desc: "", at: byte,
  }));
  return [...bytes("I", hello.input_bytes), ...bytes("Q", hello.output_bytes)];
}

function reasonForAddresses({ machine }) {
  if (!machine || machine.signals.length) return null;
  return machine.signals_problem ?? "信号名がないので、番地で出しています";
}

function visible(signals) {
  const wanted = parts.search.value.normalize("NFKC").trim().toLowerCase();
  return signals.filter((signal) => (picking || signal.added || !chosen.hidden.includes(signal.address))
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

function drawRow(row, signal, store, inputs) {
  const box = row.querySelector("input");
  if (box) {
    box.hidden = !picking;
    box.checked = !chosen.hidden.includes(signal.address);
  }
  const cell = row.lastElementChild;
  // Without the hello of this very PLC nobody knows what is at the address.
  const bytes = store.hello && (signal.area === "I" ? store.image?.i : store.image?.q);
  const text = store.hello && outside(signal, store.hello) ? "範囲外" : formatValue(readValue(bytes, signal));
  drawValue(cell, text, store.stale);
  setAttribute(cell, "data-untrusted", signal.area === "I" && Boolean(store.state) && !inputs.ok);
}

function outside({ area, byte }, hello) {
  return byte >= (area === "I" ? hello.input_bytes : hello.output_bytes);
}

/** Adds what was typed. Returns why it cannot be added, or null. */
function add(text) {
  const parsed = parseAddress(text);
  if (!parsed) return "番地が読めません。%IX1.3 か %QB0 の形で書いてください";
  const { hello } = latest;
  if (!hello) return "PLCにつながってから足してください。番地の範囲がまだわかりません";
  const address = formatAddress(parsed);
  if (outside(parsed, hello)) {
    const count = parsed.area === "I" ? hello.input_bytes : hello.output_bytes;
    const range = count ? `0 から ${count - 1} バイトです` : "ありません";
    return `${address} は範囲の外です。${parsed.area === "I" ? "入力" : "出力"}は ${range}`;
  }
  const same = signalsOf(latest).find((signal) => signal.address === address);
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
