import { rememberRegistrationQR } from "./registrationContext";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Modal } from "@/components/overlays/Modal";
import { apiBlob, apiRequest } from "@/shared/api/client";
import { useAuth } from "@/features/auth/useAuth";
import { usePermissions } from "@/features/access_control/usePermissions";

export interface QR { purpose: string; public_id: string; url: string; active: boolean }
import { button, primary, message, download } from "./ui";

export function CommonQR({ purpose }: { purpose: "registration" | "reviews" }) {
  const { role } = useAuth();
  const [qr, setQR] = useState<QR | null>(null);
  const [image, setImage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true; let objectURL = "";
    apiRequest<QR>(`/common-qr/${purpose}`, { method: "POST" }).then(async row => {
      if (active) setQR(row);
      objectURL = URL.createObjectURL(await apiBlob(`/common-qr/${purpose}/artwork?format=png`));
      if (active) setImage(objectURL); else URL.revokeObjectURL(objectURL);
    }).catch(e => { if (active) setError(message(e)); });
    return () => { active = false; if (objectURL) URL.revokeObjectURL(objectURL); };
  }, [purpose]);
  async function action(fn: () => Promise<unknown>) {
    setError(""); setBusy(true); try { await fn(); } catch (e) { setError(message(e)); } finally { setBusy(false); }
  }
  return <div className="space-y-4">
    {error && <p role="alert" className="text-red-700">{error}</p>}
    {!qr && !error && <p role="status">Loading permanent QR…</p>}
    {qr && <>
      <p className="text-sm">One permanent common QR. Downloads keep the same identity and destination.</p>
      {image && <img src={image} alt={`Permanent ${purpose} QR artwork`} className="w-full border border-border bg-white" />}
      <p className="break-all text-xs">ID: {qr.public_id}<br />{qr.url}</p>
      <p className="font-semibold">{qr.active ? "Active" : "Disabled – new scans are unavailable"}</p>
      <div className="flex flex-wrap gap-2">
        {(["png", "svg", "pdf"] as const).map(format => <button key={format} className={button} disabled={busy} onClick={() => action(() => download(`/common-qr/${purpose}/artwork?format=${format}`, `afs-${purpose}-110x40mm.${format}`))}>Download {format.toUpperCase()}</button>)}
        <button className={button} disabled={busy} onClick={() => action(() => download(`/common-qr/${purpose}/artwork?format=pdf`, "qr.pdf", true))}>Print PDF</button>
        {role === "owner" && <button className={button} disabled={busy} onClick={() => action(async () => setQR(await apiRequest<QR>(`/common-qr/${purpose}`, { method: "PATCH", body: JSON.stringify({ active: !qr.active }) })))}>{qr.active ? "Disable" : "Reactivate"}</button>}
      </div>
      <p className="text-xs text-textSecondary">Print at Actual Size / 100%. Artwork: 11 cm × 4 cm. Turn off Fit to page and verify the printed QR scans before distribution.</p>
    </>}
  </div>;
}

export function RegistrationQRButton() {
  const { can } = usePermissions(); const [open, setOpen] = useState(false);
  if (!can("leads:leads", "view")) return null;
  return <><button className={primary} onClick={() => setOpen(true)}>QR Generate</button><Modal open={open} onClose={() => setOpen(false)} title="Common customer registration QR" size="lg">{open && <CommonQR purpose="registration" />}</Modal></>;
}

export function RegistrationQRLanding() {
  const { identity } = useParams(); const navigate = useNavigate();
  const { role, isBootstrapping } = useAuth(); const [error, setError] = useState("");
  useEffect(() => {
    if (isBootstrapping) return;
    let current = true;
    apiRequest<{ entry_token: string }>(`/public/registration-qr/${identity}`, { method: "POST" }).then(result => {
      if (!current) return;
      rememberRegistrationQR(result.entry_token);
      navigate(role === "customer" ? "/portal/applications/new" : "/login?return=%2Fportal%2Fapplications%2Fnew", { replace: true });
    }).catch(e => { if (current) setError(message(e)); });
    return () => { current = false; };
  }, [identity, navigate, role, isBootstrapping]);
  return <main className="mx-auto max-w-md p-6"><h1 className="text-xl font-bold">Ashapura Financial Services</h1>{error ? <p role="alert">{error}</p> : <p role="status">Opening customer registration…</p>}</main>;
}
