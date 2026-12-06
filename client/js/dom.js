// Safe DOM builder. Text is always inserted with text nodes, never innerHTML,
// so data coming from the API or the user can't inject markup or scripts (XSS).
// Attributes are allowlisted: event handlers and URLs can't be set from data.

const SAFE_ATTRS = new Set([
  "id", "type", "for", "name", "role", "placeholder", "inputmode", "autocomplete",
  "maxlength", "minlength", "dir", "lang", "disabled", "title", "tabindex",
  "enterkeyhint", "spellcheck", "autocapitalize", "alt", "src", "pattern", "required",
  "width", "height",
]);

// `src` is only ever given constant paths from our own code; enforce same-origin anyway.
function safeSrc(value) {
  const url = new URL(String(value), window.location.href);
  if (url.origin !== window.location.origin) throw new Error("cross-origin src blocked");
  return url.pathname;
}

export function h(tag, props, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "on") for (const [ev, fn] of Object.entries(value)) el.addEventListener(ev, fn);
    else if (key === "value") el.value = String(value);
    else if (key === "src") el.setAttribute("src", safeSrc(value));
    else if (SAFE_ATTRS.has(key) || key.startsWith("aria-")) el.setAttribute(key, value === true ? "" : String(value));
    else throw new Error(`attribute not allowed: ${key}`);
  }
  appendChildren(el, children);
  return el;
}

function appendChildren(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

export function setText(el, text) {
  el.textContent = text === null || text === undefined ? "" : String(text);
}

export function replaceChildren(el, ...children) {
  el.replaceChildren();
  appendChildren(el, children);
}
