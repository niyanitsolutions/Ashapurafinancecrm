import { StaffApplicationDetailsPage } from "@/features/customer/pages/StaffApplicationDetailsPage";
import { usePermissions } from "@/features/access_control/usePermissions";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { FormField } from "@/components/forms/FormField";
import { Modal } from "@/components/overlays/Modal";
import { Pagination } from "@/components/tables/Pagination";
import { RecordForm } from "@/features/daily_operations/RecordForm";
import type { Row } from "@/features/daily_operations/api";
import { apiRequest } from "@/shared/api/client";
import { formatISTDateTime } from "@/shared/dateFormat";
import { TransferDialog } from "./TransferDialog";
import { base, type Ref, type Transfer } from "./api";
const labels: Record<string, string> = { pending: "Pending Acceptance", accepted: "Accepted", transferred_again: "Transferred Again" };
export function TransferredPage({ daily = false }: {
    daily?: boolean;
}) {
    const { can } = usePermissions();
    const [rows, setRows] = useState<Transfer[]>([]);
    const [total, setTotal] = useState(0);
    const [page, setPage] = useState(1);
    const [direction, setDirection] = useState("all");
    const [status, setStatus] = useState("");
    const [search, setSearch] = useState("");
    const [revision, setRevision] = useState(0);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState("");
    const [history, setHistory] = useState<Transfer[] | null>(null);
    const [dialog, setDialog] = useState<Ref[] | null>(null);
    const [work, setWork] = useState<{
        transfer: Transfer;
        record: Row;
    } | null>(null);
    const [busy, setBusy] = useState(false);
    const [saving, setSaving] = useState(false);
    const lock = useRef(false);
    useEffect(() => { let active = true; setLoading(true); const timer = window.setTimeout(() => apiRequest<{
        items: Transfer[];
        total: number;
    }>(`${base}?${new URLSearchParams({ daily: String(daily), direction, status, search, page: String(page) })}`).then(result => { if (active) {
        setRows(result.items);
        setTotal(result.total);
        setError(null);
    } }).catch(err => { if (active)
        setError(err.message); }).finally(() => { if (active)
        setLoading(false); }), 150); return () => { active = false; window.clearTimeout(timer); }; }, [daily, direction, status, search, page, revision]);
    useEffect(() => { const refresh = () => setRevision(value => value + 1); const timer = window.setInterval(refresh, 15000); window.addEventListener("focus", refresh); return () => { window.clearInterval(timer); window.removeEventListener("focus", refresh); }; }, []);
    async function run(action: () => Promise<void>) { if (lock.current)
        return; lock.current = true; setBusy(true); setError(null); try {
        await action();
    }
    catch (err) {
        setError(err instanceof Error ? err.message : "Unable to load this transfer.");
    }
    finally {
        lock.current = false;
        setBusy(false);
    } }
    return <section className="space-y-4 p-4 sm:p-6"><h1 className="text-xl font-semibold">{daily ? "Transferred Daily Updates" : "Transferred Leads / Customers"}</h1><p className="text-sm text-text/70">{daily ? "Accepted transferred work currently assigned to you. Update uses the existing Daily Follow-up form." : "Only your incoming and outgoing transfers are shown. Update saves the follow-up and accepts the transfer together."}</p>
 <ErrorBanner message={error}/>{notice && <p role="status" className="text-sm text-green-800">{notice}</p>}
 <div className="grid gap-3 sm:grid-cols-3"><FormField label="Search lead code, customer or permitted mobile" value={search} onChange={event => { setSearch(event.target.value); setPage(1); }}/>{!daily && <label className="text-sm">Direction<select className="mt-2 block min-h-11 w-full rounded-lg border border-border p-2" value={direction} onChange={event => { setDirection(event.target.value); setPage(1); }}>{["all", "incoming", "outgoing"].map(value => <option key={value} value={value}>{value.charAt(0).toUpperCase() + value.slice(1)}</option>)}</select></label>}{!daily && <label className="text-sm">Status<select className="mt-2 block min-h-11 w-full rounded-lg border border-border p-2" value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}><option value="">All statuses</option>{Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>}</div>
 {loading && <p role="status">Loading transfers...</p>}{!loading && !rows.length && !error && <p>No incoming or outgoing transfers.</p>}
 <div className="max-w-full overflow-x-auto rounded-xl border border-border bg-card"><table className="w-full min-w-[1000px] text-left text-sm"><thead className="bg-background"><tr>{["Lead / Customer Code", "Customer", "Direction", "Transferred By", "Transferred To", "Transfer Date", "Reason", "Status", ...(daily ? ["Mobile", "Loan Type", "Bank / NBFC", "Accepted Date", "Follow-up Status", "Remarks", "Next Follow-up"] : []), "Actions"].map(label => <th key={label} className="px-3 py-3 font-semibold">{label}</th>)}</tr></thead><tbody>{rows.map(row => <tr key={row.id} className="border-t border-border"><td className="p-3 font-medium">{row.code}</td><td className="p-3">{row.customer_name}</td><td className="p-3"><span className={`rounded-md px-2 py-1 ${row.direction === "Incoming" ? "bg-blue-50 text-blue-800" : "bg-orange-50 text-orange-800"}`}>{row.direction}</span></td><td className="p-3">{row.sender_name}</td><td className="p-3">{row.recipient_name}</td><td className="p-3">{formatISTDateTime(row.created_at)}</td><td className="p-3 whitespace-pre-wrap">{row.reason || "No reason supplied"}</td><td className="p-3"><span className="rounded-md bg-background px-2 py-1">{labels[row.status] ?? row.status}</span></td>{daily && [row.daily?.customer_number, row.daily?.loan_type, row.daily?.bank, row.accepted_at ? formatISTDateTime(row.accepted_at) : "", row.daily?.status, row.daily?.remarks, row.daily?.due_date].map((value, index) => <td key={index} className="p-3">{value || "-"}</td>)}<td className="p-3"><div className="flex flex-wrap gap-2"><Button size="sm" variant="secondary" disabled={busy} onClick={() => run(async () => setHistory(await apiRequest<Transfer[]>(`${base}/${row.id}/history`)))}>View History</Button>{row.can_update && <Button size="sm" disabled={busy} onClick={() => run(async () => setWork({ transfer: row, record: await apiRequest<Row>(`${base}/${row.id}/follow-up`) }))}>Update</Button>}{row.can_transfer && <Button size="sm" variant="secondary" disabled={busy} onClick={() => setDialog([{ entity: row.entity, record_id: row.record_id }])}>Transfer</Button>}</div></td></tr>)}</tbody></table></div>
 <Pagination page={page} pageSize={25} totalItems={total} totalPages={Math.max(1, Math.ceil(total / 25))} onPageChange={setPage}/>
 {history && <Modal solid open title="Transfer History" onClose={() => setHistory(null)}>{history.map(row => <article key={row.id} className="my-3 rounded-lg border border-border p-3 text-sm"><h2 className="font-semibold">Transfer {row.sequence}: {row.sender_name} to {row.recipient_name}</h2><p>{formatISTDateTime(row.created_at)} - {labels[row.status]}</p><p className="whitespace-pre-wrap">{row.reason}</p>{row.events?.map((event, index) => <p key={index} className="mt-2">{event.event.replaceAll("_", " ")} - {formatISTDateTime(event.created_at)}</p>)}</article>)}</Modal>}
 {work && <Modal solid open size="lg" title={work.transfer.status === "pending" ? "Accept Transfer - Daily Follow-up" : "Update Transferred Follow-up"} onClose={() => { if (!saving)
        setWork(null); }}><RecordForm area="follow-ups" record={work.record} transferId={work.transfer.id} onSavingChange={setSaving} onCancel={() => setWork(null)} onSaved={() => { setWork(null); setNotice("Follow-up saved. Transfer accepted and available in Daily Update - Transferred."); setRevision(value => value + 1); }}/>{work.record.application_id && can("customer:customers", "view") ? <section className="mt-6 border-t border-border pt-4"><h2 className="font-semibold">Original application details and documents</h2><StaffApplicationDetailsPage workspaceAction={false} applicationIdOverride={String(work.record.application_id)} /></section> : null}</Modal>}
 {dialog && <TransferDialog records={dialog} onClose={() => setDialog(null)} onDone={count => { setDialog(null); setNotice(`${count} records transferred successfully.`); setRevision(value => value + 1); }}/>}
 </section>;
}
