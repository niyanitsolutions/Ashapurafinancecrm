import {ApiError} from "@/shared/api/client";
import {getErrorMessage} from "@/shared/api/errors";
const prefix="afs_referral_consent:";
export function referralToken(path:string|null){return path?.match(/^\/partner-apply\/([A-Za-z0-9_-]{1,100})$/)?.[1] ?? null;}
export function consentContext(token:string){
 try {const row=JSON.parse(sessionStorage.getItem(prefix+token)??"null");return row && row.expires>Date.now() && typeof row.key==="string" ? row as {key:string;expires:number}:null;}catch{return null;}
}
export function setReferralConsent(token:string,accepted:boolean){if(accepted)sessionStorage.setItem(prefix+token,JSON.stringify({key:crypto.randomUUID(),expires:Date.now()+30*60*1000}));else sessionStorage.removeItem(prefix+token);}
export function clearReferralConsent(token:string){sessionStorage.removeItem(prefix+token);}

export function referralError(error:unknown){return error instanceof ApiError && error.code==="not_found" ? "Referral link is unavailable or expired." : getErrorMessage(error);}
