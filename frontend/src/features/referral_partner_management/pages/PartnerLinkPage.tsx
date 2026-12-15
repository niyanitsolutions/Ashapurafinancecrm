import {useEffect,useState} from "react";
import {Link,useNavigate,useParams} from "react-router-dom";
import {useAuth} from "@/features/auth/useAuth";
import {ErrorBanner} from "@/components/forms/ErrorBanner";
import {claimPartnerLink,resolvePartnerLink} from "../portalApi";
import {consentContext,clearReferralConsent,referralError} from "../referralContext";
const claims=new Map<string,ReturnType<typeof claimPartnerLink>>();
export function PartnerLinkPage(){
 const {token=""}=useParams();const {role,userId,isBootstrapping}=useAuth();const navigate=useNavigate();const [error,setError]=useState<string|null>(null);
 useEffect(()=>{if(isBootstrapping)return;let current=true;setError(null);
 async function open(){try{await resolvePartnerLink(token);if(!current)return;const context=consentContext(token);const target=`/partner-apply/${encodeURIComponent(token)}`;
 if(role!=="customer" || !context){navigate(`/login?return=${encodeURIComponent(target)}`,{replace:true});return;}
 const key=`${userId}:${token}:${context.key}`;let pending=claims.get(key);if(!pending){pending=claimPartnerLink(token,context.key,true);claims.set(key,pending);pending.finally(()=>{setTimeout(()=>claims.delete(key),5000);}).catch(()=>{});}
 const result=await pending;if(current){clearReferralConsent(token);navigate(`/portal/applications/${result.application_id}`,{replace:true});}
 }catch(e){if(current)setError(referralError(e));}}
 void open();return()=>{current=false;};},[token,role,userId,isBootstrapping,navigate]);
 return <div className="mx-auto max-w-xl p-6"><ErrorBanner message={error}/>{error?<div className="flex flex-wrap gap-4"><button type="button" className="text-primary underline" onClick={()=>window.location.reload()}>Retry referral</button><Link className="text-primary underline" to="/login">Open normal Customer Login</Link></div>:<p role="status">Opening Customer Login or your selected application...</p>}</div>;
}
