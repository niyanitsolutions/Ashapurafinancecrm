import { afterEach, expect, it, vi } from "vitest";
import { apiRequestRaw } from "./client";

afterEach(()=>vi.unstubAllGlobals());
it("announces only confirmed relevant mutations, preserving API envelopes",async()=>{
  const changed=vi.fn();window.addEventListener("afs-records-changed",changed);
  const body={success:true,data:{id:"saved"},error:null,meta:null};
  const fetch=vi.fn().mockImplementation(()=>Promise.resolve(new Response(JSON.stringify(body),{status:200})));
  vi.stubGlobal("fetch",fetch);
  try {
    expect(await apiRequestRaw("/daily-operations/follow-ups/id",{method:"PATCH",body:"{}"})).toEqual(body);
    expect(changed).toHaveBeenCalledTimes(1);
    await apiRequestRaw("/daily-operations/follow-ups");
    await apiRequestRaw("/auth/login",{method:"POST",body:"{}"});
    await apiRequestRaw("/daily-operations/issues/import/preview",{method:"POST",body:"{}"});
    expect(changed).toHaveBeenCalledTimes(1);
    fetch.mockResolvedValueOnce(new Response(JSON.stringify({success:false,data:null,error:{code:"conflict",message:"Changed elsewhere"},meta:null}),{status:409}));
    await expect(apiRequestRaw("/leads/id",{method:"PATCH",body:"{}"})).rejects.toMatchObject({code:"conflict"});
    expect(changed).toHaveBeenCalledTimes(1);
  } finally {window.removeEventListener("afs-records-changed",changed);}
});
