import { createContext, useContext } from "react";
import { apiRequest } from "@/shared/api/client";

export interface PartnerAccess {
  allowed: boolean;
  reason: string | null;
  approval_status: string;
  kyc_status: string;
}
export const REFERRAL_RESTRICTION = "Customer referrals are available only after your KYC is approved and your Partner account is active. Please contact the administrator if you need assistance.";
export const getPartnerAccess = () => apiRequest<PartnerAccess>("/referral-partners/me/referral-access");
export const PartnerAccessContext = createContext<{ access: PartnerAccess | null; loading: boolean }>({ access: null, loading: true });
export const usePartnerAccess = () => useContext(PartnerAccessContext);

export function partnerStatusMessage(access: PartnerAccess): string | null {
  if (access.approval_status === "deactivated") return "Your Partner account is currently suspended. Please contact the administrator.";
  if (access.approval_status !== "active") return "Your Partner account is currently inactive.";
  if (access.kyc_status === "rejected" || access.kyc_status === "reupload_required") return "Your KYC requires attention. Please review the status.";
  if (access.kyc_status !== "approved") return "Your KYC is awaiting approval.";
  return access.allowed ? null : access.reason;
}
