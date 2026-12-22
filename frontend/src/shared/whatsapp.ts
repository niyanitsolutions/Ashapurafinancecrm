import { parsePhoneNumberFromString } from "libphonenumber-js/max";

// Unprefixed CRM mobiles use India's convention. Other countries need an explicit
// + or caller-supplied calling code. Normalization never changes stored values.
export function normalizeWhatsAppPhone(value: unknown, callingCode?: string): string | null {
  if (typeof value !== "string") return null;
  const raw = value.trim();
  if (!raw || !/^\+?[\d\s().-]+$/.test(raw)) return null;
  let brackets = 0;
  for (const char of raw) {
    if (char === "(") brackets++;
    if (char === ")" && --brackets < 0) return null;
  }
  if (brackets !== 0) return null;
  const digits = raw.replace(/[\s().-]/g, "").replace(/^\+/, "");
  if (callingCode && !/^[1-9]\d{0,2}$/.test(callingCode)) return null;
  const candidates = raw.startsWith("+") ? [digits]
    : callingCode ? [callingCode + digits, ...(digits.startsWith(callingCode) ? [digits] : [])]
    : /^[6-9]\d{9}$/.test(digits) ? ["91" + digits]
    : /^91[6-9]\d{9}$/.test(digits) ? [digits] : [];
  for (const candidate of candidates) {
    const parsed = parsePhoneNumberFromString("+" + candidate, { extract: false });
    if (parsed?.isValid() && (!callingCode || parsed.countryCallingCode === callingCode)) return parsed.number.slice(1);
  }
  return null;
}
export function whatsappHref(value: unknown, callingCode?: string): string | null {
  const number = normalizeWhatsAppPhone(value, callingCode);
  return number ? `https://wa.me/${number}` : null;
}
export const WHATSAPP_TARGET = "afs-crm-whatsapp";
let chatWindow: Window | null = null;
const MANAGED_ATTEMPT_KEY = "afs-whatsapp-managed-attempt";
let managedAttempted = false;
// A retained handle helps across routes/cross-origin navigation. COOP and browser
// settings can still sever it; manually opened WhatsApp tabs cannot be controlled.
export function openWhatsApp(url: string): boolean {
  if (!/^https:\/\/wa\.me\/[1-9]\d{7,14}$/.test(url)) return false;
  try {
    if (chatWindow && !chatWindow.closed) {
      chatWindow.location.href = url;
      try { chatWindow.focus(); } catch { /* Focusing is optional; navigation succeeded. */ }
      return true;
    }
  } catch { chatWindow = null; }
  // COOP makes an isolated, still-open tab look closed. Never interpret that as
  // permission to create a replacement. Persist the guard across CRM refreshes.
  try {
    if (managedAttempted || sessionStorage.getItem(MANAGED_ATTEMPT_KEY) === "1") return false;
    sessionStorage.setItem(MANAGED_ATTEMPT_KEY, "1");
    managedAttempted = true;
  } catch { return false; } // Without storage, fail safely to the real HTTPS anchor.
  try {
    // Use only the fixed trusted WhatsApp origin. `noopener`/clearing opener
    // prevents Chromium from reusing this cross-origin target on later clicks.
    const next = window.open(url, WHATSAPP_TARGET);
    if (!next) return false;
    chatWindow = next;
    return true;
  } catch { chatWindow = null; return false; }
}
