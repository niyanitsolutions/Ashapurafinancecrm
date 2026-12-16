import { useEffect, useRef } from "react";

// Match the existing Customer dashboard's focus/30-second refresh convention.
export function usePortalRefresh(refresh:()=>void, enabled=true) {
  const latest=useRef(refresh);
  useEffect(()=>{latest.current=refresh;},[refresh]);
  useEffect(()=>{
    if(!enabled)return;
    const run=()=>{if(document.visibilityState!=="hidden")latest.current();};
    window.addEventListener("focus",run);
    const timer=window.setInterval(run,30000);
    return()=>{window.removeEventListener("focus",run);window.clearInterval(timer);};
  },[enabled]);
}
