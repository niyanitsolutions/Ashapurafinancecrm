import { BulkUploadModal } from "@/features/bulk_import/BulkUploadModal";
import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { CaseListPage, type CaseListExtraColumn } from "@/components/pages/CaseListPage";
import { usePermissions } from "@/features/access_control/usePermissions";
import { AddInsuranceLeadModal } from "@/features/insurance_management/components/AddInsuranceLeadModal";
import { listInsuranceCases, type InsuranceCaseListItem } from "@/features/insurance_management/api";
import { INSURANCE_PAYMENT_STATUS_LABELS, INSURANCE_STATUS_LABELS } from "@/features/insurance_management/statusControl";

function formatINR(value: number | null): string {
  return value == null ? "—" : `₹${value.toLocaleString("en-IN")}`;
}

// Payment tab only — Premium / Amount Paid / Balance / Payment Status columns, scoped to
// this one list rather than added to every Policy Leads tab.
const PAYMENT_COLUMNS: CaseListExtraColumn<InsuranceCaseListItem>[] = [
  { key: "premium_amount", label: "Premium", render: (c) => formatINR(c.premium_amount) },
  { key: "amount_paid", label: "Amount Paid", render: (c) => formatINR(c.amount_paid) },
  {
    key: "balance",
    label: "Balance",
    render: (c) => (c.premium_amount != null && c.amount_paid != null ? formatINR(c.premium_amount - c.amount_paid) : "—"),
  },
  {
    key: "payment_status",
    label: "Payment Status",
    render: (c) => (c.payment_status ? (INSURANCE_PAYMENT_STATUS_LABELS[c.payment_status] ?? c.payment_status) : "—"),
  },
];

export function InsuranceCaseListPage({ fixedStatus }: { fixedStatus?: string } = {}) {
  const isReEligible = fixedStatus === "re_eligible";
  const navigate = useNavigate();
  const { can, loading } = usePermissions();
  const resource = fixedStatus
    ? `insurance_management:applications.${fixedStatus}`
    : "insurance_management:applications";
  const canView = can(resource, "view");
  const canCreate = can(resource, "create");
  const [showBulk, setShowBulk] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [showAdd, setShowAdd] = useState(false);

  if (loading) return <p role="status" className="p-6">Loading permissions...</p>;
  if (!canView) return <Navigate to="/dashboard" replace />;

  return (
    <>
      {canCreate && (
        <div className="flex justify-end gap-2 px-6 pt-6">
          {(!fixedStatus || fixedStatus === "fresh_lead") && <Button variant="secondary" size="sm" onClick={() => setShowBulk(true)}>Bulk Upload</Button>}
          <Button size="sm" onClick={() => setShowAdd(true)}>
            + Add Insurance Lead
          </Button>
        </div>
      )}
      {showBulk && <BulkUploadModal kind="insurance" onClose={() => setShowBulk(false)} onImported={() => setRefreshKey((key) => key + 1)} />}
      <CaseListPage
        key={refreshKey}
        icon="insurance"
        entityLabel="Insurance"
        itemLabel="policy lead"
        detailBasePath="/insurance-cases"
        statusLabels={INSURANCE_STATUS_LABELS}
        fixedStatus={fixedStatus}
        showFollowUp={isReEligible}
        listFn={listInsuranceCases}
        refreshIntervalMs={15_000}
        extraColumns={fixedStatus === "payment" ? PAYMENT_COLUMNS : undefined}
        defaultDescription="Every insurance application moving from Fresh Lead through Policy Login to Policy Issued."
        reEligibleDescription="Rejected insurance cases that have become eligible to restart after their cooldown period."
        emptyStateDescription="An insurance policy lead is created when a customer submits an application, or by staff via + Add Insurance Lead."
        deleteResourceKey="insurance_cases"
      />
      {showAdd && (
        <AddInsuranceLeadModal
          onClose={() => setShowAdd(false)}
          onCreated={(created) => {
            setShowAdd(false);
            navigate(`/insurance-cases/${created.id}`);
          }}
        />
      )}
    </>
  );
}
