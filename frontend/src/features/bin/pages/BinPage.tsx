import { FormField } from "@/components/forms/FormField";
import { permanentlyDeleteRecord, previewAccountErasure, type AccountErasurePreview } from "../api";
import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { EmptyState } from "@/components/layout/EmptyState";
import { ConfirmDialog } from "@/components/overlays/ConfirmDialog";
import { Pagination } from "@/components/tables/Pagination";
import { Table, TableBody, TableHead, TableHeadRow, TableRow, Td, Th } from "@/components/tables/DataTable";
import {
  listBin,
  listDeletableResources,
  restoreRecord,
  type BinEntry,
  type DeletableResource,
} from "@/features/bin/api";
import { getErrorMessage } from "@/features/customer/errors";
import { formatISTDate } from "@/shared/dateFormat";
import { Icon } from "@/theme/icons";

// Centralized Bin (Owner-only — route-guarded by RequireOwner, and every /bin API call
// is Owner-gated server-side). Lists every soft-deleted business record with its module,
// stage, who deleted it and when, and its automatic permanent-deletion date (30 days
// after deletion). Restore returns the record — with all its data and relationships —
// to its module's normal lists.

export function BinPage() {
  const [entries, setEntries] = useState<BinEntry[]>([]);
  const [resources, setResources] = useState<DeletableResource[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [moduleFilter, setModuleFilter] = useState("");
  const [search, setSearch] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [purging, setPurging] = useState<BinEntry | null>(null);
  const [erasure, setErasure] = useState<AccountErasurePreview | null>(null);
  const [resultMessage, setResultMessage] = useState<string | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [typedDelete, setTypedDelete] = useState("");
  const [purgingBusy, setPurgingBusy] = useState(false);
  const [restoring, setRestoring] = useState<BinEntry | null>(null);

  useEffect(() => {
    let current = true;
    setErasure(null);
    if (purging?.resource_key !== "registered_customers") return;
    setPreviewBusy(true);
    previewAccountErasure(purging.id).then(value=>{if(current)setErasure(value);}).catch(err=>{if(current)setError(getErrorMessage(err));}).finally(()=>{if(current)setPreviewBusy(false);});
    return ()=>{current=false;};
  }, [purging]);

  useEffect(() => {
    listDeletableResources()
      .then(setResources)
      .catch(() => setResources([]));
  }, []);

  const load = () => {
    setIsLoading(true);
    listBin({ page, page_size: pageSize, module: moduleFilter || undefined, search: search || undefined })
      .then((res) => {
        setEntries(res.data);
        setTotal(res.pagination?.total ?? res.data.length);
      })
      .catch((err) => setError(getErrorMessage(err)))
      .finally(() => setIsLoading(false));
  };

  useEffect(load, [page, pageSize, moduleFilter, search]);

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const moduleLabels = useMemo(() => new Map(resources.map((r) => [r.key, r.module_label])), [resources]);

  const doRestore = async () => {
    if (!restoring) return;
    try {
      await restoreRecord(restoring.id);
      setRestoring(null);
      load();
    } catch (err) {
      setError(getErrorMessage(err));
      setRestoring(null);
    }
  };

  return (
    <div className="min-h-screen bg-background p-6">
      <ErrorBanner message={error} />
      {resultMessage && <p role="status" className="mb-4">{resultMessage}</p>}

      <div className="bg-card border border-border rounded-card shadow-card overflow-hidden">
        <div className="p-6 flex items-start gap-3.5">
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-danger/10 text-danger">
            <Icon name="trash" className="h-5 w-5" />
          </span>
          <div>
            <h1 className="text-lg font-bold text-text">Bin</h1>
            <p className="text-sm text-textSecondary mt-0.5">
              Deleted records have 30-day retention. Permanent removal remains subject to financial, compliance and dependency safeguards.
            </p>
          </div>
        </div>

        <div className="px-6 pb-6 flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[220px] max-w-sm">
            <Icon name="search" className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-textSecondary" />
            <input
              type="text"
              placeholder="Search by code or name…"
              value={search}
              onChange={(e) => {
                setPage(1);
                setSearch(e.target.value);
              }}
              className="w-full rounded-xl border border-border pl-9 pr-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary"
            />
          </div>
          <select
            value={moduleFilter}
            onChange={(e) => {
              setPage(1);
              setModuleFilter(e.target.value);
            }}
            className="rounded-xl border border-border px-3.5 py-2.5 text-sm bg-card focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary"
          >
            <option value="">All Modules</option>
            {resources.map((r) => (
              <option key={r.key} value={r.key}>
                {r.module_label}
              </option>
            ))}
          </select>
        </div>

        <div className="overflow-x-auto">
          <Table>
            <TableHead>
              <TableHeadRow>
                <Th>Record</Th>
                <Th>Module</Th>
                <Th>Stage</Th>
                <Th>Deleted By</Th>
                <Th>Deleted On</Th>
                <Th>Permanent Delete</Th>
                <Th>Actions</Th>
              </TableHeadRow>
            </TableHead>
            <TableBody>
              {isLoading && (
                <tr>
                  <Td colSpan={7} className="text-center text-text/50 py-6">
                    Loading…
                  </Td>
                </tr>
              )}
              {!isLoading && entries.length === 0 && (
                <tr>
                  <td colSpan={7}>
                    <EmptyState icon="trash" title="The Bin is empty" description="Deleted records will appear here." />
                  </td>
                </tr>
              )}
              {entries.map((e) => (
                <TableRow key={e.id}>
                  <Td>
                    <div className="font-medium text-text">{e.record_summary ?? e.record_code ?? "Deleted record"}</div>
                    {e.record_code && e.record_summary && <div className="text-xs text-textSecondary">{e.record_code}</div>}
                    {e.resource_key === "registered_customers" && <><div className="text-xs">{e.registered_mobile}</div><div className="text-xs">Applications in batch: {e.linked_applications ?? 0}; retained: {e.retained_applications ?? 0}</div></>}
                  </Td>
                  <Td>{moduleLabels.get(e.resource_key) ?? e.module_label}</Td>
                  <Td>{e.stage_label ?? "—"}</Td>
                  <Td>{e.deleted_by_name ?? e.deleted_by}</Td>
                  <Td>{formatISTDate(e.deleted_at)}</Td>
                  <Td>{formatISTDate(e.purge_at)}</Td>
                  <Td>
                    <Button size="sm" variant="secondary" onClick={() => setRestoring(e)}>
                      Restore
                    </Button>
                    <Button size="sm" variant="danger" className="ml-2" onClick={() => { setPurging(e); setTypedDelete(""); setError(null); }}>Permanently Delete</Button>
                  </Td>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </div>

      <Pagination
        page={page}
        totalPages={totalPages}
        totalItems={total}
        pageSize={pageSize}
        itemLabel="records"
        onPageChange={setPage}
        onPageSizeChange={(size) => {
          setPageSize(size);
          setPage(1);
        }}
      />

      <ConfirmDialog confirmDisabled={purgingBusy || (purging?.resource_key === "registered_customers" && (typedDelete !== "DELETE" || previewBusy || !erasure?.mobile_release_permitted))} open={purging !== null} title="Permanently delete this record?" message={`${purging?.record_summary ?? purging?.record_code ?? "This record"}: this cannot be undone. Protected financial or shared dependencies may require review.`} confirmLabel="Permanently Delete" confirmVariant="danger" onClose={() => { if (!purgingBusy) setPurging(null); }} onConfirm={async () => {
        if (!purging || purgingBusy) return;
        if (purging.resource_key === "registered_customers" && typedDelete !== "DELETE") { setError("Type DELETE before confirming permanent account deletion."); return; }
        setPurgingBusy(true);
        try { const result = purging.resource_key === "registered_customers" ? await permanentlyDeleteRecord(purging.id, typedDelete) : await permanentlyDeleteRecord(purging.id); if (purging.resource_key === "registered_customers") {
          if (!result.identity_erased || !result.mobile_released) throw new Error("Identity erasure/mobile release was not confirmed. Refresh and review the account.");
          setResultMessage(`Customer identity permanently deleted. Eligible applications erased: ${result.erased_applications ?? 0}. Protected records retained: ${result.protected_records_retained ?? 0}. Mobile number released.`);
        } setPurging(null); load(); if (result.files_pending) setError("Record removed. File cleanup is pending a safe retry."); }
        catch (err) { setError(getErrorMessage(err)); }
        finally { setPurgingBusy(false); }
      }}><ErrorBanner message={error} />{purging?.resource_key === "registered_customers" && <>{previewBusy && <p role="status">Checking all linked records...</p>}{erasure && <div className="my-3 text-sm"><p>{erasure.name} / {erasure.mobile}</p><p>Total linked applications: {erasure.counts.total}</p><p>Eligible applications for erasure: {erasure.eligible_applications}</p><p>Protected records requiring review: {erasure.protected_record_count ?? erasure.protected_records.length}</p><p>Mobile release: {erasure.mobile_release_permitted ? "Permitted after successful erasure" : "Blocked; identity and mobile remain reserved"}</p>{erasure.protected_records.map(reason=><p key={reason} className="mt-2">{reason}</p>)}</div>}<p className="my-3 text-sm">All associated applications, including earlier individual Bin entries, are assessed again inside the deletion transaction. Protected dependencies block identity erasure and mobile release.</p><FormField label="Type DELETE to permanently delete the registered account" value={typedDelete} autoComplete="off" onChange={event=>setTypedDelete(event.target.value)} /></>}</ConfirmDialog>
      <ConfirmDialog
        open={restoring !== null}
        title="Restore this record?"
        message={`${restoring?.record_code ?? restoring?.record_summary ?? "This record"} will be returned to ${
          restoring ? moduleLabels.get(restoring.resource_key) ?? restoring.module_label : "its module"
        } with all its data.`}
        confirmLabel="Restore"
        onConfirm={doRestore}
        onClose={() => setRestoring(null)}
      />
    </div>
  );
}
