import { FormField } from "@/components/forms/FormField";
import { isFieldVisible } from "@/components/forms/fieldValidation";
import type { FormDefinition } from "./api";

// Only retain the identity name required when the actual product schema has none.
// Historical profile data and all schema-authored identity/address fields are retained.
export function ApplicationProfileFields({schema, data, values, onChange}: {schema:FormDefinition;data:Record<string,unknown>;values:Record<string,unknown>;onChange:(key:string,value:string)=>void;staff?:boolean}) {
  if (schema.fields.some(field => !field.hidden && ["full_name", "full_name_as_per_pan_card", "applicant_name_as_per_pan_card", "applicant_name"].includes(field.key) && isFieldVisible(field,data))) return null;
  return <FormField label="Full Name" required value={String(values.full_name ?? "")} onChange={event => onChange("full_name", event.target.value)} />;
}
