import { useEffect, useState } from "react";
import { Modal } from "@/components/overlays/Modal";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { apiBlob } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";

export function PrivateKycPreview({ id, owner = false, onClose }: { id: string; owner?: boolean; onClose: () => void }) {
  const [file, setFile] = useState<{ url: string; type: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let active = true; let url: string | null = null;
    apiBlob(`/referral-partners/${owner ? "kyc" : "me/kyc"}/documents/${id}/content`).then(blob => {
      if (!active) return; url = URL.createObjectURL(blob); setFile({ url, type: blob.type });
    }).catch(err => { if (active) setError(getErrorMessage(err)); });
    return () => { active = false; if (url) URL.revokeObjectURL(url); };
  }, [id, owner]);
  return <Modal open title="Private KYC Document Preview" onClose={onClose}><ErrorBanner message={error} />
    {!file && !error && <p>Loading authorized document...</p>}{file && <>{file.type.startsWith("image/") ? <img src={file.url} alt="Private KYC evidence" className="max-h-[65vh] w-full object-contain" /> : <iframe src={file.url} sandbox="" title="Private KYC PDF" className="h-[65vh] w-full border border-border" />}<a href={file.url} download={file.type === "application/pdf" ? "partner-document.pdf" : "partner-document.png"} className="mt-4 block text-primary underline">Download authorized copy</a></>}
  </Modal>;
}
