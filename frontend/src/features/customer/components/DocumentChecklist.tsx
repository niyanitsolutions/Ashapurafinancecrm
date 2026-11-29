import { useState, type ReactNode } from "react";
import { groupBySection } from "@/components/forms/ProductSchemaForm";
import { FileDropZone } from "@/components/uploads/FileDropZone";
import { Button } from "@/components/buttons/Button";
import type { ApplicationDocument, RequiredDocument } from "@/features/customer/api";
import { apiRequest } from "@/shared/api/client";
import { formatISTDateTime } from "@/shared/dateFormat";
import { Icon, type IconName } from "@/theme/icons";

type UploadDocument = (documentTypeId: string, file: File, password?: string, side?: string) => void | boolean | Promise<void | boolean>;

const STATUS_BADGE: Record<ApplicationDocument["verification_status"], { label: string; className: string; icon: IconName }> = {
  verified: { label: "Verified", className: "text-success", icon: "check-circle" },
  rejected: { label: "Rejected", className: "text-danger", icon: "x-circle" },
  pending: { label: "Pending Review", className: "text-text/50", icon: "clock" },
};

function formatFileSize(bytes: number | null): string | null {
  if (bytes == null) return null;
  const mb = bytes / (1024 * 1024);
  return mb >= 1 ? `${mb.toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function isImage(contentType: string | null): boolean {
  return Boolean(contentType?.startsWith("image/"));
}

function UploadedDocumentCard({
  doc,
  previewEnabled,
  extraActions,
}: {
  doc: ApplicationDocument;
  previewEnabled: boolean;
  extraActions?: (doc: ApplicationDocument) => ReactNode;
}) {
  const badge = STATUS_BADGE[doc.verification_status];
  const size = formatFileSize(doc.file_size_bytes);
  const [accessError, setAccessError] = useState("");
  const [opening, setOpening] = useState(false);

  async function openDocument(action: "preview" | "download") {
    const tab = window.open("about:blank", "_blank");
    if (!tab) {
      setAccessError("Allow pop-ups to open this document.");
      return;
    }
    tab.opener = null;
    setOpening(true);
    setAccessError("");
    try {
      const { url } = await apiRequest<{ url: string }>(
        `/applications/${doc.application_id}/documents/${doc.id}/access/${action}`,
      );
      tab.location.replace(url);
    } catch {
      tab.close();
      setAccessError("Could not open this document. Check your access or try again.");
    } finally {
      setOpening(false);
    }
  }
  return (
    <div className="mt-2 flex items-start gap-3 rounded-md bg-text/5 p-2.5">
      {isImage(doc.content_type) && previewEnabled && doc.download_url ? (
        <img src={doc.download_url} alt={doc.file_name ?? "preview"} className="h-10 w-10 rounded object-cover shrink-0" />
      ) : (
        <Icon name="documents" className="h-8 w-8 shrink-0 text-text/30" />
      )}
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5 text-xs text-success font-medium">
          <Icon name="check-circle" className="h-3.5 w-3.5" /> Uploaded
        </div>
        <p className="truncate text-sm text-text">{doc.file_name}</p>
        <p className="text-xs text-text/40">
          {size && `${size} · `}
          {formatISTDateTime(doc.created_at)}
        </p>
        <div className="mt-1 flex items-center gap-2 flex-wrap">
          <span className={`flex items-center gap-1 text-xs font-medium ${badge.className}`}>
            <Icon name={badge.icon} className="h-3.5 w-3.5" />
            {badge.label}
          </span>
          {doc.download_url && previewEnabled && (
            <a href={doc.download_url} target="_blank" rel="noreferrer" className="text-primary hover:underline text-xs font-medium">
              Preview
            </a>
          )}
          {doc.attachment_url && (
            <a href={doc.attachment_url} className="text-primary hover:underline text-xs font-medium">
              Download
            </a>
          )}
          {doc.authorized_actions?.filter(action => action !== "preview" || previewEnabled).map(action => (
            <button key={action} type="button" disabled={opening} onClick={() => void openDocument(action)}
              className="text-primary hover:underline text-xs font-medium">
              {action === "preview" ? "Preview" : "Download"}
            </button>
          ))}
          {extraActions?.(doc)}
        </div>
        {accessError && <p role="alert" className="text-xs text-danger">{accessError}</p>}
        {doc.verification_status === "rejected" && doc.rejection_reason && (
          <p className="mt-1 text-xs text-danger">Rejected — {doc.rejection_reason}. Please re-upload this document.</p>
        )}
      </div>
    </div>
  );
}

// One upload/status slot — the entire single-document experience, parameterized on an
// optional `side` so a Front & Back document (see RequiredDocument.front_back_upload)
// renders two of these instead of forking any of this logic. `side === undefined` is
// the ordinary, single-file case — byte-for-byte the same behavior every document type
// had before Front & Back existed.
function DocumentSlot({
  typeId,
  side,
  sideLabel,
  current,
  onUpload,
  onMarkNotAvailable,
  isUploading,
  disabled,
  canMarkNotAvailable,
  isRequired,
  isMultiple,
  allowedTypes,
  maxSizeMb,
  previewEnabled,
  extraActions,
}: {
  typeId: string;
  side?: "front" | "back";
  sideLabel?: string;
  current: ApplicationDocument[];
  onUpload: (file: File) => void;
  onMarkNotAvailable?: (documentTypeId: string) => void;
  isUploading: boolean;
  disabled: boolean;
  canMarkNotAvailable: boolean;
  isRequired: boolean;
  isMultiple: boolean;
  allowedTypes?: string[] | null;
  maxSizeMb?: number | null;
  previewEnabled: boolean;
  extraActions?: (doc: ApplicationDocument) => ReactNode;
}) {
  const uploadedDocs = current.filter((d) => d.document_status === "uploaded");
  const notAvailable = uploadedDocs.length === 0 && current.some((d) => d.document_status === "not_available");
  const hasUploads = uploadedDocs.length > 0;
  // A rejected single-slot upload must stay replaceable — the reviewer already said no,
  // so the applicant/staff needs a way to supply a new file without deleting anything
  // manually. The backend's insert-then-sweep supersede (CustomerService.confirm_document)
  // already handles this correctly regardless of the current document's status; this was
  // purely a frontend gap — `canAddMore` used to go permanently false the instant ANY
  // upload existed for a non-multiple document, rejected or not, hiding the "Re-upload"
  // control exactly when it was needed most.
  const hasReplaceableRejection = uploadedDocs.some((d) => d.verification_status === "rejected");
  const canAddMore = !disabled && (isMultiple || !hasUploads || hasReplaceableRejection);

  return (
    <div className={side ? "mt-2 rounded-md border border-border/60 p-2.5" : undefined}>
      {sideLabel && (
        <div className="mb-1 flex items-center justify-between gap-2">
          <span className="text-xs font-semibold text-text/60">
            {sideLabel}
            {isRequired && <span className="text-danger"> *</span>}
          </span>
          {!hasUploads && !notAvailable && <span className="text-xs font-medium text-danger">Required</span>}
        </div>
      )}

      {uploadedDocs.map((d) => (
        <UploadedDocumentCard key={d.id} doc={d} previewEnabled={previewEnabled} extraActions={extraActions} />
      ))}

      {notAvailable && (
        <div className="mt-2 flex items-center gap-1.5 rounded-md bg-text/5 px-3 py-2 text-xs text-text/50">
          <Icon name="x-circle" className="h-3.5 w-3.5" /> Not Available
        </div>
      )}

      {canAddMore && (
        <div className="mt-2">
          {isUploading ? (
            <p className="text-xs text-text/50">Uploading…</p>
          ) : hasUploads || notAvailable ? (
            <FileDropZone
              accept={allowedTypes}
              maxSizeBytes={maxSizeMb ? maxSizeMb * 1024 * 1024 : null}
              onFile={onUpload}
              compact
              compactLabel={isMultiple ? "Add Document" : side ? `Re-upload ${side.charAt(0).toUpperCase()}${side.slice(1)}` : "Re-upload"}
            />
          ) : (
            <FileDropZone accept={allowedTypes} maxSizeBytes={maxSizeMb ? maxSizeMb * 1024 * 1024 : null} onFile={onUpload} />
          )}
          {/* "I don't have this document" production fix — required documents may now
              also be declared unavailable (the backend's own required-document
              restriction was lifted); `isRequired` no longer gates this at all. Still
              never offered once ANY upload exists (`!hasUploads`, including a verified
              one) — see the backend's matching guard against overwriting a verified
              document. */}
          {!hasUploads && !notAvailable && canMarkNotAvailable && onMarkNotAvailable && !isUploading && (
            <button
              type="button"
              onClick={() => onMarkNotAvailable(typeId)}
              className="mt-1.5 block text-xs text-text/50 hover:text-text hover:underline"
            >
              I don't have this document
            </button>
          )}
        </div>
      )}
      {notAvailable && !disabled && (
        <p className="mt-1 text-xs text-text/40">Upload it any time before submitting — it will replace this "not available" marker.</p>
      )}
    </div>
  );
}

function DocumentRow({
  doc,
  current,
  onUpload,
  onMarkNotAvailable,
  uploadingFor,
  disabled,
  canMarkNotAvailable,
  extraActions,
}: {
  doc: RequiredDocument;
  current: ApplicationDocument[];
  onUpload: UploadDocument;
  onMarkNotAvailable?: (documentTypeId: string) => void;
  uploadingFor: string | null;
  disabled: boolean;
  canMarkNotAvailable: boolean;
  extraActions?: (doc: ApplicationDocument) => ReactNode;
}) {
  // Bank Statement password — local, component-only state (never lifted to a parent
  // store, never persisted to localStorage/sessionStorage): the value is read once at
  // upload time and handed straight to `onUpload`, which forwards it to the confirm
  // API call and clears it from this component the moment the field re-renders empty
  // after a successful upload (React remounts a fresh empty input; nothing to clear
  // manually). Only rendered at all when `doc.supports_password` — see
  // RequiredDocument's own docstring on where that flag comes from. Shown once per row
  // (not per Front/Back side) — a password protects the document as a whole.
  const [password, setPassword] = useState("");
  const [pairFiles, setPairFiles] = useState<{ front?: File; back?: File }>({});
  const [pairBusy, setPairBusy] = useState(false);
  const [pairError, setPairError] = useState(false);
  const typeId = doc.document_type_id;
  const isRequired = doc.required !== false;
  const isMultiple = doc.multiple_upload === true;
  const previewEnabled = doc.preview_enabled !== false;
  const isUploading = uploadingFor === typeId;
  const [pairSelected, setPairSelected] = useState(doc.front_back_upload === true || current.some((d) => !!d.side));
  const isFrontBack = doc.front_back_optional ? pairSelected : doc.front_back_upload === true;
  const displayName = current[0]?.document_type_name || doc.name_override || doc.document_type_name || "Document";
  // Front & Back has no "not available" concept server-side (see CustomerService.
  // mark_document_not_available's own rejection of this combination) — the two-sided
  // UI never offers the action.
  const effectiveCanMarkNotAvailable = canMarkNotAvailable && !isFrontBack;

  const makeUpload = (side?: "front" | "back") => (file: File) => {
    onUpload(typeId, file, doc.supports_password ? password || undefined : undefined, side);
    if (!isFrontBack || side === "back") setPassword("");
  };

  const passwordField = doc.supports_password && (
    <div className="mb-2">
      <label className="mb-1 block text-xs font-medium text-text/60" htmlFor={`doc-password-${typeId}`}>
        {`${doc.document_type_name} Password (if applicable)`}
      </label>
      <input
        id={`doc-password-${typeId}`}
        type="password"
        autoComplete="off"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        placeholder="Enter password only if this document is protected"
        className="w-full rounded-lg border border-border px-3 py-2 text-sm focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary/30"
      />
      <p className="mt-1 text-2xs text-text/40">
        Leave blank if this document is not password protected.
      </p>
    </div>
  );

  return (
    <li className="text-sm rounded-lg border border-border p-3">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <span className="font-medium text-text">
          {displayName}
          {isRequired ? <span className="text-danger"> *</span> : !doc.requirement_group && <span className="font-normal text-text/40"> (Optional)</span>}
          {doc.note && <span className="font-normal text-text/40"> — {doc.note}</span>}
        </span>
      </div>

      {doc.front_back_optional && (
        <label className="my-2 flex items-center gap-2 text-xs">
          <input type="checkbox" checked={isFrontBack} disabled={disabled || isUploading} onChange={(e) => setPairSelected(e.target.checked)} />
          Document has Front &amp; Back
        </label>
      )}
      {isFrontBack && <p className="my-2 text-xs text-textSecondary">Both Front Side and Back Side are required.</p>}
      {passwordField}

      {isFrontBack ? (
        <>
          <DocumentSlot
            typeId={typeId}
            side="front"
            sideLabel="Front Side"
            current={current.filter((d) => d.side === "front")}
            onUpload={doc.front_back_optional ? (file) => setPairFiles((files) => ({ ...files, front: file })) : makeUpload("front")}
            isUploading={isUploading}
            disabled={disabled}
            canMarkNotAvailable={false}
            isRequired={isRequired}
            isMultiple={false}
            allowedTypes={doc.allowed_types}
            maxSizeMb={doc.max_size_mb}
            previewEnabled={previewEnabled}
            extraActions={extraActions}
          />
          <DocumentSlot
            typeId={typeId}
            side="back"
            sideLabel="Back Side"
            current={current.filter((d) => d.side === "back")}
            onUpload={doc.front_back_optional ? (file) => setPairFiles((files) => ({ ...files, back: file })) : makeUpload("back")}
            isUploading={isUploading}
            disabled={disabled}
            canMarkNotAvailable={false}
            isRequired={isRequired}
            isMultiple={false}
            allowedTypes={doc.allowed_types}
            maxSizeMb={doc.max_size_mb}
            previewEnabled={previewEnabled}
            extraActions={extraActions}
          />
          {doc.front_back_optional && (
            <div className="mt-3 space-y-2">
              <p className="text-xs text-textSecondary">Front: {pairFiles.front?.name ?? "Choose a file"} · Back: {pairFiles.back?.name ?? "Choose a file"}</p>
              {pairError && <p role="alert" className="text-xs text-danger">Upload failed. Please retry both sides.</p>}
              <Button size="sm" disabled={disabled || isUploading || pairBusy || !pairFiles.front || !pairFiles.back} onClick={async () => {
                if (!pairFiles.front || !pairFiles.back) return;
                setPairBusy(true);
                setPairError(false);
                try {
                  if (await onUpload(typeId, pairFiles.front, password || undefined, "front") === false) { setPairError(true); return; }
                  if (await onUpload(typeId, pairFiles.back, password || undefined, "back") === false) { setPairError(true); return; }
                  setPairFiles({});
                  setPassword("");
                } catch {
                  setPairError(true);
                } finally {
                  setPairBusy(false);
                }
              }}>Upload Front &amp; Back</Button>
            </div>
          )}
        </>
      ) : (
        <DocumentSlot
          typeId={typeId}
          current={current}
          onUpload={makeUpload(undefined)}
          onMarkNotAvailable={onMarkNotAvailable}
          isUploading={isUploading}
          disabled={disabled}
          canMarkNotAvailable={effectiveCanMarkNotAvailable}
          isRequired={isRequired}
          isMultiple={isMultiple}
          allowedTypes={doc.allowed_types}
          maxSizeMb={doc.max_size_mb}
          previewEnabled={previewEnabled}
          extraActions={extraActions}
        />
      )}
    </li>
  );
}

// Phase 5 (status badges added in the Customer Portal redesign) — extracted from
// ApplicationPage (Phase 3.1) so the Application form's own Documents step, the Customer
// Portal's dedicated Document Center, and (Document Management redesign) the
// Employee/Owner Staff Application view all render the exact same grouped checklist, off
// the exact same Product Schema data and the exact same document records — one
// component, not several copies of the same business logic per role.
export function DocumentChecklist({
  requiredDocuments,
  uploadedDocuments,
  onUpload,
  onMarkNotAvailable,
  uploadingFor,
  disabled = false,
  canMarkNotAvailable = false,
  extraActions,
}: {
  requiredDocuments: RequiredDocument[];
  uploadedDocuments: ApplicationDocument[];
  onUpload: UploadDocument;
  onMarkNotAvailable?: (documentTypeId: string) => void;
  uploadingFor: string | null;
  disabled?: boolean;
  // Section 6 ("I don't have this document") is Customer-only — staff never waive a
  // document on someone else's behalf (the backend endpoint is Customer-only too); this
  // just keeps the Staff view from offering an action the backend would reject anyway.
  canMarkNotAvailable?: boolean;
  // Staff-only extras (Verify/Reject) rendered next to a specific uploaded document,
  // without forking this component for the Staff Application page.
  extraActions?: (doc: ApplicationDocument) => ReactNode;
}) {
  // Governance round — a `hidden` required-document entry (Owner-set, see
  // SchemaEditorPage) is never shown, same as a hidden field never renders.
  const visibleDocuments = requiredDocuments.filter((d) => !d.hidden).map((d) =>
    d.requirement_group === "bank" ? { ...d, section: "Bank Statement or Cancelled Cheque * — Upload any ONE" } : d,
  );

  return (
    <>
      {groupBySection(visibleDocuments).map(([sectionName, docs], groupIndex) => (
        <div key={sectionName ?? "_default"} className={groupIndex > 0 ? "mt-4 pt-4 border-t border-border" : ""}>
          {sectionName && <h3 className="text-xs font-semibold text-text/50 uppercase tracking-wide mb-2">{sectionName}</h3>}
          <ul className="space-y-2.5">
            {docs.map((doc) => (
              <DocumentRow
                key={doc.document_type_id}
                doc={doc}
                current={uploadedDocuments.filter((d) => d.document_type_id === doc.document_type_id && d.is_current)}
                onUpload={onUpload}
                onMarkNotAvailable={onMarkNotAvailable}
                uploadingFor={uploadingFor}
                disabled={disabled}
                canMarkNotAvailable={canMarkNotAvailable}
                extraActions={extraActions}
              />
            ))}
          </ul>
        </div>
      ))}
    </>
  );
}

/** "3 / 5 required documents completed" + the list of what's still missing — spec §7/§8.
 * Derived purely from schema + current documents already in scope at every call site, no
 * extra API call. A Front & Back requirement (RequiredDocument.front_back_upload) only
 * counts as completed once BOTH sides have a current upload. */
export function documentCompletionSummary(requiredDocuments: RequiredDocument[], uploadedDocuments: ApplicationDocument[]) {
  const required = requiredDocuments.filter((d) => !d.hidden && d.required !== false);
  const current = uploadedDocuments.filter((d) => d.is_current);
  const uploaded = current.filter((d) => d.document_status === "uploaded");
  // "I don't have this document" production fix — a required document declared
  // not-available is "accounted for" here exactly like the backend's own
  // `submit_application` gate, so this client-side pre-check never blocks a submission
  // the backend would actually accept. Front & Back documents can never be
  // not_available (the backend refuses that combination), so they're still satisfied
  // only by a real upload of both sides.
  const isSatisfied = (d: RequiredDocument) => {
    if ((d.front_back_upload && !d.front_back_optional) || current.some((u) => u.document_type_id === d.document_type_id && !!u.side)) {
      const docs = uploaded.filter((u) => u.document_type_id === d.document_type_id);
      return docs.some((u) => u.side === "front") && docs.some((u) => u.side === "back");
    }
    return current.some((u) => u.document_type_id === d.document_type_id);
  };
  const missing = required.filter((d) => !isSatisfied(d));
  const bank = requiredDocuments.filter((d) => !d.hidden && d.requirement_group === "bank");
  if (bank.length && !bank.some((d) => isSatisfied(d) && uploaded.some((u) => u.document_type_id === d.document_type_id))) missing.push(bank[0]);
  const total = required.length + (bank.length ? 1 : 0);
  return { total, completed: total - missing.length, missing };
}
