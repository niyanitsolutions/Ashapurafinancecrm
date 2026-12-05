import { useEffect, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { PartnerMetrics } from "../components/PartnerMetrics";
import { getErrorMessage } from "@/features/customer/errors";
import { getOwnPartner, type ReferralPartner } from "../api";

export function ReferralPartnerDashboardPage() {
  const [partner, setPartner] = useState<ReferralPartner | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { getOwnPartner().then(setPartner).catch(err => setError(getErrorMessage(err))); }, []);
  if (error) return <p role="alert" className="text-sm text-danger">{error}</p>;
  if (!partner) return <p role="status">Loading Partner dashboard...</p>;
  if (partner.kyc_status !== "approved") return <Navigate to="/referral-portal/kyc" replace />;
  return <div className="space-y-5"><h1 className="text-xl font-semibold">Partner Dashboard</h1>
    {partner.approval_status !== "active" && <p className="rounded-card border border-warning/40 bg-warning/10 p-4 text-sm">{partner.approval_status === "pending_approval" ? "Your account awaits Owner activation. Referral submission is unavailable until activation." : "Your account is suspended. Historical records are preserved; contact the Owner for review."}</p>}
    <PartnerMetrics /><div className="flex flex-wrap gap-4 text-sm"><Link className="text-primary underline" to="/referral-portal/referrals">My Referrals</Link><Link className="text-primary underline" to="/referral-portal/leads">Historical Leads</Link><Link className="text-primary underline" to="/referral-portal/commissions">My Commissions</Link><Link className="text-primary underline" to="/referral-portal/payouts">Payout History</Link></div>
  </div>;
}
