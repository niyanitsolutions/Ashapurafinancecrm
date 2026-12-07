import { BUTTON_BASE_CLASSES, BUTTON_SIZE_CLASSES, BUTTON_VARIANT_CLASSES } from "@/components/buttons/Button";
import { Link } from "react-router-dom";
import { PartnerMetrics } from "../components/PartnerMetrics";
import { partnerStatusMessage, usePartnerAccess } from "../partnerAccess";

export function ReferralPartnerDashboardPage() {
  const { access, loading } = usePartnerAccess();
  const message = access ? partnerStatusMessage(access) : "Partner status is unavailable. Please refresh to retry. Referral creation is disabled until status can be verified.";
  return <div className="space-y-5"><h1 className="text-xl font-semibold">Partner Dashboard</h1>
    {loading ? <p role="status">Loading Partner status...</p> : message && <p role="status" className="rounded-card border border-warning/40 bg-warning/10 p-4 text-sm">{message}</p>}
    <PartnerMetrics /><div className="flex flex-wrap gap-4 text-sm"><Link className={`${BUTTON_BASE_CLASSES} ${BUTTON_SIZE_CLASSES.md} ${BUTTON_VARIANT_CLASSES.secondary} no-underline` } to="/referral-portal/referrals">My Referrals</Link><Link className={`${BUTTON_BASE_CLASSES} ${BUTTON_SIZE_CLASSES.md} ${BUTTON_VARIANT_CLASSES.secondary} no-underline` } to="/referral-portal/leads">Historical Leads</Link><Link className={`${BUTTON_BASE_CLASSES} ${BUTTON_SIZE_CLASSES.md} ${BUTTON_VARIANT_CLASSES.secondary} no-underline` } to="/referral-portal/commissions">My Commissions</Link><Link className={`${BUTTON_BASE_CLASSES} ${BUTTON_SIZE_CLASSES.md} ${BUTTON_VARIANT_CLASSES.secondary} no-underline` } to="/referral-portal/payouts">Payout History</Link></div>
  </div>;
}
