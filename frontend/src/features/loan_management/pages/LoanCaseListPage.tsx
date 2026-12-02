import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { useState } from "react";
import { Navigate } from "react-router-dom";
import { CaseListPage, type CaseListExtraColumn } from "@/components/pages/CaseListPage";
import { usePermissions } from "@/features/access_control/usePermissions";
import { getLoanCase, listLoanCases, type LoanCaseDetail, type LoanCaseListItem } from "@/features/loan_management/api";
import { ReEligibleUpdateModal } from "@/features/loan_management/components/ReEligibleUpdateModal";
import { UpdateLoanCaseModal } from "@/features/loan_management/components/UpdateLoanCaseModal";
import { LOAN_STATUS_LABELS } from "@/features/loan_management/constants";

const TERMINAL_STATUSES = new Set(["disbursed", "rejected"]);

const EXTRA_COLUMNS: CaseListExtraColumn<LoanCaseListItem>[] = [
  { key: "selected_bank", label: "Selected Bank", render: (c) => c.selected_bank_name || "—" },
  { key: "approved_amount", label: "Approved Amount", render: (c) => (c.approved_amount != null ? `₹${c.approved_amount.toLocaleString("en-IN")}` : "—") },
];

// Decision #132: View opens the canonical read-only detail page at
// `/loan-management/cases/:id` — NOT the legacy `/loan-cases/:id` back-compat alias, so
// Loan Management's own UI never round-trips through the old route. Update opens the
// same stage-aware modal used from the detail page, directly from the list row — no
// separate update route/page. Re-Eligible Case Management enhancement: the Re-Eligible
// tab opens a dedicated modal (status dropdown + follow-up + grouped history) instead.
export function LoanCaseListPage({ fixedStatus }: { fixedStatus?: string } = {}) {
  const { can, loading } = usePermissions();
  const resource = fixedStatus ? `loan_management:applications.${fixedStatus}` : "loan_management:applications";
  const canView = can(resource, "view");
  const canEdit = can(resource, "edit");
  // Disbursement is available to a case's `approve` holder OR its `edit` holder — mirrors
  // the backend's `require_any_permission(("approve", "edit"))` on POST /disburse.
  const canDisburse = can(resource, "approve") || canEdit;
  const isReEligible = fixedStatus === "re_eligible";
  const [updatingCase, setUpdatingCase] = useState<LoanCaseDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  if (loading) return <p role="status" className="p-6">Loading permissions...</p>;
  if (!canView) return <Navigate to="/dashboard" replace />;

  const openUpdate = (row: LoanCaseListItem) => {
    setError(null);
    getLoanCase(row.id).then(setUpdatingCase).catch((err: unknown) => setError(err instanceof Error ? err.message : "Unable to open this loan case."));
  };

  const refreshCurrent = () => {
    if (updatingCase) getLoanCase(updatingCase.id).then(setUpdatingCase).catch((err: unknown) => setError(err instanceof Error ? err.message : "Unable to reload this loan case."));
    setRefreshKey((k) => k + 1);
  };

  return (
    <>
      <ErrorBanner message={error} />
      <CaseListPage
        refreshToken={refreshKey}
        icon="loan"
        entityLabel="Loan"
        itemLabel="loan case"
        detailBasePath="/loan-management/cases"
        statusLabels={LOAN_STATUS_LABELS}
        fixedStatus={fixedStatus}
        listFn={listLoanCases}
        extraColumns={EXTRA_COLUMNS}
        defaultDescription="Every loan application moving through underwriting to disbursement."
        reEligibleDescription="Re-Eligible loan cases — a customer eligible to restart. Use Update to move the case on and log follow-ups."
        emptyStateDescription="A loan case appears here once explicitly moved from Document Collection into Loan Management."
        onUpdate={canEdit || canDisburse ? openUpdate : undefined}
        canUpdateRow={(row) => !TERMINAL_STATUSES.has(row.current_status)}
        deleteResourceKey="loan_cases"
        showFollowUp={isReEligible}
      />
      {updatingCase &&
        (isReEligible ? (
          <ReEligibleUpdateModal
            loanCase={updatingCase}
            canEdit={canEdit}
            onClose={() => setUpdatingCase(null)}
            onUpdated={refreshCurrent}
          />
        ) : (
          <UpdateLoanCaseModal
            caseId={updatingCase.id}
            loanCase={updatingCase}
            canEdit={canEdit}
            canDisburse={canDisburse}
            onClose={() => setUpdatingCase(null)}
            onUpdated={refreshCurrent}
          />
        ))}
    </>
  );
}
