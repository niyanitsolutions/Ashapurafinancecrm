import { PortalFinancialAmounts } from "../components/PortalFinancialAmounts";
import { usePortalRefresh } from "../usePortalRefresh";
import { ApplicationProfileFields } from "../applicationProfile";
import { displayDob, isDobField } from "@/shared/dob";
import { formatISTDateTime } from "@/shared/dateFormat";
import { uploadCustomerDocument as defaultUploadCustomerDocument } from "@/features/customer/customerUpload";
import { CustomerDocumentChecklist as DocumentChecklist } from "@/features/customer/components/CustomerDocumentChecklist";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useBlocker, useNavigate, useParams } from "react-router-dom";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { applicationDobErrors, computeProgress, validateFormData } from "@/components/forms/fieldValidation";
import { ProductSchemaForm, RepeatableGroupsForm, groupBySection } from "@/components/forms/ProductSchemaForm";
import { SubmitButton } from "@/components/forms/SubmitButton";
import { ConfirmDialog } from "@/components/overlays/ConfirmDialog";
import { useAuth } from "@/features/auth/useAuth";
import { documentCompletionSummary } from "@/features/customer/components/DocumentChecklist";
import {
  getApplication as defaultGetApplication,
  getOwnCustomerProfile,
  getApplicationFormDefinition,
  getFormDefinition as defaultGetFormDefinition,
  listDocuments as defaultListDocuments,
  markDocumentNotAvailable as defaultMarkDocumentNotAvailable,
  updateApplication as defaultUpdateApplication,
  submitApplication as defaultSubmitApplication,
  type ApplicationDetail,
  type ApplicationDocument,
  type FormDefinition,
  type FormField as SchemaFormField,
} from "@/features/customer/api";
import { getErrorMessage } from "@/features/customer/errors";
import { useApplicationTabLock } from "@/features/customer/useApplicationTabLock";
import { Icon } from "@/theme/icons";

// Existing secure-link fallback; direct PIN onboarding uses the complete inline profile.
const AUTOSAVE_DEBOUNCE_MS = 1500;

type SaveState = "idle" | "unsaved" | "saving" | "saved" | "error";

type WizardStep =
  | { kind: "fields"; key: string; label: string; fields: SchemaFormField[] }
  | { kind: "documents"; key: "__documents__"; label: "Documents" }
  | { kind: "review"; key: "__review__"; label: "Review" };

function SaveStatus({ state, savedSecondsAgo }: { state: SaveState; savedSecondsAgo: number | null }) {
  if (state === "unsaved") return <span className="text-xs text-warning">Unsaved changes</span>;
  if (state === "saving") return <span className="text-xs text-text/50">Saving…</span>;
  if (state === "error") return <span className="text-xs text-danger">Couldn't save — will retry on your next change.</span>;
  if (state === "saved" && savedSecondsAgo !== null) {
    return <span className="text-xs text-success">Saved {savedSecondsAgo <= 1 ? "just now" : `${savedSecondsAgo} seconds ago`}</span>;
  }
  return null;
}

export type ApplicationWorkflow = {
  applicationId?: string;
  draftPreview?: { partnerName: string; start: (payload: Parameters<typeof defaultUpdateApplication>[1], consent: boolean) => Promise<void> };
  getApplication: typeof defaultGetApplication; getFormDefinition: typeof defaultGetFormDefinition;
  listDocuments: typeof defaultListDocuments; updateApplication: typeof defaultUpdateApplication;
  submitApplication: typeof defaultSubmitApplication; uploadDocument: typeof defaultUploadCustomerDocument;
  markDocumentNotAvailable: typeof defaultMarkDocumentNotAvailable;
  getHistory: (id:string,type:string)=>Promise<ApplicationDocument[]>;
  returnTo: string; submitLabel?:string; confirmationMessage?:string; profileSupported?:boolean; allowSubmittedUploads?:boolean; readOnly?:(application:ApplicationDetail)=>boolean; statusLabel?:(application:ApplicationDetail)=>string;
};
export function ApplicationPage({workflow}: {workflow?: ApplicationWorkflow} = {}) {
  const { id: routeId } = useParams<{ id: string }>();
  const id = workflow?.applicationId ?? routeId;
  const usingWorkflow = Boolean(workflow);
  const [referralConsent, setReferralConsent] = useState(false);
  const getApplication = workflow?.getApplication ?? defaultGetApplication;
  const getFormDefinition = workflow?.getFormDefinition ?? defaultGetFormDefinition;
  const listDocuments = workflow?.listDocuments ?? defaultListDocuments;
  const updateApplication = workflow?.updateApplication ?? defaultUpdateApplication;
  const submitApplication = workflow?.submitApplication ?? defaultSubmitApplication;
  const markDocumentNotAvailable = workflow?.markDocumentNotAvailable ?? defaultMarkDocumentNotAvailable;
  const uploadCustomerDocument = workflow?.uploadDocument ?? defaultUploadCustomerDocument;
  const returnTo = workflow?.returnTo ?? "/portal/applications";
  const navigate = useNavigate();
  const { registerPreLogoutFlush } = useAuth();
  const [application, setApplication] = useState<ApplicationDetail | null>(null);
  const [formDef, setFormDef] = useState<FormDefinition | null>(null);
  const [documents, setDocuments] = useState<ApplicationDocument[]>([]);
  const [formData, setFormData] = useState<Record<string, unknown>>({});
  const [pendingProfile, setPendingProfile] = useState<Record<string, unknown>>({});
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [uploadingFor, setUploadingFor] = useState<string | null>(null);
  const [confirmSubmit, setConfirmSubmit] = useState(false);
  const submitLock = useRef(false);
  const allowNavigation = useRef(false);
  const { status: tabLockStatus, takeOver: takeOverTabLock } = useApplicationTabLock(workflow?.draftPreview ? undefined : id);
  // Restores "Same Step" after an idle auto-logout or a plain browser refresh — the
  // draft itself is already safe via autosave (below); this just keeps the wizard from
  // dumping the customer back at step 1 on return.
  const [stepIndex, setStepIndex] = useState(() => {
    if (!id) return 0;
    const saved = sessionStorage.getItem(`afs_app_step_${id}`);
    return saved ? Number(saved) : 0;
  });

  // Phase 3.1 — Auto Save / Resume Later: every change is persisted a short beat after
  // the user stops typing; reopening this page (`load()` below) already restores
  // whatever was last auto-saved. The Customer Portal redesign adds an explicit "Save
  // Draft" button and an "Unsaved changes" indicator alongside it — same mechanism,
  // more visible confidence signal.
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const [nowTick, setNowTick] = useState(() => Date.now());
  const autosaveTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const skipNextAutosave = useRef(true);
  const saveQueue = useRef<Promise<unknown>>(Promise.resolve());
  const persistDraft = useCallback((payload: Parameters<typeof updateApplication>[1]) => {
    const errors = formDef && payload.form_data ? applicationDobErrors(formDef, payload.form_data) : {};
    if (Object.keys(errors).length) {
      setFieldErrors(previous => ({ ...previous, ...errors }));
      return Promise.reject(new Error("Correct Date of Birth before saving."));
    }
    const pending = saveQueue.current.catch(() => undefined).then(() => updateApplication(id!, payload));
    saveQueue.current = pending;
    return pending;
  }, [id, formDef, updateApplication]);


  const load = () => {
    if (!id) return;
    getApplication(id)
      .then(async (app) => {
        if (!app.customer_id && !app.lead_id && ["customer_portal", "qr_customer", "partner_link"].includes(app.submission_source ?? "") && app.product_category === "loan") {
          const profile = await getOwnCustomerProfile();
          if (profile) app = {...app, customer_id:profile.id};
        }
        setApplication(app);
        setReferralConsent(app.referral_authorization === true);
        setPendingProfile(app.pending_profile ?? {});
        setFormData(app.form_data ?? {});
        skipNextAutosave.current = true;
        const def = usingWorkflow ? await getFormDefinition(app.product_category, app.product_id) : await getApplicationFormDefinition(id);
        setFormDef(def);
        const docs = await listDocuments(id);
        setDocuments(docs);
      })
      .catch((err) => setError(getErrorMessage(err)));
  };

  useEffect(load, [id, getApplication, getFormDefinition, listDocuments, usingWorkflow]);
  usePortalRefresh(load, application?.status === "submitted");

  useEffect(() => {
    if (!id) return;
    sessionStorage.setItem(`afs_app_step_${id}`, String(stepIndex));
  }, [id, stepIndex]);

  useEffect(() => {
    const interval = setInterval(() => setNowTick(Date.now()), 1000);
    return () => clearInterval(interval);
  }, []);

  const isSubmitted = application?.status === "submitted" || !!(application && workflow?.readOnly?.(application));
  const needsProfile = application?.customer_id === null && workflow?.profileSupported !== false;
  const integratedProfile = needsProfile && ["customer_portal", "qr_customer", "partner_link"].includes(application?.submission_source ?? "") && application?.product_category === "loan" && !application?.lead_id;
  const hasUnsavedChanges = saveState === "unsaved" || saveState === "saving";
  const blocker = useBlocker(({ currentLocation, nextLocation }) =>
    hasUnsavedChanges && !workflow?.draftPreview && !isSubmitting && !allowNavigation.current && currentLocation.pathname !== nextLocation.pathname);


  // Debounced autosave — fires on any formData/pendingProfile change once the initial
  // load has settled, skipping the very first render after `load()` sets state so
  // opening the page never immediately re-saves what the server just returned.
  useEffect(() => {
    if (!id || isSubmitted || workflow?.draftPreview) return;
    if (skipNextAutosave.current) {
      skipNextAutosave.current = false;
      return;
    }
    if (autosaveTimer.current) clearTimeout(autosaveTimer.current);
    autosaveTimer.current = setTimeout(async () => {
      setSaveState("saving");
      try {
        await persistDraft({ form_data: formData, pending_profile: needsProfile ? pendingProfile : undefined });
        setSaveState("saved");
        setSavedAt(new Date());
      } catch {
        setSaveState("error");
      }
    }, AUTOSAVE_DEBOUNCE_MS);
    return () => {
      if (autosaveTimer.current) clearTimeout(autosaveTimer.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [formData, pendingProfile]);

  // Tab close/refresh with unsaved changes — a real "are you sure" the browser itself
  // surfaces, not a custom modal (browsers ignore custom text here, so none is passed).
  useEffect(() => {
    const handler = (e: BeforeUnloadEvent) => {
      if (!hasUnsavedChanges || workflow?.draftPreview) return;
      e.preventDefault();
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [hasUnsavedChanges, workflow?.draftPreview]);

  // Every logout path (manual click, idle auto-logout — see AuthProvider.logout /
  // SessionGuard.tsx) flushes any pending autosave first, so a click mid-keystroke can
  // never drop the last few seconds of edits.
  useEffect(() => {
    if (!id) return;
    registerPreLogoutFlush(async () => {
      if (autosaveTimer.current) clearTimeout(autosaveTimer.current);
      if (!hasUnsavedChanges || workflow?.draftPreview) return;
      await persistDraft({ form_data: formData, pending_profile: needsProfile ? pendingProfile : undefined });
    });
    return () => registerPreLogoutFlush(null);
  }, [id, registerPreLogoutFlush, hasUnsavedChanges, formData, pendingProfile, needsProfile, persistDraft, workflow?.draftPreview]);

  const steps = useMemo<WizardStep[]>(() => {
    if (!formDef) return [];
    // Sectioned by the schema's own field list — `ProductSchemaForm`/`validateFormData`
    // both already re-check each field's own `visible_when` against live values, so a
    // step can safely carry a conditionally-hidden field without rendering or validating it.
    const sections = groupBySection(formDef.fields);
    const fieldSteps: WizardStep[] = sections.map(([sectionName, fields], i) => ({
      kind: "fields",
      key: sectionName ?? `section-${i}`,
      label: sectionName ?? "Application Details",
      fields,
    }));
    if (workflow?.draftPreview) return [{kind:"fields", key:"referral-details",label:"Application Details",fields:formDef.fields}];
    return [...fieldSteps, { kind: "documents", key: "__documents__", label: "Documents" }, { kind: "review", key: "__review__", label: "Review" }];
  }, [formDef, workflow?.draftPreview]);

  if (!id) return null;
  if (error && !application) return <ErrorBanner message={error} />;
  if (!application || !formDef) {
    return (
      <div className="max-w-app mx-auto space-y-4">
        <div className="animate-shimmer h-10 rounded-lg bg-gradient-to-r from-border via-background to-border bg-[length:200%_100%]" />
        <div className="animate-shimmer h-64 rounded-lg bg-gradient-to-r from-border via-background to-border bg-[length:200%_100%]" />
      </div>
    );
  }

  const currentStep = steps[stepIndex] ?? steps[0];

  const onFieldChange = (key: string, value: unknown) => {
    setFormData((prev) => ({ ...prev, [key]: value }));
    setSaveState("unsaved");
    setFieldErrors((prev) => {
      if (!prev[key]) return prev;
      const { [key]: _removed, ...rest } = prev;
      return rest;
    });
  };
  const onGroupChange = (groupKey: string, blocks: Record<string, unknown>[]) => {
    setFormData((prev) => ({ ...prev, [groupKey]: blocks }));
    setSaveState("unsaved");
  };
  const onProfileChange = (key: string, value: unknown) => {
    setPendingProfile((prev) => ({ ...prev, [key]: value }));
    setSaveState("unsaved");
  };

  const onUploadDocument = async (documentTypeId: string, file: File, password?: string, side?: string) => {
    setError(null);
    setUploadingFor(documentTypeId);
    try {
      if (workflow && !(await onSaveDraft())) return;
      await uploadCustomerDocument(id, documentTypeId, file, password, side, setUploadProgress);
      const docs = await listDocuments(id);
      setDocuments(docs);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setUploadingFor(null);
      setUploadProgress(null);
    }
  };

  const onMarkDocumentNotAvailable = async (documentTypeId: string) => {
    setError(null);
    try {
      if (workflow && !(await onSaveDraft())) return;
      await markDocumentNotAvailable(id, documentTypeId);
      const docs = await listDocuments(id);
      setDocuments(docs);
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const onSaveDraft = async () => {
    if (!id) return;
    if (workflow?.draftPreview) return false;
    if (autosaveTimer.current) clearTimeout(autosaveTimer.current);
    setSaveState("saving");
    try {
      await persistDraft({ form_data: formData, pending_profile: needsProfile ? pendingProfile : undefined });
      setSaveState("saved");
      setSavedAt(new Date());
      return true;
    } catch (err) {
      setSaveState("error");
      setError(getErrorMessage(err));
      return false;
    }
  };

  const onBack = () => navigate(returnTo);

  const onNext = async () => {
    setError(null);
    if (currentStep.kind === "fields") {
      const errors = validateFormData(currentStep.fields, formData);
      if (Object.keys(errors).length > 0) {
        setFieldErrors((prev) => ({ ...prev, ...errors }));
        setError("Please fix the highlighted fields before continuing.");
        return;
      }
    }
    if (workflow?.draftPreview) {
      if (!referralConsent) { setError("Please accept the referral authorization before continuing or submitting your application."); return; }
      if (submitLock.current) return;
      submitLock.current=true;setIsSubmitting(true);
      try { await workflow.draftPreview.start({form_data:formData,pending_profile:needsProfile?pendingProfile:undefined},referralConsent); }
      catch (err) { setError(getErrorMessage(err)); }
      finally { submitLock.current=false;setIsSubmitting(false); }
      return;
    }
    setStepIndex((i) => Math.min(i + 1, steps.length - 1));
    window.scrollTo({ top: 0, behavior: "auto" });
  };
  const onPrevious = () => {
    setError(null);
    setStepIndex((i) => Math.max(i - 1, 0));
  };

  const docSummary = documentCompletionSummary(formDef.required_documents, documents);
  const documentsComplete = docSummary.missing.length === 0;

  const onSubmit = async () => {
    setError(null);
    if (application.referral_authorization != null && !referralConsent) { setError("Please accept the referral authorization before submitting your application."); return; }
    const errors = validateFormData(formDef.fields, formData);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setError("Please fix the highlighted fields before submitting.");
      const firstBadStep = steps.findIndex((s) => s.kind === "fields" && s.fields.some((f) => errors[f.key]));
      if (firstBadStep >= 0) setStepIndex(firstBadStep);
      return;
    }
    if (!documentsComplete) {
      // UX pre-emption only — the backend's own check in `submit_application` is what
      // actually enforces this (a customer could otherwise call the API directly), this
      // just avoids a round-trip and surfaces the exact spec-required message.
      setError("Please upload all required documents before submitting your application.");
      const documentsStepIndex = steps.findIndex((s) => s.kind === "documents");
      if (documentsStepIndex >= 0) setStepIndex(documentsStepIndex);
      return;
    }
    setConfirmSubmit(true);
  };

  const onConfirmSubmit = async () => {
    if (submitLock.current) return;
    submitLock.current = true;
    setConfirmSubmit(false);
    setIsSubmitting(true);
    if (autosaveTimer.current) clearTimeout(autosaveTimer.current);
    try {
      // Flush the exact reviewed values before submission; do not race the debounce.
      await persistDraft({ form_data: formData, pending_profile: needsProfile ? pendingProfile : undefined });
      const profile = needsProfile && !integratedProfile
        ? { full_name: String(pendingProfile.full_name ?? ""), email: (pendingProfile.email as string) || undefined }
        : undefined;
      if (application.referral_authorization != null) await submitApplication(id, profile, referralConsent);
      else await submitApplication(id, profile);
      navigate(returnTo);
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setIsSubmitting(false);
      submitLock.current = false;
    }
  };

  const progress = application.status === "submitted" ? application.progress_percent : computeProgress(formDef.fields, formData);
  const savedSecondsAgo = savedAt ? Math.floor((nowTick - savedAt.getTime()) / 1000) : null;
  const statusLabel = workflow?.statusLabel?.(application) ?? application.processing_status_label ?? (application.status === "submitted" ? "Submitted" : "Draft");

  const isStepComplete = (step: WizardStep): boolean => {
    if (step.kind === "fields") return computeProgress(step.fields, formData) === 100;
    if (step.kind === "documents") return documentsComplete;
    return false;
  };

  return (
    <div className="max-w-app mx-auto">
      <ConfirmDialog open={confirmSubmit} title="Submit your application?"
        message={workflow?.confirmationMessage ?? "Check your details and documents. After submitting, your relationship manager will review this application."}
        confirmLabel="Confirm submission" onConfirm={() => void onConfirmSubmit()} onClose={() => setConfirmSubmit(false)} />
      <ConfirmDialog
        open={tabLockStatus === "conflict"}
        title="Already Open"
        message="Application already opened in another tab. Continue here?"
        confirmLabel="Continue"
        onConfirm={takeOverTabLock}
        onClose={() => navigate(returnTo)}
      />
      <ConfirmDialog
        open={blocker.state === "blocked"}
        title="Save before leaving?"
        message="Your latest changes have not finished saving. Save them before continuing."
        confirmLabel="Save and leave"
        onConfirm={async () => { if (await onSaveDraft()) { if (blocker.state === "blocked") blocker.proceed(); } }}
        onClose={() => { if (blocker.state === "blocked") blocker.reset(); }}
      />
      <button type="button" onClick={onBack} className="mb-3 text-sm text-primary hover:underline">
        ← Back to {workflow && !workflow.draftPreview ? "My Referrals" : "My Applications"}
      </button>

      <div className="flex items-center justify-between mb-1">
        <h1 className="text-xl font-semibold text-text">{application.application_code}</h1>
        <span className="text-xs font-medium rounded-full px-2 py-1 bg-primary/10 text-primary">{statusLabel}</span>
      </div>
      <p className="text-sm text-text/60 mb-4">{application.product_name}</p>
      <dl className="portal-card grid grid-cols-1 sm:grid-cols-3 gap-4 mb-5 text-sm">
        <div><dt className="text-slate-500">Processing stage</dt><dd>{application.current_stage_label ?? application.case_status_label ?? statusLabel}</dd></div>
        <div><dt className="text-slate-500">Submitted on</dt><dd>{application.submitted_at ? formatISTDateTime(application.submitted_at) : "Not yet submitted"}</dd></div>
        <div><dt className="text-slate-500">Next action</dt><dd>{isSubmitted ? "Check document requests and notifications" : "Complete your details and review"}</dd></div>
      </dl>

      {!isSubmitted && (
        <>
          {/* Sticky step progress bar */}
          <div className="portal-wizard-progress sticky top-0 z-10 -mx-6 mb-6 bg-background/95 backdrop-blur px-6 py-3 border-b border-border">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-medium text-text/60">Application Progress</span>
              <span className="text-xs font-medium text-text/60">{progress}%</span>
            </div>
            <div className="h-2 rounded-full bg-border overflow-hidden mb-3">
              <div className="h-full bg-primary transition-all" style={{ width: `${progress}%` }} />
            </div>
            <div className="flex flex-wrap items-center gap-x-1 gap-y-2 text-xs">
              {steps.map((step, i) => {
                const complete = isStepComplete(step);
                const isCurrent = i === stepIndex;
                return (
                  <button
                    key={step.key}
                    type="button"
                    onClick={() => setStepIndex(i)}
                    className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 font-medium transition-colors ${
                      isCurrent ? "bg-primary text-white" : complete ? "text-success" : "text-text/50 hover:text-text"
                    }`}
                  >
                    {complete && !isCurrent ? <Icon name="check-circle" className="h-3.5 w-3.5" /> : <span>{i + 1}.</span>}
                    {step.label}
                  </button>
                );
              })}
            </div>
            <div className="mt-1.5">
              <SaveStatus state={saveState} savedSecondsAgo={savedSecondsAgo} />
            </div>
          </div>
        </>
      )}

      <ErrorBanner message={error} />{workflow && !workflow.draftPreview && <button type="button" className="my-3 text-primary" onClick={()=>window.location.reload()}>Reload latest application and documents</button>}

      {application.referral_authorization != null && <section className="portal-card mb-5 text-sm" aria-label="Referral authorization"><label className="flex items-start gap-2"><input type="checkbox" disabled={isSubmitted} checked={referralConsent} onChange={event=>setReferralConsent(event.target.checked)}/>I authorize AFS and the referring Partner to process and review the information and documents I provide for this application.</label></section>}
      {workflow?.draftPreview && <section className="portal-card mb-5 text-sm" aria-label="Referral authorization">
        <p className="mb-3">Referred by: {workflow.draftPreview.partnerName}. Selected product: {application.product_name}.</p>
        <label className="flex items-start gap-2"><input type="checkbox" checked={referralConsent} onChange={event=>setReferralConsent(event.target.checked)}/>I authorize AFS and the referring Partner to process and review the information and documents I provide for this application.</label>
        <p className="mt-2 text-text/60">Your entries stay on this screen until you authorize and continue. No referral draft is created before authorization.</p>
      </section>}
      {!workflow && <PortalFinancialAmounts data={application}/>}
      {integratedProfile && !isSubmitted && stepIndex === 0 && <ApplicationProfileFields schema={formDef} data={formData} values={pendingProfile} onChange={onProfileChange} />}
      {needsProfile && !integratedProfile && !isSubmitted && stepIndex === 0 && <ApplicationProfileFields schema={formDef} data={formData} values={pendingProfile} onChange={onProfileChange} />}

      {isSubmitted ? (
        <>
          <div className="bg-card border border-border rounded-card shadow-card p-6 mb-6">
            <h2 className="text-sm font-semibold text-text/70 mb-3">Application Details</h2>
            <ProductSchemaForm fields={formDef.fields} values={formData} onChange={onFieldChange} disabled errors={fieldErrors} />
            <RepeatableGroupsForm groups={formDef.repeatable_groups} values={formData} onChange={onGroupChange} disabled />
          </div>
          <div className="bg-card border border-border rounded-card shadow-card p-6 mb-6">
            <h2 className="text-sm font-semibold text-text/70 mb-4">Documents</h2>
            <DocumentChecklist historyLoader={workflow?.getHistory} applicationId={id} progress={uploadProgress}
              requiredDocuments={formDef.required_documents}
              uploadedDocuments={documents}
              onUpload={onUploadDocument}
              uploadingFor={uploadingFor}
              disabled={!workflow?.allowSubmittedUploads}
            />
          </div>
        </>
      ) : (
        <>
          {currentStep.kind === "fields" && (
            <div className="bg-card border border-border rounded-card shadow-card p-6 mb-6">
              <h2 className="text-sm font-semibold text-text/70 mb-3">{currentStep.label}</h2>
              <ProductSchemaForm fields={currentStep.fields} values={formData} onChange={onFieldChange} errors={fieldErrors} />
            </div>
          )}

          {currentStep.kind === "documents" && (
            <div className="bg-card border border-border rounded-card shadow-card p-6 mb-6">
              <div className="flex items-center justify-between mb-4">
                <h2 className="text-sm font-semibold text-text/70">Required Documents</h2>
                {docSummary.total > 0 && (
                  <span className={`text-xs font-medium ${documentsComplete ? "text-success" : "text-text/50"}`}>
                    {docSummary.completed} / {docSummary.total} required documents completed
                  </span>
                )}
              </div>
              <DocumentChecklist historyLoader={workflow?.getHistory} applicationId={id} progress={uploadProgress}
                requiredDocuments={formDef.required_documents}
                uploadedDocuments={documents}
                onUpload={onUploadDocument}
                onMarkNotAvailable={onMarkDocumentNotAvailable}
                canMarkNotAvailable
                uploadingFor={uploadingFor}
              />
              {docSummary.missing.length > 0 && (
                <div className="mt-4 rounded-lg bg-danger/5 border border-danger/20 p-3">
                  <p className="text-xs font-medium text-danger flex items-center gap-1.5">
                    <Icon name="alert-triangle" className="h-3.5 w-3.5" /> Missing required documents:
                  </p>
                  <ul className="mt-1 text-xs text-danger/80 list-disc list-inside">
                    {docSummary.missing.map((d) => (
                      <li key={d.document_type_id}>{d.name_override || d.document_type_name}</li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {currentStep.kind === "review" && (
            <div className="space-y-4 mb-6">
              <div className="bg-card border border-border rounded-card shadow-card p-6">
                <h2 className="text-sm font-semibold text-text/70 mb-4">Review Your Application</h2>
                {groupBySection(formDef.fields).map(([sectionName, fields]) => (
                  <div key={sectionName ?? "_default"} className="mb-4 last:mb-0">
                    {sectionName && <h3 className="text-xs font-semibold uppercase tracking-wide text-text/40 mb-2">{sectionName}</h3>}
                    <dl className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-2">
                      {fields.map((f) => (
                        <div key={f.key}>
                          <dt className="text-xs text-text/50">{f.label}</dt>
                          <dd className="text-sm text-text">{isDobField(f) ? displayDob(formData[f.key]) || "Not provided" : String(formData[f.key] ?? "—")}</dd>
                        </div>
                      ))}
                    </dl>
                  </div>
                ))}
                <RepeatableGroupsForm groups={formDef.repeatable_groups} values={formData} onChange={onGroupChange} disabled />
              </div>
              <div className="bg-card border border-border rounded-card shadow-card p-6">
                <h2 className="text-sm font-semibold text-text/70 mb-4">Documents</h2>
                <DocumentChecklist historyLoader={workflow?.getHistory} applicationId={id} progress={uploadProgress}
                  requiredDocuments={formDef.required_documents}
                  uploadedDocuments={documents}
                  onUpload={onUploadDocument}
                  onMarkNotAvailable={onMarkDocumentNotAvailable}
                  canMarkNotAvailable
                  uploadingFor={uploadingFor}
                />
              </div>
            </div>
          )}

          {/* Sticky footer */}
          <div className="portal-wizard-actions sticky bottom-0 -mx-6 mt-6 bg-card border-t border-border px-6 py-4 flex items-center justify-between gap-3">
            <button
              type="button"
              onClick={onPrevious}
              disabled={stepIndex === 0}
              className="rounded-lg border border-border text-sm font-medium py-2.5 px-5 text-text/70 disabled:opacity-40"
            >
              Previous
            </button>
            <div className="flex items-center gap-3">
              {!workflow?.draftPreview && <button type="button" onClick={async () => { if (await onSaveDraft()) { allowNavigation.current = true; navigate(returnTo); } }} className="rounded-lg border border-border text-sm font-medium py-2.5 px-5 text-text/70 hover:bg-background">
                Save and continue later
              </button>}
              {currentStep.kind === "review" ? (
                <SubmitButton isSubmitting={isSubmitting} onClick={onSubmit}>
                  {workflow?.submitLabel ?? "Submit Application"}
                </SubmitButton>
              ) : (
                <button type="button" disabled={isSubmitting} onClick={()=>void onNext()} className="rounded-xl bg-gradient-to-r from-primary to-primary-dark text-white text-sm font-semibold py-2.5 px-5 shadow-card">
                  Continue
                </button>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
