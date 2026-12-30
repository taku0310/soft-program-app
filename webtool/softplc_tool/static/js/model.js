// SPDX-License-Identifier: Apache-2.0
// Reads what the server sends. Nothing here touches the page.

// How long the communication process may fail to answer before its inputs count as old.
const NO_ANSWER_US = 100_000;
const ONLINE = 1;
const HEALTH = ["未接続", "接続中", "切断"];

export const UNKNOWN = "不明";
export const NO_STEP = "工程なし";

/** "%IX1.3" or "%QB0" as {area, byte, bit}, with bit null for a byte. null if it is neither. */
export function parseAddress(text) {
  // Also what a Japanese keyboard types in full width.
  const found = /^%([IQ])(?:X(\d{1,5})\.([0-7])|B(\d{1,5}))$/.exec(text.normalize("NFKC").trim().toUpperCase());
  if (!found) return null;
  const [, area, byteOfBit, bit, byte] = found;
  return bit === undefined ? { area, byte: Number(byte), bit: null }
    : { area, byte: Number(byteOfBit), bit: Number(bit) };
}

export function formatAddress({ area, byte, bit }) {
  return bit === null ? `%${area}B${byte}` : `%${area}X${byte}.${bit}`;
}

/** The bytes of a state or stop line's "i" or "q". */
export function bytesOf(hex) {
  return Array.from({ length: hex.length / 2 }, (_, at) => parseInt(hex.slice(at * 2, at * 2 + 2), 16));
}

/** true or false for a bit, a number for a byte, null if it is not known. */
export function readValue(bytes, address) {
  const byte = bytes?.[address.byte] ?? null;
  if (byte === null || address.bit === null) return byte;
  return ((byte >> address.bit) & 1) === 1;
}

export function formatValue(value) {
  if (value === null) return UNKNOWN;
  if (typeof value === "boolean") return value ? "ON" : "OFF";
  return `0x${value.toString(16).toUpperCase().padStart(2, "0")}（${value}）`;
}

function noAnswer(state, hello) {
  return state.io_fault_run * hello.cycle_us >= NO_ANSWER_US;
}

/** Whether the inputs are those of now: {ok, reason, answering, online, total}.
 *
 * With failsafe = hold the health bytes stay as they were when the communication process stops, so they are
 * not enough: "online" says nothing while "answering" is false.
 */
export function trust(state, hello) {
  if (!state || !hello) return { ok: false, reason: null, answering: null, online: null, total: null };
  const total = hello.devices.length;
  const online = bytesOf(state.i).slice(0, total).filter((health) => health === ONLINE).length;
  if (noAnswer(state, hello)) {
    return { ok: false, reason: "通信プロセスが応答していません", answering: false, online, total };
  }
  const ok = online === total;
  return { ok, reason: ok ? null : "接続していない機器があります", answering: true, online, total };
}

/** The devices in the order of their table: [{address, health}], with the health as text. */
export function devicesOf(state, hello) {
  const bytes = bytesOf(state.i);
  return hello.devices.map((line, at) => ({
    address: line.split(" ")[0],  // the line has all columns of the table
    health: noAnswer(state, hello) ? UNKNOWN : HEALTH[bytes[at]] ?? UNKNOWN,
  }));
}

/** The conditions of a stop line, each with its value of now from a state line (null: not reported any more).
 *
 * The same condition can be in several groups. conds are the definitions of the hello the stop belongs to.
 */
export function matchConditions(stop, state, conds) {
  const now = new Map((state?.diag.conds ?? []).map((each) => [`${each.id}/${each.group}`, each]));
  return stop.diag.conds.map((each) => ({
    id: each.id, group: each.group, kind: each.kind, name: nameOf(conds, each.id),
    required: conds.find((def) => def.id === each.id)?.required || UNKNOWN,
    atStop: { value: each.value, ok: each.ok },
    now: pick(now.get(`${each.id}/${each.group}`)),
  }));
}

function pick(cond) {
  return cond ? { value: cond.value, ok: cond.ok } : null;
}

/** The name the program gave to a number, or the number where it gave none. */
export function nameOf(defs, id, field = "name") {
  return defs.find((def) => def.id === id)?.[field] || `番号${id}`;
}

export function stepName(hello, step) {
  return step === 0 ? NO_STEP : nameOf(hello.steps, step);
}

export function limitOf(hello, step) {
  return hello.steps.find((def) => def.id === step)?.limit_us ?? 0;
}

/** Seconds with at least one decimal, and as many as it takes to show `like` in full. */
export function formatSeconds(us, like = 0) {
  const digits = [1, 2].find((count) => like % 10 ** (6 - count) === 0) ?? 3;
  // Cut, not rounded: a time that is still under the limit must not look like it.
  return `${(Math.floor(us / 10 ** (6 - digits)) / 10 ** digits).toFixed(digits)}秒`;
}

/** The time of day in the browser's zone, with the date if it is not today's. */
export function formatTime(ms) {
  const time = new Date(ms);
  const two = (number) => String(number).padStart(2, "0");
  const clock = `${two(time.getHours())}:${two(time.getMinutes())}:${two(time.getSeconds())}` +
    `.${String(time.getMilliseconds()).padStart(3, "0")}`;
  const today = time.toDateString() === new Date().toDateString();
  return today ? clock : `${time.getMonth() + 1}/${time.getDate()} ${clock}`;
}

export function formatAge(ms) {
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}秒前`;
  return ms < 3_600_000 ? `${Math.floor(ms / 60_000)}分前` : `${Math.floor(ms / 3_600_000)}時間前`;
}
