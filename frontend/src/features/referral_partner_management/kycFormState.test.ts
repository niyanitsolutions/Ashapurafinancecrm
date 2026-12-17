import { expect, it } from "vitest";
import { applyKycVersion, kycErrors, kycVersionChanges, restoreKycUploads } from "./kycFormState";
import type { KycField, KycForm, KycRecord } from "./kycApi";

const field = (key: string, field_type: string, changes = {}): KycField => ({ key, label: key, field_type, required: true, hidden: false, options: [], help_text: "", allowed_types: ["image/jpeg"], max_size_mb: 5, ...changes });
const form: KycForm = { id: "old", form_version: 1, fields: [field("name", "text"), field("choice", "dropdown", { options: ["old"] }), field("pan", "file"), field("consent", "checkbox")], agreement_ids: ["terms-old"], aadhaar_format: "either", retention_days: 365, retention_policy: "Private policy", retention_policy_approved: true };
const record: KycRecord = { version: 1, status: "pending", partner_id: "partner", answers: { upi_id:"synthetic@upi", name: "Name", choice: "old", consent: true }, document_ids: { pan: "doc" }, documents: [{ id: "doc", field_key: "pan", filename: "pan.jpg", content_type: "image/jpeg", file_size_bytes: 100, review_status: "pending", version: 1 }], accepted_agreement_ids: ["terms-old"], identity: { full_name: "Partner", mobile: "9700011000" }, history: [] };

it("restores an upload confirmed before Save Draft without changing saved or locked history", () => {
  const reopened = { ...record, document_ids: {}, documents: [{ ...record.documents[0], form_version_id: form.id }] };
  expect(restoreKycUploads(reopened, form).document_ids).toEqual({ pan: "doc" });
  expect(reopened.document_ids).toEqual({});
  expect(restoreKycUploads({ ...reopened, status: "submitted" }, form).document_ids).toEqual({});
  expect(restoreKycUploads({ ...reopened, documents: [{ ...reopened.documents[0], purged_at: "2026-01-01" }] }, form).document_ids).toEqual({});
});

it("revalidates changed options, required fields and agreements against the new configuration", () => {
  const next = { ...form, id: "new", fields: [field("choice", "dropdown", { options: ["new"] }), field("required", "text")], agreement_ids: ["terms-new"] };
  const updated = applyKycVersion(record, form, next);
  const errors = kycErrors(updated, next, []);
  expect(errors.choice).toMatch(/must be one of/);
  expect(errors.required).toMatch(/required/);
  expect(errors.agreements).toMatch(/Read and accept/);
  expect(kycVersionChanges(form, next)).toContain("Agreement versions");
});
it("preserves compatible upload IDs and immutable source values", () => {
  const next = { ...form, id: "new", form_version: 2 };
  expect(applyKycVersion(record, form, next).document_ids).toEqual({ pan: "doc" });
  expect(record.document_ids).toEqual({ pan: "doc" });
  expect(record.accepted_agreement_ids).toEqual(["terms-old"]);
});
it("requires replacement for incompatible uploads and renewed consent for changed retention", () => {
  const next = { ...form, retention_days: 100, fields: [field("pan", "file", { allowed_types: ["application/pdf"] }), field("consent", "checkbox")] };
  const updated = applyKycVersion(record, form, next);
  expect(updated.document_ids).toEqual({});
  expect(updated.answers.consent).toBe(false);
  expect(updated.documents).toBe(record.documents);
  expect(kycErrors(updated, next, []).pan).toMatch(/required/);
});
