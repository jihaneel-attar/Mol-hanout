// Display formatting (Moroccan dirham, comma decimals as in the wireframes).

/** 12000 -> "120", 750 -> "7,50"; fixed=true always shows two decimals ("8,00"). */
export function formatCents(cents, fixed = false) {
  const sign = cents < 0 ? "-" : "";
  const abs = Math.abs(cents);
  const whole = Math.trunc(abs / 100);
  const frac = abs % 100;
  return fixed || frac ? `${sign}${whole},${String(frac).padStart(2, "0")}` : `${sign}${whole}`;
}

export const dh = (cents, fixed = false) => `${formatCents(cents, fixed)} درهم`;

/** "2026-12-03 10:21:00" -> "03/12" */
export function shortDate(value) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value));
  return m ? `${m[3]}/${m[2]}` : "";
}
