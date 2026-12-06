// Hash router. The URL is untrusted input: the path must match a strict
// pattern and :id segments must be positive integers, or we show "not found".
import { parseId } from "./validate.js";

const routes = [];
let root;
let current = { id: 0, controller: null };
let renderErrorScreen;
let renderNotFound;
let renderLoading;

export function route(pattern, handler) {
  routes.push({ parts: pattern.split("/").filter(Boolean), handler });
}

export function navigate(path) {
  if (`#${path}` === window.location.hash) render();
  else window.location.hash = path;
}

/** Replace the current view (e.g. a confirmation) if the user hasn't navigated away. */
function makeShow(id) {
  return (node) => {
    if (id !== current.id) return;
    root.replaceChildren(node);
    focusHeading();
  };
}

function match(path) {
  const parts = path.split("/").filter(Boolean);
  for (const r of routes) {
    if (r.parts.length !== parts.length) continue;
    const params = {};
    const ok = r.parts.every((p, i) => {
      if (p.startsWith(":")) {
        const n = parseId(parts[i]);
        params[p.slice(1)] = n;
        return n !== null;
      }
      return p === parts[i];
    });
    if (ok) return { handler: r.handler, params };
  }
  return null;
}

function focusHeading() {
  const h1 = root.querySelector("h1, h2");
  if (h1) {
    h1.setAttribute("tabindex", "-1");
    h1.focus({ preventScroll: true });
  }
  window.scrollTo(0, 0);
}

async function render() {
  current.controller?.abort();
  const id = current.id + 1;
  const controller = new AbortController();
  current = { id, controller };

  const raw = window.location.hash.replace(/^#/, "") || "/";
  const found = /^\/[a-z0-9/-]{0,64}$/.test(raw) ? match(raw) : null;
  if (!found) {
    root.replaceChildren(renderNotFound());
    focusHeading();
    return;
  }
  root.replaceChildren(renderLoading());
  const ctx = { signal: controller.signal, show: makeShow(id), reload: render };
  try {
    const node = await found.handler(found.params, ctx);
    if (id !== current.id) return;
    root.replaceChildren(node);
    focusHeading();
  } catch (err) {
    if (id !== current.id) return;
    root.replaceChildren(renderErrorScreen(err, render));
    focusHeading();
  }
}

export function start(el, { error, notFound, loading }) {
  root = el;
  renderErrorScreen = error;
  renderNotFound = notFound;
  renderLoading = loading;
  window.addEventListener("hashchange", render);
  render();
}
