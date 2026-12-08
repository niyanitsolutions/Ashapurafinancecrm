import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { Pagination } from "@/components/tables/Pagination";
import { apiRequestRaw } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";
import { KycSubmissionHistory } from "../components/KycSubmissionHistory";
import { PrivateKycPreview } from "../components/PrivateKycPreview";

interface HistoryItem { id: string; created_at?: string; submitted_at?: string; field_key?: string; status?: string; review_status?: string; review_reason?: string; event_type?: string; metadata?: { reason?: string }; version?: number; form_version?: number; purged_at?: string; retention_purged_at?: string }
export function PartnerKycHistoryPage({ owner = false }: { owner?: boolean }) {
  const { partnerId } = useParams(); const [kind, setKind] = useState("submissions"); const [page, setPage] = useState(1); const [rows, setRows] = useState<HistoryItem[]>([]); const [total, setTotal] = useState(0); const [error, setError] = useState<string | null>(null); const [loading, setLoading] = useState(true); const [preview, setPreview] = useState<string | null>(null);
  useEffect(() => { setLoading(true); setError(null); const path = owner ? `/referral-partners/kyc/review/${partnerId}/history` : "/referral-partners/me/kyc/history"; apiRequestRaw<HistoryItem[]>(`${path}?kind=${kind}&page=${page}&page_size=20`).then(result => { setRows(result.data ?? []); setTotal(result.meta?.pagination?.total ?? 0); }).catch(err => setError(getErrorMessage(err))).finally(() => setLoading(false)); }, [owner, partnerId, kind, page]);
  return <SimplePageLayout title="KYC Version and Review History" backTo={owner ? `/referral-partners/kyc-review?partner_id=${partnerId}` : "/referral-portal/kyc"} subtitle="Prior submissions and review events are preserved. Expired personal content is removed under the published retention policy; metadata remains auditable."><ErrorBanner message={error} />{kind === "submissions" && <KycSubmissionHistory owner={owner} partnerId={partnerId} />}<label className="mb-5 block text-sm">History Type<select className="ml-3 rounded border border-border p-2" value={kind} onChange={event => { setKind(event.target.value); setPage(1); }}>{["documents", "reviews", "submissions"].map(value => <option key={value} value={value}>{value === "documents" ? "Upload audit (not submitted versions)" : value === "submissions" ? "KYC Submission History" : "Review audit events"}</option>)}</select></label>
    {kind !== "submissions" && (loading ? <p>Loading history...</p> : !rows.length ? <p>No history for this category.</p> : rows.map(item => <article key={item.id} className="my-3 rounded-card border border-border bg-card p-4 text-sm"><p className="font-semibold">{item.field_key || item.event_type || `Submission version ${item.version}`}</p><p className="my-2">{item.created_at || item.submitted_at} · {item.review_status || item.status || "Audit event"}{item.form_version ? ` · Form version ${item.form_version}` : ""}</p>{(item.review_reason || item.metadata?.reason) && <p className="my-2">{item.review_reason || item.metadata?.reason}</p>}{item.purged_at || item.retention_purged_at ? <p>Personal content removed under retention policy.</p> : kind === "documents" && <Button size="sm" variant="secondary" onClick={() => setPreview(item.id)}>View Authorized Document</Button>}</article>))}
    {kind !== "submissions" && <Pagination page={page} pageSize={20} totalItems={total} totalPages={Math.max(1, Math.ceil(total / 20))} onPageChange={setPage} />}{preview && <PrivateKycPreview id={preview} owner={owner} onClose={() => setPreview(null)} />}
  </SimplePageLayout>;
}
