import "@/features/customer/portal.css";
import { useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { ApplicationPage, type ApplicationWorkflow } from "@/features/customer/pages/ApplicationPage";
import type { ApplicationDetail, ApplicationDocument } from "@/features/customer/api";
import { Button } from "@/components/buttons/Button";
import { ConfirmDialog } from "@/components/overlays/ConfirmDialog";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { apiRequest } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";
import { editReferral, getReferral, referralAction, uploadReferralDocument, type ReferralDetail } from "../portalApi";
import { usePartnerAccess } from "../partnerAccess";

export function PartnerApplicationPage(){
 const {id}=useParams();const {access}=usePartnerAccess();const [review,setReview]=useState<ReferralDetail|null>(null);const [confirm,setConfirm]=useState(false);const [error,setError]=useState<string|null>(null);const [busy,setBusy]=useState(false);
 const workflow=useMemo<ApplicationWorkflow>(()=>{
  let current:ReferralDetail;
  const map=(row:ReferralDetail):ApplicationDetail=>({id:row.id,application_code:row.application_code,customer_id:row.customer_id,customer_name:null,lead_id:null,product_category:"loan",product_id:row.product_id,product_name:row.form.product_name,assigned_to:null,assigned_to_name:null,status:row.status==="submitted" ? "submitted":"draft",created_at:row.created_at,submitted_at:row.submitted_at ?? null,progress_percent:0,case_id:null,case_type:null,case_code:null,case_status:null,case_status_label:row.partner_attribution.state.replaceAll("_"," "),form_definition_id:row.form.id,form_data:row.form_data,version:row.version,updated_at:row.updated_at});
  return {
   returnTo:id ? "/referral-portal/referrals" : "/referral-portal",
   get submitLabel(){return current?.partner_attribution.origin==="manual" ? "Submit to AFS" : "Submit for Partner Review";},
   get confirmationMessage(){return current?.partner_attribution.origin==="manual" ? "Confirm the information and documents are ready to submit to AFS." : "Save this draft for Partner review. Submission to AFS requires the existing separate confirmation.";},
   profileSupported:false, allowSubmittedUploads:access?.allowed===true, readOnly:app=>app.case_status_label!=="draft" || !access?.allowed, statusLabel:app=>app.case_status_label==="draft" ? "Draft" : app.case_status_label==="partner review" ? "Draft (Partner review)" : "Submitted",
   getApplication:async applicationId=>{current=await getReferral(applicationId);setReview(current);return map(current);},
   getFormDefinition:async()=>current.form,
   listDocuments:async applicationId=>(await getReferral(applicationId)).documents,
   updateApplication:async(_applicationId,payload)=>{const saved=await editReferral({...current,form_data:payload.form_data??current.form_data});current={...current,...saved};return map(current);},
   uploadDocument:async(applicationId,type,file,password,side,onProgress)=>{onProgress?.(0);const document=await uploadReferralDocument(applicationId,type,side??null,file,password,current.version);current={...current,version:document.application_version};setReview(current);onProgress?.(100);return document;},
   markDocumentNotAvailable:async(applicationId,type)=>{const result=await apiRequest<ApplicationDocument & {application_version:number}>(`/referral-partners/me/referrals/${applicationId}/document-not-available/${type}`,{method:"POST",body:JSON.stringify({version:current.version})});current={...current,version:result.application_version};setReview(current);return result;},
   submitApplication:async()=>{const reviewed=await referralAction(current,current.partner_attribution.origin==="manual" ? "submit_to_afs" : "review");current={...current,...reviewed};setReview(current);return map(current);},
   getHistory:(applicationId,type)=>apiRequest<ApplicationDocument[]>(`/referral-partners/me/referrals/${applicationId}/document-history/${type}`),
  };
 },[id,access?.allowed]);
 return <div className="customer-portal"><ErrorBanner message={error}/>{review?.partner_attribution.state==="partner_review" && access?.allowed && <Button disabled={busy} onClick={()=>setConfirm(true)}>Submit to AFS</Button>}<ApplicationPage key={`${id}:${access?.allowed}`} workflow={workflow}/><ConfirmDialog open={confirm} title="Submit reviewed referral to AFS" message="Confirm the information and documents have been reviewed. This uses the existing AFS submission workflow." confirmLabel="Submit to AFS" confirmDisabled={busy} onClose={()=>{if(!busy)setConfirm(false);}} onConfirm={async()=>{if(!review||busy)return;setBusy(true);setError(null);try{await referralAction(review,"submit_to_afs");window.location.reload();}catch(e){setError(getErrorMessage(e));}finally{setBusy(false);}}}/></div>;
}
