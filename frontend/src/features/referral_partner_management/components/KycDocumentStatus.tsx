export function KycDocumentStatus({ status }: { status: string }) {
  const color = status === "approved" ? "border-success/30 bg-success/10 text-green-800" : status === "rejected" ? "border-danger/30 bg-danger/10 text-red-800" : status === "reupload_required" ? "border-warning/40 bg-warning/10 text-amber-900" : "border-border bg-background text-text/70";
  return <span className={`inline-block rounded-md border px-2 py-1 text-sm font-semibold ${color}`}>{status === "reupload_required" ? "Reupload Required" : status.charAt(0).toUpperCase() + status.slice(1).replaceAll("_", " ")}</span>;
}
