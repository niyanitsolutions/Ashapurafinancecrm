import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "@/components/buttons/Button";
import { FormField } from "@/components/forms/FormField";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { ProductSchemaForm, RepeatableGroupsForm } from "@/components/forms/ProductSchemaForm";
import { applicationDobErrors, validateFormData } from "@/components/forms/fieldValidation";
import { EmployeeSelect } from "@/components/forms/EmployeeSelect";
import { useAuth } from "@/features/auth/useAuth";
import { apiRequest } from "@/shared/api/client";
import { ApplicationProfileFields } from "../applicationProfile";
import { getFormDefinition, type ApplicationDetail, type FormDefinition } from "../api";
import { ProductSelectionPage } from "./ProductSelectionPage";

export function StaffAddCustomer({onCreated}: {onCreated:(id:string,canView?:boolean)=>void}) {
  const {role,userId}=useAuth();
  const keyStorage=`afs_staff_intake_${userId}`;
  const [product,setProduct]=useState("");
  const [schema,setSchema]=useState<FormDefinition | null>(null);
  const [data,setData]=useState<Record<string,unknown>>({});
  const [profile,setProfile]=useState<Record<string,unknown>>({});
  const [mobile,setMobile]=useState("");
  const [employee,setEmployee]=useState("");
  const [assignSelf,setAssignSelf]=useState(false);
  const [error,setError]=useState<string | null>(null);
  const [errors,setErrors]=useState<Record<string,string>>({});
  const [busy,setBusy]=useState(false);
  const lock=useRef(false);
  const requestKey=useRef(sessionStorage.getItem(keyStorage) || crypto.randomUUID());
  const select=useCallback((id:string)=>{setProduct(id);setSchema(null);setData({});setErrors({});setError(null);},[]);
  useEffect(()=>{if(!product)return;let active=true;getFormDefinition("loan",product).then(value=>{if(active)setSchema(value);}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;};},[product]);
  if(!product)return <ProductSelectionPage onStaffSelect={select}/>;
  return <><ErrorBanner message={error}/>{schema ? <form onSubmit={async event=>{
    event.preventDefault();if(lock.current)return;
    const validation={...validateFormData(schema.fields,data),...applicationDobErrors(schema,data)};
    setErrors(validation);if(Object.keys(validation).length)return;
    lock.current=true;setBusy(true);setError(null);sessionStorage.setItem(keyStorage,requestKey.current);
    try {
      const app=await apiRequest<ApplicationDetail & {can_view?:boolean}>("/staff-customer-intake",{method:"POST",body:JSON.stringify({mobile,product_id:product,form_data:data,profile,employee_id:employee || null,...(assignSelf?{assign_to_self:true}:{}),request_key:requestKey.current})});
      sessionStorage.removeItem(keyStorage);if(app.can_view===false)onCreated(app.id,false);else onCreated(app.id);
    } catch(e){setError(e instanceof Error?e.message:"Unable to create application.");}
    finally{lock.current=false;setBusy(false);}
  }}><fieldset disabled={busy}>
    <FormField label="Customer mobile" type="tel" required pattern="[6-9][0-9]{9}" maxLength={10} value={mobile} onChange={e=>setMobile(e.target.value)}/>
    {role==="owner" && <EmployeeSelect activeOnly placeholder="Automatic assignment / Unassigned" label="Assign to" value={employee} onChange={setEmployee}/>}
    {role==="employee" && <label className="mb-4 flex items-center gap-2 text-sm"><input type="checkbox" checked={assignSelf} onChange={e=>setAssignSelf(e.target.checked)}/>Assign to me</label>}
    <p className="mb-3 text-sm text-textSecondary">Without an explicit assignee, the saved automatic assignment settings apply. If assignment is disabled or no employee is eligible, the application stays unassigned for review.</p>
    <ProductSchemaForm fields={schema.fields} values={data} errors={errors} onChange={(key,value)=>setData(old=>({...old,[key]:value}))}/>
    <RepeatableGroupsForm groups={schema.repeatable_groups || []} values={data} errors={errors} onChange={(key,value)=>setData(old=>({...old,[key]:value}))}/>
    {!schema.fields.some(field => !field.hidden && ["date_of_birth", "dob"].includes(field.key)) && <FormField label="Customer Date of Birth" type="date" required value={String(profile.date_of_birth || "")} onChange={e=>setProfile(old=>({...old,date_of_birth:e.target.value}))}/>}
    <ApplicationProfileFields staff schema={schema} data={data} values={profile} onChange={(key,value)=>setProfile(old=>({...old,[key]:value}))}/>
    <p className="mb-3 text-sm text-textSecondary">Save a Draft, then review and upload documents in the existing application details. Submission is a separate action.</p>
    <Button type="submit" loading={busy}>Save Draft</Button>
  </fieldset></form> : <p>Loading application form…</p>}</>;
}
