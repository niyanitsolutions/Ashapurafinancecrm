import { CustomerFinancialVisibility } from "../components/CustomerFinancialVisibility";
import { ConfirmDialog } from "@/components/overlays/ConfirmDialog";
import { apiRequest } from "@/shared/api/client";
import { ApplicationDisbursementDetails } from "@/features/daily_operations/ApplicationDisbursementDetails";
import { usePermissions } from "@/features/access_control/usePermissions";
import { SubmittedApplicationDetails } from "../components/SubmittedApplicationDetails";
import { DocumentPassword } from "@/features/customer/components/DocumentPassword";
import { StaffCustomerProfile } from "@/features/customer/components/StaffCustomerProfile";
import { useCallback, useEffect, useRef, useState } from "react";
import { OpenLinkedFollowUp } from "@/features/daily_operations/OpenLinkedFollowUp";
import { Link, useParams, useNavigate } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { EmployeeSelect } from "@/components/forms/EmployeeSelect";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { FormField } from "@/components/forms/FormField";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { Modal } from "@/components/overlays/Modal";
import { useAuth } from "@/features/auth/useAuth";
import { DocumentChecklist } from "@/features/customer/components/DocumentChecklist";
import {
  assignApplication,
  confirmDocument,
  getApplication,
  getDocumentUploadUrl,
  listDocuments,
  rejectDocument,
  verifyDocument,
  type ApplicationDetail,
  type ApplicationDocument,
} from "@/features/customer/api";
import { getErrorMessage } from "@/features/customer/errors";
import { useProductSchema } from "@/features/customer/useProductSchema";
import { documentCollectionQuery, useDocumentCollectionBackContext } from "@/shared/navigationContext";

function RejectDocumentModal({
  fileName,
  onClose,
  onConfirm,
}: {
  fileName: string;
  onClose: () => void;
  onConfirm: (reason: string) => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reason.trim()) return;
    setIsSubmitting(true);
    await onConfirm(reason.trim());
    setIsSubmitting(false);
  };

  return (
    <Modal
      open
      onClose={onClose}
      title="Reject Document"
      description={fileName}
      size="sm"
      footer={
        <>
          <Button variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="danger" type="submit" form="reject-document-form" size="sm" loading={isSubmitting} disabled={!reason.trim()}>
            Confirm Reject
          </Button>
        </>
      }
    >
      <form id="reject-document-form" onSubmit={onSubmit}>
        <FormField label="Rejection reason" value={reason} onChange={(e) => setReason(e.target.value)} required autoFocus />
      </form>
    </Modal>
  );
}

export function StaffApplicationDetailsPage({applicationIdOverride,onClose,onApplicationSaved,onFollowupSaved,workspaceAction=true}: {applicationIdOverride?:string;onClose?:()=>void;onApplicationSaved?:()=>void;onFollowupSaved?:()=>void;workspaceAction?:boolean} = {}) {
  const { applicationId: routeApplicationId } = useParams<{ applicationId: string }>();
  const applicationId = applicationIdOverride || routeApplicationId;
  const embedded = Boolean(applicationIdOverride);
  const navigate=useNavigate();
  // Opened from Leads -> Document Collection (the row-level View action and Update
  // Lead's "View Full Application" link both pass this) never from the Customer
  // Applications module or Customer Details page, which keep the original default.
  const { backTo, backLabel, fromDocumentCollection: routeFromDocumentCollection } = useDocumentCollectionBackContext("/leads/document-collection");
  const fromDocumentCollection = embedded || routeFromDocumentCollection;
  const { role } = useAuth();
  const { can } = usePermissions();
  const canEditDocuments = can("customer:customers", "edit");
  const [application, setApplication] = useState<ApplicationDetail | null>(null);
  const [documents, setDocuments] = useState<ApplicationDocument[]>([]);
  const [employeeId, setEmployeeId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [confirmSubmission,setConfirmSubmission]=useState(false);
  const [submitting,setSubmitting]=useState(false);
  const submissionLock=useRef(false);
  const [message, setMessage] = useState<string | null>(null);
  const [rejectingDoc, setRejectingDoc] = useState<ApplicationDocument | null>(null);
  const [uploadingFor, setUploadingFor] = useState<string | null>(null);

  // Document Management redesign — the Staff Application view now reads the exact same
  // Product Schema (`required_documents`) and renders it through the exact same
  // `DocumentChecklist` component the Customer Portal uses, so Employee/Owner see missing
  // required documents too, not only the ones already uploaded — and Customer/Employee/
  // Owner are guaranteed to be looking at the same document records, never a separate
  // staff-only rendering of them.
  const { data: formDef, error: schemaError } = useProductSchema(application?.product_category, application?.product_id, applicationId);

  const activeId=useRef(applicationId);
  const epoch=useRef(0);
  const load = useCallback(() => {
    if (!applicationId || activeId.current!==applicationId) return;
    const current=++epoch.current;
    getApplication(applicationId)
      .then(app=>{if(epoch.current===current)setApplication(app);})
      .catch((err) => {if(epoch.current===current)setError(getErrorMessage(err));});
    listDocuments(applicationId)
      .then(docs=>{if(epoch.current===current)setDocuments(docs);})
      .catch(() => {if(epoch.current===current)setDocuments([]);});
  },[applicationId]);

  useEffect(()=>{activeId.current=applicationId;setApplication(null);setDocuments([]);setError(null);load();const invalidate=()=>{activeId.current=undefined;epoch.current++;};return invalidate;},[applicationId,load]);

  if (!applicationId) return null;
  if (error && !application) {
    return (
      <SimplePageLayout title="Application" backTo={backTo} backLabel={backLabel}>
        <p className="text-sm text-danger">{error}</p>
      </SimplePageLayout>
    );
  }
  if (!application) {
    return (
      <SimplePageLayout title="Application" backTo={backTo} backLabel={backLabel}>
        <p className="text-sm text-text/50">Loading…</p>
      </SimplePageLayout>
    );
  }

  const onAssign = async () => {
    setError(null);
    setMessage(null);
    try {
      await assignApplication(applicationId, employeeId);
      setMessage("Application assigned.");
      load();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const onVerify = async (documentId: string) => {
    setError(null);
    setMessage(null);
    try {
      await verifyDocument(applicationId, documentId);
      setMessage("Document verified.");
      load();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const onReject = async (documentId: string, reason: string) => {
    setError(null);
    setMessage(null);
    try {
      await rejectDocument(applicationId, documentId, reason);
      setMessage("Document rejected.");
      setRejectingDoc(null);
      load();
    } catch (err) {
      setError(getErrorMessage(err));
    }
  };

  const onUploadDocument = async (documentTypeId: string, file: File, password?: string, side?: string) => {
    setError(null);
    setUploadingFor(documentTypeId);
    try {
      const { upload_url, s3_key } = await getDocumentUploadUrl(applicationId, documentTypeId, file.name, file.type);
      await fetch(upload_url, { method: "PUT", body: file, headers: { "Content-Type": file.type || "application/octet-stream" } });
      await confirmDocument(applicationId, documentTypeId, file.name, s3_key, file.type, password, side);
      setMessage("Document uploaded.");
      load();
    } catch (err) {
      setError(getErrorMessage(err));
    } finally {
      setUploadingFor(null);
    }
  };

  const documentExtraActions = (doc: ApplicationDocument) => (
    <>
      {doc.has_password && <DocumentPassword key={`${applicationId}:${doc.id}`} applicationId={applicationId} documentId={doc.id} />}
      {/* Preview/Download are already rendered by the shared UploadedDocumentCard
          (DocumentChecklist.tsx) — only staff-only actions belong here. */}
      {canEditDocuments && doc.verification_status === "pending" && (
        <>
          <button type="button" onClick={() => onVerify(doc.id)} className="text-xs font-medium text-success hover:underline">
            Verify
          </button>
          <button type="button" onClick={() => setRejectingDoc(doc)} className="text-xs font-medium text-danger hover:underline">
            Reject
          </button>
        </>
      )}
    </>
  );

  return (
    <SimplePageLayout title={application.application_code} backTo={embedded ? undefined : backTo} backLabel={backLabel}>
      {workspaceAction && <div className="mb-4"><OpenLinkedFollowUp entity="application" recordId={applicationId} label={fromDocumentCollection ? "Move to Daily Update" : undefined} mode={fromDocumentCollection ? "move" : "navigate"} onSaved={onFollowupSaved || onClose || (fromDocumentCollection ? ()=>navigate("/leads/document-collection",{replace:true}) : undefined)} /></div>}
      {application.status === "draft" && canEditDocuments && can("leads:leads","view") && !application.submission_source?.startsWith("partner_") && <Button variant="secondary" disabled={submitting} onClick={()=>setConfirmSubmission(true)}>Mark as Submitted</Button>}
      <p className="my-3 text-sm">Application status: {application.status === "draft" ? "Draft" : application.status === "submitted" ? "Submitted" : application.status}</p>
      <ConfirmDialog open={confirmSubmission} title="Mark as Submitted?" message="Review the application details and documents before confirming. Required fields and documents will be validated. Moving to Daily Update remains a separate action." confirmLabel="Mark as Submitted" onClose={()=>{if(!submitting)setConfirmSubmission(false);}} onConfirm={async()=>{
        if(submissionLock.current)return;submissionLock.current=true;setSubmitting(true);setError(null);
        try{const saved=await apiRequest<ApplicationDetail>(`/applications/${applicationId}/staff-submit`,{method:"POST"});setApplication(saved);setConfirmSubmission(false);setMessage("Application marked as Submitted.");onApplicationSaved?.();}catch(e){setConfirmSubmission(false);setError(getErrorMessage(e));}finally{submissionLock.current=false;setSubmitting(false);}
      }}/>
      <ApplicationDisbursementDetails applicationId={applicationId} />
      {role === "owner" && <CustomerFinancialVisibility applicationId={applicationId} applicationVersion={application.version ?? 1} onSaved={load}/>}
      {message && <p className="mb-4 text-sm text-success">{message}</p>}
      <ErrorBanner message={error || (schemaError ? getErrorMessage(schemaError) : null)} />

      <div className={embedded ? "grid grid-cols-1 gap-4" : "grid grid-cols-1 gap-6 lg:grid-cols-3"}>
        <div className="lg:col-span-2 space-y-6">
          {!fromDocumentCollection && application.customer_id && <StaffCustomerProfile customerId={application.customer_id} />}
            {application.case_id && (
              <p className="text-sm text-text/60 mb-2">
                Case {application.case_code}: <span className="font-medium text-text">{application.case_status_label}</span>{" "}
                <Link
                  to={`${application.case_type === "insurance" ? "/insurance-cases" : "/loan-management/cases"}/${application.case_id}${
                    fromDocumentCollection ? documentCollectionQuery() : ""
                  }`}
                  className="text-primary hover:underline"
                >
                  Manage Status →
                </Link>
              </p>
            )}
          <SubmittedApplicationDetails key={application.id} application={application} schema={formDef || null} onSaved={saved=>{setApplication(saved);if(["full_name","full_name_as_per_pan_card","applicant_name_as_per_pan_card"].some(key=>JSON.stringify(saved.form_data[key])!==JSON.stringify(application.form_data[key])))onApplicationSaved?.();}} />

          <div className="bg-card border border-border rounded-card shadow-card p-6">
            <h2 className="text-sm font-semibold text-text/70 mb-3">Documents</h2>
            {formDef ? (
              <DocumentChecklist
                requiredDocuments={formDef.required_documents}
                uploadedDocuments={documents}
                onUpload={onUploadDocument}
                uploadingFor={uploadingFor}
                disabled={!canEditDocuments}
                extraActions={documentExtraActions}
              />
            ) : (
              <p className="text-sm text-text/50">Loading…</p>
            )}
          </div>
        </div>

        <div className="bg-card border border-border rounded-card shadow-card p-6 space-y-3">
          <h3 className="text-sm font-semibold text-text/70">Assignment</h3>
          <p className="text-sm text-text">{application.assigned_to_name || "Unassigned"}</p>
          {role === "owner" && (
            <>
              <EmployeeSelect label="Assign to" value={employeeId} onChange={setEmployeeId} />
              <Button size="sm" className="w-full" disabled={!employeeId} onClick={onAssign}>
                Assign
              </Button>
            </>
          )}
        </div>
      </div>

      {rejectingDoc && (
        <RejectDocumentModal
          fileName={rejectingDoc.file_name ?? rejectingDoc.document_type_name}
          onClose={() => setRejectingDoc(null)}
          onConfirm={(reason) => onReject(rejectingDoc.id, reason)}
        />
      )}
    </SimplePageLayout>
  );
}
