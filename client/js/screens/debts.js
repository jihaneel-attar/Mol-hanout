// D01-D08 · Dettes (الديون)
import { api } from "../api.js";
import { amountEntry, button, confirmation, screen } from "../components.js";
import { h, replaceChildren, setText } from "../dom.js";
import { dh, shortDate } from "../format.js";
import { navigate } from "../router.js";
import { LIMITS, sanitizeSearch, validateAmountCents, validateName } from "../validate.js";

/** Search box + list that refreshes as the user types (debounced, stale replies ignored). */
export function searchableList({ placeholder, load, renderItem, emptyText, signal }) {
  const list = h("ul", { class: "list", "aria-live": "polite" });
  const status = h("p", { class: "error", role: "alert" });
  let seq = 0;
  let timer;

  async function refresh(raw) {
    const q = sanitizeSearch(raw); // frontend sanitization; server validates again
    const mine = ++seq;
    try {
      const items = await load(q);
      if (mine !== seq || signal.aborted) return;
      setText(status, "");
      replaceChildren(list, items.length ? items.map((it) => h("li", null, renderItem(it))) : h("li", { class: "empty" }, emptyText));
    } catch (err) {
      if (mine === seq) setText(status, err.message);
    }
  }

  const input = h("input", {
    class: "search",
    type: "search",
    placeholder,
    "aria-label": placeholder,
    maxlength: String(LIMITS.SEARCH_MAX),
    autocomplete: "off",
    spellcheck: "false",
    enterkeyhint: "search",
    on: {
      input: (e) => {
        clearTimeout(timer);
        timer = setTimeout(() => refresh(e.target.value), 250);
      },
    },
  });
  signal.addEventListener("abort", () => clearTimeout(timer));
  return { nodes: [input, status, list], ready: refresh("") };
}

export async function debtsList(_params, ctx) {
  const search = searchableList({
    placeholder: "ابحث عن زبون",
    emptyText: "لا يوجد زبائن",
    signal: ctx.signal,
    load: (q) => api.customers(q),
    renderItem: (c) =>
      h(
        "button",
        { class: "row", type: "button", on: { click: () => navigate(`/debts/${c.id}`) } },
        h("span", { class: "row-title" }, c.name),
        h("span", { class: "row-amount" }, dh(c.balance_cents)),
      ),
  });
  await search.ready;
  return screen({
    title: "الديون",
    back: "/",
    content: search.nodes,
    actions: [button("+ زبون جديد", { variant: "secondary", size: "md", onClick: () => navigate("/debts/new") })],
  });
}

export async function newCustomer() {
  const error = h("p", { class: "error", id: "name-error", role: "alert" });
  const input = h("input", {
    class: "text-input",
    id: "customer-name",
    type: "text",
    maxlength: String(LIMITS.NAME_MAX),
    autocomplete: "off",
    spellcheck: "false",
    enterkeyhint: "done",
    "aria-describedby": "name-error",
    on: {
      input: () => {
        // Live validation once the user has seen an error.
        if (error.textContent) showError(validateName(input.value).error || "");
      },
      keydown: (e) => {
        if (e.key === "Enter") save();
      },
    },
  });
  let busy = false;
  const saveBtn = button("حفظ", { onClick: save });

  function showError(msg) {
    setText(error, msg);
    input.setAttribute("aria-invalid", msg ? "true" : "false");
  }

  async function save() {
    if (busy) return;
    const check = validateName(input.value);
    if (!check.ok) {
      showError(check.error);
      input.focus();
      return;
    }
    input.value = check.value; // show the sanitized value that will be stored
    busy = saveBtn.disabled = true;
    try {
      const created = await api.createCustomer(check.value);
      navigate(`/debts/${created.id}`);
    } catch (err) {
      showError(err.message);
    } finally {
      busy = saveBtn.disabled = false;
    }
  }

  return screen({
    title: "زبون جديد",
    back: "/debts",
    content: [h("div", { class: "field" }, h("label", { for: "customer-name" }, "اسم الزبون"), input, error)],
    actions: [saveBtn],
  });
}

export async function customerDetail({ id }) {
  const c = await api.customer(id);
  const last = c.last_payment
    ? `آخر دفعة: ${dh(c.last_payment.amount_cents)} يوم ${shortDate(c.last_payment.date)}`
    : "لا توجد دفعات بعد";
  return screen({
    title: c.name,
    back: "/debts",
    contentClass: "detail",
    content: [
      h(
        "section",
        { class: "card balance-card" },
        h("p", { class: "label" }, "عليه"),
        h("p", { class: "value" }, dh(c.balance_cents)),
        h("p", { class: "meta" }, last),
      ),
    ],
    actions: [
      button("تسجيل دفعة", { onClick: () => navigate(`/debts/${id}/pay`), disabled: c.balance_cents <= 0 }),
      button("إضافة دين", { variant: "secondary", onClick: () => navigate(`/debts/${id}/add`) }),
    ],
  });
}

export async function addDebt({ id }, ctx) {
  const c = await api.customer(id);
  const entry = amountEntry({
    label: "المبلغ",
    mode: "dirham",
    signal: ctx.signal,
    validate: validateAmountCents,
    hint: (cents, touched) =>
      touched && cents > 0
        ? { text: `سيصبح عليه: ${dh(c.balance_cents + cents)}` }
        : { text: `عليه الآن: ${dh(c.balance_cents)}` },
    onConfirm: async (cents) => {
      const res = await api.addDebt(id, cents);
      ctx.show(
        confirmation({
          title: "تم تسجيل الدين",
          message: `عليه الآن: ${dh(res.balance_cents)}`,
          onOk: () => navigate(`/debts/${id}`),
        }),
      );
    },
  });
  return screen({ title: `إضافة دين · ${c.name}`, back: `/debts/${id}`, ...entry });
}

export async function addPayment({ id }, ctx) {
  const c = await api.customer(id);
  const entry = amountEntry({
    label: "المبلغ المدفوع",
    mode: "dirham",
    signal: ctx.signal,
    validate: validateAmountCents,
    hint: (cents, touched) => {
      if (touched && cents > c.balance_cents)
        return { text: `المبلغ أكبر من الدين (${dh(c.balance_cents)})`, error: true, block: true };
      if (touched && cents > 0) return { text: `الباقي بعد الدفعة: ${dh(c.balance_cents - cents)}` };
      return { text: `عليه الآن: ${dh(c.balance_cents)}` };
    },
    onConfirm: async (cents) => {
      const res = await api.addPayment(id, cents);
      ctx.show(
        confirmation({
          title: "تم تسجيل الدفعة",
          message: `الباقي عليه: ${dh(res.balance_cents)}`,
          onOk: () => navigate(`/debts/${id}`),
        }),
      );
    },
  });
  return screen({ title: `تسجيل دفعة · ${c.name}`, back: `/debts/${id}`, ...entry });
}
