// Thin fetch wrapper for the same-origin JSON API.

export class ApiError extends Error {
  constructor(status, message, field) {
    super(message);
    this.status = status;
    this.field = field;
  }
}

async function request(method, path, body) {
  const init = {
    method,
    credentials: "same-origin",
    headers: { Accept: "application/json" },
    cache: "no-store",
  };
  if (body !== undefined) {
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError(0, "تعذّر الاتصال بالخادم");
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = data && data.error;
    throw new ApiError(res.status, (err && err.message) || "حدث خطأ", err && err.field);
  }
  return data;
}

/** Build a path with a query string; values are URL-encoded by URLSearchParams. */
function withQuery(path, params) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) qs.set(k, v);
  const s = qs.toString();
  return s ? `${path}?${s}` : path;
}

const id = (n) => {
  if (!Number.isSafeInteger(n) || n < 1) throw new ApiError(400, "معرّف غير صالح");
  return String(n);
};

export const api = {
  dashboard: () => request("GET", "/api/dashboard"),

  customers: (q) => request("GET", withQuery("/api/customers", { q })),
  customer: (cid) => request("GET", `/api/customers/${id(cid)}`),
  createCustomer: (name) => request("POST", "/api/customers", { name }),
  addDebt: (cid, amount_cents) => request("POST", `/api/customers/${id(cid)}/debts`, { amount_cents }),
  addPayment: (cid, amount_cents) => request("POST", `/api/customers/${id(cid)}/payments`, { amount_cents }),

  products: (q) => request("GET", withQuery("/api/products", { q })),
  product: (pid) => request("GET", `/api/products/${id(pid)}`),
  setPrice: (pid, sale_price_cents) => request("PATCH", `/api/products/${id(pid)}/price`, { sale_price_cents }),

  purchaseList: () => request("GET", "/api/purchase-list"),
  createOrder: (items) => request("POST", "/api/orders", { items }),
  pendingOrder: () => request("GET", "/api/orders/pending"),
  receiveOrder: (oid, items) => request("POST", `/api/orders/${id(oid)}/receive`, { items }),
};
