import { h, setText } from "./dom.js";
import { formatCents } from "./format.js";
import { navigate } from "./router.js";

export function button(label, { variant = "primary", size, onClick, disabled, extra } = {}) {
  const cls = ["btn", `btn-${variant}`, size && `btn-${size}`, extra].filter(Boolean).join(" ");
  return h("button", { class: cls, type: "button", disabled, on: { click: onClick } }, label);
}

export function screen({ title, back, content = [], actions = [], contentClass = "", actionsClass = "" }) {
  return h(
    "main",
    { class: "screen" },
    h(
      "header",
      { class: "topbar" },
      back ? h("button", { class: "back", type: "button", "aria-label": "رجوع", on: { click: () => navigate(back) } }, "→") : null,
      h("h1", null, title),
    ),
    h("section", { class: `content ${contentClass}`.trim() }, content),
    actions.length ? h("div", { class: `actions ${actionsClass}`.trim() }, actions) : null,
  );
}

export function confirmation({ title, message, okLabel = "حسناً", onOk, extraActions = [] }) {
  return h(
    "main",
    { class: "screen" },
    h(
      "section",
      { class: "content confirm", role: "status" },
      h("img", { src: "/static/img/icon-success.svg", alt: "", width: "112", height: "112" }),
      h("h2", null, title),
      h("p", null, message),
    ),
    h("div", { class: "actions" }, extraActions, button(okLabel, { onClick: onOk })),
  );
}

export function loadingScreen() {
  return h("main", { class: "screen", "aria-busy": "true" }, h("p", { class: "empty" }, "جارٍ التحميل…"));
}

export function errorScreen(err, retry) {
  return screen({
    title: "حدث خطأ",
    back: "/",
    content: [h("p", { class: "error", role: "alert" }, err && err.message ? err.message : "حدث خطأ")],
    actions: [button("إعادة المحاولة", { onClick: retry })],
  });
}

export function notFoundScreen() {
  return screen({
    title: "الصفحة غير موجودة",
    back: "/",
    actions: [button("الرئيسية", { onClick: () => navigate("/") })],
  });
}

/**
 * Amount entry with the on-screen keypad (D03/D04, D06/D07, B03/B04).
 *
 * mode "dirham": whole dirhams, keys append digits (85 -> 8500 cents).
 * mode "price":  cents entry, "8" + "00" -> 8,00. Starts showing `initialCents`;
 *                the first key press replaces it.
 * hint(cents, touched) -> { text, error?: bool, block?: bool }
 * validate(cents) -> { ok, error }   (client-side check, server re-validates)
 */
export function amountEntry({ label, mode, initialCents = 0, hint, validate, confirmLabel = "تأكيد", onConfirm, signal }) {
  const MAX_DIGITS = 6; // UI cap; the real range check is validate() and the server
  let digits = "";
  let touched = false;
  let busy = false;

  const cents = () => {
    if (!touched) return mode === "price" ? initialCents : 0;
    const n = Number(digits || "0");
    return mode === "price" ? n : n * 100;
  };

  const numberEl = h("span", { class: "number" });
  const box = h("div", { class: "amount-box", role: "status", "aria-live": "polite" }, numberEl, h("span", { class: "unit" }, "درهم"));
  const hintEl = h("p", { class: "hint" });
  const errorEl = h("p", { class: "error", role: "alert" });
  const confirmBtn = button(confirmLabel, { onClick: submit });

  function refresh() {
    const value = cents();
    setText(numberEl, mode === "price" ? formatCents(value, true) : digits || "0");
    const hv = hint(value, touched);
    setText(hintEl, hv.text);
    hintEl.classList.toggle("is-error", Boolean(hv.error));
    const check = touched ? validate(value) : { ok: false };
    const invalid = (touched && value > 0 && !check.ok) || hv.block;
    box.classList.toggle("invalid", Boolean(invalid));
    setText(errorEl, touched && value > 0 && !check.ok ? check.error : "");
    confirmBtn.disabled = busy || !touched || !check.ok || Boolean(hv.block);
  }

  function press(key) {
    if (busy) return;
    if (!touched) {
      touched = true;
      digits = "";
    }
    if (key === "del") digits = digits.slice(0, -1);
    else digits = (digits + key).replace(/^0+/, "").slice(0, MAX_DIGITS);
    refresh();
  }

  async function submit() {
    const value = cents();
    const check = validate(value);
    if (!touched || !check.ok || hint(value, touched).block || busy) return;
    busy = true;
    refresh();
    try {
      await onConfirm(value);
    } catch (err) {
      setText(errorEl, err.message || "حدث خطأ");
    } finally {
      busy = false;
      refresh();
    }
  }

  const key = (label, value, small = false) =>
    h("button", { class: small ? "key small" : "key", type: "button", on: { click: () => press(value) } }, label);
  const keypad = h(
    "div",
    { class: "keypad", role: "group", "aria-label": "لوحة الأرقام" },
    ["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => key(d, d)),
    key("00", "00"),
    key("0", "0"),
    h("button", { class: "key small", type: "button", "aria-label": "حذف", on: { click: () => press("del") } }, "حذف"),
  );

  // Physical keyboard support; listener is removed when the route changes.
  document.addEventListener(
    "keydown",
    (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (/^[0-9]$/.test(e.key)) press(e.key);
      else if (e.key === "Backspace") press("del");
      else if (e.key === "Enter" && document.activeElement?.tagName !== "BUTTON") submit();
      else return;
      e.preventDefault();
    },
    { signal },
  );

  refresh();
  return {
    content: [h("div", { class: "amount-field" }, h("p", { class: "label" }, label), box, hintEl, errorEl)],
    actions: [keypad, confirmBtn],
  };
}
