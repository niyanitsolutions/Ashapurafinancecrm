import { todayISTDateString } from "./dateFormat";

export function isBirthDate(key: string, label = "") {
  return [key, label].some(name => /^(dob|dateofbirth)$/i.test(name.replace(/[ _-]/g, "")));
}

export function displayBirthDate(value: string) {
  return value.replace(/^(\d{4})-(\d{2})-(\d{2})$/, "$3-$2-$1");
}

export function birthDateError(iso: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso) || iso.startsWith("0000")) return "Enter a date in DD-MM-YYYY format.";
  const date = new Date(iso + "T00:00:00Z");
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== iso) return "Enter a valid calendar date.";
  return iso > todayISTDateString() ? "Date of Birth cannot be in the future." : null;
}
