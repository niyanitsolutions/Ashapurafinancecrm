export const reeligiblePeriods = [
  { value: "3", label: "3 Months" }, { value: "6", label: "6 Months" },
  { value: "9", label: "9 Months" }, { value: "12", label: "12 Months" },
  { value: "custom", label: "Custom" }, { value: "no", label: "No" },
];
export function reeligibleDate(period: string, today = new Date()): string {
  const days = ({ "3": 90, "6": 180, "9": 270, "12": 365 } as Record<string, number>)[period];
  if (!days) return "";
  // Local noon avoids UTC date slicing and DST-midnight gaps.
  const date = new Date(today.getFullYear(), today.getMonth(), today.getDate(), 12);
  date.setDate(date.getDate() + days);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}
