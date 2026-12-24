import { CompactText } from "@/components/tables/CompactText";
import "@/features/daily_operations/management-ui.css";
import { WhatsAppAction } from "@/components/buttons/WhatsAppAction";
import { StaffAddCustomer } from "@/features/customer/pages/StaffAddCustomer";
import { Modal } from "@/components/overlays/Modal";
import { TransferTools, TransferRowAction } from "@/features/employee_transfers/TransferTools";
import { DocumentCollectionPage } from "./DocumentCollectionPage";
import { BulkUploadModal } from "@/features/bulk_import/BulkUploadModal";
import { BulkAssignmentModal, type AssignmentResult } from "@/features/leads/components/BulkAssignmentModal";
import { useEffect, useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { ActionButton } from "@/components/tables/ActionButton";
import { Badge, StatusBadge } from "@/components/badges/Badge";
import { Button, BUTTON_BASE_CLASSES, BUTTON_SIZE_CLASSES, BUTTON_VARIANT_CLASSES } from "@/components/buttons/Button";
import { ColumnsMenu, type ColumnOption } from "@/components/tables/ColumnsMenu";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { EmptyState } from "@/components/layout/EmptyState";
import { Pagination } from "@/components/tables/Pagination";
import { Table, TableBody, TableHead, TableHeadRow, TableRow, Td, Th } from "@/components/tables/DataTable";
import { usePermissions } from "@/features/access_control/usePermissions";
import { useListDelete } from "@/features/bin/useListDelete";
import { GenerateLinkModal } from "@/features/leads/components/GenerateLinkModal";
import { FollowUpModal } from "@/features/leads/components/FollowUpModal";
import { MoveApplicationToLoanManagementModal } from "@/features/leads/components/MoveApplicationToLoanManagementModal";
import { UpdateStageModal } from "@/features/leads/components/UpdateStageModal";
import {
  ASSIGNED_SENTINEL,
  SELF_SENTINEL,
  UNASSIGNED_SENTINEL,
  exportLeadsCsvUrl,
  listLeads,
  type LeadListItem,
} from "@/features/leads/api";
import { getErrorMessage } from "@/features/leads/errors";
import { leadSourcesApi, type NamedMasterData } from "@/features/system_settings/api";
import { getAccessToken } from "@/shared/api/client";
import { followUpTone, formatISTDate, formatISTDateTime, formatISTTime } from "@/shared/dateFormat";
import { Icon } from "@/theme/icons";
import "./leads-reference.css";

// Leads (including Meta Lead Ads, which arrive via a server-side webhook the browser
// has no way to be pushed by) must appear without the user pressing refresh. This
// project has no WebSocket/SSE infrastructure anywhere yet (see DashboardPage's own
// `refreshIntervalMs`/`setInterval` widget-refresh for the established precedent) — a
// short poll on the first page is the same "reuse existing architecture" tradeoff,
// scoped to the fastest end of a deliberately-chosen 10-15s range rather than a full new
// realtime transport for a single-tenant, low-volume-webhook CRM.
const POLL_INTERVAL_MS = 15_000;

export type LeadTab = "fresh" | "my" | "document_collection" | "rejected" | "assigned";

// Query params per tab (decision 125) — mirrors the exact scoping
// `LeadService._scope_query`/`get_tab_counts` use, so a tab's list and its own count
// badge can never disagree. See backend/app/features/leads/service.py.
const TAB_QUERY: Record<LeadTab, { assigned_to?: string; stage?: string; exclude_stage?: string }> = {
  fresh: { assigned_to: UNASSIGNED_SENTINEL, stage: "fresh" },
  my: { assigned_to: SELF_SENTINEL, stage: "assigned" },
  document_collection: { stage: "document_collection" },
  rejected: { stage: "rejected" },
  assigned: { assigned_to: ASSIGNED_SENTINEL, exclude_stage: "rejected" },
};

const TAB_META: Record<LeadTab, { title: string; description: string; emptyTitle: string; emptyDescription: string }> = {
  fresh: {
    title: "Fresh Leads",
    description: "Newly captured leads from every source, waiting to be assigned.",
    emptyTitle: "You haven't created any leads yet",
    emptyDescription: "Create your first lead to begin tracking a prospect through to a loan or insurance application.",
  },
  my: {
    title: "My Leads",
    description: "Leads currently assigned to you.",
    emptyTitle: "No leads assigned to you yet",
    emptyDescription: "Leads assigned to you — by yourself or by another team member — will appear here.",
  },
  document_collection: {
    title: "Document Collection",
    description: "Leads currently collecting application documents.",
    emptyTitle: "No leads in Document Collection",
    emptyDescription: "Move a lead here from My Leads once you're ready to start collecting documents.",
  },
  rejected: {
    title: "Rejected",
    description: "Leads that were explicitly rejected, kept for reporting and audit.",
    emptyTitle: "No rejected leads",
    emptyDescription: "Rejected leads will appear here once a lead is rejected from My Leads.",
  },
  assigned: {
    title: "Assigned",
    description: "Every lead currently assigned to an employee.",
    emptyTitle: "No leads assigned yet",
    emptyDescription: "Assigned leads will appear here once someone assigns a new lead to an employee.",
  },
};

const ALL_OPTIONAL_COLUMNS: ColumnOption[] = [
  { key: "mobile", label: "Mobile" },
  { key: "source", label: "Source" },
  { key: "product", label: "Product" },
  { key: "assigned_to", label: "Assigned To" },
  { key: "status", label: "Status" },
  { key: "created_at", label: "Created On" },
];

function formatDateTime(iso: string): { date: string; time: string } {
  return { date: formatISTDate(iso), time: formatISTTime(iso) };
}

function NextFollowUp({ iso }: { iso: string | null }) {
  const tone = followUpTone(iso);
  if (!iso || !tone) return <span className="text-text/40">—</span>;
  return <Badge tone={tone}>{formatISTDate(iso)}</Badge>;
}

// Plain `<a href>` can't carry the Bearer token (see shared/api/client.ts:getAccessToken)
// — CSV export needs a real authenticated fetch + blob download instead.
async function downloadLeadsCsv(setError: (msg: string | null) => void) {
  setError(null);
  try {
    const token = getAccessToken();
    const response = await fetch(exportLeadsCsvUrl(), {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!response.ok) throw new Error("Export failed");
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "leads.csv";
    link.click();
    URL.revokeObjectURL(url);
  } catch {
    setError("Couldn't export leads. Please try again.");
  }
}

export function LeadListPage({ tab }: { tab: LeadTab }) {
  return tab === "document_collection" ? <DocumentCollectionPage /> : <UngroupedLeadListPage tab={tab} />;
}

function UngroupedLeadListPage({ tab }: { tab: LeadTab }) {
  const { can, isOwner } = usePermissions();
  const canBulkAssign = tab === "fresh" ? can("leads:leads", "assign") : tab === "document_collection" && isOwner;
  const [assignmentSelection, setAssignmentSelection] = useState<Set<string>>(new Set());
  const [assignmentIds, setAssignmentIds] = useState<string[] | null>(null);
  const [assignmentResult, setAssignmentResult] = useState<AssignmentResult | null>(null);
  const [showBulk, setShowBulk] = useState(false);
  const [addingCustomer, setAddingCustomer] = useState(false);
  const canCreate = can("leads:leads", "create");
  const canView = can("leads:leads", "view");
  const canEdit = can("leads:leads", "edit");
  const canReject = can("leads:leads", "reject");
  const canExport = can("leads:leads", "export");
  const { refreshCounts } = useOutletContext<{ refreshCounts: () => void }>();
  const [reloadKey, setReloadKey] = useState(0);
  // Owner-only delete + bulk delete into the centralized Bin. `del.enabled` is false for
  // every non-Owner, so the checkbox column and Delete buttons never render for them
  // (and the /bin API 403s them regardless). Lead-less rows (Applications, not Leads)
  // are excluded — they have no Lead record to delete.
  const del = useListDelete("leads", () => {
    setReloadKey((k) => k + 1);
    refreshCounts();
  });
  const clearDeleteSelection = del.clear;
  const [items, setItems] = useState<LeadListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [search, setSearch] = useState("");
  const [productCategory, setProductCategory] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [sources, setSources] = useState<NamedMasterData[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [linkModalLead, setLinkModalLead] = useState<LeadListItem | null>(null);
  const [followUpLead, setFollowUpLead] = useState<LeadListItem | null>(null);
  const [updateStageLead, setUpdateStageLead] = useState<LeadListItem | null>(null);

  const showAssignedTo = tab === "fresh" || tab === "my" || tab === "document_collection" || tab === "assigned";
  const showNextFollowUp = tab === "fresh" || tab === "my" || tab === "assigned";
  const showRejectedColumns = tab === "rejected";
  const showAssignedColumns = tab === "assigned";
  // Phase 3 (decision 127) — Application status (Pending/Submitted), Document
  // Collection only; read-only enrichment from the existing Application entity.
  const showApplicationStatus = tab === "document_collection";

  const menuColumns = [
    ...(tab === "fresh" ? [{ key: "code", label: "Lead Code" }, { key: "name", label: "Customer Name" }] : []),
    ...(showAssignedTo ? ALL_OPTIONAL_COLUMNS : ALL_OPTIONAL_COLUMNS.filter((c) => c.key !== "assigned_to")),
  ];
  const [visibleColumns, setVisibleColumns] = useState<Set<string>>(() => new Set(ALL_OPTIONAL_COLUMNS.map((c) => c.key)));
  const toggleColumn = (key: string) =>
    setVisibleColumns((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  const isVisible = (key: string) => visibleColumns.has(key);
  const columnCount =
    (tab === "fresh" ? 1 : 3) +
    (del.enabled || canBulkAssign ? 1 : 0) +
    menuColumns.filter((c) => isVisible(c.key)).length +
    (showNextFollowUp ? 1 : 0) +
    (showRejectedColumns ? 3 : 0) +
    (showAssignedColumns ? 2 : 0) +
    (showApplicationStatus ? 1 : 0);

  useEffect(() => {
    leadSourcesApi
      .list()
      .then((all) => setSources(all.filter((s) => s.status === "active")))
      .catch(() => setSources([]));
  }, []);

  const hasFilters = Boolean(search || productCategory || sourceId);

  const load = (opts: { silent?: boolean } = {}) => {
    if (!opts.silent) setIsLoading(true);
    listLeads({
      page,
      page_size: pageSize,
      search: search || undefined,
      product_category: productCategory || undefined,
      source_id: sourceId || undefined,
      ...TAB_QUERY[tab],
    })
      .then((res) => {
        const nextTotal = res.pagination?.total ?? res.data.length;
        // Deleting the last row on a page can leave the current page out of range —
        // snap back to the last valid page (the deps-driven effect refetches).
        const lastPage = Math.max(1, Math.ceil(nextTotal / pageSize));
        if (page > lastPage) {
          setPage(lastPage);
          return;
        }
        setItems(res.data);
        setTotal(nextTotal);
      })
      .catch((err) => {
        // A poll tick failing (a momentary network blip) shouldn't blow away an
        // already-visible, still-valid list with an error banner — only the initial,
        // user-visible load surfaces a failure.
        if (!opts.silent) setError(getErrorMessage(err));
      })
      .finally(() => {
        if (!opts.silent) setIsLoading(false);
      });
  };

  useEffect(load, [page, pageSize, search, productCategory, sourceId, tab, reloadKey]);

  // New leads (Meta Lead Ads webhooks land server-side, with nothing to push the
  // browser) must appear without a manual refresh — silently re-fetch the current view
  // in the background. Only polls the first, unfiltered page: a poll tick re-running
  // for whatever page/search/filter the user has open would otherwise yank them back to
  // page 1 results while they're mid-review of an older page.
  useEffect(() => {
    if (page !== 1 || hasFilters) return;
    const interval = window.setInterval(() => load({ silent: true }), POLL_INTERVAL_MS);
    return () => window.clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, pageSize, search, productCategory, sourceId, tab]);

  const clearFilters = () => {
    setSearch("");
    setProductCategory("");
    setSourceId("");
    setPage(1);
  };
  useEffect(() => { setAssignmentSelection(new Set()); clearDeleteSelection(); setAssignmentResult(null); }, [page, pageSize, search, productCategory, sourceId, tab, clearDeleteSelection]);
  const selectedRecordIds = [...new Set(items.filter(row => assignmentSelection.has(row.id)).map(row => tab === "document_collection" ? row.application_id : row.id).filter((id): id is string => Boolean(id)))];
  const selected = (id: string) => canBulkAssign ? assignmentSelection.has(id) : del.isSelected(id);
  const toggleSelection = (row: LeadListItem) => {
    if (canBulkAssign) setAssignmentSelection(previous => { const next = new Set(previous); if (next.has(row.id)) next.delete(row.id); else next.add(row.id); return next; });
    if (del.enabled && !row.is_lead_less) del.toggle(row.id);
  };
  const selectAllIds = items.filter(row => canBulkAssign ? tab === "fresh" || Boolean(row.application_id) : !row.is_lead_less).map(row => row.id);

  const refreshAfterAction = () => {
    load({ silent: true });
    refreshCounts();
  };

  const deletableIds = items.filter((l) => !l.is_lead_less).map((l) => l.id);

  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const meta = TAB_META[tab];

  return (
    <div className={tab === "fresh" ? "leads-reference-page leads-fresh" : tab === "rejected" ? "crm-management crm-rejected" : undefined}>
    <TransferTools onTransferred={refreshAfterAction} toolbarTargetId={tab === "fresh" ? "fresh-transfer-toolbar" : undefined}>
    <div className="min-h-screen bg-background">
      {showBulk && <BulkUploadModal kind="leads" onClose={() => setShowBulk(false)} onImported={refreshAfterAction} />}
      {assignmentIds && <BulkAssignmentModal collection={tab === "document_collection" ? "applications" : "leads"} ids={assignmentIds} onClose={() => setAssignmentIds(null)} onDone={result => {
        setAssignmentResult(result); setAssignmentIds(null);
        const completed = new Set(result.results.filter(row => row.status === "assigned").map(row => row.id));
        const remaining = items.filter(row => assignmentSelection.has(row.id) && !completed.has(tab === "document_collection" ? row.application_id ?? "" : row.id));
        setAssignmentSelection(new Set(remaining.map(row => row.id))); del.clear();
        for (const row of remaining) if (!row.is_lead_less && del.enabled) del.toggle(row.id);
        refreshAfterAction();
      }} />}
      <div className="leads-page-content p-6">
        <ErrorBanner message={error} />
        <ErrorBanner message={del.error} />
        {del.bulkBar}
        {canBulkAssign && selectedRecordIds.length > 0 && <div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-primary/20 bg-primary/5 p-3 text-sm">
          <strong>{selectedRecordIds.length} {tab === "document_collection" ? "Applications" : "Leads"} Selected</strong>
          <Button size="sm" onClick={() => setAssignmentIds(selectedRecordIds)}>Assign Selected</Button>
          <Button size="sm" variant="secondary" onClick={() => { setAssignmentSelection(new Set()); del.clear(); }}>Clear Selection</Button>
        </div>}
        {assignmentResult && <div role="status" className="mb-4 rounded-xl border border-border bg-card p-3 text-sm"><p>Successfully assigned: {assignmentResult.assigned} · Skipped: {assignmentResult.skipped} · Failed: {assignmentResult.failed}</p>
          <ul>{assignmentResult.results.filter(row => row.status !== "assigned").map(row => <li key={row.id} className="break-all">{row.id}: {row.reason}</li>)}</ul>
        </div>}

        <div className="leads-main-card bg-card border border-border rounded-card shadow-card overflow-hidden">
          <div className="leads-toolbar-card">
          <div className="leads-page-heading p-6 flex flex-wrap items-start justify-between gap-4">
            <div className="flex items-start gap-3.5">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-primary/10 text-primary">
                <Icon name="leads" className="h-5 w-5" />
              </span>
              <div>
                <h1 className="text-lg font-bold text-text">{meta.title}</h1>
                <p className="text-sm text-textSecondary mt-0.5">{meta.description}</p>
              </div>
            </div>
            <div className="leads-heading-actions flex flex-wrap items-center gap-3">
              {canExport && (
                <Button
                  variant="secondary"
                  size="sm"
                  icon={<Icon name="download" className="h-4 w-4 text-textSecondary" />}
                  onClick={() => downloadLeadsCsv(setError)}
                >
                  Export
                </Button>
              )}
              {(tab === "fresh" || tab === "my") && canCreate && can("customer:customers", "create") && can("customer:customers", "view") && <Button size="sm" onClick={() => setAddingCustomer(true)}>+ Add Customer</Button>}
              {canCreate && <Button variant="secondary" size="sm" onClick={() => setShowBulk(true)}>Bulk Upload</Button>}
              {canCreate && (
                <Link
                  to="/leads/new"
                  className={`${BUTTON_BASE_CLASSES} ${BUTTON_VARIANT_CLASSES.primary} ${BUTTON_SIZE_CLASSES.sm}`}
                >
                  <Icon name="plus" className="h-4 w-4" />
                  Create Lead
                </Link>
              )}
            </div>
          </div>

          <div className="leads-filter-row px-6 pb-6 flex flex-wrap items-center gap-3">
            <div className="relative flex-1 min-w-[240px] max-w-sm">
              <Icon name="search" className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-textSecondary" />
              <input
                type="text"
                placeholder="Search by name, code, mobile, email…"
                value={search}
                onChange={(e) => {
                  setPage(1);
                  setSearch(e.target.value);
                }}
                className="w-full rounded-xl border border-border pl-9 pr-3.5 py-2.5 text-sm transition-colors focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary"
              />
            </div>
            <select
              value={productCategory}
              onChange={(e) => {
                setPage(1);
                setProductCategory(e.target.value);
              }}
              className="rounded-xl border border-border px-3.5 py-2.5 text-sm bg-card transition-colors focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary"
            >
              <option value="">All Products</option>
              <option value="loan">Loan</option>
              <option value="insurance">Insurance</option>
            </select>
            <select
              value={sourceId}
              onChange={(e) => {
                setPage(1);
                setSourceId(e.target.value);
              }}
              className="rounded-xl border border-border px-3.5 py-2.5 text-sm bg-card transition-colors focus:outline-none focus:ring-2 focus:ring-primary/30 focus:border-primary"
            >
              <option value="">All Sources</option>
              {sources.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            {tab === "fresh" && <div id="fresh-transfer-toolbar" className="leads-transfer-slot" />}
            <div className="leads-columns ml-auto">
              <ColumnsMenu columns={menuColumns} visible={visibleColumns} onToggle={toggleColumn} />
            </div>
          </div>
          </div>

          <div className="leads-table-scroll overflow-x-auto">
            <Table>
              <TableHead>
                <TableHeadRow>
                  {(del.enabled || canBulkAssign) && (
                    <Th className="w-10">
                      <input
                        type="checkbox"
                        aria-label="Select all"
                        className="accent-primary"
                        checked={selectAllIds.length > 0 && selectAllIds.every(selected)}
                        disabled={isLoading || selectAllIds.length === 0}
                        onChange={() => { if (!canBulkAssign) { del.toggleAll(deletableIds); return; } const all = selectAllIds.every(selected); setAssignmentSelection(all ? new Set() : new Set(selectAllIds)); del.clear(); if (!all && del.enabled) for (const row of items) if (selectAllIds.includes(row.id) && !row.is_lead_less) del.toggle(row.id); }}
                      />
                    </Th>
                  )}
                  {(tab !== "fresh" || isVisible("code")) && <Th>Code</Th>}
                  {(tab !== "fresh" || isVisible("name")) && <Th>Name</Th>}
                  {isVisible("mobile") && <Th>Mobile</Th>}
                  {isVisible("source") && <Th>Source</Th>}
                  {isVisible("product") && <Th>Product</Th>}
                  {showAssignedTo && isVisible("assigned_to") && <Th>Assigned To</Th>}
                  {showAssignedColumns && <Th>Assigned By</Th>}
                  {showAssignedColumns && <Th>Assigned On</Th>}
                  {showRejectedColumns && <Th>Rejected By</Th>}
                  {showRejectedColumns && <Th>Rejected On</Th>}
                  {showRejectedColumns && <Th>Reason</Th>}
                  {showNextFollowUp && <Th>Next Follow Up</Th>}
                  {showApplicationStatus && <Th>Status</Th>}
                  {isVisible("status") && <Th>Status</Th>}
                  {isVisible("created_at") && <Th>Created On</Th>}
                  <Th>Actions</Th>
                </TableHeadRow>
              </TableHead>
              <TableBody>
                {isLoading && (
                  <tr>
                    <Td colSpan={columnCount} className="text-center text-text/50 py-6">
                      Loading…
                    </Td>
                  </tr>
                )}
                {!isLoading && items.length === 0 && (
                  <tr>
                    <td colSpan={columnCount}>
                      {hasFilters ? (
                        <EmptyState
                          icon="search"
                          title="No leads match your filters"
                          description="Try a different search term or clear the filters."
                          secondaryAction={{ label: "Clear filters", onClick: clearFilters }}
                        />
                      ) : (
                        <EmptyState
                          icon="leads"
                          title={meta.emptyTitle}
                          description={meta.emptyDescription}
                          primaryAction={tab === "fresh" && canCreate ? { label: "Create Lead", to: "/leads/new" } : undefined}
                        />
                      )}
                    </td>
                  </tr>
                )}
                {items.map((lead) => {
                  const created = formatDateTime(lead.created_at);
                  return (
                    <TableRow key={lead.id} className={(del.enabled || canBulkAssign) && selected(lead.id) ? "leads-selected-row" : undefined}>
                      {(del.enabled || canBulkAssign) && (
                        <Td>
                          {(!lead.is_lead_less || canBulkAssign) && (
                            <input
                              type="checkbox"
                              aria-label={`Select ${lead.lead_code}`}
                              className="accent-primary"
                              checked={selected(lead.id)}
                              disabled={lead.is_lead_less && !lead.application_id}
                              onChange={() => toggleSelection(lead)}
                            />
                          )}
                        </Td>
                      )}
                      {(tab !== "fresh" || isVisible("code")) && <Td className="whitespace-nowrap">
                        {lead.is_lead_less ? (
                          // Production fix "DC vs LM" — a Lead-less row has no Lead to
                          // view; its own Application page is the only real detail view.
                          <Link
                            to={`/applications/${lead.application_id}?from=document-collection`}
                            className="text-primary font-medium hover:underline"
                          >
                            {lead.lead_code}
                          </Link>
                        ) : (
                          <Link to={`/leads/${lead.id}`} className="text-primary font-medium hover:underline">
                            {lead.lead_code}
                          </Link>
                        )}
                        {lead.is_potential_duplicate && (
                          <span className="ml-2 inline-block rounded-full bg-warning/10 text-warning text-xs px-2 py-0.5">Possible duplicate</span>
                        )}
                      </Td>}
                      {(tab !== "fresh" || isVisible("name")) && <Td className="font-semibold text-text">{lead.full_name}</Td>}
                      {isVisible("mobile") && (
                        <Td className={tab === "fresh" ? "relative" : undefined}>
                          {tab === "fresh" && !isVisible("name") && <span className="sr-only">{lead.full_name}</span>}
                          <span className="inline-flex items-center gap-1.5 text-text">
                            <Icon name="phone" className="h-3.5 w-3.5 text-textSecondary" />
                            {lead.mobile}
                          </span>
                        </Td>
                      )}
                      {isVisible("source") && (
                        <Td>
                          <Badge tone="info">{lead.source_name}</Badge>
                        </Td>
                      )}
                      {isVisible("product") && <Td>{lead.product_name}</Td>}
                      {showAssignedTo && isVisible("assigned_to") && <Td>{lead.assigned_to_name || "—"}</Td>}
                      {showAssignedColumns && <Td>{lead.assigned_by_name || "—"}</Td>}
                      {showAssignedColumns && <Td>{lead.assigned_at ? formatISTDate(lead.assigned_at) : "—"}</Td>}
                      {showRejectedColumns && <Td>{lead.rejected_by_name || "—"}</Td>}
                      {showRejectedColumns && <Td>{lead.rejected_at ? formatISTDate(lead.rejected_at) : "—"}</Td>}
                      {showRejectedColumns && <Td><CompactText text={lead.rejected_reason || "—"} /></Td>}
                      {showNextFollowUp && (
                        <Td>
                          <NextFollowUp iso={lead.next_follow_up_date} />
                        </Td>
                      )}
                      {showApplicationStatus && (
                        <Td>
                          {lead.application_status === "submitted" ? (
                            <StatusBadge status="submitted" label="Submitted" />
                          ) : (
                            <StatusBadge status="pending" label="Pending" />
                          )}
                          {tab === "document_collection" && lead.submission_source && lead.submission_source !== "unknown" && (
                            <span className="block text-xs text-text/60" title={lead.submitted_at ? `Submitted: ${formatISTDateTime(lead.submitted_at)}` : undefined}>
                              {lead.submission_source === "secure_link" ? (lead.submitted_at ? "Secure link submission" : "Secure link") : lead.submission_source === "staff_assisted" ? "Staff assisted" : (lead.submitted_at ? "Customer submitted" : "Self service")}
                            </span>
                          )}
                          {tab === "document_collection" && lead.submitted_at && <time className="block text-xs text-text/60" dateTime={lead.submitted_at}>{formatISTDateTime(lead.submitted_at)}</time>}
                        </Td>
                      )}
                      {isVisible("status") && (
                        <Td>
                          <StatusBadge status={lead.status} />
                        </Td>
                      )}
                      {isVisible("created_at") && (
                        <Td>
                          <div className="flex items-center gap-1.5 text-text">
                            <Icon name="calendar" className="h-3.5 w-3.5 text-textSecondary shrink-0" />
                            <div>
                              <div>{created.date}</div>
                              <div className="text-2xs text-textSecondary">{created.time}</div>
                            </div>
                          </div>
                        </Td>
                      )}
                      <Td>
                        <div className="lead-row-actions flex items-center gap-2">
                          {/* Document Collection's View opens the existing, unmodified
                              staff Application page (spec §20) once one exists — the
                              same real Accept/Reject/Re-upload/version-history flow
                              every other Application entry point already uses (decision
                              127). Falls back to the Lead's own details page when the
                              customer hasn't used Generate Link yet — there's nothing
                              else to show. */}
                          {(tab === "fresh" || tab === "my") && <TransferRowAction entity={lead.is_lead_less ? "application" : "lead"} recordId={lead.id} code={lead.lead_code} />}
                          {canView && <ActionButton
                            iconOnly={tab === "fresh" || tab === "rejected"}
                            to={
                              tab === "document_collection" && lead.application_id
                                ? `/applications/${lead.application_id}?from=document-collection`
                                : `/leads/${lead.id}`
                            }
                            variant="view"
                          />}
                          {/* Production fix "DC vs LM" — a Lead-less row has no Lead to
                              generate a link for, edit, or follow up on; its only real
                              action is Update (Move to Loan Management). */}
                          {!lead.is_lead_less && tab !== "rejected" && canEdit && <ActionButton iconOnly={tab === "fresh"} variant="link" onClick={() => setLinkModalLead(lead)} />}
                          {!lead.is_lead_less && (tab === "fresh" || tab === "my") && canEdit && (
                            <ActionButton iconOnly={tab === "fresh"} variant="followup" onClick={() => setFollowUpLead(lead)} />
                          )}
                          {/* A Lead-less row's only "Update" action is Move to Loan
                              Management — there's no Reject/financial-assessment
                              concept for it, so it's gated on canEdit alone. */}
                          {tab === "document_collection" && lead.is_lead_less && lead.product_category === "loan" && canEdit && (
                            <ActionButton variant="update" onClick={() => setUpdateStageLead(lead)} />
                          )}
                          {!lead.is_lead_less && (tab === "my" || tab === "document_collection") && (canEdit || canReject) && (
                            <ActionButton variant="update" onClick={() => setUpdateStageLead(lead)} />
                          )}
                          {!lead.is_lead_less && canEdit && tab !== "rejected" && (
                            <ActionButton iconOnly={tab === "fresh"} to={`/leads/${lead.id}`} state={{ startEditing: true }} variant="edit" />
                          )}
                          {(tab === "fresh" || tab === "my") && <WhatsAppAction mobile={lead.mobile} />}
                          {del.enabled && !lead.is_lead_less && (
                            <ActionButton iconOnly={tab === "fresh" || tab === "rejected"} variant="delete" onClick={() => del.requestDelete(lead.id)} />
                          )}
                        </div>
                      </Td>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        </div>

        <Pagination
          page={page}
          totalPages={totalPages}
          totalItems={total}
          pageSize={pageSize}
          itemLabel="leads"
          onPageChange={setPage}
          onPageSizeChange={(size) => {
            setPageSize(size);
            setPage(1);
          }}
        />
      </div>

      {linkModalLead && (
        <GenerateLinkModal leadId={linkModalLead.id} leadCode={linkModalLead.lead_code} onClose={() => setLinkModalLead(null)} />
      )}
      {followUpLead && (
        <FollowUpModal
          leadId={followUpLead.id}
          leadCode={followUpLead.lead_code}
          currentFollowUpDate={followUpLead.next_follow_up_date}
          onClose={() => {
            setFollowUpLead(null);
            refreshAfterAction();
          }}
          onSaved={refreshAfterAction}
        />
      )}
      {updateStageLead &&
        (updateStageLead.is_lead_less ? (
          <MoveApplicationToLoanManagementModal lead={updateStageLead} onClose={() => setUpdateStageLead(null)} onChanged={refreshAfterAction} />
        ) : (
          <UpdateStageModal lead={updateStageLead} onClose={() => setUpdateStageLead(null)} onChanged={refreshAfterAction} />
        ))}
      {addingCustomer && <Modal open size="lg" title="Add Customer" onClose={() => setAddingCustomer(false)}><StaffAddCustomer onCreated={() => {setAddingCustomer(false); refreshAfterAction();}}/></Modal>}
      {del.dialog}
    </div>
    </TransferTools>
    </div>
  );
}
