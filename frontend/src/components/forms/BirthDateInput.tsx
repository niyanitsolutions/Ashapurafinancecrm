import { useRef, useState } from "react";
import { birthDateError, displayBirthDate } from "@/shared/birthDate";
import { todayISTDateString } from "@/shared/dateFormat";

export function BirthDateInput({ id, value, required, onChange }: {
  id: string; value: string; required: boolean; onChange: (value: string) => void;
}) {
  const picker = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState<string | null>(null);
  const error = value ? birthDateError(value) : null;
  return <>
    <div className="flex items-center gap-2">
      <input id={id} required={required} placeholder="DD-MM-YYYY" className="min-w-0 flex-1 rounded border border-border px-3 py-2 text-sm"
        aria-invalid={!!error} aria-describedby={error ? id + "-error" : undefined}
        value={error && draft !== null ? draft : displayBirthDate(value)}
        onChange={event => {
          const text = event.target.value;
          setDraft(text);
          const parts = /^(\d{2})([-/])(\d{2})\2(\d{4})$/.exec(text);
          onChange(parts ? `${parts[4]}-${parts[3]}-${parts[1]}` : text ? "invalid date" : "");
        }} />
      <label className="relative flex h-10 w-10 items-center justify-center rounded border border-border">
        <span aria-hidden="true">📅</span>
        <input ref={picker} aria-label="Choose Date of Birth" type="date" max={todayISTDateString()}
          className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
          value={error ? "" : value} onClick={() => picker.current?.showPicker?.()}
          onChange={event => { setDraft(null); onChange(event.target.value); }} />
      </label>
    </div>
    {error && <p id={id + "-error"} className="text-xs text-danger">{error}</p>}
  </>;
}
