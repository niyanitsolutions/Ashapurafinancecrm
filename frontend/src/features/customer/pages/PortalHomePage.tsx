import { useFinancialPolicy } from "../financialPolicyContext";
import { PortalFinancialAmounts } from "../components/PortalFinancialAmounts";
import { PortalOverview } from "@/features/customer/components/PortalOverview";
import { useEffect, useRef, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { getOwnCustomerProfile, getOwnDashboard, type Customer, type DocumentPreviewItem, type PortalDashboard } from "@/features/customer/api";
import { getErrorMessage } from "@/features/customer/errors";
import { buildMilestones, type MilestoneState } from "@/features/customer/timelineSummary";
import { listOwnAdditionalDocuments, listOwnBankOffers, listOwnLoanCases, type AdditionalDocument, type CustomerBankOffer } from "@/features/loan_management/api";
import { formatISTDateTime } from "@/shared/dateFormat";
import { Icon, type IconName } from "@/theme/icons";

const MILESTONE_STYLES: Record<MilestoneState, string> = {
  completed: "bg-success text-white",
  current: "bg-primary text-white",
  upcoming: "bg-border text-text/40",
  rejected: "bg-danger text-white",
};
const MILESTONE_ICON: Record<MilestoneState, IconName> = { completed: "check-circle", current: "clock", upcoming: "clock", rejected: "x-circle" };

function SkeletonBlock({ className = "" }: { className?: string }) {
  return <div className={`animate-shimmer rounded-lg bg-gradient-to-r from-border via-background to-border bg-[length:200%_100%] ${className}`} />;
}

function Hero({ customer, dashboard }: { customer: Customer; dashboard: PortalDashboard | null }) {
  const ctaTo = dashboard?.has_application
    ? dashboard.status_label === "Draft"
      ? `/portal/applications/${dashboard.application_id}`
      : `/portal/applications/${dashboard.application_id}/timeline`
    : "/portal/applications/new?category=loan";
  const ctaLabel = dashboard?.has_application ? (dashboard.status_label === "Draft" ? "Continue Application" : "Track Status") : "Start an Application";

  return (
    <div className="portal-card mb-6 border-l-4 border-l-orange-500">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold">{customer.full_name.trim().toLowerCase() === "customer" ? "Welcome" : `Welcome, ${customer.full_name}`}</h1>
          {customer.full_name.trim().toLowerCase() === "customer" && <p className="mt-1 text-sm text-slate-600">Name not provided. Complete your application or update your profile.</p>}
          <p className="text-sm text-slate-600 mt-0.5">{customer.customer_code}</p>
        </div>
        <Link
          to={ctaTo}
          className="hover-lift rounded-xl bg-white text-primary text-sm font-semibold py-2.5 px-5 shadow-card"
        >
          {ctaLabel}
        </Link>
      </div>

      {dashboard?.has_application && (
        <div className="mt-5 grid grid-cols-2 sm:grid-cols-4 gap-4 border-t border-slate-200 pt-4">
          <div>
            <p className="text-[11px] uppercase tracking-wide text-slate-600">Product</p>
            <p className="text-sm font-medium">{dashboard.product_name}</p>
          </div>
          <div>
            <p className="text-[11px] uppercase tracking-wide text-slate-600">Current Stage</p>
            <p className="text-sm font-medium">{dashboard.current_stage_label}</p>
          </div>
          <div>
            <p className="text-[11px] uppercase tracking-wide text-slate-600">Progress</p>
            <p className="text-sm font-medium">{dashboard.progress_percent}%</p>
          </div>
          <div>
            <p className="text-[11px] uppercase tracking-wide text-slate-600">Relationship Manager</p>
            <p className="text-sm font-medium">{dashboard.relationship_manager?.name ?? "Not yet assigned"}</p>
          </div>
        </div>
      )}
    </div>
  );
}

// Requirement 11/13: a loan offer awaiting acceptance, or a named Additional Document
// awaiting upload, must be impossible to miss — not just another timeline entry. Shown
// prominently at the TOP of the portal home page, above every other card.
function ActionRequiredBanner({ dashboard }: { dashboard: PortalDashboard }) {
  const policy=useFinancialPolicy();
  const [offer, setOffer] = useState<CustomerBankOffer | null>(null);
  const [selectedBankName, setSelectedBankName] = useState<string | null>(null);
  const [pendingDocs, setPendingDocs] = useState<AdditionalDocument[]>([]);

  useEffect(() => {
    if (dashboard.current_stage_label !== "Offer Acceptance" && dashboard.current_stage_label !== "Additional Documents") return;
    listOwnLoanCases()
      .then(async (cases) => {
        const match = cases.find((c) => c.application_id === dashboard.application_id);
        if (!match) return;
        if (match.current_status === "offer_acceptance") {
          setSelectedBankName(match.selected_bank_name);
          const offers = await listOwnBankOffers(match.id);
          setOffer(offers.find((o) => o.bank_name === match.selected_bank_name) ?? offers[0] ?? null);
        } else if (match.current_status === "additional_documents") {
          const docs = await listOwnAdditionalDocuments(match.id);
          setPendingDocs(docs.filter((d) => d.document_status === "requested" || d.verification_status === "rejected"));
        }
      })
      .catch(() => {});
  }, [dashboard.current_stage_label, dashboard.application_id, policy?.show_approved_amount]);

  if (dashboard.current_stage_label === "Offer Acceptance" && (offer || selectedBankName)) {
    return (
      <div className="mb-6 rounded-card border-2 border-warning bg-warning/10 p-5 shadow-card animate-fade-in">
        <div className="flex items-center gap-2 mb-2">
          <Icon name="clock" className="h-5 w-5 text-warning" />
          <h2 className="text-sm font-bold uppercase tracking-wide text-warning">Action Required</h2>
        </div>
        <p className="text-sm text-text mb-3">Your loan offer is ready for acceptance.</p>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-4 text-sm">
          <div>
            <p className="text-[11px] uppercase tracking-wide text-text/40">Bank</p>
            <p className="font-semibold text-text">{offer?.bank_name ?? selectedBankName}</p>
          </div>
          {offer && (
            <>
              {(!policy || policy.show_approved_amount) && offer.approved_amount != null && <div>
                <p className="text-[11px] uppercase tracking-wide text-text/40">Approved Amount</p>
                <p className="font-semibold text-text">₹{offer.approved_amount.toLocaleString("en-IN")}</p>
              </div>}
              {offer.emi_per_month != null && (
                <div>
                  <p className="text-[11px] uppercase tracking-wide text-text/40">EMI</p>
                  <p className="font-semibold text-text">₹{offer.emi_per_month.toLocaleString("en-IN")}</p>
                </div>
              )}
            </>
          )}
        </div>
        <Link to={`/portal/applications/${dashboard.application_id}/loan-offers`} className="inline-block rounded-xl bg-warning text-white text-sm font-semibold py-2.5 px-5 hover-lift">
          Review &amp; Accept Offer
        </Link>
      </div>
    );
  }

  if (dashboard.current_stage_label === "Additional Documents" && pendingDocs.length > 0) {
    return (
      <div className="mb-6 rounded-card border-2 border-warning bg-warning/10 p-5 shadow-card animate-fade-in">
        <div className="flex items-center gap-2 mb-2">
          <Icon name="clock" className="h-5 w-5 text-warning" />
          <h2 className="text-sm font-bold uppercase tracking-wide text-warning">Action Required</h2>
        </div>
        <p className="text-sm text-text mb-2">
          {pendingDocs.length === 1 ? "An additional document is required" : `${pendingDocs.length} additional documents are required`}:
        </p>
        <ul className="mb-4 list-disc pl-5 text-sm text-text">
          {pendingDocs.map((d) => (
            <li key={d.id}>
              {d.name}
              {d.verification_status === "rejected" && <span className="text-danger"> — rejected, please re-upload</span>}
            </li>
          ))}
        </ul>
        <Link
          to={`/portal/applications/${dashboard.application_id}/additional-documents`}
          className="inline-block rounded-xl bg-warning text-white text-sm font-semibold py-2.5 px-5 hover-lift"
        >
          Upload Document
        </Link>
      </div>
    );
  }

  return null;
}

function RelationshipManagerCard({ dashboard }: { dashboard: PortalDashboard }) {
  const rm = dashboard.relationship_manager;
  return (
    <div className="bg-card border border-border rounded-card shadow-card p-5 flex flex-col">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-text/40 mb-1">Relationship Manager</h3>
      {rm ? (
        <>
          <p className="text-lg font-semibold text-text mb-3">{rm.name}</p>
          <div className="space-y-1.5 mb-4 text-sm">
            <a href={`tel:${rm.mobile}`} className="flex items-center gap-2 text-text/70 hover:text-primary">
              <Icon name="phone" className="h-4 w-4" /> {rm.mobile}
            </a>
            <a href={`mailto:${rm.email}`} className="flex items-center gap-2 text-text/70 hover:text-primary">
              <Icon name="mail" className="h-4 w-4" /> {rm.email}
            </a>
          </div>
        </>
      ) : (
        <p className="text-sm text-text/40 mb-4">Not yet assigned — we'll let you know once someone is handling your application.</p>
      )}
      <div className="mt-auto flex items-center gap-4">
        {rm && (
          <Link to="/portal/messages" className="text-sm font-medium text-primary hover:underline">
            Contact RM →
          </Link>
        )}
        <Link to="/portal/support" className="text-sm font-medium text-primary hover:underline">
          Contact Support →
        </Link>
      </div>
    </div>
  );
}

export function DocumentActionAlerts({ dashboard }: { dashboard: PortalDashboard }) {
  const documents = [...new Map(dashboard.document_groups.flatMap(group => group.documents).map(doc => [doc.document_type_id, doc])).values()];
  const rejected = documents.filter(doc => doc.required !== false && doc.verification_status === "rejected").length;
  const pending = documents.filter(doc => doc.required !== false && !doc.uploaded && doc.verification_status !== "rejected" && doc.verification_status !== "verified" && doc.document_status !== "not_available").length;
  return <div className="mb-6 space-y-3" aria-live="polite">{(dashboard.additional_documents_count ?? 0) > 0 && <Link className="portal-button" to={`/portal/applications/${dashboard.application_id}/additional-documents`}>Upload {dashboard.additional_documents_count} requested additional document(s)</Link>}{[{count: pending, kind: "pending", action: "Upload Pending Documents"}, {count: rejected, kind: "rejected", action: "Re-upload Rejected Documents"}].filter(item => item.count > 0).map(item => <div key={item.kind} role="status" className={`rounded-card border-2 p-4 flex flex-wrap items-center justify-between gap-3 ${item.kind === "rejected" ? "border-danger bg-danger/10" : "border-warning bg-warning/10"}`}><p className="font-semibold">{item.count} document{item.count === 1 ? "" : "s"} {item.kind} — Please {item.kind === "rejected" ? "re-upload" : "upload"}</p><Link className="rounded-lg bg-primary px-4 py-2 text-white text-sm font-semibold" to={`/portal/documents?application=${dashboard.application_id}&status=${item.kind}`}>{item.action}</Link></div>)}</div>;
}

function PendingDocumentsCard({ dashboard }: { dashboard: PortalDashboard }) {
  const flatGroups = dashboard.document_groups.map(group=>({...group,documents:group.documents.filter(doc=>doc.required !== false)})).filter(group=>group.documents.length);
  return (
    <div className="bg-card border border-border rounded-card shadow-card p-5">
      <div className="flex items-center justify-between mb-3">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-text/40">Pending Documents</h3>
        <span className="text-xs text-text/50">{dashboard.pending_documents_count} remaining</span>
      </div>
      {flatGroups.length === 0 && <p className="text-sm text-text/40 mb-3">Nothing required yet.</p>}
      {flatGroups.map((group, i) => (
        <div key={group.section ?? "_default"} className={i > 0 ? "mt-3 pt-3 border-t border-border" : ""}>
          {group.section && <p className="text-[11px] font-semibold uppercase tracking-wide text-text/40 mb-1.5">{group.section}</p>}
          <ul className="space-y-1">
            {group.documents.map((doc: DocumentPreviewItem) => (
              <li key={doc.document_type_id} className="text-sm flex items-center gap-1.5">
                <Icon name={doc.verification_status === "rejected" ? "x-circle" : doc.verification_status === "verified" ? "check-circle" : "clock"} className={`h-4 w-4 ${doc.verification_status === "rejected" ? "text-danger" : doc.verification_status === "verified" ? "text-success" : "text-text/30"}`} />
                <span className={doc.uploaded ? "text-text" : "text-text/70"}>{doc.document_type_name}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
      <Link to="/portal/documents" className="mt-4 inline-block text-sm font-medium text-primary hover:underline">
        Upload →
      </Link>
    </div>
  );
}

function TimelineSummaryWidget({ dashboard }: { dashboard: PortalDashboard }) {
  const milestones = buildMilestones(dashboard);
  return (
    <div className="bg-card border border-border rounded-card shadow-card p-5">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-text/40 mb-4">Timeline</h3>
      <div className="flex items-start overflow-x-auto pb-2">
        {milestones.map((m, i) => (
          <div key={`${i}-${m.label}`} className="flex items-center">
            <div className="flex flex-col items-center w-24 shrink-0 text-center animate-slide-up" style={{ animationDelay: `${i * 60}ms` }}>
              <span className={`flex h-7 w-7 items-center justify-center rounded-full transition-colors ${MILESTONE_STYLES[m.state]}`}>
                <Icon name={MILESTONE_ICON[m.state]} className="h-4 w-4" />
              </span>
              <span className={`mt-1 text-xs ${m.state === "upcoming" ? "text-text/40" : "text-text"}`}>{m.label}</span>
            </div>
            {i < milestones.length - 1 && <span className="h-0.5 w-6 bg-border shrink-0 -mt-6" />}
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1">
        <Link to={`/portal/applications/${dashboard.application_id}/timeline`} className="text-sm font-medium text-primary hover:underline">
          View Full Timeline →
        </Link>
        {(dashboard.current_stage_label === "Credit Evaluation" || dashboard.current_stage_label === "Offer Acceptance") && (
          <Link to={`/portal/applications/${dashboard.application_id}/loan-offers`} className="text-sm font-medium text-primary hover:underline">
            View Loan Offers →
          </Link>
        )}
      </div>
    </div>
  );
}

const ACTIVITY_ICON: Record<string, IconName> = {
  captured: "applications",
  assigned: "user",
  application_submitted: "check-circle",
  document_uploaded: "upload",
};

function RecentActivity({ dashboard }: { dashboard: PortalDashboard }) {
  return (
    <div className="bg-card border border-border rounded-card shadow-card p-5">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-text/40 mb-2">Recent Activity</h3>
      <ul className="space-y-2.5">
        {dashboard.recent_activity.map((a, i) => (
          <li key={i} className="flex items-start gap-2.5 text-sm">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
              <Icon name={ACTIVITY_ICON[a.event_type] ?? "clock"} className="h-3.5 w-3.5" />
            </span>
            <span>
              <span className="block text-text capitalize">{a.event_type.replace(/_/g, " ")}</span>
              {a.created_at && <span className="block text-xs text-text/40">{formatISTDateTime(a.created_at)}</span>}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// Phase 5 (rebuilt in Phase 5.1, restyled in the Customer Portal redesign) — the Customer
// Portal's landing page. One summary call (`getOwnDashboard`) renders the whole screen;
// every deeper view (full timeline, full document list, full message history) is a
// separate page, fetched only once opened.
export function PortalHomePage() {
  const [customer, setCustomer] = useState<Customer | null | undefined>(undefined);
  const [dashboard, setDashboard] = useState<PortalDashboard | null>(null);
  const [error, setError] = useState<string | null>(null);

  const dashboardEpoch=useRef(0);
  const loadDashboard = () => {
    const current=++dashboardEpoch.current;
    setError(null);
    getOwnDashboard()
      .then(value=>{if(current===dashboardEpoch.current)setDashboard(value);})
      .catch((err) => {if(current===dashboardEpoch.current)setError(getErrorMessage(err));});
  };

  const loadCustomer = () => {
    setError(null);
    getOwnCustomerProfile()
      .then(setCustomer)
      .catch((err) => setError(getErrorMessage(err)));
  };
  useEffect(loadCustomer, []);

  useEffect(() => {
    if (customer === undefined) return;
    loadDashboard();
    const refresh = () => loadDashboard();
    window.addEventListener("focus", refresh);
    window.addEventListener("afs-financial-visibility-changed",refresh);
    const timer = window.setInterval(refresh, 30000);
    return () => { window.removeEventListener("focus", refresh);window.removeEventListener("afs-financial-visibility-changed",refresh); window.clearInterval(timer); };
  }, [customer]);

  if (customer === undefined) {
    if (error) return <div className="portal-card"><ErrorBanner message={error} /><button type="button" onClick={loadCustomer}>Try again</button></div>;
    return (
      <div className="max-w-app mx-auto space-y-4">
        <SkeletonBlock className="h-32" />
        <SkeletonBlock className="h-24" />
      </div>
    );
  }
  if (customer === null) {
    if (error) return <ErrorBanner message={error} />;
    if (!dashboard) return <p role="status">Loading your registration...</p>;
    return <Navigate to={dashboard.application_profile_pending ? "/portal/applications/new" : "/portal/profile/setup"} replace />;
  }

  return (
    <div className="max-w-app mx-auto">
      {error && (
        <div className="mb-4">
          <ErrorBanner message={error} />
          <button type="button" onClick={loadDashboard} className="mt-2 text-sm font-medium text-primary hover:underline">
            Try Again
          </button>
        </div>
      )}

      <Hero customer={customer} dashboard={dashboard} />
      {dashboard?.has_application && <><PortalFinancialAmounts data={dashboard}/><DocumentActionAlerts dashboard={dashboard} /></>}
      {dashboard?.has_application && <ActionRequiredBanner dashboard={dashboard} />}
      <PortalOverview counts={dashboard?.application_counts} pendingDocuments={dashboard?.pending_documents_count ?? null} />

      {!dashboard && !error && (
        <div className="space-y-4">
          <SkeletonBlock className="h-20" />
          <SkeletonBlock className="h-40" />
        </div>
      )}

      {dashboard && dashboard.has_application && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <RelationshipManagerCard dashboard={dashboard} />
            <PendingDocumentsCard dashboard={dashboard} />
          </div>

          <TimelineSummaryWidget dashboard={dashboard} />

          {dashboard.recent_activity.length > 0 && <RecentActivity dashboard={dashboard} />}

        </div>
      )}
    </div>
  );
}
