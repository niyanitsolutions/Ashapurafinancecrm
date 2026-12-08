import { useEffect, useState } from "react";
import { Button } from "@/components/buttons/Button";
import { apiRequestRaw } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";
import type { KycDocument } from "../kycApi";
import { PrivateKycPreview } from "./PrivateKycPreview";
import { KycDocumentStatus } from "./KycDocumentStatus";
interface Submission { id: string; submission_number: number; status: string; submitted_at: string; submitted_by?: string; reviewed_at?: string; review_reason?: string; documents: KycDocument[]; retention_purged_at?: string }
export function KycSubmissionHistory({ owner = false, partnerId, refreshKey }: { owner?: boolean; partnerId?: string; refreshKey?: string | number }) {
  const [loading, setLoading] = useState(true);
  const [items, setItems] = useState<Submission[]>([]); const [error, setError] = useState(""); const [page, setPage] = useState(1); const [total, setTotal] = useState(0); const [preview, setPreview] = useState<string | null>(null);
  useEffect(() => {
    let active = true; setLoading(true);
    const path = owner ? `/referral-partners/kyc/review/${partnerId}/history` : "/referral-partners/me/kyc/history";
    apiRequestRaw<Submission[]>(`${path}?kind=submissions&page=${page}&page_size=10`).then(result => { if (active) { setItems(result.data ?? []); setTotal(result.meta?.pagination?.total ?? 0); setError(""); } }).catch(err => { if (active) setError(getErrorMessage(err)); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [owner, partnerId, page, refreshKey]);
  return <section className="mt-6 rounded-xl border border-border bg-card p-4"><h2 className="mb-2 text-lg font-semibold">KYC Submission History</h2><p className="mb-3 text-sm text-text/70">Versions represent successful submissions. Draft file selections are not submitted versions.</p>
    {error && <p role="alert" className="text-danger">{error}</p>}{loading && <p role="status" className="text-sm">Loading submission history...</p>}{!loading && !items.length && !error && <p className="text-sm">No submitted KYC versions.</p>}
    {items.map(item => <details key={item.id} className="my-3 rounded-lg border border-border p-3"><summary className="cursor-pointer font-semibold">Version {item.submission_number} - {item.status.replaceAll("_", " ")} - {new Date(item.submitted_at).toLocaleString()}</summary>
      {item.review_reason && <p className="my-2 whitespace-pre-wrap text-sm">Overall remark: {item.review_reason}</p>}{item.reviewed_at && <p className="my-2 text-xs">Reviewed: {new Date(item.reviewed_at).toLocaleString()}</p>}
      {(item.documents ?? []).map(document => <div key={document.id} className="my-2 rounded border border-border p-3 text-sm"><strong>{document.label ?? document.field_key.replaceAll("_", " ")}</strong><p className="break-all">{document.filename ?? "Filename unavailable"}</p><KycDocumentStatus status={document.review_status} />{document.review_reason && <p className="my-2 whitespace-pre-wrap">{document.review_reason}</p>}{document.reviewed_at && <p className="my-2 text-xs">Reviewed: {new Date(document.reviewed_at).toLocaleString()}</p>}{!document.purged_at && !item.retention_purged_at && <Button size="sm" variant="secondary" className="mt-2" onClick={() => setPreview(document.id)}>View Document</Button>}</div>)}
    </details>)}
    {total > 10 && <div className="flex items-center gap-3"><Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous Versions</Button><span>{page}</span><Button variant="secondary" disabled={page * 10 >= total} onClick={() => setPage(page + 1)}>Next Versions</Button></div>}
    {preview && <PrivateKycPreview id={preview} owner={owner} onClose={() => setPreview(null)} />}
  </section>;
}
