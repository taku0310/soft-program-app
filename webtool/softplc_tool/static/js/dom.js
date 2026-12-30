// SPDX-License-Identifier: Apache-2.0
// Makes and changes elements. Text only ever goes in as text, and what has not changed is not touched:
// the page is drawn several times a second while someone uses it.

/** An element with properties, "data-", "aria-" and other attributes, and children (elements or texts). */
export function el(tag, properties = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(properties)) {
    if (name in element) element[name] = value;
    else element.setAttribute(name, value);
  }
  element.append(...children);
  return element;
}

export function setText(element, text) {
  if (element.textContent !== text) element.textContent = text;
}

export function setClass(element, name) {
  if (element.className !== name) element.className = name;
}

/** Sets an attribute, or removes it for null and false. true is the empty value. */
export function setAttribute(element, name, value) {
  const wanted = value === true ? "" : value;
  if (wanted === null || wanted === false) element.removeAttribute(name);
  else if (element.getAttribute(name) !== String(wanted)) element.setAttribute(name, wanted);
}

/** Shows the text, or hides the element without one. */
export function setNote(element, text) {
  setText(element, text ?? "");
  element.hidden = !text;
}

const made = new WeakMap();

/** One child per item, kept as long as its key is there, so that focus and scroll position stay. */
export function drawList(parent, items, keyOf, make, update) {
  const old = made.get(parent) ?? new Map();
  const children = new Map();
  for (const item of items) {
    const key = keyOf(item);
    children.set(key, old.get(key) ?? make(item));
  }
  for (const [key, child] of old) {
    if (!children.has(key)) child.remove();
  }
  let next = parent.firstElementChild;
  for (const child of children.values()) {
    if (child === next) next = next.nextElementSibling;
    else parent.insertBefore(child, next);
  }
  made.set(parent, children);
  for (const item of items) update(children.get(keyOf(item)), item);
}

/** A list of plain texts. */
export function drawTexts(list, texts) {
  drawList(list, texts.map((text, at) => ({ text, at })), (item) => item.at, () => el("li"),
    (line, item) => setText(line, item.text));
}

/** A cell with a value, in the colours of ON and OFF. */
export function drawValue(cell, text, stale) {
  setText(cell, text);
  setClass(cell, { ON: "on", OFF: "of", 不明: "unknown", 記録なし: "unknown", 読込中: "unknown" }[text] ?? "");
  setAttribute(cell, "data-stale", stale);
}
