import { useEffect, useRef, useState } from "react";
import { Modal } from "@/components/overlays/Modal";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { apiRequest } from "@/shared/api/client";
import { base, eligibility, refOnly, type Eligible, type Ref } from "./api";
export function TransferDialog({ records, onClose, onDone }: {
    records: Ref[];
    onClose: () => void;
    onDone: (count: number) => void;
}) {
    const [preview, setPreview] = useState<Eligible[]>([]);
    const [loading, setLoading] = useState(true);
    const [employees, setEmployees] = useState<{
        id: string;
        name: string;
        code: string;
    }[]>([]);
    const [search, setSearch] = useState("");
    const [destination, setDestination] = useState("");
    const [reason, setReason] = useState("");
    const [confirmed, setConfirmed] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const lock = useRef(false);
    const operation = useRef<{
        body: string;
        key: string;
    } | null>(null);
    const selection = JSON.stringify(records.map(refOnly));
    useEffect(() => { let active = true; setLoading(true); eligibility(JSON.parse(selection)).then(rows => { if (active)
        setPreview(rows); }).catch(err => { if (active)
        setError(err.message); }).finally(() => { if (active)
        setLoading(false); }); return () => { active = false; }; }, [selection]);
    useEffect(() => { let active = true; const timer = window.setTimeout(() => { apiRequest<typeof employees>(`${base}/employees?search=${encodeURIComponent(search)}`).then(rows => { if (active)
        setEmployees(rows); }).catch(err => { if (active)
        setError(err.message); }); }, 200); return () => { active = false; window.clearTimeout(timer); }; }, [search]);
    async function submit() { if (lock.current)
        return; lock.current = true; setBusy(true); setError(null); try {
        const payload = { records: preview.map(row => refOnly({ ...row, entity: row.requested_entity, record_id: row.requested_id })), destination_employee_id: destination, reason, confirmed };
        const body = JSON.stringify(payload);
        if (operation.current?.body !== body)
            operation.current = { body, key: crypto.randomUUID() };
        const response = await apiRequest<{
            count: number;
        }>(base, { method: "POST", body: JSON.stringify({ ...payload, request_key: operation.current.key }) });
        window.dispatchEvent(new Event("afs-work-transfer-changed"));
        onDone(response.count);
    }
    catch (err) {
        setError(err instanceof Error ? err.message : "Unable to transfer. Please refresh and retry.");
    }
    finally {
        lock.current = false;
        setBusy(false);
    } }
    const invalid = loading || preview.length !== records.length || preview.some(row => !row.eligible);
    return <Modal solid open title="Transfer Leads / Customers" onClose={() => { if (!busy)
        onClose(); }}><p className="mb-4 font-medium">{records.length} selected {records.length === 1 ? "record" : "records"}</p><ErrorBanner message={error}/>
 {loading && <p role="status">Checking current ownership...</p>}{preview.filter(row => !row.eligible).map(row => <p role="alert" key={row.requested_id} className="mb-3 text-danger">{row.reason}</p>)}
 <FormField label="Search destination employees" value={search} onChange={event => { setSearch(event.target.value); setDestination(""); setConfirmed(false); }}/>
 <label className="mb-4 block text-sm font-medium">Destination employee<select className="mt-2 block min-h-11 w-full rounded-lg border border-border bg-card p-3" value={destination} onChange={event => { setDestination(event.target.value); setConfirmed(false); }}><option value="">Select an active employee</option>{employees.map(row => <option key={row.id} value={row.id}>{row.name}{row.code ? ` (${row.code})` : ""}</option>)}</select></label>
 <FormField label="Transfer reason (optional)" maxLength={1000} value={reason} onChange={event => setReason(event.target.value)}/>
 <p className="my-3 text-sm">You are transferring {records.length} records to {employees.find(row => row.id === destination)?.name ?? "the selected employee"}. Their ownership will change immediately.</p>
 <label className="mb-5 flex items-start gap-2 text-sm"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)}/>I confirm this transfer and the selected destination.</label>
 <div className="flex flex-wrap gap-3"><Button loading={busy} disabled={!destination || !confirmed || invalid} onClick={() => void submit()}>Confirm Transfer</Button><Button variant="secondary" disabled={busy} onClick={onClose}>Cancel</Button></div></Modal>;
}
