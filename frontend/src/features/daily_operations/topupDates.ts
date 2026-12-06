export function eligibilityPreview(start: string | undefined, period: string | undefined): string {
  if (!start || !period || !["3", "4", "6", "12"].includes(period)) return "—";
  const [year, month, day] = start.split("-").map(Number);
  const target = new Date(Date.UTC(year, month - 1 + Number(period), 1));
  const last = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
  target.setUTCDate(Math.min(day, last));
  return target.toISOString().slice(0, 10);
}
