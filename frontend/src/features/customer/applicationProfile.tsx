import { FormField } from "@/components/forms/FormField";
import { isFieldVisible } from "@/components/forms/fieldValidation";
import type { FormDefinition } from "./api";

const profileFields = [
  ["full_name", "Full Name", "text", ["full_name", "full_name_as_per_pan_card", "applicant_name_as_per_pan_card"]],
  ["email", "Email", "email", ["email", "email_address", "personal_email_id", "email_id", "personal_official_email_id"]],
  ["date_of_birth", "Date of Birth", "date", ["date_of_birth", "dob"]],
  ["pan_number", "PAN Number", "text", ["pan_number", "pan", "pan_card_number"]],
  ["aadhaar_number", "Aadhaar Number", "text", ["aadhaar_number", "aadhaar", "aadhaar_card_number"]],
  ["line1", "Address Line 1", "text", ["address_line_1", "address_line1", "current_residential_address_with_pin_code"]],
  ["line2", "Address Line 2", "text", ["address_line_2", "address_line2"]],
  ["city", "City", "text", ["city"]], ["state", "State", "text", ["state"]],
  ["pincode", "Pincode", "text", ["pincode", "pin_code"]], ["country", "Country", "text", ["country"]],
] as const;

export function ApplicationProfileFields({schema, data, values, onChange, staff=false}: {schema:FormDefinition;data:Record<string,unknown>;values:Record<string,unknown>;onChange:(key:string,value:string)=>void;staff?:boolean}) {
  return <div className="bg-card border border-border rounded-card shadow-card p-6 mb-6"><h2 className="text-sm font-semibold text-text/70 mb-3">Your Details</h2><p className="mb-4 text-sm">{staff ? "These details create the customer profile. Contact verification remains separate." : "These details will populate your profile when you submit. Your verified mobile is already linked."}</p><div className="grid grid-cols-1 md:grid-cols-2 gap-x-6">
    {profileFields.filter(([, , , aliases])=>!schema.fields.some(field=>!field.hidden&&aliases.some(alias=>alias===field.key)&&isFieldVisible(field,data))).map(([key,label,type])=><FormField key={key} label={label} type={type} required={key==="full_name"} value={String(values[key]??"")} placeholder={values[`has_${key}`]?"Saved securely; leave blank to keep":undefined} onChange={event=>onChange(key,key==="pan_number"?event.target.value.toUpperCase():event.target.value)}/>)}
  </div></div>;
}
