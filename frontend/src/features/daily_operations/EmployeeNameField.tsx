import { useId } from "react";
import { FormField } from "@/components/forms/FormField";

export function EmployeeNameField({ value, onChange, options, disabled = false, label = "Employee name" }: {
  value: string; onChange: (name: string) => void; options: { id: string; name: string }[];
  disabled?: boolean; label?: string;
}) {
  const listId = useId();
  return <>
    <FormField id={`${listId}-employee`} label={label} value={value} list={listId} maxLength={200} disabled={disabled}
      placeholder="Choose or type a name" name="daily_record_employee_label" autoComplete="off" data-lpignore="true" data-1p-ignore="true" spellCheck={false} onChange={event => onChange(event.target.value)} />
    <datalist id={listId}>{options.map(employee => <option key={employee.id} value={employee.name} />)}</datalist>
  </>;
}
