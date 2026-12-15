import {useEffect,useState} from "react";
import {Link,useNavigate,useParams} from "react-router-dom";
import {useAuth} from "@/features/auth/useAuth";
import {ErrorBanner} from "@/components/forms/ErrorBanner";
import {claimPartnerLink,resolvePartnerLink} from "../portalApi";
import {consentContext,setReferralConsent,clearReferralConsent,referralError} from "../referralContext";
const claims=new Map<string,ReturnType<typeof claimPartnerLink>>();
export function PartnerLinkPage(){
 const {token=""}=useParams();const {role,userId,isBootstrapping}=useAuth();const navigate=useNavigate();const [error,setError]=useState<string|null>(null);
 const [product,setProduct]=useState<string|null>(null);const [consent,setConsent]=useState(false);const [revision,setRevision]=useState(0);
 useEffect(()=>{if(isBootstrapping)return;let current=true;setError(null);setProduct(null);setConsent(false);
 async function open(){try{const resolved=await resolvePartnerLink(token);if(!current)return;const context=consentContext(token);const target=`/partner-apply/${encodeURIComponent(token)}`;
 if(role!=="customer"){navigate(`/login?return=${encodeURIComponent(target)}`,{replace:true});return;}
 if(!context){setProduct(resolved.product_name);return;}
 const key=`${userId}:${token}:${context.key}`;let pending=claims.get(key);if(!pending){pending=claimPartnerLink(token,context.key,true);claims.set(key,pending);pending.finally(()=>{setTimeout(()=>claims.delete(key),5000);}).catch(()=>{});}
 const result=await pending;if(current){clearReferralConsent(token);navigate(`/portal/applications/${result.application_id}`,{replace:true});}
 }catch(e){if(current)setError(referralError(e));}}
 void open();return()=>{current=false;};},[token,role,userId,isBootstrapping,navigate,revision]);
 return <div className="mx-auto max-w-xl p-6"><ErrorBanner message={error}/>{error?<div className="flex flex-wrap gap-4"><button type="button" className="text-primary underline" onClick={()=>window.location.reload()}>Retry referral</button><Link className="text-primary underline" to="/login">Open normal Customer Login</Link></div>:product?<section className="rounded-xl border border-border bg-card p-5">
 <h1 className="mb-3 text-xl font-semibold">Authorize referral application</h1><p className="mb-4">Selected product: {product}</p>
 <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={consent} onChange={event=>setConsent(event.target.checked)}/>I authorize AFS and the referring Partner to process and review the information and documents I provide for this application.</label>
 <button type="button" disabled={!consent} className="mt-4 rounded-lg bg-primary px-4 py-2 text-white disabled:opacity-50" onClick={()=>{setReferralConsent(token,true);setProduct(null);setRevision(value=>value+1);}}>Continue Application</button>
 <Link to="/portal/applications" className="ml-4 text-primary underline">Cancel</Link></section>:<p role="status">Opening Customer Login or your selected application...</p>}</div>;
}
