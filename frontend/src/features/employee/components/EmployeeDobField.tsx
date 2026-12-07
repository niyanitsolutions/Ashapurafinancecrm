import { useId, type Ref } from "react";
import { FormField } from "@/components/forms/FormField";
import { todayISTDateString } from "@/shared/dateFormat";
import { displayEmployeeDob, normalizeEmployeeDob } from "../dob";

export function EmployeeDobField({ value, onChange, onBlur, name, error }: {
  value?: string;
  onChange: (value: string) => void;
  onBlur: () => void;
  name: string;
  ref?: Ref<HTMLInputElement>;
  error?: string;
}) {
  const id = useId();
  return <div>
    <FormField id={id} label="Date of birth" name={name}
      value={displayEmployeeDob(value ?? "")} onChange={e => onChange(e.target.value)} onBlur={onBlur}
      placeholder="DD/MM/YYYY or DD-MM-YYYY" error={error} aria-describedby={`${id}-hint`} />
    <p id={`${id}-hint`} className="text-xs text-text/50">DD/MM/YYYY or DD-MM-YYYY, or select a calendar date.</p>
    <input type="date" aria-label="Choose date of birth" className="mb-4 rounded border border-border bg-card p-2 text-sm"
      max={todayISTDateString()} value={normalizeEmployeeDob(value ?? "") ?? ""}
      onChange={e => onChange(e.target.value)} onBlur={onBlur} />
  </div>;
}
