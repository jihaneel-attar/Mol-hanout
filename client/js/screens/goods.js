// B01-B09 · Marchandise (البضاعة)
import { api } from "../api.js";
import { amountEntry, button, confirmation, screen } from "../components.js";
import { h, setText } from "../dom.js";
import { dh } from "../format.js";
import { navigate } from "../router.js";
import { LIMITS, validatePriceCents, validateQty } from "../validate.js";
import { searchableList } from "./debts.js";

const lowBadge = () => h("span", { class: "badge" }, "قليل");

export async function productsList(_params, ctx) {
  const search = searchableList({
    placeholder: "ابحث عن منتج",
    emptyText: "لا توجد منتجات",
    signal: ctx.signal,
    load: (q) => api.products(q),
    renderItem: (p) =>
      h(
        "button",
        { class: "row", type: "button", on: { click: () => navigate(`/goods/${p.id}`) } },
        h(
          "span",
          { class: "row-main" },
          h("span", { class: "row-title" }, p.name),
          h("span", { class: "row-sub" }, `المخزون: ${p.stock}`),
        ),
        h("span", { class: "row-side" }, h("span", { class: "price" }, dh(p.sale_price_cents)), p.is_low ? lowBadge() : null),
      ),
  });
  const [toBuy] = await Promise.all([api.purchaseList(), search.ready]);
  return screen({
    title: "البضاعة",
    back: "/",
    content: search.nodes,
    actions: [
      button(`قائمة الشراء (${toBuy.length})`, { onClick: () => navigate("/goods/purchase-list") }),
      button("استلام بضاعة", { variant: "secondary", size: "md", onClick: () => navigate("/goods/receive") }),
    ],
  });
}

export async function productDetail({ id }) {
  const p = await api.product(id);
  return screen({
    title: p.name,
    back: "/goods",
    contentClass: "detail",
    content: [
      h(
        "ul",
        { class: "list" },
        h(
          "li",
          { class: "row tall" },
          h("span", { class: "row-label" }, "سعر البيع"),
          h("span", { class: "row-value" }, dh(p.sale_price_cents)),
        ),
        h(
          "li",
          { class: "row tall" },
          h("span", { class: "row-label" }, "المخزون"),
          h("span", { class: "row-value" }, String(p.stock), p.is_low ? lowBadge() : null),
        ),
      ),
    ],
    actions: [button("تغيير السعر", { onClick: () => navigate(`/goods/${id}/price`) })],
  });
}

export async function editPrice({ id }, ctx) {
  const p = await api.product(id);
  const shortName = p.name.split(" ")[0];
  const entry = amountEntry({
    label: "السعر الجديد",
    mode: "price",
    initialCents: p.sale_price_cents,
    signal: ctx.signal,
    validate: validatePriceCents,
    hint: (cents, touched) => {
      if (!touched || cents <= 0) return { text: `سعر الشراء: ${dh(p.purchase_price_cents, true)}` };
      const margin = cents - p.purchase_price_cents;
      return margin >= 0
        ? { text: `الربح: ${dh(margin, true)} في كل علبة` }
        : { text: `خسارة: ${dh(-margin, true)} في كل علبة`, error: true };
    },
    onConfirm: async (cents) => {
      const res = await api.setPrice(id, cents);
      ctx.show(
        confirmation({
          title: "تم تغيير السعر",
          message: `السعر الجديد: ${dh(res.sale_price_cents, true)}`,
          onOk: () => navigate(`/goods/${id}`),
        }),
      );
    },
  });
  return screen({ title: `تغيير السعر · ${shortName}`, back: `/goods/${id}`, ...entry });
}

const isWhatsAppUrl = (url) => typeof url === "string" && url.startsWith("https://wa.me/");

export async function purchaseList(_params, ctx) {
  const items = await api.purchaseList();
  const error = h("p", { class: "error", role: "alert" });
  let busy = false;

  async function send() {
    if (busy || !items.length) return;
    busy = sendBtn.disabled = true;
    // Open the tab during the click (async opens get popup-blocked), fill it in after the API answers.
    const tab = window.open("about:blank", "_blank");
    try {
      const res = await api.createOrder(items.map((i) => ({ product_id: i.product_id, qty: i.suggested_qty })));
      if (!isWhatsAppUrl(res.whatsapp_url)) throw new Error("رابط واتساب غير صالح");
      let fallback = [];
      if (tab) {
        tab.opener = null;
        tab.location.href = res.whatsapp_url;
      } else {
        fallback = [
          button("فتح واتساب", {
            variant: "secondary",
            onClick: () => window.open(res.whatsapp_url, "_blank", "noopener,noreferrer"),
          }),
        ];
      }
      ctx.show(
        confirmation({
          title: "تم إرسال الطلب",
          message: "أرسلنا القائمة إلى المورّد عبر واتساب",
          onOk: () => navigate("/goods"),
          extraActions: fallback,
        }),
      );
    } catch (err) {
      tab?.close();
      setText(error, err.message);
    } finally {
      busy = sendBtn.disabled = false;
    }
  }

  const sendBtn = button("إرسال الطلب عبر واتساب", { onClick: send, disabled: !items.length, extra: "btn-text-sm" });
  const rows = items.map((i) =>
    h(
      "li",
      { class: "row" },
      h("span", { class: "row-main" }, h("span", { class: "row-title" }, i.name), h("span", { class: "row-sub" }, `المتبقي: ${i.stock}`)),
      h("span", { class: "order-qty" }, h("span", { class: "label" }, "اطلب"), h("span", { class: "value" }, String(i.suggested_qty))),
    ),
  );
  return screen({
    title: "قائمة الشراء",
    back: "/goods",
    content: [
      h("p", { class: "subtitle" }, "منتجات قاربت على النفاد"),
      h("ul", { class: "list" }, rows.length ? rows : h("li", { class: "empty" }, "لا توجد منتجات ناقصة")),
      error,
    ],
    actions: [sendBtn],
  });
}

export async function receive(_params, ctx) {
  const { order } = await api.pendingOrder();
  if (!order) {
    return screen({
      title: "استلام بضاعة",
      back: "/goods",
      content: [h("p", { class: "empty" }, "لا توجد طلبية في انتظار الاستلام")],
      actions: [button("رجوع", { variant: "secondary", onClick: () => navigate("/goods") })],
    });
  }

  const qty = new Map(order.items.map((i) => [i.product_id, i.qty_ordered]));
  const error = h("p", { class: "error", role: "alert" });
  let busy = false;

  const stepper = (item) => {
    const out = h("output", { "aria-live": "polite" }, String(qty.get(item.product_id)));
    const change = (delta) => {
      const next = Math.min(LIMITS.QTY_MAX, Math.max(0, qty.get(item.product_id) + delta));
      qty.set(item.product_id, next);
      setText(out, String(next));
    };
    return h(
      "span",
      { class: "stepper" },
      h("button", { type: "button", "aria-label": `إنقاص ${item.name}`, on: { click: () => change(-1) } }, "−"),
      out,
      h("button", { type: "button", "aria-label": `زيادة ${item.name}`, on: { click: () => change(1) } }, "+"),
    );
  };

  async function confirmReceipt() {
    if (busy) return;
    const items = [...qty].map(([product_id, q]) => ({ product_id, qty: q }));
    const bad = items.map((i) => validateQty(i.qty, true)).find((c) => !c.ok);
    if (bad) return setText(error, bad.error);
    busy = confirmBtn.disabled = true;
    try {
      const res = await api.receiveOrder(order.id, items);
      ctx.show(
        confirmation({
          title: "تمت إضافة البضاعة",
          message: `أُضيفت ${res.added_units} علبة إلى المخزون`,
          onOk: () => navigate("/goods"),
        }),
      );
    } catch (err) {
      setText(error, err.message);
    } finally {
      busy = confirmBtn.disabled = false;
    }
  }

  const confirmBtn = button("تأكيد الاستلام", { onClick: confirmReceipt });
  return screen({
    title: "استلام بضاعة",
    back: "/goods",
    content: [
      h("p", { class: "subtitle" }, "تحقّق من الكميات ثم اضغط تأكيد"),
      h(
        "ul",
        { class: "list" },
        order.items.map((item) =>
          h(
            "li",
            { class: "row" },
            h("span", { class: "row-main" }, h("span", { class: "row-title" }, item.name), h("span", { class: "row-sub" }, "الكمية المستلمة")),
            stepper(item),
          ),
        ),
      ),
      error,
    ],
    actions: [confirmBtn],
  });
}
