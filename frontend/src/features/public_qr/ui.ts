import { apiBlob } from "@/shared/api/client";
export const button = "rounded-lg border border-border bg-card px-3 py-2 text-sm font-medium hover:bg-background disabled:opacity-50";
export const primary = "rounded-lg bg-primary px-3 py-2 text-sm font-semibold text-white disabled:opacity-50";
export const input = "w-full rounded-lg border border-border bg-card px-3 py-2 text-sm";
export function message(error: unknown) { return error instanceof Error ? error.message : "Unable to complete this request."; }
export async function download(path: string, filename: string, print = false) {
  const blob = await apiBlob(path);
  const url = URL.createObjectURL(blob);
  if (print) {
    const tab = window.open(url, "_blank", "noopener,noreferrer");
    if (!tab) { /* Some browsers return null for noopener windows; PDF still opens. */ }
  } else {
    const a = document.createElement("a"); a.href = url; a.download = filename; a.click();
  }
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

