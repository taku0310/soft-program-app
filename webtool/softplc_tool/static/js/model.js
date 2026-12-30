// SPDX-License-Identifier: Apache-2.0
// Reads what the server sends. Nothing here touches the page.

// How long the communication process may fail to answer before its inputs count as old.
const NO_ANSWER_US = 100_000;
const ONLINE = 1;
const HEALTH = ["未接続", "接続中", "切断"];

export const UNKNOWN = "不明";
export const NO_RECORD = "記録なし";
// Not in the record yet, but it may still come.
export const READING = "読込中";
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

export function formatValue(value, unknown = UNKNOWN) {
  if (value === null) return unknown;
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

/** How far two scans are apart, with the decimals it takes to tell one scan from the next. */
export function formatDistance(us, cycleUs) {
  // Rounded: the scans never come exactly one cycle apart.
  return `${(us / 1e6).toFixed(cycleUs % 10_000 === 0 ? 2 : 3)}秒`;
}

/** The time of day in the browser's zone, with the date if it is not today's, and the year if it is not this one. */
export function formatTime(ms) {
  const time = new Date(ms);
  const two = (number) => String(number).padStart(2, "0");
  const clock = `${two(time.getHours())}:${two(time.getMinutes())}:${two(time.getSeconds())}` +
    `.${String(time.getMilliseconds()).padStart(3, "0")}`;
  const now = new Date();
  if (time.toDateString() === now.toDateString()) return clock;
  const year = time.getFullYear() === now.getFullYear() ? "" : `${time.getFullYear()}/`;
  return `${year}${time.getMonth() + 1}/${time.getDate()} ${clock}`;
}

// So much, and no jump: less can be slow drift. clock.py has the same limit.
const JUMP_US = 1_000_000;

/** The time of day at a time of the PLC's clock, which stands still while the computer sleeps. null: unknown.
 *
 * clock are the [us, wallUs] of the clip, which are only there if the two moved against each other. {us, wallUs} is
 * one more such pair, which holds everywhere without them.
 */
export function timeOfDay(clock, { us: knownUs, wallUs }, us) {
  if (!clock) return wallUs + us - knownUs;
  const points = [...clock.filter(([at]) => at !== knownUs), [knownUs, wallUs]].sort((a, b) => a[0] - b[0]);
  const count = countUpTo(points.map(([at]) => at), us);
  if (!count) return null;
  const [[from, wall], next] = [points[count - 1], points[count]];
  if (from === us || !next) return wall + us - from;
  const moved = next[1] - next[0] - (wall - from);
  // Nobody knows when between the two lines it jumped.
  if (Math.abs(moved) > JUMP_US) return null;
  return wall + us - from + Math.round(moved * (us - from) / (next[0] - from));
}

export function formatAge(ms) {
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}秒前`;
  return ms < 3_600_000 ? `${Math.floor(ms / 60_000)}分前` : `${Math.floor(ms / 3_600_000)}時間前`;
}

// --- a clip: what /api/clips and /api/recent answer ---

// The numbers of "state" events, by the names of state and stop lines.
export const STATE_NUMBERS = { none: 0, wait_link: 1, running: 2, stopped: 3 };

const indexes = new WeakMap();

/** What is looked up at every step, made once per clip: the clip can hold 100,000 events. */
function indexOf(clip) {
  if (!indexes.has(clip)) {
    const segments = clip.segments.map(indexSegment);
    indexes.set(clip, { segments, points: knownTimes(clip) });
  }
  return indexes.get(clip);
}

function indexSegment(segment) {
  const changes = new Map();  // by kind and offset, each in the order of time
  const scans = [];           // those in which anything changed
  for (const [, scan, us, kind, offset, , , after] of segment.events) {
    const key = `${kind}/${offset}`;
    if (!changes.has(key)) changes.set(key, { kind, offset, scans: [], us: [], values: [] });
    const change = changes.get(key);
    change.scans.push(scan);
    change.us.push(us);
    change.values.push(after);
    if (scans.at(-1) !== scan) scans.push(scan);
  }
  return { from: segment.from_scan, to: segment.to_scan, fromUs: segment.from_us, toUs: segment.to_us,
    base: segment.base, changes, scans };
}

/** The scans with a time, in order. The ends of a segment can be estimates, and the clip does not say so. */
function knownTimes({ segments, stop }) {
  const points = { scans: [], us: [], exact: [] };
  const add = (scan, us, exact) => {
    if (points.scans.at(-1) === scan) {
      if (!exact || points.exact.at(-1)) return;
      points.us[points.us.length - 1] = us;
      points.exact[points.exact.length - 1] = true;
      return;
    }
    points.scans.push(scan);
    points.us.push(us);
    points.exact.push(exact);
  };
  for (const segment of segments) {
    add(segment.from_scan, segment.from_us, false);
    for (const [, scan, us] of segment.events) add(scan, us, true);
    add(segment.to_scan, segment.to_us, false);
  }
  if (stop) {
    const at = countUpTo(points.scans, stop.scan);
    const there = points.scans[at - 1] === stop.scan ? 1 : 0;
    for (const [name, value] of [["scans", stop.scan], ["us", stop.mono_us], ["exact", true]]) {
      points[name].splice(at - there, there, value);
    }
  }
  return points;
}

/** How many of the numbers, which are in order, are not above the limit. */
function countUpTo(numbers, limit) {
  let [low, high] = [0, numbers.length];
  while (low < high) {
    const middle = (low + high) >> 1;
    if (numbers[middle] <= limit) low = middle + 1;
    else high = middle;
  }
  return low;
}

function segmentAt(clip, scan) {
  return indexOf(clip).segments.find((segment) => segment.from <= scan && scan <= segment.to) ?? null;
}

/** The values at a scan: {i, q, step, state}, null for a byte nobody knows. null where nothing is recorded. */
export function imageAt(clip, scan) {
  const segment = segmentAt(clip, scan);
  if (!segment) return null;
  const image = { ...segment.base, i: [...segment.base.i], q: [...segment.base.q] };
  for (const { kind, offset, scans, values } of segment.changes.values()) {
    const count = countUpTo(scans, scan);
    if (!count) continue;
    if (kind === "I") image.i[offset] = values[count - 1];
    else if (kind === "Q") image.q[offset] = values[count - 1];
    else image[kind] = values[count - 1];
  }
  return image;
}

/** The values the stop line gives for its own scan. They are there even where the changes are lost. */
export function imageOfStop(stop) {
  const { step, state } = stop.diag;
  return { i: bytesOf(stop.i), q: bytesOf(stop.q), step, state: STATE_NUMBERS[state] ?? state };
}

/** The PLC's clock at a scan. Only the scans of events and of the stop are exact, others are put between them. */
export function timeOfScan(clip, scan) {
  const { scans, us, exact } = indexOf(clip).points;
  const count = countUpTo(scans, scan);
  if (count && scans[count - 1] === scan) return { us: us[count - 1], exact: exact[count - 1] };
  if (count && count < scans.length) {
    const share = (scan - scans[count - 1]) / (scans[count] - scans[count - 1]);
    return { us: Math.round(us[count - 1] + share * (us[count] - us[count - 1])), exact: false };
  }
  const near = count ? count - 1 : 0;
  return { us: us[near] + (scan - scans[near]) * clip.hello.cycle_us, exact: false };
}

/** Whether there is a record of the scan. */
export function isRecorded(clip, scan) {
  return segmentAt(clip, scan) !== null;
}

/** The next scan (direction 1) or the one before (-1) in which anything changed, or null.
 *
 * A hole in the record is not jumped over: the first scan in it comes before what is behind it.
 */
export function changeFrom(clip, scan, direction, limit) {
  const { segments } = indexOf(clip);
  const ahead = (number) => (number - scan) * direction > 0;
  const inside = segments.find((segment) => segment.from <= scan && scan <= segment.to);
  if (inside) {
    const found = direction > 0 ? inside.scans[countUpTo(inside.scans, scan)]
      : inside.scans[countUpTo(inside.scans, scan - 1) - 1];
    if (found !== undefined) return found;
    const end = direction > 0 ? inside.to : inside.from;
    return end === limit ? null : end + direction;
  }
  const stop = clip.stop && !isRecorded(clip, clip.stop.scan) && ahead(clip.stop.scan) ? clip.stop.scan : null;
  const next = direction > 0 ? segments.find((segment) => ahead(segment.from))
    : segments.findLast((segment) => ahead(segment.to));
  if (!next) return stop;
  // A segment without a change is still a place where the record goes on.
  const there = direction > 0 ? next.scans[0] ?? next.from : next.scans.at(-1) ?? next.to;
  return stop !== null && (there - stop) * direction > 0 ? stop : there;
}

/** How long the step at the scan has been going on: {us, exact, atLeast}, or null if the record does not tell.
 *
 * After a stop it is the time up to the stop. atLeast: the step began before the record did.
 */
export function timeInStep(clip, scan) {
  const { stop } = clip;
  if (stop?.scan === scan) return timeOfStop(stop);
  const segment = segmentAt(clip, scan);
  if (!segment) return null;
  const states = segment.changes.get("state/0") ?? { scans: [], values: [] };
  let count = countUpTo(states.scans, scan);
  let end = scan;
  if ((count ? states.values[count - 1] : segment.base.state) === STATE_NUMBERS.stopped) {
    if (!count) return null;  // which stop that was is not recorded
    end = states.scans[count - 1];
    if (stop?.scan === end) return timeOfStop(stop);
    count = countUpTo(states.scans, end);
  }
  const steps = segment.changes.get("step/0");
  const begun = steps ? countUpTo(steps.scans, end) : 0;
  const since = begun ? steps.scans[begun - 1] : -1;
  // When the program goes on in the same step, only it knows from when the time counts again.
  for (let at = count - 1; at >= 0 && states.scans[at] > since; at--) {
    if (states.values[at] !== STATE_NUMBERS.stopped) return null;
  }
  const { us, exact } = timeOfScan(clip, end);
  if (!begun) return { us: us - segment.fromUs, exact: false, atLeast: true };
  return { us: us - steps.us[begun - 1], exact, atLeast: false };
}

function timeOfStop(stop) {
  return { us: stop.diag.in_step_us, exact: true, atLeast: false };
}

/** The bits or the byte at an address over the whole clip, as in runsOf(). */
export function runsOfAddress(clip, address) {
  const offset = address.byte;
  return runsOf(clip, [[address.area, offset]], (segment) => [segment.base[address.area.toLowerCase()][offset] ?? null],
    ([byte]) => (byte === null || address.bit === null ? byte : ((byte >> address.bit) & 1) === 1));
}

/** The step and the state together over the whole clip. The values are "step/state". */
export function runsOfStep(clip) {
  return runsOf(clip, [["step", 0], ["state", 0]], ({ base }) => [base.step, base.state],
    ([step, state]) => (step === null || state === null ? null : `${step}/${state}`));
}

/** How a value goes on over time: [{from, to, value}] in the PLC's time, null where nothing is recorded. */
function runsOf(clip, keys, baseOf, read) {
  const runs = [];
  const { cycle_us: cycle } = clip.hello;
  const { segments } = indexOf(clip);
  for (const [at, segment] of segments.entries()) {
    if (at) runs.push({ from: runs.at(-1).to, to: segment.fromUs, value: null });
    const parts = baseOf(segment);
    const lists = keys.map(([kind, offset]) => segment.changes.get(`${kind}/${offset}`));
    let run = { from: segment.fromUs, to: 0, value: read(parts) };
    for (const { us, part, value } of inOrder(lists)) {
      parts[part] = value;
      const now = read(parts);
      if (now === run.value) continue;
      // Several changes in one scan count as one.
      if (us > run.from) runs.push({ ...run, to: us });
      run = { from: us, to: 0, value: now };
    }
    // The last scan lasts until the next, which only counts where there is one.
    const next = segments[at + 1];
    runs.push({ ...run, to: segment.toUs + (next ? Math.min(cycle, next.fromUs - segment.toUs) : 0) });
  }
  return runs;
}

/** The changes of one or two addresses, in the order of time. */
function* inOrder([first, second]) {
  let [one, two] = [0, 0];
  const [length, others] = [first?.us.length ?? 0, second?.us.length ?? 0];
  while (one < length || two < others) {
    if (two >= others || (one < length && first.us[one] <= second.us[two])) {
      yield { us: first.us[one], part: 0, value: first.values[one++] };
    } else {
      yield { us: second.us[two], part: 1, value: second.values[two++] };
    }
  }
}

/** The runs as blocks of whole pixels that do not overlap, so at most one per pixel: [{from, to, value, kind}].
 *
 * kind is "none" for no record, "value", or "many" for a pixel with more in it than can be shown. Each block is
 * where it belongs to within one pixel, however many changes come before it.
 */
export function packRuns(runs, { startUs, endUs, width }) {
  if (endUs === startUs) {
    // A record of one scan.
    const value = runs.at(-1)?.value ?? null;
    return [{ from: 0, to: width, value, kind: value === null ? "none" : "value" }];
  }
  const scale = width / (endUs - startUs);
  const blocks = [];
  for (const { from, to, value } of withHoles(runs, startUs, endUs)) {
    const [left, right] = [(from - startUs) * scale, (to - startUs) * scale];
    const start = Math.max(Math.round(left), blocks.at(-1)?.to ?? 0);
    const end = Math.min(Math.round(right), width);
    if (end > start) addBlock(blocks, start, end, value, value === null ? "none" : "value");
    else markPixel(blocks, Math.min(Math.floor(left), width - 1), value === null ? "none" : "many");
  }
  return blocks;
}

function addBlock(blocks, from, to, value, kind) {
  const last = blocks.at(-1);
  if (last && last.to === from && last.kind === kind && kind !== "value") last.to = to;
  else blocks.push({ from, to, value, kind });
}

/** Marks the pixel something too narrow is in: the next free one, or the last that is drawn. */
function markPixel(blocks, pixel, kind) {
  const last = blocks.at(-1);
  if (last && last.to > pixel) {
    // What is not recorded must never be covered.
    if (last.kind === kind || last.kind === "none") return;
    last.to -= 1;
    if (last.to === last.from) blocks.pop();
  }
  addBlock(blocks, pixel, pixel + 1, null, kind);
}

/** The runs, with what is not recorded before the first and after the last. */
function withHoles(runs, startUs, endUs) {
  const first = runs.length ? runs[0].from : endUs;
  const last = runs.length ? runs.at(-1).to : endUs;
  return [
    ...(first > startUs ? [{ from: startUs, to: first, value: null }] : []), ...runs,
    ...(last < endUs ? [{ from: last, to: endUs, value: null }] : []),
  ];
}
