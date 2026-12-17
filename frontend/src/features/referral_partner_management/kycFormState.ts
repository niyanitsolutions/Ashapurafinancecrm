import { validUpi } from "./upi";
import { ApiError } from "@/shared/api/client";
import { normalizeFieldValue, validateField } from "@/components/forms/fieldValidation";
import type { FormField } from "@/features/customer/api";
import { kycFieldVisible, type KycForm, type KycRecord } from "./kycApi";

export const fileKinds = ["file", "image", "pdf", "signature"];
const scalarKinds: Record<string, FormField["field_type"]> = { dropdown: "select", radio: "select", email: "text", mobile: "text", address: "textarea" };

// The upload endpoint persists files before Save Draft attaches their IDs. Recover
// the newest confirmed pending upload when reopening, without changing history.
export function restoreKycUploads(record: KycRecord, form: KycForm): KycRecord {
  if (!["pending", "rejected", "reupload_required"].includes(record.status)) return record;
  const document_ids = { ...record.document_ids };
  const seen = new Set<string>();
  for (const doc of record.documents) {
    if (doc.form_version_id !== form.id || seen.has(doc.field_key)) continue;
    seen.add(doc.field_key);
    const field = form.fields.find(field => field.key === doc.field_key && fileKinds.includes(field.field_type));
    if (!field || doc.review_status !== "pending" || doc.purged_at || (doc.retention_until && Date.parse(doc.retention_until) <= Date.now())) continue;
    if (!field.allowed_types.includes(doc.content_type) || (doc.file_size_bytes ?? 0) > field.max_size_mb * 1024 * 1024) continue;
    if (!document_ids[doc.field_key] || doc.replaces_document_id === document_ids[doc.field_key]) document_ids[doc.field_key] = doc.id;
  }
  return { ...record, document_ids };
}

export function kycVersionChanges(old: KycForm, next: KycForm): string[] {
  const changes = next.fields.filter(field => JSON.stringify(field) !== JSON.stringify(old.fields.find(prior => prior.key === field.key))).map(field => field.label);
  const removed = old.fields.filter(field => !next.fields.some(current => current.key === field.key)).map(field => `Removed: ${field.label}`);
  if (JSON.stringify(old.agreement_ids) !== JSON.stringify(next.agreement_ids)) changes.push("Agreement versions");
  if (old.retention_policy !== next.retention_policy || old.retention_days !== next.retention_days) changes.push("Retention policy");
  if (old.aadhaar_format !== next.aadhaar_format) changes.push("Required Aadhaar document format");
  return [...changes, ...removed];
}

export function kycErrors(record: KycRecord, form: KycForm, accepted: string[]) {
  const errors: Record<string, string> = {};
  if(!validUpi(record.answers.upi_id))errors.upi_id="Enter a valid UPI ID such as name@bank or mobilenumber@bank.";
  for (const field of form.fields.filter(field => kycFieldVisible(field, record.answers))) {
    const value = fileKinds.includes(field.field_type) ? record.document_ids[field.key] : record.answers[field.key];
    const document = record.documents.find(doc => doc.id === value);
    if (field.required && (value === undefined || value === null || value === "" || value === false || (document && ["rejected", "reupload_required"].includes(document.review_status)))) errors[field.key] = `${field.label} is required.`;
    if (!fileKinds.includes(field.field_type) && !(["pan_number", "account_number", "confirm_account_number"].includes(field.key) && String(value).startsWith("*"))) {
      const definition: FormField = {
        key: field.key, label: field.label, required: field.required, section: null,
        field_type: scalarKinds[field.field_type] ?? field.field_type as FormField["field_type"],
        options: field.options, options_source: "static",
        validation: (field.validation ?? (["email", "mobile"].includes(field.field_type) ? { format: field.field_type } : null)) as FormField["validation"],
      };
      const error = validateField(definition, normalizeFieldValue(definition, value));
      if (error) errors[field.key] = error;
    }
  }
  if (!form.agreement_ids.every(id => accepted.includes(id))) errors.agreements = "Read and accept every agreement for this form version.";
  return errors;
}

export function serverKycErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError) || !error.details || typeof error.details !== "object") return {};
  if ("field_errors" in error.details) return error.details.field_errors as Record<string, string>;
  if (Array.isArray(error.details)) return Object.fromEntries(error.details.filter(item => item.loc?.length).map(item => [item.loc.at(-1), item.msg]));
  return {};
}

export function applyKycVersion(record: KycRecord, old: KycForm, next: KycForm): KycRecord {
  const compatible = next.fields.filter(field => old.fields.some(prior => prior.key === field.key && prior.field_type === field.field_type));
  const answers = Object.fromEntries(Object.entries(record.answers).filter(([key]) => compatible.some(field => field.key === key)));
  if (old.retention_policy !== next.retention_policy || old.retention_days !== next.retention_days) answers.consent = false;
  if (next.aadhaar_format !== "either" && answers.aadhaar_type !== next.aadhaar_format) answers.aadhaar_type = next.aadhaar_format;
  const document_ids = Object.fromEntries(Object.entries(record.document_ids).filter(([key, id]) => {
    const field = compatible.find(field => field.key === key);
    const doc = record.documents.find(doc => doc.id === id);
    return field && doc && field.allowed_types.includes(doc.content_type) && (doc.file_size_bytes ?? 0) <= field.max_size_mb * 1024 * 1024;
  }));
  return { ...record, answers, document_ids };
}
