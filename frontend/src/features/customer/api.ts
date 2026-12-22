import { registrationQRToken } from "@/features/public_qr/registrationContext";
import { ApiError, apiRequest, apiRequestRaw, type PaginationMeta } from "@/shared/api/client";
import type { NamedMasterData } from "@/features/system_settings/api";

export interface Address {
  line1: string;
  line2?: string | null;
  city: string;
  state: string;
  pincode: string;
  country?: string;
}

export type RegistrationSource = "lead" | "direct";

export interface Customer {
  id: string;
  customer_code: string;
  full_name: string;
  mobile: string;
  email: string | null;
  date_of_birth: string | null;
  gender: string | null;
  pan_number_masked: string | null;
  aadhaar_number_masked: string | null;
  address: Address | null;
  status: string;
  converted_from_lead_id: string | null;
  registration_source: RegistrationSource;
  lead_code: string | null;
  lead_source_name: string | null;
  created_at: string;
}

export interface CustomerListItem {
  id: string;
  customer_code: string;
  full_name: string;
  mobile: string;
  email: string | null;
  status: string;
  registration_source: RegistrationSource;
  created_at: string;
}

export interface CompleteProfileInput {
  full_name: string;
  email?: string;
  date_of_birth?: string;
  gender?: string;
  pan_number?: string;
  aadhaar_number?: string;
  address?: Address;
}

export type UpdateProfileInput = Partial<CompleteProfileInput>;

// Phase 3.1 — conditional visibility: this field only counts/renders when the named
// controlling field's current value matches (mirrors backend field_validation.py).
export interface FieldCondition {
  field_key: string;
  operator: "equals" | "not_equals" | "in";
  value: unknown;
}

// Phase 3.1 — declarative validation metadata; `format` selects a built-in regex
// (kept in one place, `fieldValidation.ts`, mirroring the backend's own single source).
// Governance round — min_value/max_value/min_date/max_date/mask/auto_uppercase/trim.
export interface FieldValidation {
  min_length?: number | null;
  max_length?: number | null;
  pattern?: string | null;
  format?: "email" | "mobile" | "pan" | "aadhaar" | "ifsc" | "gst" | "pincode" | null;
  min_value?: number | null;
  max_value?: number | null;
  min_date?: string | null;
  max_date?: string | null;
  mask?: string | null;
  auto_uppercase?: boolean;
  trim?: boolean;
}

// Governance round — `source`/`master_key` trace a field back to its Master Template
// origin (see backend `app.features.customer.models` module docstring): a "master"
// field may be hidden/relabelled/reordered/re-validated by the Owner but never
// deleted/re-keyed/re-typed; a "custom" field (Owner-added) is fully free.
export type FieldSource = "master" | "custom";

export interface FormField {
  key: string;
  label: string;
  field_type: "text" | "number" | "date" | "select" | "textarea" | "checkbox";
  required: boolean;
  options: string[] | null;
  // Grouping label (e.g. "Basic Information") — null on older/ungrouped schemas, in
  // which case every field should render as one flat, unlabeled group.
  section: string | null;
  visible_when?: FieldCondition | null;
  validation?: FieldValidation | null;
  options_source?: "static" | "api";
  // Reserved for a future API-sourced dropdown (states/cities/branches) — no such
  // endpoint exists yet; the renderer already knows how to call one when it does.
  options_endpoint?: string | null;
  source?: FieldSource;
  master_key?: string | null;
  placeholder?: string | null;
  hidden?: boolean;
}

export interface RequiredDocument {
  front_back_optional?: boolean;
  requirement_group?: string | null;
  document_type_id: string;
  document_type_name: string;
  section: string | null;
  note: string | null;
  name_override?: string | null;
  required?: boolean;
  allowed_types?: string[] | null;
  max_size_mb?: number | null;
  multiple_upload?: boolean;
  preview_enabled?: boolean;
  source?: FieldSource;
  hidden?: boolean;
  // Front & Back upload — generic, config-driven: when true, the upload UI collects two
  // independent files ("front"/"back") for this document instead of one.
  front_back_upload?: boolean;
  // Effective password-eligibility — this product schema's own override if explicitly
  // set, otherwise inherited from the document type's global DocumentType.
  // supports_password master-data flag. See DocumentChecklist.
  supports_password?: boolean;
  // Local-editor-only field (Schema Editor) — the backend never populates this on a
  // read; it exists purely so a same-session toggle of the "Password Protected"
  // override survives before Save. See SchemaEditorPage's DocumentsTab.
  password_protected?: boolean | null;
}

// Phase 3.1 — a repeatable block of fields (Co-Applicants, Partners, Nominees, ...).
// Values live at `formData[group.key] = [{fieldKey: value, ...}, ...]`.
export interface RepeatableGroup {
  key: string;
  label: string;
  add_button_label: string | null;
  min_count: number;
  max_count: number | null;
  fields: FormField[];
}

export type SchemaStatus = "active" | "draft" | "archived";

export interface FormDefinition {
  id: string;
  product_category: string;
  product_id: string;
  product_name: string;
  // Insurance Policy Leads redesign — populated for insurance schemas only.
  insurance_category_id: string | null;
  insurance_category_name: string | null;
  fields: FormField[];
  required_documents: RequiredDocument[];
  repeatable_groups: RepeatableGroup[];
  // Schema version/audit metadata — Owner/Admin-only, never render this to a Customer.
  status: SchemaStatus;
  version: number;
  created_by: string | null;
  created_at: string;
  updated_at: string;
  // Governance round — freeze/version lifecycle. `schema_version` is the Owner-facing
  // "Version 2"/"Version 3" — deliberately separate from `version` above (which bumps
  // on every write, including a plain Hide/relabel edit) so it only ever changes via
  // "New Version" and always means what it says.
  is_locked: boolean;
  frozen_at: string | null;
  frozen_by: string | null;
  schema_version: number;
  source_schema_version: number | null;
}

// ---- product schema authoring (Owner) ----
// `source`/`master_key` are deliberately absent from the *Input* shapes below — they're
// never client-supplied. The backend derives them itself by diffing incoming `key`s
// against the stored schema's current fields, which is what makes the master/custom
// split tamper-proof (see `CustomerService.update_form_definition`'s diff-by-key merge).

export interface FormFieldInput {
  key: string;
  label: string;
  field_type: FormField["field_type"];
  required?: boolean;
  options?: string[] | null;
  section?: string | null;
  visible_when?: FieldCondition | null;
  validation?: FieldValidation | null;
  options_source?: "static" | "api";
  options_endpoint?: string | null;
  placeholder?: string | null;
  hidden?: boolean;
}

export interface RequiredDocumentInput {
  document_type_id: string;
  section?: string | null;
  note?: string | null;
  name_override?: string | null;
  required?: boolean;
  allowed_types?: string[] | null;
  max_size_mb?: number | null;
  multiple_upload?: boolean;
  preview_enabled?: boolean;
  hidden?: boolean;
  front_back_upload?: boolean;
  password_protected?: boolean | null;
}

export interface RepeatableGroupInput {
  key: string;
  label: string;
  add_button_label?: string | null;
  min_count?: number;
  max_count?: number | null;
  fields: FormFieldInput[];
}

export interface FormDefinitionCreateInput {
  product_category: string;
  product_id: string;
  fields: FormFieldInput[];
  required_documents: RequiredDocumentInput[];
  repeatable_groups?: RepeatableGroupInput[];
  status?: SchemaStatus;
}

export interface FormDefinitionUpdateInput {
  fields?: FormFieldInput[];
  required_documents?: RequiredDocumentInput[];
  repeatable_groups?: RepeatableGroupInput[];
  status?: SchemaStatus;
}

export interface PortalFinancialData { approved_amount?:number; disbursed_amount?:number; disbursed_at?:string|null; processing_status?:string|null; processing_status_label?:string|null; current_stage_label?:string|null }

export interface ApplicationListItem extends PortalFinancialData {
  submission_source?: string;
  last_customer_activity_at?: string | null;
  id: string;
  application_code: string;
  customer_id: string | null;
  customer_name: string | null;
  lead_id: string | null;
  product_category: string;
  product_id: string;
  product_name: string;
  assigned_to: string | null;
  assigned_to_name: string | null;
  status: "draft" | "submitted";
  created_at: string;
  submitted_at: string | null;
  progress_percent: number;
  // Assignment/status consistency — the linked Loan/Insurance Case, if one exists yet.
  // `assigned_to`/`assigned_to_name` above are always kept in sync with the case's own
  // assignment server-side; these are purely additive so a caller can also show the
  // case's own pipeline status (intentionally distinct from `status` above).
  case_id: string | null;
  case_type: "loan" | "insurance" | null;
  case_code: string | null;
  case_status: string | null;
  case_status_label: string | null;
}

export interface ApplicationDetail extends ApplicationListItem {
  referral_authorization?: boolean | null;
  pending_profile?: Record<string, unknown> | null;
  version?: number;
  form_definition_id: string;
  form_data: Record<string, unknown>;
  updated_at: string;
}

export type DocumentAvailabilityStatus = "uploaded" | "not_available";

export interface ApplicationDocument {
  id: string;
  application_id: string;
  document_type_id: string;
  document_type_name: string;
  file_name: string | null;
  content_type: string | null;
  download_url: string | null;
  // A second, distinct URL for the same file that actually downloads it (real
  // Content-Disposition: attachment) — download_url above stays the inline/Preview URL.
  attachment_url: string | null;
  created_at: string;
  verification_status: "pending" | "verified" | "rejected";
  verified_by_name: string | null;
  verified_at: string | null;
  rejection_reason: string | null;
  document_status: DocumentAvailabilityStatus;
  file_size_bytes: number | null;
  is_current: boolean;
  doc_version: number;
  replaces_document_id: string | null;
  // Boolean only — the actual password is never included here or in any list/get
  // response. See revealDocumentPassword for the dedicated, staff-only reveal call.
  has_password?: boolean;
  // Front & Back upload — which side this row represents; null for every ordinary
  // (non-front-back) document.
  side?: "front" | "back" | null;
}

// `link_status` is the only field guaranteed to be present — every other field is
// populated only for the outcome it's relevant to (never `lead_id`/internal IDs).
export type LinkStatus = "valid" | "not_found" | "expired" | "disabled" | "already_used" | "already_submitted";

export interface ResolvedSecureLink {
  link_status: LinkStatus;
  full_name?: string;
  mobile?: string;
  email?: string;
  product_category?: string;
  product_id?: string;
  product_name?: string;
  has_active_account?: boolean;
  application_reference?: string;
  submitted_at?: string;
  application_status?: string;
  // Application Summary card (valid link only)
  lead_reference?: string;
  created_by_name?: string;
  link_created_at?: string;
  // Expired-link "Contact your Relationship Manager" card only
  relationship_manager_name?: string;
  relationship_manager_mobile?: string;
  relationship_manager_email?: string;
}

export interface SecureLink {
  id: string;
  secure_code: string;
  link_url: string;
  status: "active" | "used" | "revoked";
  expires_at: string;
  one_time_use: boolean;
  created_by: string | null;
  created_by_name: string | null;
  created_at: string;
  used_at: string | null;
  last_opened_at: string | null;
  notification_status: Record<string, string> | null;
}

export type NotifyChannel = "whatsapp" | "sms" | "email";

export interface GenerateSecureLinkInput {
  expiry_minutes?: number;
  one_time_use?: boolean;
  notify_channels?: NotifyChannel[];
}

export interface PaginatedResponse<T> {
  data: T[];
  pagination: PaginationMeta | null;
}

// ---- public onboarding ----

export interface RegistrationDetails {
  mobile: string;
  pin: string;
  confirm_pin: string;
}
export function startDirectRegistration(payload: RegistrationDetails) {
  return apiRequest<import("@/features/auth/pinApi").Challenge>("/customer-registration/start", {
    method: "POST", body: JSON.stringify(payload),
  });
}
export function completeDirectRegistration(payload: RegistrationDetails & { authorization: string }) {
  return apiRequest<null>("/customer-registration/complete", { method: "POST", body: JSON.stringify({ ...payload, qr_entry_token: registrationQRToken() }) });
}

export function resolveSecureLink(secureCode: string) {
  return apiRequest<ResolvedSecureLink>(`/secure-links/${secureCode}`);
}

// ---- secure link claim (authenticated customer) ----

export function claimSecureLink(secureCode: string) {
  return apiRequest<ApplicationDetail>(`/secure-links/${secureCode}/claim`, { method: "POST" });
}

// ---- secure link generation/management (staff) ----

export function getCurrentSecureLink(leadId: string) {
  return apiRequest<SecureLink | null>(`/leads/${leadId}/secure-link`);
}

export function generateSecureLink(leadId: string, input: GenerateSecureLinkInput = {}) {
  return apiRequest<SecureLink>(`/leads/${leadId}/secure-links`, { method: "POST", body: JSON.stringify(input) });
}

export function disableSecureLink(linkId: string) {
  return apiRequest<SecureLink>(`/secure-links/${linkId}/disable`, { method: "POST" });
}

export function notifySecureLink(linkId: string, channels: NotifyChannel[]) {
  return apiRequest<SecureLink>(`/secure-links/${linkId}/notify`, { method: "POST", body: JSON.stringify({ channels }) });
}

export function logSecureLinkEvent(linkId: string, eventType: string) {
  return apiRequest<null>(`/secure-links/${linkId}/log-event`, { method: "POST", body: JSON.stringify({ event_type: eventType }) });
}

// ---- customer profile (self) ----

export function getOwnCustomerProfile() {
  return apiRequest<Customer | null>("/customers/me");
}

export function completeOwnProfile(payload: CompleteProfileInput) {
  return apiRequest<Customer>("/customers/me", { method: "POST", body: JSON.stringify(payload) });
}

export function updateOwnProfile(payload: UpdateProfileInput) {
  return apiRequest<Customer>("/customers/me", { method: "PATCH", body: JSON.stringify(payload) });
}

// ---- form definitions (Product Schema Engine — shared read, every portal) ----

export function getFormDefinition(productCategory: string, productId: string) {
  return apiRequest<FormDefinition>(`/application-form-definitions?product_category=${productCategory}&product_id=${productId}`);
}

// ---- active products (Customer Portal's own read — never system_settings' employee-gated endpoints) ----

export function listPortalProducts(category: "loan" | "insurance", opts?: { insuranceCategoryId?: string }) {
  const qs = new URLSearchParams({ category });
  if (opts?.insuranceCategoryId) qs.set("insurance_category_id", opts.insuranceCategoryId);
  return apiRequest<NamedMasterData[]>(`/portal-products?${qs.toString()}`);
}

// Insurance Policy Leads redesign — the first step under "Apply for Insurance".
export function listPortalInsuranceCategories() {
  return apiRequest<NamedMasterData[]>("/portal-insurance-categories");
}

// ---- product schema authoring (Owner) ----

export interface CreatableProduct {
  id: string;
  name: string;
  product_category: string;
  category_id: string | null;
  category_name: string | null;
}

// Insurance Policy Leads redesign (spec §7) — products with no schema yet, for "New Schema".
export function listCreatableProducts(productCategory: "loan" | "insurance") {
  return apiRequest<CreatableProduct[]>(`/product-schemas/creatable-products?product_category=${productCategory}`);
}

export function listProductSchemas() {
  return apiRequest<FormDefinition[]>("/product-schemas");
}

export function getProductSchema(formDefinitionId: string) {
  return apiRequest<FormDefinition>(`/product-schemas/${formDefinitionId}`);
}

export function createProductSchema(payload: FormDefinitionCreateInput) {
  return apiRequest<FormDefinition>("/product-schemas", { method: "POST", body: JSON.stringify(payload) });
}

export function updateProductSchema(formDefinitionId: string, payload: FormDefinitionUpdateInput) {
  return apiRequest<FormDefinition>(`/product-schemas/${formDefinitionId}`, { method: "PATCH", body: JSON.stringify(payload) });
}

// ---- product schema governance (freeze/version/publish/compare/audit) ----

export function freezeProductSchema(formDefinitionId: string, confirmedChecklist: string[]) {
  return apiRequest<FormDefinition>(`/product-schemas/${formDefinitionId}/freeze`, {
    method: "POST",
    body: JSON.stringify({ confirmed_checklist: confirmedChecklist }),
  });
}

export function createProductSchemaVersion(formDefinitionId: string) {
  return apiRequest<FormDefinition>(`/product-schemas/${formDefinitionId}/new-version`, { method: "POST" });
}

export function publishProductSchema(formDefinitionId: string) {
  return apiRequest<FormDefinition>(`/product-schemas/${formDefinitionId}/publish`, { method: "POST" });
}

export interface SchemaFieldDiffEntry {
  key: string;
  attribute: string;
  old_value: unknown;
  new_value: unknown;
}

export interface SchemaCompareResponse {
  product_name: string;
  schema_version_a: number;
  schema_version_b: number;
  added_fields: FormField[];
  removed_fields: FormField[];
  modified_fields: SchemaFieldDiffEntry[];
  added_documents: RequiredDocument[];
  removed_documents: RequiredDocument[];
  modified_documents: SchemaFieldDiffEntry[];
  unchanged_field_count: number;
  unchanged_document_count: number;
}

export function compareProductSchemas(productCategory: string, productId: string, schemaVersionA: number, schemaVersionB: number) {
  const params = new URLSearchParams({
    product_category: productCategory,
    product_id: productId,
    schema_version_a: String(schemaVersionA),
    schema_version_b: String(schemaVersionB),
  });
  return apiRequest<SchemaCompareResponse>(`/product-schemas/compare?${params}`);
}

export interface SchemaAuditEntry {
  id: string;
  event_type: string;
  changed_by: string | null;
  changed_by_name: string | null;
  changed_at: string;
  changes: SchemaFieldDiffEntry[];
  metadata: Record<string, unknown>;
}

export function getProductSchemaAudit(productCategory: string, productId: string) {
  const params = new URLSearchParams({ product_category: productCategory, product_id: productId });
  return apiRequest<SchemaAuditEntry[]>(`/product-schemas/audit?${params}`);
}

// ---- applications (customer self-service) ----

export function startApplication(productCategory: string, productId: string, requestKey?: string, createNew = false) {
  return apiRequest<ApplicationDetail>("/applications", { method: "POST", body: JSON.stringify({ qr_entry_token: registrationQRToken(), resume_draft: !createNew, product_category: productCategory, product_id: productId, request_key: requestKey }) });
}

export function listOwnApplications(status?: string) {
  const qs = status ? `?status=${status}` : "";
  return apiRequest<ApplicationListItem[]>(`/applications/me${qs}`, {cache:"no-store"});
}

export function getApplication(applicationId: string) {
  return apiRequest<ApplicationDetail>(`/applications/${applicationId}`, {cache:"no-store"});
}

export function updateApplication(applicationId: string, payload: { form_data?: Record<string, unknown>; pending_profile?: Record<string, unknown> }) {
  return apiRequest<ApplicationDetail>(`/applications/${applicationId}`, { method: "PATCH", body: JSON.stringify(payload) });
}

export function submitApplication(applicationId: string, profile?: CompleteProfileInput, referralConsent?: boolean) {
  return apiRequest<ApplicationDetail>(`/applications/${applicationId}/submit`, { method: "POST", body: JSON.stringify({ profile, ...(referralConsent === undefined ? {} : {referral_consent:referralConsent}) }) });
}

export function getDocumentUploadUrl(applicationId: string, documentTypeId: string, fileName: string, contentType?: string) {
  return apiRequest<{ upload_url: string; s3_key: string }>(`/applications/${applicationId}/documents/upload-url`, {
    method: "POST",
    body: JSON.stringify({ document_type_id: documentTypeId, file_name: fileName, content_type: contentType }),
  });
}

export function confirmDocument(
  applicationId: string, documentTypeId: string, fileName: string, s3Key: string, contentType?: string, password?: string, side?: string,
) {
  return apiRequest<ApplicationDocument>(`/applications/${applicationId}/documents`, {
    method: "POST",
    body: JSON.stringify({ document_type_id: documentTypeId, file_name: fileName, s3_key: s3Key, content_type: contentType, password, side }),
  });
}

export function listDocuments(applicationId: string) {
  return apiRequest<ApplicationDocument[]>(`/applications/${applicationId}/documents`);
}

export function markDocumentNotAvailable(applicationId: string, documentTypeId: string) {
  return apiRequest<ApplicationDocument>(`/applications/${applicationId}/documents/${documentTypeId}/not-available`, { method: "POST" });
}

export function getDocumentHistory(applicationId: string, documentTypeId: string) {
  return apiRequest<ApplicationDocument[]>(`/applications/${applicationId}/documents/${documentTypeId}/history`);
}

// The browser's PUT goes straight to S3 (not through this backend), so failures here are
// never an ApiError from apiRequest — a CORS-blocked preflight or any other network-level
// failure surfaces as a bare, detail-free TypeError, and a non-2xx S3 response (e.g. a
// signature mismatch) resolves normally with `response.ok === false` rather than
// throwing. Both are normalized into the same ApiError shape the rest of the app already
// knows how to turn into friendly copy (see shared/api/errors.ts) — full technical detail
// goes to the console either way, never into the message shown to the customer.
export async function putFileToStorage(uploadUrl: string, file: File): Promise<void> {
  let response: Response;
  try {
    response = await fetch(uploadUrl, { method: "PUT", body: file, headers: { "Content-Type": file.type || "application/octet-stream" } });
  } catch (err) {
    console.error("[Document Upload] Storage PUT failed before a response was received (network/CORS)", err);
    throw new ApiError("document_upload_failed", "Document upload failed. Please try again.", err);
  }
  if (!response.ok) {
    console.error(`[Document Upload] Storage rejected the upload: ${response.status} ${response.statusText}`);
    throw new ApiError("document_upload_failed", "Document upload failed. Please try again.", { status: response.status, statusText: response.statusText });
  }
}

/** The full three-step upload flow (get presigned URL -> PUT to storage -> confirm) —
 * the one place this is implemented, used by every page that lets a customer upload a
 * document (Document Center, the Application form's own checklist). */
export async function uploadApplicationDocument(
  applicationId: string, documentTypeId: string, file: File, password?: string, side?: string,
): Promise<ApplicationDocument> {
  const { upload_url, s3_key } = await getDocumentUploadUrl(applicationId, documentTypeId, file.name, file.type);
  await putFileToStorage(upload_url, file);
  return confirmDocument(applicationId, documentTypeId, file.name, s3_key, file.type, password, side);
}

// ---- document verification (staff) ----

export function verifyDocument(applicationId: string, documentId: string) {
  return apiRequest<ApplicationDocument>(`/applications/${applicationId}/documents/${documentId}/verify`, { method: "PATCH" });
}

export function rejectDocument(applicationId: string, documentId: string, reason: string) {
  return apiRequest<ApplicationDocument>(`/applications/${applicationId}/documents/${documentId}/reject`, {
    method: "PATCH",
    body: JSON.stringify({ reason }),
  });
}

// Staff-only, on-demand reveal of a bank statement's password — same authorization
// boundary as verifyDocument/rejectDocument (CustomerEditDep + assignment-scoped IDOR
// check server-side). Never call this from a list rendering path; only on an explicit
// user action, and never persist the result beyond that action's own lifetime.
export function revealDocumentPassword(applicationId: string, documentId: string) {
  return apiRequest<{ password: string }>(`/applications/${applicationId}/documents/${documentId}/password`);
}

// ---- Phase 5: Portal Home / Dashboard ----

export interface RelationshipManager {
  id: string;
  name: string;
  email: string;
  mobile: string;
}

export interface DocumentPreviewItem {
  required?:boolean;
  verification_status?: "pending" | "verified" | "rejected" | null;
  document_status?: string | null;
  document_type_id: string;
  document_type_name: string;
  note: string | null;
  uploaded: boolean;
}

export interface DocumentGroupPreview {
  section: string | null;
  documents: DocumentPreviewItem[];
}

export interface PortalDashboard extends PortalFinancialData {
  timeline_entries?:TimelineEntry[];
  additional_documents_count?:number; additional_documents_case_id?:string|null;
  application_profile_pending?: boolean;
  application_counts?: { all: number; draft: number; submitted: number };
  has_application: boolean;
  has_lead: boolean;
  application_id: string | null;
  application_code: string | null;
  product_name: string | null;
  product_category: string | null;
  status_label: string | null;
  current_stage_label: string | null;
  progress_percent: number;
  next_action: string | null;
  relationship_manager: RelationshipManager | null;
  pending_documents_count: number;
  completed_documents_count: number;
  document_groups: DocumentGroupPreview[];
  recent_message_count: number;
  recent_messages: MessageItem[];
  recent_activity: { event_type: string; created_at: string | null }[];
}

export interface TimelineEntry {
  label: string;
  state: "completed" | "current" | "upcoming" | "rejected";
  occurred_at: string | null;
  actor_name: string | null;
}

export interface MessageItem {
  channel: string;
  template_name: string;
  subject: string | null;
  body: string;
  status: string;
  sent_at: string | null;
  created_at: string;
}

export function getOwnDashboard() {
  return apiRequest<PortalDashboard>("/customers/me/dashboard", {cache:"no-store"});
}

export function getApplicationTimeline(applicationId: string) {
  return apiRequest<TimelineEntry[]>(`/applications/${applicationId}/timeline`);
}

export function listOwnMessages() {
  return apiRequest<MessageItem[]>("/customers/me/messages");
}

export function raiseSupportRequest(subject: string, message: string) {
  return apiRequest<{ created_task: boolean }>("/customers/me/support-requests", {
    method: "POST",
    body: JSON.stringify({ subject, message }),
  });
}

// ---- staff views (Owner + assigned Employee) ----

export async function listApplicationsStaff(params: {
  page?: number; page_size?: number; search?: string; customer_id?: string; assigned_to?: string; unassigned_only?: boolean;
  status?: string; product_category?: string;
}): Promise<PaginatedResponse<ApplicationListItem>> {
  const usp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") usp.set(key, String(value));
  }
  const qs = usp.toString();
  const envelope = await apiRequestRaw<ApplicationListItem[]>(`/applications${qs ? `?${qs}` : ""}`);
  return { data: envelope.data ?? [], pagination: envelope.meta?.pagination ?? null };
}

export function assignApplication(applicationId: string, employeeId: string) {
  return apiRequest<ApplicationDetail>(`/applications/${applicationId}/assign`, { method: "POST", body: JSON.stringify({ employee_id: employeeId }) });
}

export async function listCustomersStaff(params: { page?: number; page_size?: number; search?: string }): Promise<PaginatedResponse<CustomerListItem>> {
  const usp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") usp.set(key, String(value));
  }
  const qs = usp.toString();
  const envelope = await apiRequestRaw<CustomerListItem[]>(`/customers${qs ? `?${qs}` : ""}`);
  return { data: envelope.data ?? [], pagination: envelope.meta?.pagination ?? null };
}

export function getCustomerStaff(customerId: string) {
  return apiRequest<Customer>(`/customers/${customerId}`);
}


export function getApplicationFormDefinition(id: string) {
  return apiRequest<FormDefinition>(`/applications/${id}/form-definition`);
}
export function updateSubmittedApplication(id: string, form_data: Record<string, unknown>, version: number, reason: string) {
  return apiRequest<ApplicationDetail>(`/applications/${id}`, {method:"PATCH",body:JSON.stringify({form_data,version,reason})});
}
