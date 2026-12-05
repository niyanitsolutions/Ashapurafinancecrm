import { apiRequest, apiRequestRaw } from "@/shared/api/client";
import type { FormDefinition } from "@/features/customer/api";

export interface PartnerReferral {
  id: string; application_code: string; customer_id: string; customer_name?: string;
  mobile?: string; product_id: string; product_name?: string; application_status?: string;
  status: string; version: number; form_data: Record<string, unknown>; created_at: string;
  partner_attribution: { partner_id: string; referral_id: string; origin: string; submission_mode: string; state: string; released_at?: string };
}
export interface ReferralDetail extends PartnerReferral {
  form: FormDefinition; validation_errors: string[]; missing_documents: string[];
  documents: { id: string; document_type_id: string; document_type_name: string; verification_status: string; side?: string }[];
}
export interface PartnerLink { id: string; product_id: string; status: string; created_at: string; expires_at: string; submission_mode: string; path?: string }
export const referralProducts = () => apiRequest<{ id: string; name: string }[]>("/referral-partners/me/referral-products");
export const listReferrals = (page: number) => apiRequestRaw<PartnerReferral[]>(`/referral-partners/me/referrals?page=${page}&page_size=20`);
export const getReferral = (id: string) => apiRequest<ReferralDetail>(`/referral-partners/me/referrals/${id}`);
export const createManualReferral = (payload: { request_key: string; full_name: string; mobile: string; email?: string; product_id: string; customer_consent: boolean; form_data: Record<string, unknown> }) => apiRequest<PartnerReferral>("/referral-partners/me/referrals", { method: "POST", body: JSON.stringify(payload) });
export const editReferral = (record: PartnerReferral) => apiRequest<PartnerReferral>(`/referral-partners/me/referrals/${record.id}`, { method: "PATCH", body: JSON.stringify({ version: record.version, form_data: record.form_data }) });
export const referralAction = (record: PartnerReferral, action: string) => apiRequest<PartnerReferral>(`/referral-partners/me/referrals/${record.id}/action`, { method: "POST", body: JSON.stringify({ version: record.version, action }) });
export async function uploadReferralDocument(id: string, documentType: string, side: string | null, file: File, password?: string) {
  const body = new FormData(); body.append("document_type_id", documentType); body.append("file", file);
  if (side) body.append("side", side); if (password) body.append("pdf_password", password);
  return apiRequest(`/referral-partners/me/referrals/${id}/documents`, { method: "POST", body });
}
export const referralDocument = (id: string, documentId: string) => apiRequest<{ url: string }>(`/referral-partners/me/referrals/${id}/documents/${documentId}`);
export const generateCustomerLink = (product_id: string) => apiRequest<PartnerLink>("/referral-partners/me/customer-links", { method: "POST", body: JSON.stringify({ product_id }) });
export const listCustomerLinks = (page: number) => apiRequestRaw<PartnerLink[]>(`/referral-partners/me/customer-links?page=${page}&page_size=20`);
export const resolvePartnerLink = (token: string) => apiRequest<{ product_name: string; expires_at: string; status: string }>(`/partner-links/${encodeURIComponent(token)}`);
export const claimPartnerLink = (token: string, request_key: string, customer_consent: boolean) => apiRequest<{ application_id: string }>(`/partner-links/${encodeURIComponent(token)}/claim`, { method: "POST", body: JSON.stringify({ request_key, customer_consent }) });
