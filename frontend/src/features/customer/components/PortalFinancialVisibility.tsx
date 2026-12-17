import { useEffect, useRef, useState, type ReactNode } from "react";
import { apiRequest } from "@/shared/api/client";

import { FinancialPolicy, type Policy } from "../financialPolicyContext";

export function PortalFinancialVisibility({children}:{children:ReactNode}) {
  const [policy,setPolicy]=useState<Policy>({show_approved_amount:false,show_disbursed_amount:false});
  const previous=useRef<string|null>(null);
  useEffect(()=>{
    let active=true;let running=false;
    const refresh=async()=>{
      if(document.visibilityState==="hidden"||running)return;
      running=true;
      try {
        const result=await apiRequest<Policy>("/portal-financial-visibility",{cache:"no-store",signal:AbortSignal.timeout(2500)});
        const next={show_approved_amount:result?.show_approved_amount===true,show_disbursed_amount:result?.show_disbursed_amount===true};
        if(!active)return;
        const signature=JSON.stringify(next);
        if(signature!==previous.current){previous.current=signature;setPolicy(next);window.dispatchEvent(new Event("afs-financial-visibility-changed"));}
      } catch {if(active){previous.current=null;setPolicy({show_approved_amount:false,show_disbursed_amount:false});}}
      finally {running=false;}
    };
    const focus=()=>{setPolicy({show_approved_amount:false,show_disbursed_amount:false});previous.current=null;void refresh();};
    const visibility=()=>{if(document.visibilityState==="hidden"){setPolicy({show_approved_amount:false,show_disbursed_amount:false});previous.current=null;}else focus();};
    void refresh();const timer=window.setInterval(()=>void refresh(),1000);
    window.addEventListener("focus",focus);document.addEventListener("visibilitychange",visibility);
    return()=>{active=false;clearInterval(timer);window.removeEventListener("focus",focus);document.removeEventListener("visibilitychange",visibility);};
  },[]);
  return <FinancialPolicy.Provider value={policy}>{children}</FinancialPolicy.Provider>;
}
