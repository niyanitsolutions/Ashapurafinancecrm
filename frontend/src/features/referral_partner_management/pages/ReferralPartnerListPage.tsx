import { PartnerDetails, partnerLinkClass } from "../components/PartnerDetails";
import { useEffect, useState } from "react";
import { CommissionCoverage } from "../components/CommissionCoverage";
import { Link } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { FormField } from "@/components/forms/FormField";
import { EmptyState } from "@/components/layout/EmptyState";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { ConfirmDialog } from "@/components/overlays/ConfirmDialog";
import { Modal } from "@/components/overlays/Modal";
import { Pagination } from "@/components/tables/Pagination";
import { usePermissions } from "@/features/access_control/usePermissions";
import { isPasswordStrong, PasswordStrengthChecklist } from "@/features/auth/components/PasswordStrengthChecklist";
import { Icon } from "@/theme/icons";
import { useListDelete } from "@/features/bin/useListDelete";
import { getErrorMessage } from "@/features/customer/errors";
import {
  approveReferralPartner,
  createReferralPartner,
  deactivateReferralPartner,
  listReferralPartners,
  type ReferralPartner,
} from "@/features/referral_partner_management/api";

const PAGE_SIZE = 20;

function CreatePartnerModal({ onClose, onSaved }: { onClose: () => void; onSaved: (successMessage: string) => void }) {
  const [fullName, setFullName] = useState("");
  const [mobile, setMobile] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [temporaryPassword, setTemporaryPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!fullName.trim()) {
      setError("Full name is required.");
      return;
    }
    if (!isPasswordStrong(password) || new TextEncoder().encode(password).length > 72) {
      setError("Password must meet the requirements below and be at most 72 bytes.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Password confirmation does not match.");
      return;
    }
    setIsSubmitting(true);
    try {
      await createReferralPartner({
        full_name: fullName.trim(), mobile, email: email || undefined,
        initial_password: password, confirm_password: confirmPassword, temporary_password: temporaryPassword,
      });
      setPassword("");
      setConfirmPassword("");
      onSaved(`Partner account created. They can log in with mobile ${mobile} and the initial password you set${temporaryPassword ? "; a password change is required on first login" : ""}. Referrals remain blocked until approval.`);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      open
      onClose={() => { if (!isSubmitting) onClose(); }}
      title="Create Partner Account"
      description="Set an initial password and share it securely with the Partner. The account starts pending approval."
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button type="submit" form="create-partner-form" size="sm" loading={isSubmitting}>
            Create Account
          </Button>
        </>
      }
    >
      <form id="create-partner-form" onSubmit={onSubmit}>
        <ErrorBanner message={error} />
        <div className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
          <FormField label="Full Name" value={fullName} onChange={(e) => setFullName(e.target.value)} maxLength={200} disabled={isSubmitting} required />
          <FormField label="Mobile Number" type="tel" inputMode="numeric" pattern="[6-9][0-9]{9}" maxLength={10} value={mobile} onChange={(e) => setMobile(e.target.value)} disabled={isSubmitting} required />
          <FormField label="Email Address (optional)" type="email" value={email} onChange={(e) => setEmail(e.target.value)} disabled={isSubmitting} />
        </div>
        <div className="relative">
          <FormField label="Initial Password" type={showPassword ? "text" : "password"} autoComplete="new-password" value={password} onChange={(e) => { setPassword(e.target.value); setTemporaryPassword(false); }} className="pr-12" disabled={isSubmitting} required />
          <button type="button" aria-label={showPassword ? "Hide passwords" : "Show passwords"} aria-pressed={showPassword} className="absolute right-3 top-9 text-text/60" onClick={() => setShowPassword(!showPassword)}>
            <Icon name={showPassword ? "eye-off" : "eye"} />
          </button>
        </div>
        <PasswordStrengthChecklist password={password} />
        <FormField label="Confirm Password" type={showPassword ? "text" : "password"} autoComplete="new-password" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} disabled={isSubmitting} required />
        <Button type="button" variant="secondary" size="sm" disabled={isSubmitting} onClick={() => {
          setError(null);
          const random = crypto.getRandomValues(new Uint8Array(18));
          const generated = `Aa1!${Array.from(random, (n) => n.toString(16).padStart(2, "0")).join("")}`;
          setPassword(generated);
          setConfirmPassword(generated);
          setTemporaryPassword(true);
          setShowPassword(true);
        }}>Generate Temporary Password</Button>
        {temporaryPassword && <p className="mt-2 text-sm text-text/60">The Partner must change this temporary password on first login. Copy it now and share it securely; it cannot be retrieved later.</p>}
      </form>
    </Modal>
  );
}

export function ReferralPartnerListPage() {
  const [commissionPartner, setCommissionPartner] = useState<string | null>(null);
  const { isOwner } = usePermissions();
  const canCreate = isOwner;
  const [reloadKey, setReloadKey] = useState(0);
  const del = useListDelete("referral_partners", () => setReloadKey((k) => k + 1));
  const [items, setItems] = useState<ReferralPartner[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [approvalStatus, setApprovalStatus] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [viewPartner,setViewPartner] = useState<ReferralPartner | null>(null);
  const [deactivateTarget, setDeactivateTarget] = useState<ReferralPartner | null>(null);

  const load = () => {
    setIsLoading(true);
    listReferralPartners({ page, page_size: PAGE_SIZE, approval_status: approvalStatus || undefined })
      .then((res) => {
        setItems(res.data);
        setTotal(res.pagination?.total ?? res.data.length);
      })
      .catch((err) => setError(getErrorMessage(err)))
      .finally(() => setIsLoading(false));
  };

  useEffect(load, [page, approvalStatus, reloadKey]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const run = async (action: () => Promise<unknown>, successMessage: string) => {
    setError(null);
    setMessage(null);
    try {
      await action();
      setMessage(successMessage);
      load();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  return (
    <SimplePageLayout
      title="Channel Partners"
      subtitle="Manage the partners who refer leads to you, and their approval status."
      actions={canCreate ? <Button size="sm" onClick={() => setIsCreateOpen(true)}>+ Create Partner Account</Button> : undefined}
    >
      {commissionPartner && <Modal open title="Partner commission setup" onClose={() => setCommissionPartner(null)}><CommissionCoverage partnerId={commissionPartner} /></Modal>}
      {message && <p className="mb-4 text-sm text-success">{message}</p>}
      <ErrorBanner message={error} />
      <ErrorBanner message={del.error} />
      {del.bulkBar}

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <select value={approvalStatus} onChange={(e) => { setPage(1); setApprovalStatus(e.target.value); }} className="rounded-xl border border-border px-3.5 py-2.5 text-sm bg-card">
          <option value="">All Statuses</option>
          <option value="pending_approval">Pending Approval</option>
          <option value="active">Active</option>
          <option value="deactivated">Deactivated</option>
        </select>
      </div>

      {!isLoading && items.length === 0 ? (
        <EmptyState
          icon="referral"
          title="No channel partners yet"
          description="Add your first channel partner to start tracking their referred leads and commissions."
          primaryAction={canCreate ? { label: "+ Create Partner Account", onClick: () => setIsCreateOpen(true) } : undefined}
        />
      ) : (
        <div className="bg-card border border-border rounded-card shadow-card overflow-x-auto">
          <table className="w-full min-w-[1100px] text-sm">
            <thead>
              <tr className="border-b border-border text-left text-text/60">
                {del.enabled && (
                  <th className="px-4 py-3 w-10">
                    <input
                      type="checkbox"
                      aria-label="Select all"
                      className="accent-primary"
                      checked={items.length > 0 && items.every((p) => del.isSelected(p.id))}
                      onChange={() => del.toggleAll(items.map((p) => p.id))}
                    />
                  </th>
                )}
                <th className="px-4 py-3">Code</th>
                <th className="px-4 py-3">Name</th>
                <th className="px-4 py-3">Mobile</th>
                <th className="px-4 py-3">Business</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3"></th>
              </tr>
            </thead>
            <tbody>
              {isLoading && <tr><td colSpan={del.enabled ? 7 : 6} className="px-4 py-6 text-center text-text/50">Loading…</td></tr>}
              {!isLoading &&
                items.map((partner) => (
                  <tr key={partner.id} className="border-b border-border last:border-0 hover:bg-background">
                    {del.enabled && (
                      <td className="px-4 py-3">
                        <input
                          type="checkbox"
                          aria-label={`Select ${partner.partner_code}`}
                          className="accent-primary"
                          checked={del.isSelected(partner.id)}
                          onChange={() => del.toggle(partner.id)}
                        />
                      </td>
                    )}
                    <td className="px-4 py-3">{partner.partner_code}</td>
                    <td className="px-4 py-3">{partner.full_name}</td>
                    <td className="px-4 py-3">{partner.mobile}</td>
                    <td className="px-4 py-3">{partner.business_name || "—"}</td>
                    <td className="px-4 py-3 capitalize">{partner.approval_status.replace("_", " ")}<span className="block text-xs text-text/60">KYC: {(partner.kyc_status ?? "pending").replaceAll("_", " ")}</span></td>
                    <td className="min-w-80 px-4 py-3"><div className="flex flex-wrap items-center gap-2">
                      <Button size="sm" variant="secondary" onClick={()=>setViewPartner(partner)}>View</Button>
                      {/* Approve/Deactivate stay Owner-only server-side (no matrix-grantable
                          permission exists for them) — gate on isOwner, not a permission check. */}
                      {isOwner && partner.approval_status !== "active" && (
                        <button type="button" disabled={partner.kyc_status !== "approved"} title={partner.kyc_status !== "approved" ? "Approve complete KYC before activation" : "Activate Partner"} onClick={() => run(() => approveReferralPartner(partner.id), "Partner account activated.")} className="text-primary hover:underline text-xs mr-3 disabled:opacity-50">
                          Activate
                        </button>
                      )}
                      {isOwner && partner.kyc_status === "approved" && <Button size="sm" variant="secondary" onClick={() => setCommissionPartner(partner.id)}>Commission Setup</Button>}{isOwner && <><Link className={partnerLinkClass} to={`/referral-partners/kyc-review?partner_id=${partner.id}`}>KYC Review</Link><Link className={partnerLinkClass} to={`/referral-partners/${partner.id}/settings`}>Referral Settings</Link></>}
                      {isOwner && partner.approval_status !== "deactivated" && (
                        <Button size="sm" variant="danger" onClick={() => setDeactivateTarget(partner)}>Deactivate</Button>
                      )}
                      {del.enabled && (
                        <Button size="sm" variant="danger" onClick={() => del.requestDelete(partner.id)}>Delete</Button>
                      )}
                      {!isOwner && <span className="text-text/30">—</span>}
                    </div></td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
      )}

      <Pagination page={page} totalPages={totalPages} totalItems={total} pageSize={PAGE_SIZE} itemLabel="partners" onPageChange={setPage} />

      {isCreateOpen && canCreate && (
        <CreatePartnerModal
          onClose={() => setIsCreateOpen(false)}
          onSaved={(successMessage) => {
            setIsCreateOpen(false);
            setMessage(successMessage);
            load();
          }}
        />
      )}

      {viewPartner && <PartnerDetails partner={viewPartner} owner={isOwner} onClose={()=>setViewPartner(null)}/>}
      <ConfirmDialog
        open={deactivateTarget !== null}
        title="Deactivate Referral Partner"
        message={deactivateTarget ? `Deactivate ${deactivateTarget.full_name}? They will no longer be able to submit leads.` : ""}
        confirmLabel="Deactivate"
        confirmVariant="danger"
        onConfirm={async () => {
          if (!deactivateTarget) return;
          await run(() => deactivateReferralPartner(deactivateTarget.id), "Referral Partner deactivated.");
          setDeactivateTarget(null);
        }}
        onClose={() => setDeactivateTarget(null)}
      />
      {del.dialog}
    </SimplePageLayout>
  );
}
