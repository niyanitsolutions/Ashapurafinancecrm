import { Link } from "react-router-dom";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { TextareaField } from "@/components/forms/TextareaField";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { Modal } from "@/components/overlays/Modal";
import { useAuth } from "@/features/auth/useAuth";
import { apiRequest } from "@/shared/api/client";
import { formatISTDateTime } from "@/shared/dateFormat";
import { getErrorMessage } from "../errors";

const base = "/customer-account-deletion";
type DeletionRequest = { id: string; user_id: string; name: string; mobile: string; requested_at: string; reason: string; status: string; version: number; review_notes: string; history: { status: string; at: string; reason?: string; notes?: string }[] };
type Preview = { user_id: string; name: string; mobile: string; account_deleted: boolean; closure_blocked_reason?: string | null; retained_counts: Record<string, number>; retention_warning: string };
const explanation = "Submitting an account deletion request does not immediately delete your account. Your request will be reviewed by our team. Financial, loan, and legally required records may need to be retained.";

function useOwnDeletionState() {
  const { userId } = useAuth();
  return useQuery({ queryKey: ["own-account-deletion", userId], enabled: !!userId, queryFn: () => apiRequest<{ enabled: boolean; request: DeletionRequest | null }>("/me/account-deletion") });
}

export function PortalDeletionSettingsLink() {
  const state = useOwnDeletionState();
  return state.data?.enabled ? <Link className="portal-nav-link" to="/portal/profile?account-settings=1">Account settings</Link> : null;
}

export function PortalAccountDeletion() {
  const client = useQueryClient();
  const state = useOwnDeletionState();
  const [open, setOpen] = useState(false);
  const [confirmation, setConfirmation] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!state.data) return state.isError ? <ErrorBanner message="Unable to load account settings. Please refresh to retry." /> : null;
  const request = state.data.request;
  return <section className="mb-6 rounded-card border border-border bg-card p-6"><h2 className="mb-3 font-semibold">Account Settings</h2>
    {request && <><p>Account deletion request: <strong>{request.status}</strong></p>{request.review_notes && <p className="mt-2 whitespace-pre-wrap">{request.review_notes}</p>}</>}
    {state.data.enabled && request?.status !== "Pending" && <Button variant="secondary" onClick={() => { setOpen(true); setConfirmation(""); setError(null); }}>Delete My Account</Button>}
    {open && <Modal solid open title="Request account deletion" onClose={() => { if (!busy) setOpen(false); }}><p className="mb-4 text-sm">{explanation}</p><ErrorBanner message={error} /><form onSubmit={async event => {
      event.preventDefault(); if (busy || confirmation !== "DELETE") return; setBusy(true); setError(null);
      try { await apiRequest("/me/account-deletion", { method: "POST", body: JSON.stringify({ confirmation, reason }) }); await client.invalidateQueries({ queryKey: ["own-account-deletion"] }); setOpen(false); }
      catch (caught) { setError(getErrorMessage(caught)); } finally { setBusy(false); }
    }}><TextareaField label="Reason (optional)" maxLength={2000} value={reason} onChange={event => setReason(event.target.value)} /><FormField label="Type DELETE to confirm your request" autoComplete="off" value={confirmation} onChange={event => setConfirmation(event.target.value)} /><div className="flex flex-wrap gap-3"><Button variant="secondary" disabled={busy} onClick={() => setOpen(false)}>Cancel</Button><Button type="submit" loading={busy} disabled={confirmation !== "DELETE"}>Submit deletion request</Button></div></form></Modal>}
  </section>;
}

export function OwnerAccountDeletion({ customerId, request, onDone }: { customerId?: string; request?: DeletionRequest; onDone?: () => void }) {
  const { role } = useAuth();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [confirmation, setConfirmation] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const preview = useQuery({ queryKey: ["account-deletion-preview", customerId, request?.user_id], enabled: role === "owner" && open,
    queryFn: () => apiRequest<Preview>(customerId ? `/customers/${customerId}/account-deletion` : `${base}/accounts/${request!.user_id}`) });
  if (role !== "owner") return null;
  async function act(decision: "approve" | "reject") {
    if (busy || confirmation !== "DELETE" || !preview.data) return;
    setBusy(true); setError(null);
    try {
      await apiRequest(request ? `${base}/requests/${request.user_id}/review` : `${base}/accounts/${preview.data.user_id}`, { method: "POST", body: JSON.stringify({ confirmation, reason: notes, ...(request ? { decision, version: request.version } : {}) }) });
      setNotice(decision === "reject" ? "Request rejected. Customer account remains active." : request ? "Account and eligible applications moved to Bin for 30 days. Protected records are retained." : "Portal access permanently closed. Linked records retained; no files or business records erased.");
      await client.invalidateQueries({ queryKey: ["account-deletion-requests"] });
      await client.invalidateQueries({ queryKey: ["registered-customers"] });
      await client.invalidateQueries({ queryKey: ["account-deletion-preview"] });
      setOpen(false); onDone?.();
    } catch (caught) { setError(getErrorMessage(caught)); } finally { setBusy(false); }
  }
  return <div className="my-4"><p role="status" className="mb-2 text-sm">{notice}</p><Button variant="secondary" onClick={() => { setOpen(true); setConfirmation(""); setNotes(""); setError(null); }}>{request ? "Review account deletion request" : "Permanently Delete Customer Account"}</Button>
    {open && <Modal solid open title={request ? "Review account deletion request" : "Permanently Delete Customer Account"} onClose={() => { if (!busy) setOpen(false); }}>
      <ErrorBanner message={error ?? (preview.isError ? getErrorMessage(preview.error) : null)} />
      {preview.isPending && <p role="status">Loading account impact...</p>}
      {preview.data && <><p className="mb-3 font-semibold">{preview.data.name} / {preview.data.mobile}</p><p className="mb-4 text-sm">{request ? "Approval moves the account and eligible unprocessed applications to the existing Bin for 30 days. Processed financial records are retained internally. This is recoverable deletion, not permanent erasure." : preview.data.retention_warning}</p><ErrorBanner message={preview.data.closure_blocked_reason ?? null} />
        <ul className="mb-4 text-sm">{Object.entries(preview.data.retained_counts).map(([key, count]) => <li key={key}>{key.replaceAll("_", " ")}: {count} retained</li>)}</ul>
        {request && <p className="mb-3 whitespace-pre-wrap">Request reason: {request.reason || "Not provided"}</p>}
        {preview.data.account_deleted ? <p>This account is already permanently closed.</p> : <><TextareaField label="Review notes / rejection reason" maxLength={2000} value={notes} onChange={event => setNotes(event.target.value)} /><FormField label="Type DELETE to confirm the account action" autoComplete="off" value={confirmation} onChange={event => setConfirmation(event.target.value)} /><div className="flex flex-wrap gap-3"><Button variant="secondary" disabled={busy} onClick={() => setOpen(false)}>Cancel</Button>{request && <Button variant="secondary" disabled={busy || confirmation !== "DELETE" || !notes.trim()} onClick={() => void act("reject")}>Reject request</Button>}<Button loading={busy} disabled={confirmation !== "DELETE" || !!preview.data.closure_blocked_reason} onClick={() => void act("approve")}>{request ? "Approve and move to Bin" : "Permanently close portal account"}</Button></div></>}
      </>}
    </Modal>}
  </div>;
}

export function CustomerDeletionSettings() {
  const { role } = useAuth();
  const client = useQueryClient();
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState("Pending");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const settings = useQuery({ queryKey: ["customer-deletion-settings"], enabled: role === "owner", queryFn: () => apiRequest<{ enabled: boolean }>(`${base}/settings`) });
  const requests = useQuery({ queryKey: ["account-deletion-requests", status, page], enabled: role === "owner", queryFn: () => apiRequest<{ items: DeletionRequest[]; total: number }>(`${base}/requests?page=${page}${status ? `&status=${status}` : ""}`) });
  if (role !== "owner") return null;
  return <section className="mb-6 space-y-4 rounded-card border border-border bg-card p-6"><h2 className="text-lg font-semibold">Customer account deletion</h2><ErrorBanner message={error ?? (settings.isError || requests.isError ? "Unable to load deletion settings or requests. Refresh to retry." : null)} />
    <label className="flex items-start gap-3"><input type="checkbox" checked={settings.data?.enabled ?? false} disabled={!settings.data || busy} onChange={async event => {
      setBusy(true); setError(null);
      try { await apiRequest(`${base}/settings`, { method: "PUT", body: JSON.stringify({ enabled: event.target.checked }) }); await client.invalidateQueries({ queryKey: ["customer-deletion-settings"] }); }
      catch (caught) { setError(getErrorMessage(caught)); } finally { setBusy(false); }
    }} /><span><strong>Allow Customers to Request Account Deletion</strong><span className="mt-1 block text-sm text-textSecondary">When enabled, customers can submit an account deletion request from their Customer Portal. Requests require Owner review and approval.</span></span></label>
    <label className="block text-sm">Request status <select value={status} onChange={event => { setStatus(event.target.value); setPage(1); }} className="ml-2 rounded-lg border border-border bg-card p-2"><option value="Pending">Pending</option><option value="Rejected">Rejected</option><option value="Completed">Completed</option><option value="">All</option></select></label>
    {requests.data?.items.length === 0 && <p>No deletion requests.</p>}
    {requests.data?.items.map(request => <article key={request.id} className="rounded-lg border border-border p-4"><h3 className="font-semibold">{request.name} / {request.mobile}</h3><p className="text-sm">{formatISTDateTime(request.requested_at)} / {request.status}</p><p className="whitespace-pre-wrap text-sm">{request.reason || "No reason provided"}</p>{request.review_notes && <p className="whitespace-pre-wrap text-sm">Review notes: {request.review_notes}</p>}<details className="mt-2 text-sm"><summary>Request history</summary><ul>{request.history.map((entry, index) => <li key={index}>{formatISTDateTime(entry.at)} / {entry.status} {entry.reason || entry.notes}</li>)}</ul></details>{request.status === "Pending" && <OwnerAccountDeletion request={request} />}</article>)}
    <div className="flex items-center gap-3"><Button variant="secondary" disabled={page === 1 || requests.isFetching} onClick={() => setPage(page - 1)}>Previous</Button><span>Page {page}</span><Button variant="secondary" disabled={!requests.data || page * 20 >= requests.data.total || requests.isFetching} onClick={() => setPage(page + 1)}>Next</Button></div>
  </section>;
}
