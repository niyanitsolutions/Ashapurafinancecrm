import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/buttons/Button";
import { Modal } from "@/components/overlays/Modal";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { apiRequest } from "@/shared/api/client";

type Run = { _id: string; status: string; preview_hash: string; processed: number; total: number; error?: string };
type Item = { collection: string; id: string; kind: string; reference?: string; old_employee_id: string | null; employee_id: string };
type Preview = { completed: boolean; run?: Run; preview_hash: string; configuration: { employee_ids: string[] }; starting_cursor: { sequence: number; next_employee_id: string }; summary: { eligible: number; currently_assigned: number; currently_unassigned: number; employee_changes: number; daily_synchronized: number; excluded: number; registration_only_excluded: number; old_counts: Record<string, number>; new_counts: Record<string, number> }; items: Item[]; excluded: { collection: string; id: string; reason: string }[] };
const base = "/leads/auto-assignment/redistribution";
export function DocumentRedistribution({ employeeName }: { employeeName: (id: string) => string }) {
  const client = useQueryClient();
  const [preview, setPreview] = useState<Preview | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [acknowledged, setAcknowledged] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const status = useQuery({ queryKey: ["auto-assignment", "redistribution"], queryFn: () => apiRequest<Run | null>(base) });
  const run = status.data?.status ? status.data : null;
  async function work(action: () => Promise<void>) {
    setBusy(true); setError(null);
    try { await action(); await client.invalidateQueries({ queryKey: ["auto-assignment"] }); }
    catch (e) { setError(e instanceof Error ? e.message : "Redistribution could not be completed."); await status.refetch(); }
    finally { setBusy(false); }
  }
  async function step(hash: string) { await apiRequest<Run>(`${base}/step`, { method: "POST", body: JSON.stringify({ preview_hash: hash, confirm: true }) }); }
  return <section aria-label="One-time Document Collection redistribution" className="rounded-card border border-border bg-card p-4 sm:p-5">
    <h2 className="text-lg font-semibold">One-time Document Collection redistribution</h2>
    <p className="mt-2 text-sm text-textSecondary">Preview existing intake using the saved order and Document Collection cursor. Linked Daily Follow-up ownership will match its source. Fresh Leads ownership and its cursor stay in place.</p>
    <ErrorBanner message={error ?? status.error?.message ?? run?.error ?? null} />
    {run && <p role="status" className="mt-3 text-sm">Execution: {run.status} &middot; {run.processed} of {run.total} approved operations committed in this revision.</p>}
    {run?.status !== "completed" && <div className="mt-4 flex flex-wrap gap-3">
      <Button variant="secondary" disabled={busy || status.isLoading} onClick={() => work(async () => { setPreview(await apiRequest<Preview>(`${base}/preview`)); setAcknowledged(false); })}>Preview redistribution</Button>
      {run && <Button disabled={busy} onClick={() => work(async () => step(run.preview_hash))}>{run.status === "failed" ? "Retry confirmed remainder" : "Continue confirmed batch"}</Button>}
    </div>}
    {preview && !preview.completed && run?.status !== "completed" && <div className="mt-4 space-y-3 text-sm">
      <p>Saved order: {preview.configuration.employee_ids.map(employeeName).join(" / ")}</p>
      <p>Document cursor: {preview.starting_cursor.sequence} &middot; Next: {employeeName(preview.starting_cursor.next_employee_id)}</p>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">{Object.entries({ "Eligible intake": preview.summary.eligible, "Currently assigned": preview.summary.currently_assigned, "Unassigned": preview.summary.currently_unassigned, "Employee changes": preview.summary.employee_changes, "Daily rows to synchronize": preview.summary.daily_synchronized, "Excluded / review": preview.summary.excluded, "Registration-only excluded": preview.summary.registration_only_excluded }).map(([label, value]) => <div key={label}><dt className="text-textSecondary">{label}</dt><dd className="font-semibold">{value}</dd></div>)}</dl>
      <div className="overflow-x-auto"><table className="w-full text-left"><caption className="text-left font-semibold">Current and proposed intake ownership</caption><thead><tr><th>Employee</th><th>Current</th><th>Proposed</th></tr></thead><tbody>{[...new Set([...Object.keys(preview.summary.old_counts), ...Object.keys(preview.summary.new_counts)])].map(id => <tr key={id}><td>{id === "unassigned" ? "Unassigned" : employeeName(id)}</td><td>{preview.summary.old_counts[id] ?? 0}</td><td>{preview.summary.new_counts[id] ?? 0}</td></tr>)}</tbody></table></div>
      <details><summary>Review all proposed records and exclusions</summary><ul className="mt-2 space-y-2 break-all">{preview.items.map(row => <li key={`${row.collection}:${row.id}`}>{row.reference ?? row.id} &middot; {row.kind} &middot; {row.old_employee_id ? employeeName(row.old_employee_id) : "Unassigned"} &rarr; {employeeName(row.employee_id)}</li>)}{preview.excluded.map(row => <li key={`${row.collection}:${row.id}`}>{row.collection} {row.id}: {row.reason.replaceAll("_", " ")}</li>)}</ul></details>
      <p className="text-textSecondary">Each source and its linked Daily rows commit together. This is a resumable batch operation; earlier committed items remain committed if a later item fails. Changed data requires a new preview and confirmation of the remainder.</p>
      <Button disabled={busy || !preview.items.length} onClick={() => { setAcknowledged(false); setConfirming(true); }}>Review execution confirmation</Button>
    </div>}
    {preview?.completed && <p className="mt-3 text-sm">This one-time redistribution has already completed.</p>}
    <Modal open={confirming} onClose={() => setConfirming(false)} title="Confirm one-time redistribution">
      <p>This changes existing Document Collection ownership and linked Daily Follow-up employee references using the reviewed plan. It does not redistribute Fresh Leads.</p>
      <label className="my-4 flex items-start gap-2"><input type="checkbox" checked={acknowledged} onChange={e => setAcknowledged(e.target.checked)} />I approve execution of this preview, including the displayed exclusions.</label>
      <div className="flex flex-wrap gap-3"><Button variant="secondary" disabled={busy} onClick={() => setConfirming(false)}>Cancel</Button><Button disabled={busy || !acknowledged || !preview} onClick={() => work(async () => { if (!preview) return; await apiRequest<Run>(`${base}/confirm`, { method: "POST", body: JSON.stringify({ preview_hash: preview.preview_hash, confirm: true }) }); setConfirming(false); await step(preview.preview_hash); setPreview(null); })}>Confirm redistribution</Button></div>
    </Modal>
  </section>;
}

