import { CompactText } from "@/components/tables/CompactText";
import "@/features/daily_operations/management-ui.css";
import { WhatsAppAction } from "@/components/buttons/WhatsAppAction";
import { useSearchParams } from "react-router-dom";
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
import { formatISTDate, formatISTDateTime } from "@/shared/dateFormat";
import { TransferDialog } from "./TransferDialog";
import { base, type Ref, type Transfer } from "./api";
const labels: Record<string, string> = { pending: "Pending Acceptance", accepted: "Accepted", transferred_again: "Transferred Again" };
export function TransferredPage({ daily = false }: {
    daily?: boolean;
}) {
    const { can } = usePermissions();
    const [params] = useSearchParams();
    const filterQuery = new URLSearchParams([...params].filter(([key])=>["employee","employee_name","bank","loan_type","date_from","date_to","overdue","follow_up_status"].includes(key))).toString();
    const [rows, setRows] = useState<Transfer[]>([]);
    const [total, setTotal] = useState(0);
    const [page, setPage] = useState(1);
    const [activeOnly,setActiveOnly] = useState(true);
    const [direction, setDirection] = useState("all");
    const [status, setStatus] = useState("");
    const [search, setSearch] = useState(params.get("search")??"");
    const [revision, setRevision] = useState(0);
    const requestKey = JSON.stringify([daily, direction, status, search, page, filterQuery, activeOnly]);
    const [loadedKey, setLoadedKey] = useState<string | null>(null);
    const visibleRows = loadedKey === requestKey ? rows : [];
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [notice, setNotice] = useState("");
    const [history, setHistory] = useState<Transfer[] | null>(null);
    const [historyId,setHistoryId]=useState("");const [historyPage,setHistoryPage]=useState(1);const [historyTotal,setHistoryTotal]=useState(0);
    const [dialog, setDialog] = useState<Ref[] | null>(null);
    const [work, setWork] = useState<{
        transfer: Transfer;
        record: Row;
    } | null>(null);
    const [viewApplication,setViewApplication] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);
    const [saving, setSaving] = useState(false);
    const lock = useRef(false);
    useEffect(() => { let active = true; const request = new AbortController(); setLoading(true); const timer = window.setTimeout(() => apiRequest<{
        items: Transfer[];
        total: number;
    }>(`${base}?${new URLSearchParams({ active_only:String(activeOnly), direction, status, search, page: String(page) })}&${filterQuery}`, { signal: request.signal }).then(result => { if (active) {
        setRows(result.items);
        setLoadedKey(requestKey);
        setTotal(result.total);
        setError(null);
    } }).catch(err => { if (active)
        setError(err.message); }).finally(() => { if (active)
        setLoading(false); }), 150); return () => { active = false; request.abort(); window.clearTimeout(timer); }; }, [daily, direction, status, search, page, revision, filterQuery, activeOnly, requestKey]);
    useEffect(() => { const refresh = () => setRevision(value => value + 1); const timer = window.setInterval(refresh, 15000); window.addEventListener("focus", refresh); window.addEventListener("afs-work-transfer-changed", refresh); return () => { window.clearInterval(timer); window.removeEventListener("focus", refresh); window.removeEventListener("afs-work-transfer-changed", refresh); }; }, []);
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
    async function loadHistory(id:string,next=1){const result=await apiRequest<{items:Transfer[];total:number}>(`${base}/${id}/history?page=${next}&page_size=25`);setHistoryId(id);setHistoryPage(next);setHistoryTotal(result.total);setHistory(result.items);}
    return <section className="crm-management crm-transferred space-y-4 p-4 sm:p-6"><h1 className="text-xl font-semibold">{daily ? "Transferred Daily Updates" : "Transferred Leads / Customers"}</h1><p className="text-sm text-text/70">{"Both Transferred views show the same records and history. Update saves the follow-up and accepts the transfer together."}</p>
 <ErrorBanner message={error}/>{notice && <p role="status" className="text-sm text-green-800">{notice}</p>}
 <div className="flex flex-wrap gap-2"><Button variant={activeOnly?"primary":"secondary"} onClick={()=>{setActiveOnly(true);setDirection("all");setPage(1);}}>Current transferred work</Button><Button variant={!activeOnly?"primary":"secondary"} onClick={()=>{setActiveOnly(false);setPage(1);}}>All transfer history</Button></div>
 <div className="grid gap-3 sm:grid-cols-3"><FormField label="Search lead code, customer or permitted mobile" value={search} onChange={event => { setSearch(event.target.value); setPage(1); }}/>{<label className="text-sm">Direction<select className="mt-2 block min-h-11 w-full rounded-lg border border-border p-2" value={direction} onChange={event => { setDirection(event.target.value); setPage(1); }}>{["all", "incoming", "outgoing"].map(value => <option key={value} value={value}>{value.charAt(0).toUpperCase() + value.slice(1)}</option>)}</select></label>}{<label className="text-sm">Status<select className="mt-2 block min-h-11 w-full rounded-lg border border-border p-2" value={status} onChange={event => { setStatus(event.target.value); setPage(1); }}><option value="">All statuses</option>{Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>}</div>
 {(loading || loadedKey !== requestKey && !error) && <p role="status">Loading transfers...</p>}{!loading && loadedKey === requestKey && !visibleRows.length && !error && <p>No incoming or outgoing transfers.</p>}
 <div className="max-w-full overflow-x-auto rounded-xl border border-border bg-card"><table className="w-full min-w-[1400px] text-left text-sm"><thead className="bg-background"><tr>{["Date","Loan Type","Bank / NBFC","CX Name","CX Number","Today Case Status","Employee Name","Next Follow-up","Re-Eligible Date","Actions"].map(label=><th key={label} className="px-3 py-3 font-semibold">{label}</th>)}</tr></thead><tbody>{visibleRows.map(row=><tr key={row.id} className="border-t border-border"><td className="p-3">{formatISTDate(row.daily?.date??row.created_at)}</td><td className="p-3">{row.daily?.loan_type||"Not recorded"}</td><td className="p-3">{row.daily?.bank||"Not recorded"}</td><td className="p-3">{row.customer_name||"Name unavailable"}<small className="block text-textSecondary">{row.entity==="application"?"Linked Application":row.entity==="lead"?"Linked Lead":"Daily Follow-up"}</small></td><td className="p-3">{row.daily?.customer_number||"Not available"}</td><td className="p-3 whitespace-pre-wrap"><CompactText text={row.daily?.remarks||"Not recorded"} /></td><td className="p-3">{row.daily?.employee_name||"Not available"}</td><td className="p-3">{row.daily?.due_date?formatISTDate(row.daily.due_date):"Not recorded"}</td><td className="p-3">{row.daily?.reeligible_date?formatISTDate(row.daily.reeligible_date):"Not recorded"}</td><td className="p-3"><span className={`mb-2 block rounded-md px-2 py-1 text-xs ${row.direction==="Incoming"?"bg-blue-50 text-blue-800":row.direction==="Outgoing"?"bg-orange-50 text-orange-800":"bg-background"}`}>{row.direction} / {labels[row.status]??row.status}</span><div className="flex flex-wrap gap-2"><WhatsAppAction mobile={row.daily?.customer_number} /><Button size="sm" variant="secondary" disabled={busy} onClick={()=>run(async()=>loadHistory(row.id))}>View History</Button>{row.entity==="application"&&can("customer:customers","view")&&(row.can_update||row.direction==="Administrative")&&<Button size="sm" variant="secondary" onClick={()=>setViewApplication(row.record_id)}>View</Button>}{row.can_update&&<Button size="sm" disabled={busy} onClick={()=>run(async()=>setWork({transfer:row,record:await apiRequest<Row>(`${base}/${row.id}/follow-up`)}))}>Update</Button>}{row.can_transfer&&<Button size="sm" variant="secondary" disabled={busy} onClick={()=>setDialog([{entity:row.entity,record_id:row.record_id}])}>Transfer</Button>}</div></td></tr>)}</tbody></table></div>
 {viewApplication&&<Modal solid open size="lg" title="Original application details and documents" onClose={()=>setViewApplication(null)}><StaffApplicationDetailsPage workspaceAction={false} applicationIdOverride={viewApplication}/></Modal>}
 {loadedKey === requestKey && <Pagination page={page} pageSize={25} totalItems={total} totalPages={Math.max(1, Math.ceil(total / 25))} onPageChange={setPage}/>}
 {history && <Modal solid open title="Transfer History" onClose={() => setHistory(null)}><ErrorBanner message={error}/>{history.map(row => <article key={row.id} className="my-3 rounded-lg border border-border p-3 text-sm"><h2 className="font-semibold">Transfer {row.sequence}: {row.sender_name} to {row.recipient_name}</h2><p>{formatISTDateTime(row.created_at)} - {labels[row.status]}</p><p>Transfer ID: {row.id}</p><p>{row.code || row.record_id} / Original module: {row.source_module?.replaceAll("_"," ") || "Existing source workflow"}</p><p className="whitespace-pre-wrap">{row.reason}</p>{row.events?.map((event, index) => <p key={index} className="mt-2">{event.event.replaceAll("_", " ")} - {formatISTDateTime(event.created_at)}</p>)}</article>)}<Pagination page={historyPage} pageSize={25} totalItems={historyTotal} totalPages={Math.max(1,Math.ceil(historyTotal/25))} onPageChange={next=>void run(()=>loadHistory(historyId,next))}/></Modal>}
 {work && <Modal solid open size="lg" title={work.transfer.status === "pending" ? "Accept Transfer - Daily Follow-up" : "Update Transferred Follow-up"} onClose={() => { if (!saving)
        setWork(null); }}><RecordForm area="follow-ups" record={work.record} transferId={work.transfer.id} onSavingChange={setSaving} onCancel={() => setWork(null)} onSaved={() => { setWork(null); setNotice("Follow-up saved. Transfer accepted and available in Daily Update - Transferred."); setRevision(value => value + 1); window.dispatchEvent(new Event("afs-work-transfer-changed")); }}/>{work.record.application_id && can("customer:customers", "view") ? <section className="mt-6 border-t border-border pt-4"><h2 className="font-semibold">Original application details and documents</h2><StaffApplicationDetailsPage workspaceAction={false} applicationIdOverride={String(work.record.application_id)} /></section> : null}</Modal>}
 {dialog && <TransferDialog records={dialog} onClose={() => setDialog(null)} onDone={count => { setDialog(null); setNotice(`${count} records transferred successfully.`); setRevision(value => value + 1); window.dispatchEvent(new Event("afs-work-transfer-changed")); }}/>}
 </section>;
}
