import { GoogleReviewsPage } from "@/features/google_reviews/GoogleReviewsPage";
import { PublicReviewPage } from "@/features/google_reviews/PublicReviewPage";
import { RegistrationQRLanding } from "@/features/public_qr/CommonQR";
import { RegisteredCustomersPage } from "@/features/customer/pages/RegisteredCustomersPage";
import { DevTrackerPage } from "@/features/dev_tracker/DevTrackerPage";
import { TransferredPage } from "@/features/employee_transfers/TransferredPage";
import { LegacyCustomerListRedirect } from "./LegacyCustomerListRedirect";
import { PortalNotificationsPage } from "@/features/customer/pages/PortalNotificationsPage";
import {EmployeeHrSettingsPage} from "@/features/employee/pages/EmployeeHrSettingsPage";
import {EmployeeHrReportsPage} from "@/features/employee/pages/EmployeeHrReportsPage";
import {EmployeeLeavePage} from "@/features/employee/pages/EmployeeLeavePage";
import {EmployeeOnboardingPage} from "@/features/employee/pages/EmployeeOnboardingPage";
import { createBrowserRouter, Navigate, Outlet } from "react-router-dom";
import { DailyOperationsPage } from "@/features/daily_operations/DailyOperationsPage";
import { TransferCentre } from "@/features/daily_operations/TransferCentre";
import { DailyUpdateLayout } from "@/features/daily_operations/DailyUpdateLayout";
import { VoiceAssistantPage } from "@/features/voice_assistant/VoiceAssistantPage";
import { InvoiceListPage } from "@/features/invoices/InvoiceListPage";
import { InvoiceFormPage } from "@/features/invoices/InvoiceFormPage";
import { InvoiceViewPage } from "@/features/invoices/InvoiceViewPage";
import { InvoiceSettingsPage } from "@/features/invoices/InvoiceSettingsPage";
import { AppShell } from "@/components/layout/AppShell";
import { HomeRedirect } from "@/app/HomeRedirect";
import { RequirePermission } from "@/features/access_control/components/RequirePermission";
import { GeoExceptionPage } from "@/features/access_control/pages/GeoExceptionPage";
import { RoleListPage } from "@/features/access_control/pages/RoleListPage";
import { TemporaryAccessPage } from "@/features/access_control/pages/TemporaryAccessPage";
import { RequireAuth, RequireOwner } from "@/features/auth/components/RequireAuth";
import { DashboardPage } from "@/features/dashboard/pages/DashboardPage";
import { ChangePasswordPage } from "@/features/auth/pages/ChangePasswordPage";
import { ForceChangePasswordPage } from "@/features/auth/pages/ForceChangePasswordPage";
import { ForgotPasswordPage } from "@/features/auth/pages/ForgotPasswordPage";
import { LoginPage } from "@/features/auth/pages/LoginPage";
import { OtpVerificationPage } from "@/features/auth/pages/OtpVerificationPage";
import { ResetPasswordPage } from "@/features/auth/pages/ResetPasswordPage";
import { SessionsPage } from "@/features/auth/pages/SessionsPage";
import { CustomerPortalLayout } from "@/features/customer/components/CustomerPortalLayout";
import { RequireCustomer } from "@/features/customer/components/RequireCustomer";
import { ApplicationListPage } from "@/features/customer/pages/ApplicationListPage";
import { ApplicationPage } from "@/features/customer/pages/ApplicationPage";
import { ApplicationTimelinePage } from "@/features/customer/pages/ApplicationTimelinePage";
import { LoanOffersPage } from "@/features/customer/pages/LoanOffersPage";
import { AdditionalDocumentsPage } from "@/features/customer/pages/AdditionalDocumentsPage";
import { DisbursementsPage } from "@/features/loan_management/pages/DisbursementsPage";
import { CompleteProfilePage } from "@/features/customer/pages/CompleteProfilePage";
import { CustomerDetailsPage } from "@/features/customer/pages/CustomerDetailsPage";
import { ConversationPage } from "@/features/customer/pages/ConversationPage";
import { DocumentsPage } from "@/features/customer/pages/DocumentsPage";
import { MessagesPage } from "@/features/customer/pages/MessagesPage";
import { PortalHomePage } from "@/features/customer/pages/PortalHomePage";
import { ProductSelectionPage } from "@/features/customer/pages/ProductSelectionPage";
import { ProfilePage } from "@/features/customer/pages/ProfilePage";
import { RegisterPage } from "@/features/customer/pages/RegisterPage";
import { SecureLinkLandingPage } from "@/features/customer/pages/SecureLinkLandingPage";
import { SupportPage } from "@/features/customer/pages/SupportPage";
import { StaffApplicationDetailsPage } from "@/features/customer/pages/StaffApplicationDetailsPage";
import { CreateEmployeePage } from "@/features/employee/pages/CreateEmployeePage";
import { EmployeeActivityOverviewPage } from "@/features/employee/pages/EmployeeActivityOverviewPage";
import { EmployeeDetailsPage } from "@/features/employee/pages/EmployeeDetailsPage";
import { EmployeeDocumentsOverviewPage } from "@/features/employee/pages/EmployeeDocumentsOverviewPage";
import { EditEmployeePage } from "@/features/employee/pages/EditEmployeePage";
import { EmployeeListPage } from "@/features/employee/pages/EmployeeListPage";
import { EmployeeLoginHistoryPage } from "@/features/employee/pages/EmployeeLoginHistoryPage";
import { EmployeeProfilePage } from "@/features/employee/pages/EmployeeProfilePage";
import { EmployeeSessionsPage } from "@/features/employee/pages/EmployeeSessionsPage";
import { EmployeesLayout } from "@/features/employee/pages/EmployeesLayout";
import { AssignRolePage } from "@/features/access_control/pages/AssignRolePage";
import { PermissionMatrixPage } from "@/features/access_control/pages/PermissionMatrixPage";
import { RoleDetailsPage } from "@/features/access_control/pages/RoleDetailsPage";
import { LeadCapturePage } from "@/features/lead_capture/pages/LeadCapturePage";
import { InsuranceCaseDetailsPage } from "@/features/insurance_management/pages/InsuranceCaseDetailsPage";
import { InsuranceAnalyticsPage } from "@/features/insurance_management/pages/InsuranceAnalyticsPage";
import { InsuranceCaseListPage } from "@/features/insurance_management/pages/InsuranceCaseListPage";
import { InsuranceManagementLayout } from "@/features/insurance_management/pages/InsuranceManagementLayout";
import { AdvisorDetailsPage } from "@/features/recruitment/pages/AdvisorDetailsPage";
import { AdvisorListPage } from "@/features/recruitment/pages/AdvisorListPage";
import { AgencyCodeListPage } from "@/features/recruitment/pages/AgencyCodeListPage";
import { RecruitmentDetailsPage } from "@/features/recruitment/pages/RecruitmentDetailsPage";
import { RecruitmentLayout } from "@/features/recruitment/pages/RecruitmentLayout";
import { RecruitmentListPage } from "@/features/recruitment/pages/RecruitmentListPage";
import { IntegrationDetailsPage } from "@/features/integrations/pages/IntegrationDetailsPage";
import { IntegrationListPage } from "@/features/integrations/pages/IntegrationListPage";
import { CreateLeadPage } from "@/features/leads/pages/CreateLeadPage";
import { LeadDetailsPage } from "@/features/leads/pages/LeadDetailsPage";
import { LeadListPage } from "@/features/leads/pages/LeadListPage";
import { LeadsLayout } from "@/features/leads/pages/LeadsLayout";
import { LoanCaseDetailsPage } from "@/features/loan_management/pages/LoanCaseDetailsPage";
import { LoanCaseListPage } from "@/features/loan_management/pages/LoanCaseListPage";
import { LoanManagementLayout } from "@/features/loan_management/pages/LoanManagementLayout";
import { TopUpLoanListPage } from "@/features/loan_management/pages/TopUpLoanListPage";
import { RequireReferralPartner } from "@/features/referral_partner_management/components/RequireReferralPartner";
import { ReferralPartnerPortalLayout } from "@/features/referral_partner_management/components/ReferralPartnerPortalLayout";
import { ReferralPartnerCommissionHistoryPage } from "@/features/referral_partner_management/pages/ReferralPartnerCommissionHistoryPage";
import { ReferralPartnerDashboardPage } from "@/features/referral_partner_management/pages/ReferralPartnerDashboardPage";
import { PartnerKycPage } from "@/features/referral_partner_management/pages/PartnerKycPage";
import { PartnerKycHistoryPage } from "@/features/referral_partner_management/pages/PartnerKycHistoryPage";
import { PartnerKycAdminPage } from "@/features/referral_partner_management/pages/PartnerKycAdminPage";
import { PartnerApplicationPage } from "@/features/referral_partner_management/pages/PartnerApplicationPage";
import { PartnerReferralsPage } from "@/features/referral_partner_management/pages/PartnerReferralsPage";
import { PartnerLinkPage } from "@/features/referral_partner_management/pages/PartnerLinkPage";
import { PartnerSettingsPage } from "@/features/referral_partner_management/pages/PartnerSettingsPage";
import { PartnerSecurityPage } from "@/features/referral_partner_management/pages/PartnerSecurityPage";
import { ReferralPartnerLeadsPage } from "@/features/referral_partner_management/pages/ReferralPartnerLeadsPage";
import { ReferralPartnersLayout } from "@/features/referral_partner_management/pages/ReferralPartnersLayout";
import { ReferralPartnerListPage } from "@/features/referral_partner_management/pages/ReferralPartnerListPage";
import { CommissionRulesPage } from "@/features/referral_partner_management/pages/CommissionRulesPage";
import { PartnerFinancialRulesPage } from "@/features/referral_partner_management/pages/PartnerFinancialRulesPage";
import { PartnerFinancialLedgerPage } from "@/features/referral_partner_management/pages/PartnerFinancialLedgerPage";
import { PartnerReportsPage } from "@/features/referral_partner_management/pages/PartnerReportsPage";
import { CommissionLedgerPage } from "@/features/referral_partner_management/pages/CommissionLedgerPage";
import { ReportsLayout } from "@/features/reporting/pages/ReportsLayout";
import { ReportCatalogPage } from "@/features/reporting/pages/ReportCatalogPage";
import { ReportViewerPage } from "@/features/reporting/pages/ReportViewerPage";
import { ScheduledReportsPage } from "@/features/reporting/pages/ScheduledReportsPage";
import { BinPage } from "@/features/bin/pages/BinPage";
import { CommunicationPage } from "@/features/communication/pages/CommunicationPage";
import { SupportTicketListPage } from "@/features/support/pages/SupportTicketListPage";
import { ConversationsPage } from "@/features/messaging/pages/ConversationsPage";
import { TaskListPage } from "@/features/reminders/pages/TaskListPage";
import { CreateAccountPage } from "@/features/owner/pages/CreateAccountPage";
import { RequirePrimaryOwner } from "@/features/owner/components/RequirePrimaryOwner";
import { CreateSecondaryOwnerPage } from "@/features/owner/pages/CreateSecondaryOwnerPage";
import { EditSecondaryOwnerPage } from "@/features/owner/pages/EditSecondaryOwnerPage";
import { OwnerAccountListPage } from "@/features/owner/pages/OwnerAccountListPage";
import { NotificationListPage } from "@/features/reminders/pages/NotificationListPage";
import { DepartmentsPage } from "@/features/system_settings/pages/DepartmentsPage";
import { DesignationsPage } from "@/features/system_settings/pages/DesignationsPage";
import { CommunicationProvidersPage } from "@/features/communication/pages/CommunicationProvidersPage";
import { DocumentTypesPage } from "@/features/system_settings/pages/DocumentTypesPage";
import { GeoFencingPage } from "@/features/geo_fencing/pages/GeoFencingPage";
import { InsuranceCategoriesPage } from "@/features/system_settings/pages/InsuranceCategoriesPage";
import { InsuranceProductsPage } from "@/features/system_settings/pages/InsuranceProductsPage";
import { LoanProductsPage } from "@/features/system_settings/pages/LoanProductsPage";
import { SettingsHomePage } from "@/features/system_settings/pages/SettingsHomePage";
import { SettingsLayout } from "@/features/system_settings/pages/SettingsLayout";
import { StatusMastersPage } from "@/features/system_settings/pages/StatusMastersPage";
import { LeadSourcesPage } from "@/features/system_settings/pages/LeadSourcesPage";
import { BranchesPage } from "@/features/system_settings/pages/BranchesPage";
import { NotificationTemplatesPage } from "@/features/system_settings/pages/NotificationTemplatesPage";
import { CompanySettingsPage } from "@/features/system_settings/pages/CompanySettingsPage";
import { AutoAssignmentPage } from "@/features/system_settings/pages/AutoAssignmentPage";
import { ReminderRulesPage } from "@/features/reminders/pages/ReminderRulesPage";
import { ProductSchemasPage } from "@/features/customer/pages/ProductSchemasPage";
import { SchemaEditorPage } from "@/features/customer/pages/SchemaEditorPage";
import { SchemaComparePage } from "@/features/customer/pages/SchemaComparePage";

export const router = createBrowserRouter([
  { path: "/register-qr/:identity", element: <RegistrationQRLanding /> },
  { path: "/review/:identity", element: <PublicReviewPage /> },
  {
    path: "/login",
    element: <LoginPage />,
  },
  {
    path: "/forgot-password",
    element: <ForgotPasswordPage />,
  },
  {
    path: "/verify-otp",
    element: <OtpVerificationPage />,
  },
  {
    path: "/reset-password",
    element: <ResetPasswordPage />,
  },
  // Public Module 6B onboarding entry points — see docs/decisions/DECISIONS.md #046-#049.
  {
    path: "/register",
    element: <RegisterPage />,
  },
  // Login page's "Create New Account" — decides Owner first-run vs. Customer registration.
  {
    path: "/create-account",
    element: <CreateAccountPage />,
  },
  {
    path: "/apply/:secureCode",
    element: <SecureLinkLandingPage />,
  },
  { path: "/partner-apply/:token", element: <PartnerLinkPage /> },
  {
    element: <RequireAuth />,
    children: [
      // A pure redirect decision (Owner/Employee -> /dashboard, Customer -> /portal,
      // Referral Partner -> /referral-portal) — deliberately renders nothing itself.
      // "/" and AppShell are siblings under this same RequireAuth, so an index route
      // here can only ever replace RequireAuth's own Outlet, never AppShell's — if this
      // route rendered Dashboard content directly (as it originally did), that content
      // would appear as AppShell's sibling instead of its child, silently skipping the
      // Sidebar/Topbar. Routing every role through a real nested path instead avoids
      // that class of bug entirely, and matches how every other page is reached.
      { index: true, element: <HomeRedirect /> },
      // Standalone, no chrome — same placement pattern as HomeRedirect. Reached only
      // when RequireAuth detects must_change_password (see RequireAuth.tsx).
      { path: "/force-change-password", element: <ForceChangePasswordPage /> },
      {
        // Real shell (Module 5) — Sidebar/Topbar wrap every authenticated Owner/Employee
        // route nested below, including /dashboard itself now (see HomeRedirect.tsx).
        element: <AppShell />,
        children: [
          { path: "/dashboard", element: <DashboardPage /> },
          { path: "/profile", element: <EmployeeProfilePage /> },
            { path: "/profile/onboarding", element: <EmployeeOnboardingPage /> },
            { path: "/profile/leave", element: <EmployeeLeavePage /> },
            { path: "/profile/attendance", element: <EmployeeHrReportsPage key="own-attendance" section="attendance" /> },
            { path: "/profile/edit-request", element: <EmployeeOnboardingPage requestMode /> },
            { path: "/employees/:employeeId/edit-request", element: <EmployeeOnboardingPage requestMode /> },
            { path: "/employees/:employeeId/onboarding", element: <EmployeeOnboardingPage /> },
          { path: "/profile/change-password", element: <ChangePasswordPage /> },
          { path: "/profile/sessions", element: <SessionsPage backTo="/profile" /> },
          { path: "/profile/login-history", element: <EmployeeLoginHistoryPage scope="self" /> },
          // Not RequireOwner-wrapped — Employees granted `leads:leads` (Access Control)
          // reach these too; the backend enforces the real permission, not this route guard.
          {
            // Fresh Leads / My Leads / Document Collection / Rejected / Assigned tabs —
            // same list component reused per tab via the `tab` prop (decision 125,
            // replacing the prior boolean `assignedOnly`; fixedStatus/reEligible
            // pattern, see Loan/Insurance Management below). Create/detail routes sit
            // outside the tab layout, same precedent as Employees' create/detail routes.
            path: "/leads",
            element: <LeadsLayout />,
            children: [
              { index: true, element: <LeadListPage tab="fresh" /> },
              { path: "my", element: <LeadListPage tab="my" /> },
              { path: "transferred", element: <TransferredPage /> },
              { path: "document-collection", element: <LeadListPage tab="document_collection" /> },
              { path: "rejected", element: <LeadListPage tab="rejected" /> },
              { path: "assigned", element: <LeadListPage tab="assigned" /> },
              // Top Up Loan — moved here from Loan Management (its original placement);
              // the underlying data/actions are still entirely Loan Management's own
              // (same TopUpLoanListPage component, same /loan-cases API, same
              // loan_management:applications permission) — only the tab's location
              // changed, per explicit instruction not to duplicate or redesign it.
              { path: "top-up", element: <TopUpLoanListPage key="top_up" /> },
              // Re-Eligible — moved here from Loan Management (production spec). The
              // underlying data/actions are still entirely Loan Management's own (same
              // LoanCaseListPage component, same /loan-cases?status=re_eligible API, same
              // loan_management:applications permission) — only the tab's location changed.
              { path: "re-eligible", element: <LoanCaseListPage key="re_eligible" fixedStatus="re_eligible" /> },
            ],
          },
          {
            // Direct-URL/bookmark protection: View must never imply Create (see the
            // Permission Matrix's View-gates-Create/Edit rule) — everything else on this
            // page relies on backend 403 + hidden buttons (see comments elsewhere in this
            // file), but Create Lead has no other guard preventing the form itself from
            // rendering before the create API call.
            element: <RequirePermission module="leads" resource="leads" action="create" redirectTo="/leads" />,
            children: [{ path: "/leads/new", element: <CreateLeadPage /> }],
          },
          { path: "/leads/:leadId", element: <LeadDetailsPage /> },
          // Module 6B staff views — role-gated server-side (require_staff / require_owner,
          // decision 050), not permission-based, so no RequireOwner wrapper here either.
          // Secure link generation/management now happens inline on LeadDetailsPage's own
          // card + modal (no separate navigation) — no route needed for it anymore.
          {
            // Customers / Customer Applications tabs — same shared-layout pattern as
            // Employees (list-level tabs share a layout, detail routes sit outside it).
            // /applications isn't nested under /customers in the URL, same as
            // AdministrationLayout already grouping unrelated absolute paths.
            element: <Outlet />,
            children: [
              { path: "/customers", element: <LegacyCustomerListRedirect /> },
              { path: "/applications", element: <LegacyCustomerListRedirect /> },
            ],
          },
          { path: "/customers/:customerId", element: <CustomerDetailsPage /> },
          { path: "/applications/:applicationId", element: <StaffApplicationDetailsPage /> },
          // Module 6C — permission-gated server-side (require_permission("loan_management"/
          // "insurance_management", "applications", ...), not require_owner), so no
          // RequireOwner wrapper here either. Left exactly as-is for back-compat
          // (bookmarks, dashboard widgets, ?status= deep links); the sidebar now points
          // into /loan-management and /insurance-management below instead. Loan
          // Management's own View action, however, now targets the canonical
          // /loan-management/cases/:caseId route below (decision #132) — the same
          // LoanCaseDetailsPage component either way, just no longer the URL Loan
          // Management's own UI ever links to.
          { path: "/loan-cases", element: <LoanCaseListPage /> },
          { path: "/loan-cases/:caseId", element: <LoanCaseDetailsPage /> },
          { path: "/loan-management/cases/:caseId", element: <LoanCaseDetailsPage /> },
          { path: "/insurance-cases", element: <InsuranceCaseListPage /> },
          { element: <RequirePermission module="invoices" resource="invoices" action="view" redirectTo="/" />, children: [
            { path: "/invoices", element: <InvoiceListPage /> },
            { path: "/invoices/:invoiceId", element: <InvoiceViewPage /> },
          ] },
          { element: <RequirePermission module="voice_assistant" resource="calls" action="view" redirectTo="/" />, children: [
            { path: "/voice-assistant", element: <VoiceAssistantPage /> },
            { path: "/voice-assistant/:section", element: <VoiceAssistantPage /> },
          ] },
          { element: <RequirePermission module="invoices" resource="invoices" action="create" redirectTo="/invoices" />, children: [
            { path: "/invoices/new", element: <InvoiceFormPage /> },
          ] },
          { element: <RequirePermission module="invoices" resource="invoices" action="edit" redirectTo="/invoices" />, children: [
            { path: "/invoices/:invoiceId/edit", element: <InvoiceFormPage /> },
          ] },
          { path: "/insurance-cases/:caseId", element: <InsuranceCaseDetailsPage /> },
          // Tabbed Loan/Insurance Management — same list pages as above, reused verbatim
          // (fixedStatus/reEligible are additive optional props), just addressed under a
          // dedicated URL per tab instead of one page with a ?status= query string.
          {
            path: "/loan-management",
            element: <LoanManagementLayout />,
            children: [
              { index: true, element: <Navigate to="/loan-management/cases" replace /> },
              // Production bug: every tab below renders the SAME <LoanCaseListPage>
              // component type at the SAME position under this layout's <Outlet/>, just
              // with a different `fixedStatus`. React Router does not remount a
              // component across sibling routes like this on its own — it reuses the
              // instance and only updates props — so `CaseListPage`'s internal `status`/
              // `page`/`search`/`unassignedOnly` state (seeded once via a `useState`
              // lazy initializer) stayed frozen at whichever tab was opened first, no
              // matter which tab the badges said should be showing. Every subsequent tab
              // click kept querying that first tab's status, which is exactly why the
              // list looked "stuck empty" while its own badge correctly showed a nonzero
              // count. An explicit `key` per tab forces a genuine remount on tab change,
              // resetting every bit of that state correctly with zero changes needed
              // inside CaseListPage.tsx itself.
              { path: "cases", element: <LoanCaseListPage key="new_customer" fixedStatus="new_customer" /> },
              { path: "credit-evaluation", element: <LoanCaseListPage key="credit_evaluation" fixedStatus="credit_evaluation" /> },
              { path: "offer-acceptance", element: <LoanCaseListPage key="offer_acceptance" fixedStatus="offer_acceptance" /> },
              { path: "additional-documents", element: <LoanCaseListPage key="additional_documents" fixedStatus="additional_documents" /> },
              { path: "rv-ov-ref", element: <LoanCaseListPage key="rv_ov_ref" fixedStatus="rv_ov_ref" /> },
              { path: "esign-nach-kyc", element: <LoanCaseListPage key="esign_nach_kyc" fixedStatus="esign_nach_kyc" /> },
              { path: "final-evaluation", element: <LoanCaseListPage key="final_evaluation" fixedStatus="final_evaluation" /> },
              { path: "send-for-disbursement", element: <LoanCaseListPage key="send_for_disbursement" fixedStatus="send_for_disbursement" /> },
              { path: "disbursements", element: <DisbursementsPage key="disbursements" /> },
              { path: "on-hold", element: <LoanCaseListPage key="on_hold" fixedStatus="on_hold" /> },
              // "Re-Eligible" moved to /leads/re-eligible (production spec) — same
              // LoanCaseListPage component, same /loan-cases?status=re_eligible API, same
              // loan_management:applications permission; only the tab's location changed.
              { path: "rejected", element: <LoanCaseListPage key="rejected" fixedStatus="rejected" /> },
            ],
          },
          // Bookmark/deep-link safety for the old Re-Eligible URL — same courtesy as the
          // /settings/api-settings redirect below.
          { path: "/loan-management/re-eligible", element: <Navigate to="/leads/re-eligible" replace /> },
          {
            path: "/insurance-management",
            element: <InsuranceManagementLayout />,
            children: [
              { index: true, element: <Navigate to="/insurance-management/fresh-leads" replace /> },
              // Policy Leads pipeline (redesign) — one tab per stage. Same shared
              // <CaseListPage> component/bug as Loan Management above; keyed per stage so
              // tab-to-tab navigation forces a real remount instead of reusing stale
              // filter state.
              { path: "fresh-leads", element: <InsuranceCaseListPage key="fresh_lead" fixedStatus="fresh_lead" /> },
              { path: "policy-document", element: <InsuranceCaseListPage key="policy_document" fixedStatus="policy_document" /> },
              { path: "policy-login", element: <InsuranceCaseListPage key="policy_login" fixedStatus="policy_login" /> },
              { path: "payment", element: <InsuranceCaseListPage key="payment" fixedStatus="payment" /> },
              { path: "policy-issued", element: <InsuranceCaseListPage key="policy_issued" fixedStatus="policy_issued" /> },
              { path: "re-eligible", element: <InsuranceCaseListPage key="re_eligible" fixedStatus="re_eligible" /> },
              { path: "rejected", element: <InsuranceCaseListPage key="rejected" fixedStatus="rejected" /> },
              { path: "on-hold", element: <InsuranceCaseListPage key="on_hold" fixedStatus="on_hold" /> },
              // Bookmark/deep-link safety for the pre-redesign tab URLs.
              { path: "cases", element: <Navigate to="/insurance-management/fresh-leads" replace /> },
              { path: "policies-issued", element: <Navigate to="/insurance-management/policy-issued" replace /> },
              // Insurance Advisor Recruitment (Phase 1) — a second workflow inside the
              // same module. Own sub-tab layout; keyed per stage for the same remount
              // reason as the case tabs above.
              {
                path: "recruitment",
                element: <RecruitmentLayout />,
                children: [
                  { index: true, element: <Navigate to="/insurance-management/recruitment/fresh" replace /> },
                  // 2026 redesign: one flat tab per recruitment stage (Doc Collection is no
                  // longer a parent). Keyed per stage for a real remount on tab switch.
                  { path: "fresh", element: <RecruitmentListPage key="rec_fresh" variant="fresh" /> },
                  { path: "bop", element: <RecruitmentListPage key="rec_bop" variant="bop" /> },
                  { path: "doc-collection", element: <RecruitmentListPage key="rec_doc" variant="doc_collection" /> },
                  { path: "exam-fee-status", element: <RecruitmentListPage key="rec_examfee" variant="exam_fee_status" /> },
                  { path: "examination", element: <RecruitmentListPage key="rec_exam" variant="examination" /> },
                  { path: "re-examination", element: <RecruitmentListPage key="rec_reexam" variant="re_examination" /> },
                  { path: "agency-code", element: <AgencyCodeListPage key="rec_agency" /> },
                  { path: "rejected", element: <RecruitmentListPage key="rec_rejected" variant="rejected" /> },
                  // Bookmark/deep-link safety for the pre-redesign nested Doc Collection URLs.
                  { path: "doc-collection/examination", element: <Navigate to="/insurance-management/recruitment/examination" replace /> },
                  { path: "doc-collection/re-examination", element: <Navigate to="/insurance-management/recruitment/re-examination" replace /> },
                  { path: "doc-collection/agency-code", element: <Navigate to="/insurance-management/recruitment/agency-code" replace /> },
                ],
              },
              { path: "recruitment/:recruitmentId", element: <RecruitmentDetailsPage /> },
              // Phase 2 — Advisor Management. One list with independent Profession / Type /
              // Status filters (the old QR / Non-QR sub-tabs are now the Type filter).
              { path: "advisors", element: <AdvisorListPage /> },
              { path: "advisors/qr", element: <Navigate to="/insurance-management/advisors" replace /> },
              { path: "advisors/non-qr", element: <Navigate to="/insurance-management/advisors" replace /> },
              { path: "advisors/:advisorId", element: <AdvisorDetailsPage /> },
              { path: "analytics", element: <InsuranceAnalyticsPage /> },
            ],
          },
          // Module 6D — Tasks permission-gated server-side (require_permission
          // "reminders"/"tasks"), Notifications self-service (require_staff only, no
          // permission needed — each user reads only their own inbox).
          { element: <RequirePermission module="google_reviews" resource="feedback" action="view" redirectTo="/" />, children: [{ path: "/google-reviews", element: <GoogleReviewsPage /> }] },
          { element: <RequirePermission module="dev_tracker" resource="tasks" action="view" redirectTo="/" />, children: [{ path: "/dev-tracker", element: <DevTrackerPage /> }] },
          {
            path: "/daily-operations",
            element: <DailyUpdateLayout />,
            children: [
              { path: "follow-ups", element: <DailyOperationsPage key="daily-follow-ups" area="follow-ups" /> },
              { path: "rejected", element: <DailyOperationsPage key="daily-rejected" area="follow-ups" rejectedView /> },
              { path: "progress", element: <DailyOperationsPage key="daily-progress" area="progress" /> },
              { path: "sessions", element: <DailyOperationsPage key="daily-sessions" area="sessions" /> },
              { path: "issues", element: <DailyOperationsPage key="daily-issues" area="issues" /> },
              { path: "transfers", element: <TransferCentre /> },
              { path: "transferred", element: <TransferredPage daily /> },
            ],
          },
          { path: "/tasks", element: <TaskListPage /> },
          { path: "/notifications", element: <NotificationListPage /> },
          // Reminder Rules automates Tasks — permission-gated (reminder_rules), reachable
          // by any staff member with that grant even without full Settings access (see
          // navConfig's employeeTo), so it stays outside RequireOwner like Tasks itself.
          { path: "/reminder-rules", element: <ReminderRulesPage /> },
          // Module 8 — permission-gated server-side (require_permission("reporting",
          // "reports", ...)), not require_owner, so no RequireOwner wrapper here either.
          {
            element: <ReportsLayout />,
            children: [
              { path: "/reports", element: <ReportCatalogPage /> },
              { path: "/scheduled-reports", element: <ScheduledReportsPage /> },
            ],
          },
          { path: "/reports/:reportKey", element: <ReportViewerPage /> },
          // Module 9A — permission-gated server-side (require_permission("integrations",
          // "configs", ...)), not require_owner, so no RequireOwner wrapper here either.
          { path: "/integrations", element: <IntegrationListPage /> },
          { path: "/integrations/:configId", element: <IntegrationDetailsPage /> },
          // Module 9C — permission-gated server-side (require_permission("communication",
          // ...)), not require_owner, so no RequireOwner wrapper here either.
          { path: "/communication", element: <CommunicationPage /> },
          // Production stabilization pass — permission-gated server-side
          // (require_permission("support"/"messaging", ...)), not require_owner.
          { path: "/support-tickets", element: <SupportTicketListPage /> },
          { path: "/conversations", element: <ConversationsPage /> },
          // Administration — /lead-capture is permission-gated (not owner-only): a
          // non-Owner employee granted just `lead_capture:sources` reaches it directly
          // (navConfig's employeeTo points here), so it stays outside RequireOwner.
          { path: "/lead-capture", element: <LeadCapturePage /> },
          {
            element: <RequireOwner />,
            children: [
              // Centralized Bin — Owner-only (also enforced by every /bin API's
              // Depends(require_owner)).
              { path: "/bin", element: <BinPage /> },
              {
                path: "/employees",
                element: <EmployeesLayout />,
                children: [
                  { index: true, element: <EmployeeListPage /> },
                  { path: "new", element: <CreateEmployeePage /> },
                    { path: "onboarding", element: <EmployeeHrReportsPage key="onboarding" section="profile-completion" /> },
                    { path: "attendance", element: <EmployeeHrReportsPage key="attendance" section="attendance" /> },
                    { path: "leave", element: <EmployeeLeavePage /> },
                    { path: "login-logout", element: <DailyOperationsPage key="employee-sessions" area="sessions" /> },
                    { path: "edit-requests", element: <EmployeeHrReportsPage key="edits" section="edits" /> },
                    { path: "reports", element: <EmployeeHrReportsPage key="reports" selectable /> },
                    { path: "settings", element: <EmployeeHrSettingsPage /> },
                  { path: "documents", element: <EmployeeDocumentsOverviewPage /> },
                  { path: "activity", element: <EmployeeActivityOverviewPage /> },
                ],
              },
              { path: "/roles", element: <RoleListPage /> },
              { path: "/settings/departments", element: <DepartmentsPage /> },
              { path: "/settings/designations", element: <DesignationsPage /> },
              { path: "/temporary-access", element: <TemporaryAccessPage /> },
            ],
          },
          {
            // Owner Account Management — Primary Owner creating/editing/deactivating
            // Secondary Owner accounts. Not part of the Administration ComingSoon bundle
            // above (Employees/Roles/etc.): this is a real, shipping feature of its own,
            // gated by RequirePrimaryOwner (Secondary Owners are redirected away, same as
            // RequireOwner does to a non-Owner elsewhere) — the backend independently
            // enforces the same restriction on every request (see require_primary_owner).
            element: <RequirePrimaryOwner />,
            children: [
              { path: "/owner-accounts", element: <OwnerAccountListPage /> },
              { path: "/owner-accounts/new", element: <CreateSecondaryOwnerPage /> },
              { path: "/owner-accounts/:ownerId/edit", element: <EditSecondaryOwnerPage /> },
            ],
          },
          {
            element: <RequireOwner />,
            children: [
              { path: "/registered-customers", element: <RegisteredCustomersPage /> },
              // Per-record detail/edit pages.
              { path: "/employees/:employeeId", element: <EmployeeDetailsPage /> },
              { path: "/employees/:employeeId/edit", element: <EditEmployeePage /> },
              { path: "/employees/:employeeId/sessions", element: <EmployeeSessionsPage /> },
              { path: "/employees/:employeeId/login-history", element: <EmployeeLoginHistoryPage scope="owner" /> },
              { path: "/roles/:roleId", element: <RoleDetailsPage /> },
              { path: "/roles/:roleId/permissions", element: <PermissionMatrixPage /> },
              { path: "/roles/:roleId/assign", element: <AssignRolePage /> },
              {
                // Full Settings Center (see the UI/UX redesign initiative) — every
                // module-scoped configuration screen lives under one consistent tab
                // strip + hub landing page now; nothing here is Coming Soon anymore.
                element: <SettingsLayout />,
                children: [
                  { path: "/settings", element: <SettingsHomePage /> },
                  { path: "/settings/lead-sources", element: <LeadSourcesPage /> },
                  { path: "/settings/loan-products", element: <LoanProductsPage /> },
                  { path: "/settings/insurance-categories", element: <InsuranceCategoriesPage /> },
                  { path: "/settings/insurance-products", element: <InsuranceProductsPage /> },
                  { path: "/settings/document-types", element: <DocumentTypesPage /> },
                  { path: "/settings/geo-fencing", element: <GeoFencingPage /> },
                  { path: "/geo-exceptions", element: <GeoExceptionPage /> },
                  { path: "/settings/communication-providers", element: <CommunicationProvidersPage /> },
                  { path: "/settings/reminder-rules", element: <ReminderRulesPage /> },
                  { path: "/settings/branches", element: <BranchesPage /> },
                  { path: "/settings/status-masters", element: <StatusMastersPage /> },
                  { path: "/settings/notification-templates", element: <NotificationTemplatesPage /> },
                  { path: "/settings/company", element: <CompanySettingsPage /> },
                  { path: "/settings/auto-assignment", element: <AutoAssignmentPage /> },
                  { path: "/settings/invoices", element: <InvoiceSettingsPage /> },
                  { path: "/settings/product-schemas", element: <ProductSchemasPage /> },
                  { path: "/settings/product-schemas/compare", element: <SchemaComparePage /> },
                  { path: "/settings/product-schemas/:schemaId", element: <SchemaEditorPage /> },
                ],
              },
              // API Settings is retired in favor of Connections (Integrations module),
              // which already covers the same providers with real Test Connection —
              // redirect rather than a dead link for anyone with the old URL bookmarked.
              { path: "/settings/api-settings", element: <Navigate to="/integrations" replace /> },
              // Module 7 — Commission Rules/Ledger stay Owner-only (require_owner
              // server-side, no Employee role for those). Referral Partners' own list
              // moved out of this RequireOwner block (see below) once its backend
              // gate became require_permission for an Employee with the right grant.
              {
                element: <ReferralPartnersLayout />,
                children: [
                  { path: "/commission-rules", element: <PartnerFinancialRulesPage owner /> },
                  { path: "/commission-ledger", element: <PartnerFinancialLedgerPage owner /> },
                  { path: "/commission-rules/legacy", element: <CommissionRulesPage /> },
                  { path: "/commission-ledger/legacy", element: <CommissionLedgerPage /> },
                  { path: "/referral-partners/kyc-review", element: <PartnerKycAdminPage /> },
                  { path: "/referral-partners/:partnerId/kyc-history", element: <PartnerKycHistoryPage owner /> },
                  { path: "/referral-partners/reports", element: <PartnerReportsPage /> },
                  { path: "/referral-partners/kyc-configuration", element: <PartnerKycAdminPage /> },
                  { path: "/referral-partners/:partnerId/settings", element: <PartnerSettingsPage /> },
                ],
              },
            ],
          },
          // Module 7 — Referral Partners list/create, permission-gated server-side
          // (require_permission("referral_partner_management", "partners", action)),
          // not require_owner — so, like /leads and /communication, it stays outside
          // RequireOwner. Approve/deactivate (inside ReferralPartnerListPage itself)
          // remain Owner-only, enforced server-side regardless of this route guard.
          {
            element: <ReferralPartnersLayout />,
            children: [{ path: "/referral-partners", element: <ReferralPartnerListPage /> }],
          },
        ],
      },
      {
        // Customer Portal — its own shell (not AppShell/Sidebar), see
        // CustomerPortalLayout's docstring.
        element: <RequireCustomer />,
        children: [
          {
            element: <CustomerPortalLayout />,
            children: [
              { path: "/portal", element: <PortalHomePage /> },
              { path: "/portal/profile/setup", element: <CompleteProfilePage /> },
              { path: "/portal/profile", element: <ProfilePage /> },
              { path: "/portal/profile/sessions", element: <SessionsPage backTo="/portal/profile" /> },
              { path: "/portal/applications", element: <ApplicationListPage /> },
              { path: "/portal/applications/new", element: <ProductSelectionPage /> },
              { path: "/portal/applications/:id", element: <ApplicationPage /> },
              { path: "/portal/applications/:id/timeline", element: <ApplicationTimelinePage /> },
              { path: "/portal/applications/:id/loan-offers", element: <LoanOffersPage /> },
              { path: "/portal/applications/:id/additional-documents", element: <AdditionalDocumentsPage /> },
              { path: "/portal/documents", element: <DocumentsPage /> },
              // "Message your RM" — a real two-way thread (see backend `messaging`
              // module), distinct from the one-way Communication History feed below.
              { path: "/portal/messages", element: <ConversationPage /> },
              // "Notifications" here is the pre-existing, deliberately-kept outbound
              // Communication History feed (WhatsApp/SMS/Email delivery log) — see
              // MessagesPage's own docstring on why it was built as a feed with no
              // read-tracking. In-app Notification rows (e.g. Document Rejected) are a
              // SEPARATE, newer concept — reachable via CustomerNotificationBell in the
              // header and its own dedicated inbox below, not this route. Not merged
              // into one page in this round to avoid redesigning an already-shipped,
              // working feature; both surfaces read from the same backend Notification
              // model this route's sibling below does.
              { path: "/portal/notifications", element: <MessagesPage /> },
              { path: "/portal/alerts", element: <PortalNotificationsPage /> },
              { path: "/portal/support", element: <SupportPage /> },
            ],
          },
        ],
      },
      {
        // Referral Partner Portal (Module 7) — its own shell, mirroring the Customer
        // Portal's own separation from Dashboard's AppShell/Sidebar.
        element: <RequireReferralPartner />,
        children: [
          {
            element: <ReferralPartnerPortalLayout />,
            children: [
              { path: "/referral-portal", element: <ReferralPartnerDashboardPage /> },
              { path: "/referral-portal/kyc", element: <PartnerKycPage /> },
              { path: "/referral-portal/kyc-history", element: <PartnerKycHistoryPage /> },
              { path: "/referral-portal/applications/:id", element: <PartnerApplicationPage /> },
              { path: "/referral-portal/referrals", element: <PartnerReferralsPage /> },
              { path: "/referral-portal/add-customer", element: <PartnerReferralsPage /> },
              { path: "/referral-portal/customer-links", element: <PartnerReferralsPage /> },
              { path: "/referral-portal/security", element: <PartnerSecurityPage /> },
              { path: "/referral-portal/notifications", element: <NotificationListPage /> },
              { path: "/referral-portal/security/password", element: <ChangePasswordPage backTo="/referral-portal/security" /> },
              { path: "/referral-portal/leads", element: <ReferralPartnerLeadsPage /> },
              { path: "/referral-portal/commission-rules", element: <PartnerFinancialRulesPage /> },
              { path: "/referral-portal/commissions", element: <PartnerFinancialLedgerPage /> },
              { path: "/referral-portal/payouts", element: <PartnerFinancialLedgerPage payouts /> },
              { path: "/referral-portal/commissions/legacy", element: <ReferralPartnerCommissionHistoryPage /> },
            ],
          },
        ],
      },
    ],
  },
]);
