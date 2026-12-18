import { useState } from "react";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { Modal } from "@/components/overlays/Modal";
import { apiRequest } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";

interface Result { kind?: "customer" | "registered_user"; customer_id: string; name?: string; previous_employee?: string; assignment_version?: number; status: string; reason?: string }
export function CustomerBulkAssignment({ customerIds, employees, onClose, onChanged }: { customerIds: string[]; employees: { id: string; name: string }[]; onClose: () => void; onChanged: () => void }) {
  const [employee, setEmployee] = useState(""); const [results, setResults] = useState<Result[] | null>(null);
  const [busy, setBusy] = useState(false); const [confirmed, setConfirmed] = useState(false); const [error, setError] = useState<string | null>(null);
  const send = async (confirm: boolean) => {
    setBusy(true); setError(null);
    try {
      const customers = confirm ? (results ?? []).filter(row => row.status === "ready").map(row => ({ customer_id: row.customer_id, ...(row.kind === "registered_user" ? { kind: row.kind } : {}), assignment_version: row.assignment_version ?? 0 })) : customerIds.map(value => ({ customer_id: value.replace(/^registered_user:/, ""), ...(value.startsWith("registered_user:") ? { kind: "registered_user" } : {}), assignment_version: 0 }));
      const result = await apiRequest<{ results: Result[] }>("/daily-operations/customer-assignments", { method: "POST", body: JSON.stringify({ employee_id: employee, customers, confirm }) });
      if (confirm) { setResults(current => [...(current ?? []).filter(row => row.status !== "ready"), ...result.results]); setConfirmed(true); onChanged(); } else setResults(result.results);
    } catch (err) { setError(getErrorMessage(err)); } finally { setBusy(false); }
  };
  return <Modal open title="Assign selected Customers" onClose={onClose}>
    <ErrorBanner message={error} /><p className="mb-3 text-sm">{customerIds.length} Customers selected. All linked applications share the selected primary employee; notes and history remain intact.</p>
    <label className="block text-sm">Employee<select aria-label="Employee" className="my-2 block w-full rounded border border-border p-2" value={employee} disabled={busy || confirmed} onChange={event => { setEmployee(event.target.value); setResults(null); }}><option value="">Select employee</option>{employees.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label>
    {results && <ul className="my-3 space-y-3 text-sm">{results.map(row => <li key={`${row.kind ?? "customer"}:${row.customer_id}`}><strong>{row.name ?? row.customer_id}</strong>{row.previous_employee && <p>Current employee: {row.previous_employee}</p>}<p>{row.status.replaceAll("_", " ")}{row.reason ? `: ${row.reason}` : ""}</p></li>)}</ul>}
    <div className="mt-4 flex flex-wrap gap-3"><Button variant="secondary" disabled={!employee || busy || confirmed} onClick={() => void send(false)}>Preview assignments</Button>{results && !confirmed && <Button disabled={busy || !results.some(row => row.status === "ready")} loading={busy} onClick={() => void send(true)}>Confirm assignment ({results.filter(row => row.status === "ready").length})</Button>}</div>
    {confirmed && <p role="status" className="mt-3 text-sm">Assigned: {results?.filter(row => row.status === "assigned").length ?? 0}. Already assigned: {results?.filter(row => row.status === "already_assigned").length ?? 0}. Blocked or failed: {results?.filter(row => ["blocked", "failed"].includes(row.status)).length ?? 0}. Review the individual outcomes above; close and preview failed items again to retry.</p>}
  </Modal>;
}
