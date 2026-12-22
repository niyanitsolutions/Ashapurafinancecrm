import { useEffect, useRef, useState } from "react";
import { CommissionCoverage } from "../components/CommissionCoverage";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { getErrorMessage } from "@/shared/api/errors";
import { ApiError } from "@/shared/api/client";
import { KycDocumentReviewCard } from "../components/KycDocumentReviewCard";
import { KycSubmissionHistory } from "../components/KycSubmissionHistory";
import { PrivateKycPreview } from "../components/PrivateKycPreview";
import { KycFormPreview } from "../components/KycFormPreview";
import { getKyc, getKycDefaults, getKycForm, kycFieldVisible, listKycQueue, openKycFile, publishKycForm, reviewKyc, revealKycReviewValues, uploadKycFile, type KycField, type KycForm, type KycRecord } from "../kycApi";

const kinds = ["text", "number", "email", "mobile", "date", "dropdown", "radio", "checkbox", "address", "file", "image", "pdf", "signature"];
export function PartnerKycAdminPage() {
  const configuration = useLocation().pathname.endsWith("configuration");
  const [params] = useSearchParams(); const initialPartnerId = params.get("partner_id");
  const [form, setForm] = useState<KycForm | null>(null);
  const [protectedKeys, setProtectedKeys] = useState<string[]>([]);
  const [requiredKeys, setRequiredKeys] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const operation = useRef<{ body: string; key: string } | null>(null);
  const running = useRef(false);
  const [publishConflict, setPublishConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const [uploadStatus, setUploadStatus] = useState("");
  const [preview, setPreview] = useState(false);
  const [items, setItems] = useState<{ id: string; full_name: string; mobile: string; kyc_status?: string }[]>([]);
  const [page, setPage] = useState(1); const [total, setTotal] = useState(0);
  const [search, setSearch] = useState(""); const [status, setStatus] = useState("");
  const [selected, setSelected] = useState<KycRecord | null>(null);
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [reviewForm, setReviewForm] = useState<KycForm | null>(null);
  const [verified, setVerified] = useState<string[]>([]); const [reason, setReason] = useState("");
  useEffect(() => {
    if (configuration || !initialPartnerId) return;
    getKyc(initialPartnerId).then(async record => { setSelected(record); setReviewForm(record.form_version_id ? await getKycForm(true, record.form_version_id) : null); }).catch(err => setError(getErrorMessage(err)));
  }, [configuration, initialPartnerId]);
  const run = async (action: () => Promise<void>) => { if (running.current) return; running.current = true; setBusy(true); setError(null); setMessage(""); try { await action(); } catch (err) { setError(getErrorMessage(err)); } finally { running.current = false; setBusy(false); } };
  useEffect(() => {
    if (!configuration) return;
    getKycDefaults().then(async defaults => {
      setProtectedKeys(defaults.fields.map(field => field.key));
      setRequiredKeys(defaults.fields.filter(field => field.required).map(field => field.key));
      try { setForm(await getKycForm(true)); } catch (err) { if (err instanceof ApiError && err.code === "conflict") setForm({ ...defaults, retention_days: 365, retention_policy: "", retention_policy_approved: false }); else throw err; }
    }).catch(err => setError(getErrorMessage(err)));
  }, [configuration]);
  useEffect(() => {
    if (configuration) return;
    listKycQueue(page, status, search).then(response => { setItems(response.data ?? []); setTotal(response.meta?.pagination?.total ?? 0); }).catch(err => setError(getErrorMessage(err)));
  }, [configuration, page, status, search]);
  const changeField = (index: number, changes: Partial<KycField>) => setForm(current => current ? { ...current, fields: current.fields.map((field, position) => position === index ? { ...field, ...changes } : field) } : current);
  const moveField = (index: number, delta: number) => setForm(current => {
    if (!current || index + delta < 0 || index + delta >= current.fields.length) return current;
    const fields = [...current.fields]; [fields[index], fields[index + delta]] = [fields[index + delta], fields[index]]; return { ...current, fields };
  });
  const select = (id: string) => run(async () => {
    const record = await getKyc(id); setSelected(record); setVerified([]); setReason("");
    setReviewForm(record.form_version_id ? await getKycForm(true, record.form_version_id) : null);
  });
  return <SimplePageLayout title={configuration ? "Partner KYC Configuration" : "Partner KYC Review"} subtitle={configuration ? "Publishing creates an immutable version. Previous submissions keep their original form and agreements." : "Only Owners can review private KYC documents. Document review does not prove government authentication or bank ownership."}>
    {previewId && <PrivateKycPreview id={previewId} owner onClose={() => setPreviewId(null)} />}
    <ErrorBanner message={error} />{message && <p role="status" className="mb-4 text-success">{message}</p>}
    {configuration && publishConflict && <Button disabled={busy} variant="secondary" onClick={() => run(async () => { setForm(await getKycForm(true)); operation.current = null; setPublishConflict(false); setMessage("Current configuration loaded. Review it and reapply your edits before publishing."); })}>Load Current Configuration (replaces unsaved edits)</Button>}
    {configuration && !form && !error && <p>Loading KYC configuration...</p>}
    {configuration && form && <form onSubmit={event => { event.preventDefault(); void run(async () => { const body = JSON.stringify(form);
        if (!operation.current || operation.current.body !== body) operation.current = { body, key: crypto.randomUUID() };
        try {
          const published = await publishKycForm(form, operation.current.key);
          operation.current = null; setPublishConflict(false); setForm(published);
          let confirmation = `KYC form version ${published.form_version} published.`;
          try {
            const current = await getKycForm(true);
            if ((current.form_version ?? 0) >= (published.form_version ?? 0)) setForm(current);
          } catch {
            confirmation = `KYC form version ${published.form_version} published. The latest configuration could not be refreshed; the confirmed publication is retained.`;
          }
          setMessage(confirmation);
        } catch (err) {
          const retrySame = err instanceof ApiError && !!err.details && typeof err.details === "object" && "retry_same_request" in err.details && err.details.retry_same_request === true;
          if (err instanceof ApiError && !retrySame && !["network_error", "internal_error", "http_500", "http_502", "http_503", "http_504"].includes(err.code)) operation.current = null;
          setPublishConflict(err instanceof ApiError && err.code === "conflict" && !retrySame);
          throw err;
        } }); }}>
      <p className="mb-4">Published version: {form.form_version ?? "none"}. Essential identity, banking and consent controls are protected.</p>
      <fieldset disabled={busy}>
        <div className="mb-4 grid gap-4 md:grid-cols-2">
          <label className="text-sm">Required Aadhaar format<select className="mt-2 block w-full rounded-lg border border-border p-2" value={form.aadhaar_format} onChange={event => setForm({ ...form, aadhaar_format: event.target.value })}><option value="either">PDF or front/back images</option><option value="pdf">PDF only</option><option value="images">Front/back images only</option></select></label>
          <FormField label="Retention days approved by your policy" type="number" min={1} max={3650} required value={form.retention_days} onChange={event => setForm({ ...form, retention_days: Number(event.target.value) })} />
          <label className="text-sm md:col-span-2">Retention and deletion policy<textarea required minLength={10} maxLength={3000} className="mt-2 block w-full rounded-lg border border-border p-3" value={form.retention_policy} onChange={event => setForm({ ...form, retention_policy: event.target.value, retention_policy_approved: false })} /></label>
          <label className="text-sm md:col-span-2"><input type="checkbox" required checked={form.retention_policy_approved} onChange={event => setForm({ ...form, retention_policy_approved: event.target.checked })} /> I approve this policy for Partner KYC collection. Obtain legal/privacy review before live use.</label>
        </div>
        <label className="mb-4 block text-sm">Is an agreement required for Partner registration?<select className="mt-2 block rounded-lg border border-border p-2" value={String(form.agreement_required ?? true)} onChange={event => setForm({ ...form, agreement_required: event.target.value === "true" })}><option value="true">Yes</option><option value="false">No</option></select></label>
        <p role="status" className="mb-2 text-sm">{busy ? "Processing upload or configuration..." : uploadStatus}</p>
        <div className="mb-4 rounded-xl border border-border p-4"><label className="text-sm font-medium">Upload a new version of an agreement (PDF)<input className="mt-2 block" type="file" accept="application/pdf" onChange={event => { const file = event.target.files?.[0]; if (file) void run(async () => { setUploadStatus(`Uploading ${file.name}...`); let document; try { document = await uploadKycFile(file, "agreement", "", undefined, true); } catch (err) { setUploadStatus(`Upload failed: ${file.name}. Previous agreements retained.`); throw err; } setUploadStatus(`Uploaded: ${document.filename ?? file.name}`); setForm(current => current ? { ...current, agreement_ids: [...current.agreement_ids, document.id], agreement_filenames: { ...current.agreement_filenames, [document.id]: document.filename ?? file.name } } : current); }); event.target.value = ""; }} /></label>
          {form.agreement_ids.map((id, index) => <div key={id} className="mt-2 flex flex-wrap gap-3"><span>{form.agreement_filenames?.[id] ?? `Agreement ${index + 1}`} - Uploaded</span><Button variant="secondary" size="sm" onClick={() => run(async () => { await openKycFile(id, true); })}>View Agreement {index + 1}</Button><Button variant="secondary" size="sm" onClick={() => setForm({ ...form, agreement_ids: form.agreement_ids.filter(value => value !== id) })}>Remove from New Version</Button></div>)}
        </div>
        <div className="mb-4 flex gap-3"><Button variant="secondary" onClick={() => setPreview(!preview)}>{preview ? "Edit Fields" : "Preview Form"}</Button><Button variant="secondary" onClick={() => setForm({ ...form, fields: [...form.fields, { key: `custom_${Date.now()}`, label: "New Field", field_type: "text", required: false, hidden: false, help_text: "", options: [], allowed_types: ["application/pdf", "image/png", "image/jpeg"], max_size_mb: 5 }] })}>Add Custom Field</Button></div>
        {preview && <KycFormPreview form={form} />}
        <div className="space-y-3">{!preview && form.fields.map((field, index) => <div key={field.key} className="rounded-xl border border-border bg-card p-4">
          {preview ? <p>{index + 1}. {field.label} {field.required ? "*" : ""} — {field.field_type}{field.hidden ? " (hidden)" : ""}{field.visible_when ? ` (shown when ${field.visible_when.field_key} ${field.visible_when.operator} ${String(field.visible_when.value)})` : ""}<span className="block text-sm text-text/60">{field.help_text}</span></p> : <>
            <div className="grid gap-3 md:grid-cols-3"><FormField label="Field label" value={field.label} required onChange={event => changeField(index, { label: event.target.value })} />
              <label className="text-sm">Type<select className="mt-2 block w-full rounded-lg border border-border p-2" disabled={protectedKeys.includes(field.key)} value={field.field_type} onChange={event => changeField(index, { field_type: event.target.value })}>{kinds.map(kind => <option key={kind}>{kind}</option>)}</select></label>
              <FormField label="Help text" value={field.help_text} onChange={event => changeField(index, { help_text: event.target.value })} />
              {["dropdown", "radio"].includes(field.field_type) && <FormField label="Options (comma separated)" value={field.options.join(", ")} onChange={event => changeField(index, { options: event.target.value.split(",").map(value => value.trim()).filter(Boolean) })} />}
              {["file", "image", "pdf", "signature"].includes(field.field_type) && <><FormField label="File limit (MB)" type="number" min={1} max={10} value={field.max_size_mb} onChange={event => changeField(index, { max_size_mb: Number(event.target.value) })} /><label className="text-sm">Allowed file types{["application/pdf", "image/jpeg", "image/png"].map(mime => <label key={mime} className="block"><input type="checkbox" checked={field.allowed_types.includes(mime)} onChange={event => changeField(index, { allowed_types: event.target.checked ? [...field.allowed_types, mime] : field.allowed_types.filter(value => value !== mime) })} /> {mime}</label>)}</label></>}
              {!protectedKeys.includes(field.key) && <><FormField label="Minimum length" type="number" min={0} value={String(field.validation?.min_length ?? "")} onChange={event => changeField(index, { validation: { ...field.validation, min_length: event.target.value ? Number(event.target.value) : null } })} /><FormField label="Maximum length" type="number" min={1} value={String(field.validation?.max_length ?? "")} onChange={event => changeField(index, { validation: { ...field.validation, max_length: event.target.value ? Number(event.target.value) : null } })} /><FormField label="Show when field key equals (optional key)" value={field.visible_when?.field_key ?? ""} onChange={event => changeField(index, { visible_when: event.target.value ? { field_key: event.target.value, operator: "equals", value: field.visible_when?.value ?? "" } : null })} />{field.visible_when && <FormField label="Condition value" value={String(field.visible_when.value)} onChange={event => changeField(index, { visible_when: { ...field.visible_when!, value: event.target.value } })} />}</>}
            </div>
            <div className="flex flex-wrap items-center gap-3 text-sm"><label><input type="checkbox" checked={field.required} disabled={requiredKeys.includes(field.key)} onChange={event => changeField(index, { required: event.target.checked, hidden: event.target.checked ? false : field.hidden })} /> Required</label>{requiredKeys.includes(field.key) && <span className="text-text/60">Required and visible for identity, banking or consent validation.</span>}<label><input type="checkbox" checked={field.hidden} disabled={requiredKeys.includes(field.key)} onChange={event => changeField(index, { hidden: event.target.checked, required: event.target.checked ? false : field.required })} /> Hidden</label><Button variant="secondary" size="sm" disabled={index === 0} onClick={() => moveField(index, -1)}>Move Up</Button><Button variant="secondary" size="sm" disabled={index === form.fields.length - 1} onClick={() => moveField(index, 1)}>Move Down</Button>{!protectedKeys.includes(field.key) && <Button variant="secondary" size="sm" onClick={() => setForm({ ...form, fields: form.fields.filter(item => item.key !== field.key) })}>Remove Field</Button>}</div>
          </>}
        </div>)}</div>
        <Button type="submit" className="mt-5" loading={busy}>Publish New Form Version</Button>
      </fieldset>
    </form>}
    {!configuration && <>
      <div className="mb-4 grid gap-3 md:grid-cols-2"><FormField label="Search Partners" value={search} onChange={event => { setPage(1); setSearch(event.target.value); }} /><label className="text-sm">KYC status<select className="mt-2 block w-full rounded-lg border border-border p-2" value={status} onChange={event => { setPage(1); setStatus(event.target.value); }}><option value="">All</option>{["pending", "submitted", "under_review", "reupload_required", "approved", "rejected", "suspended"].map(value => <option key={value}>{value}</option>)}</select></label></div>
      {items.length === 0 && <p>No matching Partners.</p>}
      <div className="space-y-2">{items.map(item => <div key={item.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-card p-4"><span>{item.full_name} · {item.mobile} · {item.kyc_status ?? "pending"}</span><Button size="sm" variant="secondary" disabled={busy} onClick={() => select(item.id)}>Review KYC</Button></div>)}</div>
      <div className="my-4 flex items-center gap-3"><Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button><span>Page {page}</span><Button variant="secondary" disabled={page * 20 >= total} onClick={() => setPage(page + 1)}>Next</Button></div>
      {selected && <section className="mt-5 rounded-xl border border-border bg-card p-5"><h2 className="font-semibold">{selected.identity.full_name} — {selected.status} — form {reviewForm?.form_version ?? "not submitted"}</h2>
        {selected.status === "approved" && <CommissionCoverage partnerId={selected.partner_id} revision={selected.version} />}
        {selected.has_approved_baseline && <section className="my-4 rounded border border-border p-3"><h3 className="font-semibold">Changes from approved KYC</h3><p className="text-sm">The approved version remains effective during review.</p><ul className="mt-2 space-y-2 text-sm">{selected.changed_fields?.map(field => <li key={field.key}>{field.key.replaceAll("_", " ")}: {String(field.before ?? "Empty")} → {String(field.after ?? "Empty")}</li>)}{selected.changed_documents?.map(key => <li key={key}>{key.replaceAll("_", " ")}: replacement document</li>)}</ul></section>}
        <p className="my-3 text-sm">Verify the supplied evidence and fields. Account activation is a separate Owner action.</p>
        {selected.form_version_id && <Button variant="secondary" disabled={busy} onClick={() => run(async () => { const values = await revealKycReviewValues(selected.partner_id); setSelected({ ...selected, answers: { ...selected.answers, ...values } }); })}>Reveal Banking and PAN for Review (Audited)</Button>}
        {reviewForm?.fields.filter(field => !["file", "image", "pdf", "signature"].includes(field.field_type) && kycFieldVisible(field, selected.answers)).map(field => <label key={field.key} className="mb-2 block text-sm"><input type="checkbox" checked={verified.includes(field.key)} onChange={event => setVerified(current => event.target.checked ? [...current, field.key] : current.filter(value => value !== field.key))} /> {field.label}: {String(selected.answers[field.key] ?? "Missing")}</label>)}
        <FormField label="Overall KYC remark (separate from document remarks)" value={reason} onChange={event => setReason(event.target.value)} />
        <h3 className="mt-5 font-semibold">{selected.submission_number ? `Current submitted KYC - Version ${selected.submission_number}` : "No submitted KYC version"}</h3>
        {selected.documents.filter(doc => Object.values(selected.document_ids).includes(doc.id)).map(doc => <KycDocumentReviewCard key={`${selected.submission_id ?? "legacy"}:${doc.id}:${doc.version}`} document={doc} label={reviewForm?.fields.find(field => field.key === doc.field_key)?.label ?? doc.field_key.replaceAll("_", " ")} submissionId={selected.submission_id} editable={["submitted", "under_review", "reupload_required"].includes(selected.status)} disabled={busy} onView={() => setPreviewId(doc.id)} onUpdated={async () => { const updated = await getKyc(selected.partner_id); setSelected(updated); setItems(current => current.map(item => item.id === updated.partner_id ? { ...item, kyc_status: updated.status } : item)); setMessage("Document review saved."); }} />)}

        {["submitted", "under_review", "reupload_required"].includes(selected.status) && <div className="my-4 flex flex-wrap gap-3">{["under_review", "approve", "reject", "reupload_required"].map(action => <Button key={action} disabled={busy} variant={action === "approve" ? "primary" : "secondary"} onClick={() => run(async () => { const updated = await reviewKyc(selected.partner_id, selected.version, action, reason, verified); setSelected(updated); setItems(current => current.map(item => item.id === updated.partner_id ? { ...item, kyc_status: updated.status } : item)); setMessage("KYC review recorded."); })}>{action === "approve" ? "Approve Complete KYC" : action.replaceAll("_", " ")}</Button>)}</div>}
        <KycSubmissionHistory key={selected.partner_id} owner partnerId={selected.partner_id} refreshKey={selected.history.length} />
        <Link to={`/referral-partners/${selected.partner_id}/kyc-history`} className="mt-5 block text-sm text-primary underline">All Document, Submission and Review History</Link><h3 className="mt-5 font-medium">Audit Events</h3>{selected.history.filter(event => event.event_type.includes("reviewed")).map(event => <p key={event.id} className="mt-1 text-sm">{event.created_at} — {event.event_type} — {String(event.metadata.reason ?? "")}</p>)}
      </section>}
    </>}
  </SimplePageLayout>;
}
