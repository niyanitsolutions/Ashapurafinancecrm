import { useState } from "react";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { getErrorMessage } from "@/shared/api/errors";
import { reviewKycDocument, type KycDocument } from "../kycApi";
import { KycDocumentStatus } from "./KycDocumentStatus";

export function KycDocumentReviewCard({ document: original, label, submissionId, editable, disabled, onView, onUpdated }: { document: KycDocument; label: string; submissionId?: string | null; editable: boolean; disabled: boolean; onView: () => void; onUpdated: () => Promise<void> }) {
  const [document, setDocument] = useState(original);
  const [remark, setRemark] = useState(original.review_reason ?? "");
  const [busy, setBusy] = useState(false); const [error, setError] = useState(""); const [message, setMessage] = useState("");
  const review = async (action: string) => {
    if (busy) return;
    if (action !== "approve" && remark.trim().length < 3) { setError("Enter a specific remark (at least 3 characters) for this document."); return; }
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await reviewKycDocument(document.id, document.version, action, remark, submissionId);
      setDocument({ ...document, ...result }); setMessage("Document review saved.");
      try { await onUpdated(); } catch { setError("Review saved, but refreshing KYC failed. Reload before further review."); }
    } catch (err) { setError(getErrorMessage(err)); }
    finally { setBusy(false); }
  };
  return <article className="my-3 rounded-xl border border-border bg-card p-4" aria-label={`Review ${label}`}>
    <div className="flex flex-wrap items-start justify-between gap-3"><div><h3 className="font-semibold">{label}</h3><p className="break-all text-sm text-text/70">{document.filename ?? "Filename unavailable"}</p></div><KycDocumentStatus status={document.review_status} /></div>
    {document.review_reason && <p className="my-2 whitespace-pre-wrap text-sm"><strong>Owner remark:</strong> {document.review_reason}</p>}
    {document.reviewed_at && <p className="my-2 text-xs text-text/60">Reviewed: {new Date(document.reviewed_at).toLocaleString()}</p>}
    <Button size="sm" variant="secondary" onClick={onView}>View Document</Button>
    {editable && <><div className="my-3"><FormField label={`Reviewer remark for ${label}`} value={remark} maxLength={1000} onChange={event => setRemark(event.target.value)} /></div><div className="flex flex-wrap gap-2"><Button size="sm" variant="secondary" disabled={busy || disabled} onClick={() => review("approve")}>Approve</Button><Button size="sm" variant="danger" disabled={busy || disabled} onClick={() => review("reject")}>Reject</Button><Button size="sm" variant="secondary" disabled={busy || disabled} onClick={() => review("reupload_required")}>Reupload Required</Button></div></>}
    {message && <p role="status" className="mt-2 text-sm text-green-800">{message}</p>}{error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
  </article>;
}
