import { useEffect, useState } from "react";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { apiRequest } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";
import { validUpi } from "../upi";

export interface Beneficiary {version:number; account_holder:string|null;bank_name:string|null;masked_account_number:string|null;ifsc:string|null;upi_id:string|null;upi_verified:boolean;upi_qr:string|null;bank_qr:string|null;bank_qr_unavailable_reason:string;upi_qr_unavailable_reason:string}
export function PaymentBeneficiary({data,method}:{data:Beneficiary;method:string}) {
  return <section className="my-4 rounded border border-border p-3 text-sm" aria-label="Partner payment beneficiary"><h3 className="font-semibold">{method==="upi"?"UPI":"Bank Transfer"}</h3><p>{data.account_holder??"Account holder unavailable"}</p>{method==="upi"?<><p className="break-all">{data.upi_id??"UPI ID missing — action required"}</p>{data.upi_qr?<img className="mx-auto h-48 w-48 max-w-full" src={data.upi_qr} alt="UPI payment QR"/>:<p className="mt-2 text-text/60">{data.upi_qr_unavailable_reason}</p>}<p className="mt-2">Format validation does not verify UPI ownership. A payment aid is not proof of payment.</p></>:<><p>{data.bank_name??"Bank unavailable"}</p><p>Account: {data.masked_account_number??"Unavailable"}</p><p>IFSC: {data.ifsc??"Unavailable"}</p>{data.bank_qr?<img className="mx-auto h-48 w-48 max-w-full" src={data.bank_qr} alt="Bank transfer QR"/>:<p className="mt-2 text-text/60">{data.bank_qr_unavailable_reason}</p>}</>}</section>;
}
export function PartnerPaymentDetails({approved,revision}:{approved:boolean;revision?:number}) {
  const [data,setData]=useState<Beneficiary|null>(null);const [upi,setUpi]=useState("");const [error,setError]=useState<string|null>(null);const [busy,setBusy]=useState(false);const [saved,setSaved]=useState(false);
  useEffect(()=>{let active=true;apiRequest<Beneficiary>("/referral-partners/me/payment-details",{cache:"no-store"}).then(value=>{if(active){setData(value);setUpi(value.upi_id??"");}}).catch(err=>{if(active)setError(getErrorMessage(err));});return()=>{active=false;};},[revision]);
  return <section className="my-5" aria-label="Saved payment details"><h2 className="font-semibold">Saved payment details</h2><ErrorBanner message={error}/>{data&&<><PaymentBeneficiary data={data} method="bank_transfer"/><PaymentBeneficiary data={data} method="upi"/>{approved&&<div><FormField label="UPI ID" value={upi} onChange={event=>{setUpi(event.target.value);setSaved(false);}} maxLength={255}/><Button type="button" loading={busy} disabled={!validUpi(upi)} onClick={async()=>{setBusy(true);setError(null);try{setData(await apiRequest<Beneficiary>("/referral-partners/me/kyc/upi",{method:"PUT",body:JSON.stringify({version:data.version,upi_id:upi.trim().toLowerCase()})}));setSaved(true);}catch(err){setError(getErrorMessage(err));}finally{setBusy(false);}}}>Save UPI ID</Button><p className="mt-2 text-sm">This updates only your UPI ID. Existing approved bank details and KYC status remain unchanged.</p>{saved&&<p role="status">UPI ID saved. Ownership has not been verified.</p>}</div>}</>}</section>;
}
