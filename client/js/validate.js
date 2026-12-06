// Client-side sanitization and validation. Mirrors server/validators.py.
// These checks give instant feedback; the server re-checks everything and
// is the one that decides. Keep the limits below in sync with the server.

export const LIMITS = Object.freeze({
  NAME_MAX: 60,
  SEARCH_MAX: 40,
  AMOUNT_MAX_CENTS: 10_000_000, // 100 000 DH
  PRICE_MAX_CENTS: 1_000_000, // 10 000 DH
  QTY_MAX: 10_000,
});

const INVISIBLE = /[\p{Cc}\p{Cf}\p{Co}\p{Cs}\p{Cn}]/gu;
const ALLOWED = /^[\p{L}\p{M}\p{Nd} .\-'()/]*$/u;
const DISALLOWED_CHAR = /[^\p{L}\p{M}\p{Nd} .\-'()/]/gu;
const HAS_LETTER = /\p{L}/u;

/** Normalize, turn whitespace into single spaces, drop control/invisible/bidi chars, trim. */
export function sanitizeText(value) {
  return String(value ?? "")
    .normalize("NFKC")
    .replace(/﻿/gu, "") // JS counts BOM as whitespace; the server drops it as invisible
    .replace(/\s+/gu, " ")
    .replace(INVISIBLE, "")
    .trim();
}

/** Returns { ok: true, value } or { ok: false, error }. */
export function validateName(raw) {
  const value = sanitizeText(raw);
  if (!value) return { ok: false, error: "الاسم مطلوب" };
  if (value.length > LIMITS.NAME_MAX) return { ok: false, error: "النص طويل جدا" };
  if (!ALLOWED.test(value)) return { ok: false, error: "الاسم يحتوي على رموز غير مسموحة" };
  if (!HAS_LETTER.test(value)) return { ok: false, error: "الاسم يجب أن يحتوي على حروف" };
  return { ok: true, value };
}

/** Search text: unsafe characters are removed (not rejected) so typing never errors. */
export function sanitizeSearch(raw) {
  return sanitizeText(raw).replace(DISALLOWED_CHAR, "").slice(0, LIMITS.SEARCH_MAX).trim();
}

function validateInt(value, lo, hi, message) {
  if (!Number.isSafeInteger(value)) return { ok: false, error: "يجب إدخال رقم صحيح" };
  if (value < lo || value > hi) return { ok: false, error: message };
  return { ok: true, value };
}

export const validateAmountCents = (v) =>
  validateInt(v, 1, LIMITS.AMOUNT_MAX_CENTS, "المبلغ يجب أن يكون بين 0,01 و 100000 درهم");

export const validatePriceCents = (v) =>
  validateInt(v, 1, LIMITS.PRICE_MAX_CENTS, "السعر يجب أن يكون بين 0,01 و 10000 درهم");

export const validateQty = (v, allowZero = false) =>
  validateInt(v, allowZero ? 0 : 1, LIMITS.QTY_MAX, `الكمية يجب أن تكون بين ${allowZero ? 0 : 1} و ${LIMITS.QTY_MAX}`);

/** Route parameters (from the URL hash) must be positive integer ids. */
export function parseId(raw) {
  return /^[1-9]\d{0,8}$/.test(raw) ? Number(raw) : null;
}
