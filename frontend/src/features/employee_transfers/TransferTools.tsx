import { useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Button } from "@/components/buttons/Button";
import { apiRequest } from "@/shared/api/client";
import { TransferDialog } from "./TransferDialog";
import { TransferContext } from "./context";
import { base, eligibility, refKey, refOnly, type Eligible, type Ref } from "./api";
export function TransferTools({ children, onTransferred, toolbarTargetId }: {
    children: ReactNode;
    onTransferred: () => void;
    toolbarTargetId?: string;
}) {
    const [toolbarTarget, setToolbarTarget] = useState<HTMLElement | null>(null);
    useEffect(() => { setToolbarTarget(toolbarTargetId ? document.getElementById(toolbarTargetId) : null); }, [toolbarTargetId]);
    const [employee, setEmployee] = useState(false);
    const [refs, setRefs] = useState<Record<string, Ref>>({});
    const [eligible, setEligible] = useState<Record<string, Eligible>>({});
    const [selected, setSelected] = useState<Set<string>>(new Set());
    const [dialog, setDialog] = useState<Ref[] | null>(null);
    const [notice, setNotice] = useState("");
    const [revision, setRevision] = useState(0);
    const [eligibilityError, setEligibilityError] = useState<string | null>(null);
    useEffect(() => { let active = true; apiRequest<{
        employee_id: string | null;
        can_transfer?: boolean;
    }>(`${base}/identity`).then(row => { if (active)
        setEmployee(row.can_transfer ?? Boolean(row.employee_id)); }).catch(() => { }); return () => { active = false; }; }, []);
    const register = useCallback((record: Ref) => { const key = refKey(record); setRefs(old => old[key] ? old : { ...old, [key]: refOnly(record) }); return () => { setRefs(old => { const next = { ...old }; delete next[key]; return next; }); setSelected(old => { const next = new Set(old); next.delete(key); return next; }); }; }, []);
    useEffect(() => { const refresh = () => setRevision(value => value + 1); const timer = window.setInterval(refresh, 15000); window.addEventListener("focus", refresh); window.addEventListener("afs-work-transfer-changed", refresh); return () => { window.clearInterval(timer); window.removeEventListener("focus", refresh); window.removeEventListener("afs-work-transfer-changed", refresh); }; }, []);
    const signature = JSON.stringify(Object.values(refs).sort((a, b) => refKey(a).localeCompare(refKey(b))));
    useEffect(() => {
        if (!employee || signature === "[]") return;
        let active = true;
        // Row registration and StrictMode mounts settle before one bounded request.
        const timer = window.setTimeout(() => {
            setEligibilityError(null);
            const rows: Ref[] = JSON.parse(signature);
            void (async () => {
                const values: Eligible[] = [];
                for (let i = 0; active && i < rows.length; i += 100) values.push(...await eligibility(rows.slice(i, i + 100)));
                if (active) setEligible(Object.fromEntries(values.map(row => [`${row.requested_entity}:${row.requested_id}`, row])));
            })().catch(err => {
                if (active) { setEligible({}); setEligibilityError(err instanceof Error ? err.message : "Unable to check transfer eligibility."); }
            });
        }, 150);
        return () => { active = false; window.clearTimeout(timer); };
    }, [employee, signature, revision]);
    const toggle = (key: string) => setSelected(old => { const next = new Set(old); if (next.has(key))
        next.delete(key);
    else if (next.size < 100)
        next.add(key); return next; });
    const toolbar = employee && Object.values(eligible).some(row => row.eligible) ? <div data-transfer-toolbar className="m-4 flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card p-3 text-sm"><label className="flex items-center gap-2"><input type="checkbox" checked={selected.size > 0 && Object.entries(eligible).filter(([, row]) => row.eligible).slice(0, 100).every(([key]) => selected.has(key))} onChange={() => setSelected(selected.size ? new Set() : new Set(Object.entries(eligible).filter(([, row]) => row.eligible).slice(0, 100).map(([key]) => key)))}/>Select eligible records for transfer (maximum 100)</label><Button variant="secondary" disabled={!selected.size} onClick={() => setDialog([...selected].map(key => refs[key]))}>Bulk Transfer ({selected.size})</Button>{selected.size > 0 && <Button variant="ghost" onClick={() => setSelected(new Set())}>Clear Transfer Selection</Button>}</div> : null;
    return <TransferContext.Provider value={{ register, eligible, selected, toggle, open: setDialog }}>
 {toolbarTarget ? createPortal(toolbar, toolbarTarget) : toolbar}
 {eligibilityError && <div role="alert" className="mx-4 my-3 text-sm text-danger">{eligibilityError} <Button variant="secondary" size="sm" onClick={() => setRevision(value => value + 1)}>Retry eligibility</Button></div>}
 {notice && <p role="status" className="mx-4 my-3 text-sm text-green-800">{notice}</p>}{children}
 {dialog && <TransferDialog records={dialog} onClose={() => setDialog(null)} onDone={count => { setDialog(null); setSelected(new Set()); setNotice(`${count} records transferred successfully.`); setRevision(value => value + 1); onTransferred(); }}/>}
 </TransferContext.Provider>;
}
export function TransferRowAction({ entity, recordId, code }: {
    entity: Ref["entity"];
    recordId: string;
    code: string;
}) {
    const { register, eligible, selected, toggle, open } = useContext(TransferContext);
    const key = `${entity}:${recordId}`;
    useEffect(() => register({ entity, record_id: recordId }), [register, entity, recordId]);
    if (!eligible[key]?.eligible)
        return null;
    return <span className="inline-flex items-center gap-2"><input type="checkbox" aria-label={`Select ${code} for transfer`} checked={selected.has(key)} disabled={!selected.has(key) && selected.size >= 100} onChange={() => toggle(key)}/><Button size="sm" variant="secondary" onClick={() => open([{ entity, record_id: recordId }])}>Transfer</Button></span>;
}
