import { PartnerPaymentDetails } from "../components/PartnerPaymentDetails";
import { beginKycUpdate } from "../kycApi";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { SignaturePad, type SignatureValue } from "@/features/recruitment/components/SignaturePad";
import { KycDocumentStatus } from "../components/KycDocumentStatus";
import { KycSubmissionHistory } from "../components/KycSubmissionHistory";
import { PrivateKycPreview } from "../components/PrivateKycPreview";
import { applyKycVersion, kycErrors, kycVersionChanges, restoreKycUploads, serverKycErrors } from "../kycFormState";
import { getErrorMessage } from "@/shared/api/errors";
import { acceptPartnerAgreements, getPartnerAgreements, getKyc, getKycForm, kycFieldVisible, openKycFile, saveKyc, uploadKycFile, type PartnerAgreements, type KycField, type KycForm, type KycRecord } from "../kycApi";

const withAccountIdentity = (data: KycRecord): KycRecord => ({ ...data, answers: { ...data.answers, ...Object.fromEntries(Object.entries(data.identity).filter(([, value]) => value)) } });

export function PartnerKycPage() {
  const running = useRef(false);
  const root = useRef<HTMLDivElement>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [uploads, setUploads] = useState<Record<string, { filename: string; size: number; status: string; file?: File }>>({});
  const [nextForm, setNextForm] = useState<KycForm | null>(null);
  const [record, setRecord] = useState<KycRecord | null>(null);
  const [form, setForm] = useState<KycForm | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [pdfPassword, setPdfPassword] = useState("");
  const [signature, setSignature] = useState<SignatureValue | null>(null);
  const [accepted, setAccepted] = useState<string[]>([]);
  const [opened, setOpened] = useState<string[]>([]);
  const [terms, setTerms] = useState<PartnerAgreements | null>(null);
  const [renewalAccepted, setRenewalAccepted] = useState<string[]>([]);
  const [previewId, setPreviewId] = useState<string | null>(null);
  useEffect(() => {
    getKyc().then(async data => {
      const loadedForm = await getKycForm(false, data.form_version_id);
      setRecord(restoreKycUploads(withAccountIdentity(data), loadedForm));
      setAccepted(data.accepted_agreement_ids ?? []);
      setForm(loadedForm);
      const current = await getPartnerAgreements(); setTerms(current); setRenewalAccepted(current.accepted_agreement_ids);
    }).catch(err => setError(getErrorMessage(err)));
  }, []);
  const locked = !record || !["pending", "rejected", "reupload_required"].includes(record.status);
  useEffect(() => {
    if (!form) return;
    let active = true;
    const refresh = async () => {
      try {
        const latest = await getKycForm();
        if (!active) return;
        if (!locked && latest.id !== form.id) setNextForm(latest);
        const current = await getPartnerAgreements();
        if (active) { setTerms(current); setRenewalAccepted(current.accepted_agreement_ids); }
      } catch { /* Keep entered values and retry on the next focus/poll. */ }
    };
    const timer = window.setInterval(() => void refresh(), 30000);
    window.addEventListener("focus", refresh);
    void refresh();
    return () => { active = false; window.clearInterval(timer); window.removeEventListener("focus", refresh); };
  }, [form, locked]);
  const focusError = useCallback((key: string) => {
    const node = root.current?.querySelector<HTMLElement>(`[data-kyc-field="${key}"]`) ?? root.current?.querySelector<HTMLElement>("[data-kyc-summary]");
    node?.scrollIntoView?.({ behavior: "smooth", block: "center" });
    (node?.querySelector<HTMLElement>("input:not([disabled]),select:not([disabled]),textarea:not([disabled]),button:not([disabled])") ?? node)?.focus();
  }, []);
  useEffect(() => {
    if (!busy && Object.keys(fieldErrors).length) focusError(Object.keys(fieldErrors)[0]);
  }, [fieldErrors, busy, focusError]);
  const showErrors = (errors: Record<string, string>) => {
    setFieldErrors(errors);
  };
  const run = async (action: () => Promise<void>) => {
    if (running.current) return; running.current = true;
    setBusy(true); setError(null); setMessage("");
    try { await action(); } catch (err) { const errors = serverKycErrors(err); if (Object.keys(errors).length) showErrors(errors); else setError(getErrorMessage(err)); } finally { running.current = false; setBusy(false); }
  };
  const update = (key: string, value: unknown) => { setFieldErrors(current => { const next = { ...current }; delete next[key]; return next; }); setRecord(current => current ? { ...current, answers: { ...current.answers, [key]: value,
    ...(key === "same_address" && value === true ? { permanent_address: current.answers.current_address ?? "" } : {}),
    ...(key === "current_address" && current.answers.same_address === true ? { permanent_address: value } : {}),
  } } : current); };
  const upload = (field: KycField, file: File) => {
    if (running.current || !record || !form) return;
    setUploads(current => ({ ...current, [field.key]: { filename: file.name, size: file.size, status: "Uploading...", file } }));
    setFieldErrors(current => { const next = { ...current }; delete next[field.key]; return next; });
    return run(async () => {
      try {
        if (record.answers.consent !== true) throw new Error("Confirm informed consent before uploading personal documents.");
        if (!file.size || file.size > field.max_size_mb * 1024 * 1024) throw new Error(`Choose a non-empty file up to ${field.max_size_mb} MB.`);
        if (file.type && file.type !== "application/octet-stream" && !field.allowed_types.includes(file.type)) throw new Error(`Accepted types: ${field.allowed_types.join(", ")}.`);
        const document = await uploadKycFile(file, field.key, form.id, field.key === "aadhaar_pdf" ? pdfPassword : undefined, false, record.answers.consent === true);
        setPdfPassword("");
        setRecord(current => current ? { ...current, document_ids: { ...current.document_ids, [field.key]: document.id }, draft_document_ids: { ...current.draft_document_ids, [field.key]: document.id }, documents: [document, ...current.documents.filter(item => item.field_key !== field.key)] } : current);
        setUploads(current => ({ ...current, [field.key]: { filename: document.filename ?? file.name, size: document.file_size_bytes ?? file.size, status: "Uploaded for review - draft (not submitted)" } }));
      } catch (err) {
        setUploads(current => ({ ...current, [field.key]: { filename: file.name, size: file.size, status: "Upload failed. Retry or select a replacement.", file } }));
        showErrors({ [field.key]: getErrorMessage(err) });
      }
    });
  };
  const save = (submit: boolean) => run(async () => {
    if (!record || !form) return;
    if (nextForm) { setError("Review and apply the new KYC configuration before saving or submitting."); return; }
    const errors = submit ? kycErrors(record, form, accepted) : {};
    if (submit) root.current?.querySelectorAll<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>("input,select,textarea").forEach(input => {
      if (!input.disabled && !input.validity.valid) {
        const key = input.closest<HTMLElement>("[data-kyc-field]")?.dataset.kycField;
        if (key && !errors[key]) errors[key] = input.validationMessage;
      }
    });
    if (Object.keys(errors).length) { showErrors(errors); return; }
    setFieldErrors({});
    setRecord(withAccountIdentity(await saveKyc({ ...record, accepted_agreement_ids: accepted }, form.id, submit)));
    setMessage(submit ? "KYC submitted for Owner review." : "KYC draft saved.");
  });
  return <SimplePageLayout title="Complete Partner KYC" subtitle="Private document review. Uploading documents does not verify bank ownership or authenticate Aadhaar.">
    {previewId && <PrivateKycPreview id={previewId} onClose={() => setPreviewId(null)} />}
    <PartnerPaymentDetails approved={record?.status === "approved"} revision={record?.version} onUpdated={async () => setRecord(withAccountIdentity(await getKyc()))}/>
    {record?.status === "approved" && <Button variant="secondary" disabled={busy} onClick={() => run(async () => { const updated = await beginKycUpdate(record.version); setRecord(withAccountIdentity(updated)); setMessage("Update KYC details, then submit for Owner review. Approved details stay in use until approval."); })}>Update KYC Details</Button>}
    {record?.has_approved_baseline && <p role="status" className="my-3 text-sm">{record.approved_baseline_current === false ? "Previous KYC approval expired. Submit updated KYC for Owner review before referral activity." : "KYC update in progress. Your previously approved details remain in use until the Owner approves this version."}</p>}
    <div ref={root}>
    <div data-kyc-summary tabIndex={-1}><ErrorBanner message={error} />
    {!!Object.keys(fieldErrors).length && <p role="alert" className="mb-4 text-danger">Check the highlighted fields below.</p>}</div>
    {nextForm && <section role="status" className="mb-4 rounded-xl border border-warning p-4">
      <p>KYC configuration version {nextForm.form_version} is available. Review the updated fields, required documents, retention policy and agreements before submitting. Compatible answers and uploads will be kept; removed or incompatible fields need review.</p>
      {form && <p className="my-2 text-sm">Changes: {kycVersionChanges(form, nextForm).join("; ") || "New published configuration version"}.</p>}
      <Button disabled={busy} onClick={() => {
        if (!record || !form) return;
        const updated = applyKycVersion(record, form, nextForm);
        const agreements = accepted.filter(id => nextForm.agreement_ids.includes(id));
        setRecord(updated); setForm(nextForm); setNextForm(null); setAccepted(agreements); setOpened([]); setUploads({}); setSignature(null);
        showErrors(kycErrors(updated, nextForm, agreements)); setError(null);
        setMessage("Updated KYC configuration applied. Review highlighted fields and agreements before submitting.");
      }}>Review and Apply Updated Form</Button>
    </section>}
    <Link to="/referral-portal/kyc-history" className="mb-4 block text-sm text-primary underline">All KYC Versions and Review History</Link>
    {message && <p role="status" className="mb-4 text-success">{message}</p>}
    {!record && !error && <p>Loading KYC...</p>}
    {record && <p className="mb-4">KYC status: <strong>{record.status.replaceAll("_", " ")}</strong>. Account approval is separate.</p>}
    {record && <section className="mb-5 rounded-xl border border-border bg-card p-4" aria-label="KYC submission status">
      <h2 className="font-semibold">{record.submission_number ? `Latest submitted KYC - Version ${record.submission_number}` : "Draft - not yet submitted"}</h2>
      {record.submission_number ? <p className="my-2 text-sm">{["submitted", "under_review"].includes(record.status) ? "Awaiting Owner review." : `Overall KYC status: ${record.status.replaceAll("_", " ")}.`} Account activation is separate.</p> : <p className="my-2 text-sm">Uploading or replacing a file does not create a submitted version.</p>}
      {(record.submitted_documents ?? record.documents).some(doc => ["rejected", "reupload_required"].includes(doc.review_status)) && <h3 className="my-3 font-semibold text-amber-900">Action Required - Please update your KYC documents.</h3>}
      {(record.submitted_documents ?? record.documents).map(doc => <div key={doc.id} className="my-2 rounded-lg border border-border p-3 text-sm"><strong>{form?.fields.find(field => field.key === doc.field_key)?.label ?? doc.field_key.replaceAll("_", " ")}</strong> <KycDocumentStatus status={doc.review_status} />{doc.review_reason && <p className="mt-2 whitespace-pre-wrap">{doc.review_reason}</p>}{["rejected", "reupload_required"].includes(doc.review_status) && <Button variant="secondary" size="sm" className="mt-2" onClick={() => focusError(doc.field_key)}>Update {form?.fields.find(field => field.key === doc.field_key)?.label ?? doc.field_key}</Button>}</div>)}
      {record.draft_document_ids && Object.keys(record.draft_document_ids).length > 0 && <p className="mt-3 text-sm font-medium">Draft replacements are saved. Submit KYC to create the next version for review.</p>}
    </section>}
    {record?.review_reason && <p className="mb-4 rounded-lg border border-warning/40 p-3 text-sm">Owner review: {record.review_reason}</p>}
    {record && form && <form noValidate onSubmit={event => { event.preventDefault(); void save(true); }} onInvalidCapture={event => {
      const input = event.target as HTMLInputElement;
      const key = input.closest<HTMLElement>("[data-kyc-field]")?.dataset.kycField;
      if (key) { event.preventDefault(); showErrors({ [key]: input.validationMessage }); }
    }}>
      <fieldset disabled={busy || locked} className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {form.fields.filter(field => field.key === "consent").map(field => <label data-kyc-field={field.key} key={field.key} className="rounded-xl border border-border bg-card p-4 text-sm lg:col-span-2"><input type="checkbox" checked={record.answers.consent === true} onChange={event => update("consent", event.target.checked)} required /> {field.label}. Accept before uploading personal documents. {form.retention_policy}{fieldErrors[field.key] && <span role="alert" className="block text-danger">{fieldErrors[field.key]}</span>}</label>)}
        {form.fields.filter(field => field.key !== "consent" && kycFieldVisible(field, record.answers)).map(field => <div data-kyc-field={field.key} key={field.key} tabIndex={-1} className="min-w-0 rounded-xl border border-border bg-card p-4">
          {!["file", "image", "pdf", "signature"].includes(field.field_type) ? (
            ["dropdown", "radio"].includes(field.field_type) ? <label className="block text-sm font-medium">{field.label}{field.required ? " *" : ""}<select className="mt-2 w-full rounded-lg border border-border p-2" value={String(record.answers[field.key] ?? "")} aria-invalid={!!fieldErrors[field.key]} onChange={event => update(field.key, event.target.value)} required={field.required}>
              <option value="">Select</option>{field.options.filter(option => field.key !== "aadhaar_type" || form.aadhaar_format === "either" || option === form.aadhaar_format).map(option => <option key={option}>{option}</option>)}
            </select></label> : field.field_type === "checkbox" ? <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={!!record.answers[field.key]} onChange={event => update(field.key, event.target.checked)} required={field.required} />{field.label}{field.required ? " *" : ""}</label> :
              <FormField error={fieldErrors[field.key]} label={field.label + (field.required ? " *" : "")} type={field.field_type === "mobile" ? "tel" : ["number", "email", "date"].includes(field.field_type) ? field.field_type : "text"} value={String(record.answers[field.key] ?? "")} onChange={event => update(field.key, event.target.value)} required={field.required} readOnly={["full_name", "mobile"].includes(field.key) || (field.key === "email" && !!record.identity.email) || (field.key === "permanent_address" && record.answers.same_address === true)} />
          ) : <>
            <p className="mb-2 text-sm font-medium">{field.label}{field.required ? " *" : ""}</p>
            {field.key === "aadhaar_pdf" && <FormField label="PDF password (only for encrypted PDFs)" type="password" autoComplete="off" value={pdfPassword} onChange={event => setPdfPassword(event.target.value)} />}
            {field.field_type === "signature" && <>
              <SignaturePad value={signature} onChange={setSignature} allowedMethods={["draw", "upload"]} />
              {signature && <Button type="button" variant="secondary" onClick={() => {
                if (signature.blob) void upload(field, new File([signature.blob], signature.fileName ?? "signature.png", { type: signature.blob.type }));
              }}>Save Signature Image</Button>}
            </>}
            {field.field_type !== "signature" && <input className="block w-full min-w-0 max-w-full text-sm" aria-label={`Upload ${field.label}`} disabled={record.answers.consent !== true} type="file" accept={field.allowed_types.join(",")} onChange={event => { const file = event.target.files?.[0]; if (file) void upload(field, file); event.target.value = ""; }} aria-invalid={!!fieldErrors[field.key]} />}
            <p className="mt-1 text-xs text-text/60">Maximum {field.max_size_mb} MB. Accepted: {field.allowed_types.join(", ")}.</p>
            <p role="status" className="mt-1 break-words text-sm">{uploads[field.key] ? `${uploads[field.key].filename} (${(uploads[field.key].size / 1024).toFixed(1)} KB) - ${uploads[field.key].status}` : (() => {
              const doc = record.documents.find(item => item.id === record.document_ids[field.key]);
              return doc ? `${doc.filename ?? field.label}${doc.file_size_bytes ? ` (${(doc.file_size_bytes / 1024).toFixed(1)} KB)` : ""} - Uploaded: ${doc.review_status.replaceAll("_", " ")}` : "No document uploaded.";
            })()}</p>
            {record.document_ids[field.key] && <div className="mt-2"><Button size="sm" variant="secondary" onClick={() => setPreviewId(record.document_ids[field.key])}>Preview Document</Button>{record.documents.find(doc => doc.id === record.document_ids[field.key])?.review_status === "approved" && <p className="mt-2 text-sm text-green-800">Approved document retained. No replacement needed.</p>}</div>}
            {uploads[field.key]?.file && uploads[field.key].status !== "Uploading..." && <Button variant="secondary" disabled={busy || record.answers.consent !== true} onClick={() => { const file = uploads[field.key].file; if (file) void upload(field, file); }}>Retry Upload</Button>}
          </>}
          {fieldErrors[field.key] && (["file", "image", "pdf", "signature", "dropdown", "radio", "checkbox"].includes(field.field_type)) && <p role="alert" className="mt-2 text-sm text-danger">{fieldErrors[field.key]}</p>}
          {field.help_text && <p className="text-xs text-text/60">{field.help_text}</p>}
        </div>)}
      </fieldset>
      <div data-kyc-field="agreements" className="my-5 rounded-xl border border-border bg-card p-4">
        {fieldErrors.agreements && <p role="alert" className="text-danger">{fieldErrors.agreements}</p>}
        <h2 className="mb-2 font-semibold">Agreements and retention</h2><p className="mb-3 text-sm">{form.retention_policy}</p>
        {form.agreement_ids.map(id => <div key={id} className="mb-3 flex flex-wrap items-center gap-3">
          <Button variant="secondary" disabled={busy} onClick={() => run(async () => { await openKycFile(id); setOpened(current => [...current, id]); })}>Open Agreement {form.agreement_ids.indexOf(id) + 1}</Button>
          <label className="text-sm"><input type="checkbox" disabled={locked || busy || (!opened.includes(id) && !accepted.includes(id))} checked={accepted.includes(id)} onChange={event => { setFieldErrors(current => { const next = { ...current }; delete next.agreements; return next; }); setAccepted(current => event.target.checked ? [...current, id] : current.filter(value => value !== id)); }} /> I have read and accept this version</label>
        </div>)}
      </div>
      {!locked && <div className="flex flex-wrap gap-3"><Button variant="secondary" disabled={busy} onClick={() => save(false)}>Save Draft</Button><Button type="submit" loading={busy}>Submit KYC</Button></div>}
      {locked && terms && record.form_version_id && terms.form_version_id !== record.form_version_id && <section className="my-5 rounded-xl border border-border p-4">
        <h2 className="font-semibold">Current Agreement Versions</h2><p className="my-2 text-sm">Your submitted KYC keeps its original form. Accept updated agreements before new referral activity. {terms.retention_policy}</p>
        {terms.agreement_ids.map((id, index) => <div key={id} className="my-2 flex flex-wrap items-center gap-3"><Button variant="secondary" disabled={busy} onClick={() => run(async () => { await openKycFile(id); setOpened(current => [...current, id]); })}>Open Current Agreement {index + 1}</Button><label className="text-sm"><input type="checkbox" disabled={busy || (!opened.includes(id) && !renewalAccepted.includes(id))} checked={renewalAccepted.includes(id)} onChange={event => setRenewalAccepted(current => event.target.checked ? [...current, id] : current.filter(value => value !== id))} /> I have read and accept this version</label></div>)}
        <Button disabled={busy || !terms.agreement_ids.every(id => renewalAccepted.includes(id))} onClick={() => run(async () => { setTerms(await acceptPartnerAgreements(terms)); setMessage("Current agreement versions accepted."); })}>Accept Current Agreements</Button>
      </section>}

    </form>}
    {record && <KycSubmissionHistory refreshKey={`${record.submission_number}:${record.version}`} />}
    </div>
  </SimplePageLayout>;
}
