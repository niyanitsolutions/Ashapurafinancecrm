import { todayISTDateString } from "./dateFormat";

export function isDobField(field: { key: string; label: string }): boolean {
  return /(^|_)dob($|_)/i.test(field.key) || /\bdob\b/i.test(field.label) || /date[ _-]*of[ _-]*birth|birth[ _-]*date/i.test(`${field.key} ${field.label}`);
}

/** Canonical API dates and manual input deliberately use separate parsers. */
export function canonicalDob(value: unknown): string | null {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const [year, month, day] = value.split("-").map(Number);
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  return year >= 1 && month >= 1 && month <= 12 && day >= 1 && day <= days[month - 1] ? value : null;
}

export function parseManualDob(value: string): string | null {
  const match = /^(\d{2})([-/])(\d{2})\2(\d{4})$/.exec(value);
  return match ? canonicalDob(`${match[4]}-${match[3]}-${match[1]}`) : null;
}

export function displayDob(value: unknown): string {
  const iso = canonicalDob(value);
  return iso ? `${iso.slice(8, 10)}-${iso.slice(5, 7)}-${iso.slice(0, 4)}` : String(value ?? "");
}

export function dobError(value: unknown, max = todayISTDateString()): string | null {
  if (!canonicalDob(value)) return "Enter a valid Date of Birth in DD-MM-YYYY or DD/MM/YYYY format.";
  return String(value) > max ? "Date of Birth cannot be in the future." : null;
}
