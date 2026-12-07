import { z } from "zod";
import { todayISTDateString } from "@/shared/dateFormat";

// Calendar arithmetic only: DOB is a date, never an instant in a timezone.
export function normalizeEmployeeDob(value: string): string | null {
  const text = value.trim();
  const iso = /^(\d{4})-(\d{2})-(\d{2})(?:T00:00:00(?:\.0+)?(?:Z|\+00:00)?)?$/.exec(text);
  const indian = /^(\d{2})([/-])(\d{2})\2(\d{4})$/.exec(text);
  if (!iso && !indian) return null;
  const [year, month, day] = iso
    ? [Number(iso[1]), Number(iso[2]), Number(iso[3])]
    : [Number(indian![4]), Number(indian![3]), Number(indian![1])];
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  if (year < 1 || month < 1 || month > 12 || day < 1 || day > days[month - 1]) return null;
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

export function displayEmployeeDob(value: string): string {
  const iso = normalizeEmployeeDob(value);
  return iso ? `${iso.slice(8)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : value;
}

export const employeeDobSchema = z.string().optional().transform((value, ctx) => {
  if (!value?.trim()) return undefined;
  const iso = normalizeEmployeeDob(value);
  if (!iso) {
    ctx.addIssue({ code: "custom", message: "Enter a valid date of birth in DD/MM/YYYY or DD-MM-YYYY format." });
    return z.NEVER;
  }
  if (iso > todayISTDateString()) {
    ctx.addIssue({ code: "custom", message: "Date of birth cannot be in the future." });
    return z.NEVER;
  }
  return iso;
});
