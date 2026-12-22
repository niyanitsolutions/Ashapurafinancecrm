import { apiBlob, apiRequest, apiRequestRaw } from "@/shared/api/client";

export interface KycField {
  key: string; label: string; field_type: string; required: boolean; hidden: boolean;
  help_text: string; options: string[]; allowed_types: string[]; max_size_mb: number;
  visible_when?: { field_key: string; operator: string; value: unknown } | null;
  validation?: Record<string, unknown> | null;
}
export function kycFieldVisible(field: KycField, answers: Record<string, unknown>): boolean {
  if (field.hidden) return false;
  const condition = field.visible_when;
  if (!condition) return true;
  if (condition.operator === "in") return Array.isArray(condition.value) && condition.value.includes(answers[condition.field_key]);
  if (condition.operator === "not_equals") return answers[condition.field_key] !== condition.value;
  return answers[condition.field_key] === condition.value;
}
export interface KycForm {
  id: string; form_version: number; agreement_required?: boolean; agreement_filenames?: Record<string, string>; fields: KycField[]; agreement_ids: string[];
  aadhaar_format: string; retention_days: number; retention_policy: string; retention_policy_approved: boolean;
}
export interface KycDocument {
  id: string; label?: string; reviewed_at?: string; reviewed_by?: string; filename?: string; field_key: string; review_status: string; review_reason?: string;
  content_type: string; version: number; file_size_bytes?: number; form_version_id?: string;
  replaces_document_id?: string; retention_until?: string; purged_at?: string | null;
}
export interface KycRecord {
  has_approved_baseline?: boolean;
  approved_baseline_current?: boolean;
  changed_fields?: { key: string; before: unknown; after: unknown }[];
  changed_documents?: string[];
  submission_number?: number; submission_id?: string | null; submitted_documents?: KycDocument[]; submitted_document_ids?: Record<string, string>; draft_document_ids?: Record<string, string>;
  review_reason?: string;
  version: number; status: string; partner_id: string; form_version_id?: string;
  answers: Record<string, unknown>; document_ids: Record<string, string>;
  accepted_agreement_ids: string[]; documents: KycDocument[];
  identity: { full_name: string; mobile: string; email?: string };
  history: { id: string; event_type: string; created_at: string; metadata: Record<string, unknown> }[];
}
export interface PartnerAgreements { form_version_id: string; agreement_ids: string[]; accepted_agreement_ids: string[]; retention_policy: string }
export const getPartnerAgreements = () => apiRequest<PartnerAgreements>("/referral-partners/me/kyc/terms");
export const acceptPartnerAgreements = (terms: PartnerAgreements) => apiRequest<PartnerAgreements>("/referral-partners/me/kyc/terms", { method: "POST", body: JSON.stringify({ form_version_id: terms.form_version_id, agreement_ids: terms.agreement_ids }) });
export const getKyc = (partnerId?: string) => apiRequest<KycRecord>(partnerId ? `/referral-partners/kyc/review/${partnerId}` : "/referral-partners/me/kyc");
export const beginKycUpdate = (version: number) => apiRequest<KycRecord>("/referral-partners/me/kyc/update", { method: "POST", body: JSON.stringify({ version }) });
export const revealKycReviewValues = (id: string) => apiRequest<Record<string, unknown>>(`/referral-partners/kyc/review/${id}/sensitive`);
export const getKycForm = (owner = false, versionId?: string) => apiRequest<KycForm>(`${owner ? "/referral-partners/kyc/configuration" : "/referral-partners/me/kyc/configuration"}${versionId ? `?version_id=${encodeURIComponent(versionId)}` : ""}`, { cache: "no-store" });
export const getKycDefaults = () => apiRequest<KycForm>("/referral-partners/kyc/configuration/defaults");
export const publishKycForm = (form: KycForm, requestKey: string) => apiRequest<KycForm>("/referral-partners/kyc/configuration", { method: "POST", body: JSON.stringify({ ...form, request_key: requestKey, base_form_version_id: form.id || null }) });
export const saveKyc = (record: KycRecord, formId: string, submit: boolean) => apiRequest<KycRecord>(`/referral-partners/me/kyc${submit ? "/submit" : ""}`, {
  method: submit ? "POST" : "PUT", body: JSON.stringify({ version: record.version, form_version_id: formId, answers: record.answers, document_ids: record.document_ids, accepted_agreement_ids: record.accepted_agreement_ids }),
});
export async function uploadKycFile(file: File, fieldKey: string, formId: string, password?: string, agreement = false, consent = false) {
  const data = new FormData(); data.append("file", file); data.append("field_key", fieldKey); data.append("form_version_id", formId);
  if (password) data.append("pdf_password", password);
  data.append("consent", String(consent));
  return apiRequest<KycDocument>(agreement ? "/referral-partners/kyc/agreements" : "/referral-partners/me/kyc/documents", { method: "POST", body: data });
}
export async function openKycFile(id: string, owner = false) {
  const blob = await apiBlob(`/referral-partners/${owner ? "kyc" : "me/kyc"}/documents/${id}/content`);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a"); link.href = url; link.download = blob.type === "application/pdf" ? "partner-document.pdf" : "partner-document.png"; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export const reviewKycDocument = (id: string, version: number, action: string, reason: string, submissionId?: string | null) => apiRequest<{ review_status: string; version: number; review_reason: string; reviewed_at: string; reviewed_by: string }>(`/referral-partners/kyc/documents/${id}/review`, { method: "POST", body: JSON.stringify({ version, action, reason, submission_id: submissionId }) });
export const reviewKyc = (id: string, version: number, action: string, reason: string, verified_fields: string[]) => apiRequest<KycRecord>(`/referral-partners/kyc/review/${id}`, { method: "POST", body: JSON.stringify({ version, action, reason, verified_fields }) });
export const listKycQueue = (page: number, status: string, search: string) => apiRequestRaw<{ id: string; full_name: string; mobile: string; kyc_status?: string }[]>(`/referral-partners/kyc/review?page=${page}&page_size=20&status=${encodeURIComponent(status)}&search=${encodeURIComponent(search)}`);
