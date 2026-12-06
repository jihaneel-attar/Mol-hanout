// A01 · Accueil
import { api } from "../api.js";
import { button, screen } from "../components.js";
import { h } from "../dom.js";
import { dh } from "../format.js";
import { navigate } from "../router.js";

function lowStockText(n) {
  if (n === 1) return "منتج واحد قارب على النفاد";
  if (n === 2) return "منتجان قاربا على النفاد";
  if (n <= 10) return `${n} منتجات قاربت على النفاد`;
  return `${n} منتجًا قاربت على النفاد`;
}

export async function home() {
  const d = await api.dashboard();
  return screen({
    title: d.shop_name,
    contentClass: "home",
    content: [
      h(
        "section",
        { class: "card profit-card" },
        h("p", { class: "label" }, "ربح اليوم"),
        h("p", { class: "value" }, dh(d.today_profit_cents)),
      ),
      d.low_stock_count > 0
        ? h(
            "button",
            { class: "alert-link", type: "button", on: { click: () => navigate("/goods/purchase-list") } },
            h("span", null, lowStockText(d.low_stock_count)),
            h("span", { class: "arrow", "aria-hidden": "true" }, "←"),
          )
        : null,
    ],
    actionsClass: "home",
    actions: [
      button("الديون", { size: "xl", onClick: () => navigate("/debts") }),
      button("البضاعة", { size: "xl", onClick: () => navigate("/goods") }),
    ],
  });
}
