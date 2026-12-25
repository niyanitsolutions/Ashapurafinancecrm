import { formatINR } from "./format";
import type { DashboardMetric } from "./analyticsApi";

export function metricValue(item: DashboardMetric) {
  if(item.value==null)return "Unavailable";
  if(item.unit!=="INR")return typeof item.value==="number"?item.value.toLocaleString("en-IN"):item.value;
  if(typeof item.value==="number")return formatINR(item.value);
  const text=String(item.value),negative=text.startsWith("-");
  const [whole,fraction]=text.replace(/^-/u,"").split(".");
  // Preserve exact stored decimal strings; no floating point ledger arithmetic.
  return `${negative?"-":""}₹${BigInt(whole).toLocaleString("en-IN")}${fraction?`.${fraction}`:""}`;
}
