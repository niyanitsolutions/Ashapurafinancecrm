import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { SignaturePad, type SignatureValue } from "@/features/recruitment/components/SignaturePad";
import { PrivateKycPreview } from "../components/PrivateKycPreview";
import { getErrorMessage } from "@/shared/api/errors";
import { acceptPartnerAgreements, getPartnerAgreements, getKyc, getKycForm, kycFieldVisible, openKycFile, saveKyc, uploadKycFile, type PartnerAgreements, type KycField, type KycForm, type KycRecord } from "../kycApi";

export function PartnerKycPage() {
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
      setRecord({ ...data, answers: { ...data.answers, ...Object.fromEntries(Object.entries(data.identity).filter(([, value]) => value)) } });
      setAccepted(data.accepted_agreement_ids ?? []);
      setForm(await getKycForm(false, data.form_version_id));
      const current = await getPartnerAgreements(); setTerms(current); setRenewalAccepted(current.accepted_agreement_ids);
    }).catch(err => setError(getErrorMessage(err)));
  }, []);
  const run = async (action: () => Promise<void>) => {
    setBusy(true); setError(null); setMessage("");
    try { await action(); } catch (err) { setError(getErrorMessage(err)); } finally { setBusy(false); }
  };
  const update = (key: string, value: unknown) => setRecord(current => current ? { ...current, answers: { ...current.answers, [key]: value,
    ...(key === "same_address" && value === true ? { permanent_address: current.answers.current_address ?? "" } : {}),
    ...(key === "current_address" && current.answers.same_address === true ? { permanent_address: value } : {}),
  } } : current);
  const upload = (field: KycField, file: File) => run(async () => {
    if (!record || !form) return;
    if (record.answers.consent !== true) throw new Error("Confirm informed consent before uploading personal documents.");
    const document = await uploadKycFile(file, field.key, form.id, field.key === "aadhaar_pdf" ? pdfPassword : undefined, false, record.answers.consent === true);
    setPdfPassword("");
    setRecord(current => current ? { ...current, document_ids: { ...current.document_ids, [field.key]: document.id }, documents: [document, ...current.documents] } : current);
    setMessage(`${field.label} uploaded for review.`);
  });
  const locked = !record || !["pending", "rejected", "reupload_required"].includes(record.status);
  return <SimplePageLayout title="Complete Partner KYC" subtitle="Private document review. Uploading documents does not verify bank ownership or authenticate Aadhaar.">
    {previewId && <PrivateKycPreview id={previewId} onClose={() => setPreviewId(null)} />}
    <ErrorBanner message={error} />
    <Link to="/referral-portal/kyc-history" className="mb-4 block text-sm text-primary underline">All KYC Versions and Review History</Link>
    {message && <p role="status" className="mb-4 text-success">{message}</p>}
    {!record && !error && <p>Loading KYC...</p>}
    {record && <p className="mb-4">KYC status: <strong>{record.status.replaceAll("_", " ")}</strong>. Account approval is separate.</p>}
    {record?.review_reason && <p className="mb-4 rounded-lg border border-warning/40 p-3 text-sm">Owner review: {record.review_reason}</p>}
    {record && form && <form onSubmit={event => { event.preventDefault(); void run(async () => { setRecord(await saveKyc({ ...record, accepted_agreement_ids: accepted }, form.id, true)); setMessage("KYC submitted for Owner review."); }); }}>
      <fieldset disabled={busy || locked} className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {form.fields.filter(field => field.key === "consent").map(field => <label key={field.key} className="rounded-xl border border-border bg-card p-4 text-sm md:col-span-2"><input type="checkbox" checked={record.answers.consent === true} onChange={event => update("consent", event.target.checked)} required /> {field.label}. Accept before uploading personal documents. {form.retention_policy}</label>)}
        {form.fields.filter(field => field.key !== "consent" && kycFieldVisible(field, record.answers)).map(field => <div key={field.key} className="min-w-0 rounded-xl border border-border bg-card p-4">
          {!["file", "image", "pdf", "signature"].includes(field.field_type) ? (
            ["dropdown", "radio"].includes(field.field_type) ? <label className="block text-sm font-medium">{field.label}{field.required ? " *" : ""}<select className="mt-2 w-full rounded-lg border border-border p-2" value={String(record.answers[field.key] ?? "")} onChange={event => update(field.key, event.target.value)} required={field.required}>
              <option value="">Select</option>{field.options.filter(option => field.key !== "aadhaar_type" || form.aadhaar_format === "either" || option === form.aadhaar_format).map(option => <option key={option}>{option}</option>)}
            </select></label> : field.field_type === "checkbox" ? <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={!!record.answers[field.key]} onChange={event => update(field.key, event.target.checked)} required={field.required} />{field.label}{field.required ? " *" : ""}</label> :
              <FormField label={field.label + (field.required ? " *" : "")} type={field.field_type === "mobile" ? "tel" : ["number", "email", "date"].includes(field.field_type) ? field.field_type : "text"} value={String(record.answers[field.key] ?? "")} onChange={event => update(field.key, event.target.value)} required={field.required} readOnly={["full_name", "mobile"].includes(field.key) || (field.key === "email" && !!record.identity.email) || (field.key === "permanent_address" && record.answers.same_address === true)} />
          ) : <>
            <p className="mb-2 text-sm font-medium">{field.label}{field.required ? " *" : ""}</p>
            {field.key === "aadhaar_pdf" && <FormField label="PDF password (only for encrypted PDFs)" type="password" autoComplete="off" value={pdfPassword} onChange={event => setPdfPassword(event.target.value)} />}
            {field.field_type === "signature" && <>
              <SignaturePad value={signature} onChange={setSignature} allowedMethods={["draw", "upload"]} />
              {signature && <Button type="button" variant="secondary" onClick={() => {
                if (signature.blob) void upload(field, new File([signature.blob], signature.fileName ?? "signature.png", { type: signature.blob.type }));
              }}>Save Signature Image</Button>}
            </>}
            {field.field_type !== "signature" && <input aria-label={`Upload ${field.label}`} disabled={record.answers.consent !== true} type="file" accept={field.allowed_types.join(",")} onChange={event => { const file = event.target.files?.[0]; if (file) void upload(field, file); event.target.value = ""; }} />}
            <p className="mt-1 text-xs text-text/60">Maximum {field.max_size_mb} MB. {record.document_ids[field.key] ? "Document uploaded." : "No document uploaded."}</p>
          </>}
          {field.help_text && <p className="text-xs text-text/60">{field.help_text}</p>}
        </div>)}
      </fieldset>
      <div className="my-5 rounded-xl border border-border bg-card p-4">
        <h2 className="mb-2 font-semibold">Agreements and retention</h2><p className="mb-3 text-sm">{form.retention_policy}</p>
        {form.agreement_ids.map(id => <div key={id} className="mb-3 flex flex-wrap items-center gap-3">
          <Button variant="secondary" disabled={busy} onClick={() => run(async () => { await openKycFile(id); setOpened(current => [...current, id]); })}>Open Agreement {form.agreement_ids.indexOf(id) + 1}</Button>
          <label className="text-sm"><input type="checkbox" disabled={locked || busy || (!opened.includes(id) && !accepted.includes(id))} checked={accepted.includes(id)} onChange={event => setAccepted(current => event.target.checked ? [...current, id] : current.filter(value => value !== id))} /> I have read and accept this version</label>
        </div>)}
      </div>
      {!locked && <div className="flex flex-wrap gap-3"><Button variant="secondary" disabled={busy} onClick={() => run(async () => { setRecord(await saveKyc({ ...record, accepted_agreement_ids: accepted }, form.id, false)); setMessage("KYC draft saved."); })}>Save Draft</Button><Button type="submit" loading={busy}>Submit KYC</Button></div>}
      {terms && record.form_version_id && terms.form_version_id !== record.form_version_id && <section className="my-5 rounded-xl border border-border p-4">
        <h2 className="font-semibold">Current Agreement Versions</h2><p className="my-2 text-sm">Your submitted KYC keeps its original form. Accept updated agreements before new referral activity. {terms.retention_policy}</p>
        {terms.agreement_ids.map((id, index) => <div key={id} className="my-2 flex flex-wrap items-center gap-3"><Button variant="secondary" disabled={busy} onClick={() => run(async () => { await openKycFile(id); setOpened(current => [...current, id]); })}>Open Current Agreement {index + 1}</Button><label className="text-sm"><input type="checkbox" disabled={busy || (!opened.includes(id) && !renewalAccepted.includes(id))} checked={renewalAccepted.includes(id)} onChange={event => setRenewalAccepted(current => event.target.checked ? [...current, id] : current.filter(value => value !== id))} /> I have read and accept this version</label></div>)}
        <Button disabled={busy || !terms.agreement_ids.every(id => renewalAccepted.includes(id))} onClick={() => run(async () => { setTerms(await acceptPartnerAgreements(terms)); setMessage("Current agreement versions accepted."); })}>Accept Current Agreements</Button>
      </section>}
      <div className="mt-6 space-y-2">{record.documents.map(doc => <div key={doc.id} className="rounded-lg border border-border p-3 text-sm"><strong>{doc.field_key}</strong>: {doc.review_status} {doc.review_reason && <span className="text-danger">— {doc.review_reason}</span>} <Button size="sm" variant="secondary" onClick={() => setPreviewId(doc.id)}>Preview Document</Button></div>)}</div>
    </form>}
  </SimplePageLayout>;
}
