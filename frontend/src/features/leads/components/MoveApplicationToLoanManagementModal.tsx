import { OpenLinkedFollowUp } from "@/features/daily_operations/OpenLinkedFollowUp";
import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { StatusBadge } from "@/components/badges/Badge";
import { Modal } from "@/components/overlays/Modal";
import {
  getLeadLessApplicationSummary,
  type ApplicationDocumentSummary,
  type LeadListItem,
} from "@/features/leads/api";
import { getErrorMessage } from "@/features/leads/errors";

// Keep the existing export for callers. Document Collection now links the submitted
// original application to Daily Update, preserving documents and application status.
export function MoveApplicationToLoanManagementModal({
  lead,
  onClose,
  onChanged,
}: {
  lead: Pick<LeadListItem, "application_id" | "lead_code">;
  onClose: () => void;
  onChanged: (notice?: string) => void;
}) {
  const location=useLocation();
  const [summary, setSummary] = useState<ApplicationDocumentSummary | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!lead.application_id) {
      setIsLoading(false);
      return;
    }
    getLeadLessApplicationSummary(lead.application_id)
      .then(setSummary)
      .catch((err) => setError(getErrorMessage(err)))
      .finally(() => setIsLoading(false));
  }, [lead.application_id]);

  return (
    <Modal open onClose={onClose} title="Move to Daily Update" description={lead.lead_code}>
      {error && <p className="mb-3 text-sm text-danger">{error}</p>}

      {isLoading ? (
        <p className="py-6 text-center text-sm text-textSecondary">Loading…</p>
      ) : !lead.application_id ? (
        <p className="text-sm text-textSecondary">No application found.</p>
      ) : (
        <div className="space-y-4">
          <div className="flex items-center gap-2">
            <span className="text-sm text-textSecondary">Status:</span>
            {summary?.application_status === "submitted" ? (
              <StatusBadge status="submitted" label="Submitted" />
            ) : (
              <StatusBadge status="pending" label="Pending" />
            )}
          </div>
          {summary?.application_status === "submitted" && (
            <p className="text-sm text-text">
              {summary.documents_verified} of {summary.documents_required} required documents verified.
              {/* "I don't have this document" — reported separately from Verified, never
                  folded into it, so this never implies an unavailable document was
                  actually verified. */}
              {summary.documents_not_available > 0 && ` ${summary.documents_not_available} marked not available.`}
            </p>
          )}
          <Link onClick={onClose} to={`/leads/document-collection?${new URLSearchParams({...Object.fromEntries(new URLSearchParams(location.pathname === "/leads/document-collection" ? location.search : "")),application:lead.application_id})}`} className="inline-block text-sm font-medium text-primary hover:underline">
            View Full Application →
          </Link>

          <div className="border-t border-border pt-4 space-y-2">
            {summary?.application_status === "submitted" ? <OpenLinkedFollowUp entity="application" recordId={lead.application_id} requireSubmitted mode="move" label="Move to Daily Update" onSaved={() => { onChanged("Application linked to Daily Update."); onClose(); }} /> : <p className="text-sm text-textSecondary">The customer must submit their application before moving to Daily Update.</p>}
            <Button variant="secondary" className="w-full" onClick={onClose}>
              Close
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
}
