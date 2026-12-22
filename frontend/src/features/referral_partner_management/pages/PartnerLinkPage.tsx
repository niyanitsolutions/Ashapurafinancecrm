import { groupBySection } from "@/components/forms/ProductSchemaForm";
import {useEffect,useMemo,useState} from "react";
import {Link,useNavigate,useParams} from "react-router-dom";
import {useAuth} from "@/features/auth/useAuth";
import {ErrorBanner} from "@/components/forms/ErrorBanner";
import {ApplicationPage,type ApplicationWorkflow} from "@/features/customer/pages/ApplicationPage";
import {getApplication,getFormDefinition,getApplicationFormDefinition,updateApplication,type ApplicationDetail} from "@/features/customer/api";
import {pendingApplicationIntent} from "@/features/customer/applicationIntent";
import {claimPartnerLink,resolvePartnerLink} from "../portalApi";
import {referralError} from "../referralContext";
import "@/features/customer/portal.css";
export function PartnerLinkPage(){
 const {token=""}=useParams();const {role,userId,isBootstrapping}=useAuth();const navigate=useNavigate();
 const [error,setError]=useState<string|null>(null);const [link,setLink]=useState<Awaited<ReturnType<typeof resolvePartnerLink>>|null>(null);
 useEffect(()=>{if(isBootstrapping)return;let current=true;setError(null);setLink(null);
 resolvePartnerLink(token).then(resolved=>{if(!current)return;if(role!=="customer"){navigate(`/login?return=${encodeURIComponent(`/partner-apply/${token}`)}`,{replace:true});return;}setLink(resolved);}).catch(e=>{if(current)setError(referralError(e));});
 return()=>{current=false;};},[token,role,isBootstrapping,navigate]);
 const workflow=useMemo<ApplicationWorkflow|null>(()=>{
 if(!link?.product_id)return null;
 const preview:ApplicationDetail={id:`referral-preview-${token}`,application_code:"New Application",customer_id:null,customer_name:null,lead_id:null,product_category:"loan",product_id:link.product_id,product_name:link.product_name,assigned_to:null,assigned_to_name:null,status:"draft",created_at:new Date().toISOString(),submitted_at:null,progress_percent:0,case_id:null,case_type:null,case_code:null,case_status:null,case_status_label:null,form_definition_id:"",form_data:{},updated_at:new Date().toISOString(),submission_source:"customer_portal"};
 const unavailable=async()=>{throw new Error("Authorize the referral in the application form before saving documents or submitting.");};
 return {applicationId:preview.id,returnTo:"/portal/applications",getApplication:async()=>preview,getFormDefinition,listDocuments:async()=>[],updateApplication:unavailable,submitApplication:unavailable,uploadDocument:unavailable,markDocumentNotAvailable:unavailable,getHistory:async()=>[],draftPreview:{partnerName:link.partner_name??"Referring Partner",start:async(payload,consent)=>{
   const intent=await pendingApplicationIntent(`link:${userId}:${token}`);
   const result=await claimPartnerLink(token,intent.requestKey,consent);
   const existing=await getApplication(result.application_id);
   if(existing.status==="draft")await updateApplication(existing.id,{form_data:{...existing.form_data,...payload.form_data},pending_profile:{...existing.pending_profile,...payload.pending_profile}});
   if(existing.status==="draft"){const schema=await getApplicationFormDefinition(existing.id);sessionStorage.setItem(`afs_app_step_${existing.id}`,String(groupBySection(schema.fields).length));}
   navigate(`/portal/applications/${result.application_id}`,{replace:true});intent.complete();
 }}};
 },[link,token,userId,navigate]);
 return <div className="customer-portal mx-auto max-w-5xl p-6"><ErrorBanner message={error}/>{error?<div className="flex flex-wrap gap-4"><button type="button" className="text-primary underline" onClick={()=>window.location.reload()}>Retry referral</button><Link className="text-primary underline" to="/login">Open normal Customer Login</Link></div>:workflow?<ApplicationPage key={token} workflow={workflow}/>:<p role="status">Opening Customer Login or your selected application...</p>}</div>;
}
