import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/features/auth/useAuth";
import { recordPagePolicy, invalidateRecordPages } from "@/shared/recordCache";
import { Outlet } from "react-router-dom";
import { ModuleTabs } from "@/components/layout/ModuleTabs";
import { usePermissions } from "@/features/access_control/usePermissions";
import { getLeadCounts } from "@/features/leads/api";
import { getLoanCaseCounts } from "@/features/loan_management/api";

// 5-tab Leads pipeline (decision 125, Leads workflow redesign Phase 1) — replaces the
// prior "New Leads"/"Assigned Leads" split, which was only ever a client-side
// derivation from `assigned_to` presence, not a real stage concept. Counts are fetched
// once here (server-computed, same scoping the matching tab's list query uses — see
// LeadService.get_tab_counts) and refetched on the same interval LeadListPage polls on,
// so a badge never drifts far from what its tab actually shows.
const COUNT_POLL_INTERVAL_MS = 15_000;

export function LeadsLayout() {
  const { can } = usePermissions();
  // Top Up Loan's own data/actions are entirely Loan Management's (same case list,
  // same permission) — only its tab moved here. Gated on the same
  // loan_management:applications:view permission the underlying API already
  // enforces, so this tab is never shown to someone who'd immediately get a 403 from
  // it; not a new permission, just reusing the existing check client-side too.
  // Top Up Loan and Re-Eligible both come from Loan Management (same case list, same
  // permission) — only their tabs live here. Gated on the same
  // loan_management:applications:view permission the underlying API already enforces.
  const canViewLoanCases = can("loan_management:applications", "view");
  const {userId, role} = useAuth();
  const cache=useQueryClient();
  const leadCounts=useQuery({...recordPagePolicy,refetchInterval:COUNT_POLL_INTERVAL_MS,
    queryKey:["crm-records",userId,role,"lead-counts"],queryFn:({signal})=>getLeadCounts(signal)});
  const loanCounts=useQuery({...recordPagePolicy,refetchInterval:COUNT_POLL_INTERVAL_MS,
    queryKey:["crm-records",userId,role,"loan-lead-counts"],queryFn:getLoanCaseCounts,enabled:canViewLoanCases});
  const counts=leadCounts.data;
  const topUpCount=loanCounts.data?.top_up_eligible;
  const reEligibleCount=loanCounts.data?.re_eligible;
  const loadCounts=()=>{void invalidateRecordPages(cache);};

  const tabs = [
    { label: "Fresh Leads", to: "/leads", matchKey: "leads", exact: true, count: counts?.fresh },
    { label: "My Leads", to: "/leads/my", matchKey: "leads", count: counts?.my_leads },
    { label: "Document Collection", to: "/leads/document-collection", matchKey: "leads", count: counts?.document_collection },
    { label: "Transferred", to: "/leads/transferred" },
    { label: "Rejected", to: "/leads/rejected", matchKey: "leads", count: counts?.rejected },
    { label: "Assigned", to: "/leads/assigned", matchKey: "leads", count: counts?.assigned },
    ...(canViewLoanCases
      ? [
          { label: "Top Up Loan", to: "/leads/top-up", matchKey: "leads", count: topUpCount },
          { label: "Re-Eligible", to: "/leads/re-eligible", matchKey: "leads", count: reEligibleCount },
        ]
      : []),
  ];

  return (
    <>
      <ModuleTabs tabs={tabs} />
      <Outlet context={{ refreshCounts: loadCounts }} />
    </>
  );
}
