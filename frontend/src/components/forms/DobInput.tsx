import { useEffect, useRef, useState, type InputHTMLAttributes } from "react";
import { canonicalDob, displayDob, dobError, parseManualDob } from "@/shared/dob";
import { todayISTDateString } from "@/shared/dateFormat";

export function DobInput({ value, onChange, onBlur, min, max, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  const [draft, setDraft] = useState(displayDob(value));
  const [error, setError] = useState<string | null>(null);
  const emitted = useRef<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const today = todayISTDateString();
  const upper = max && String(max) < today ? String(max) : today;
  useEffect(() => {
    const incoming = String(value ?? "");
    if (emitted.current === incoming) return;
    setDraft(displayDob(incoming));
    setError(null);
    input.current?.setCustomValidity("");
  }, [value]);
  function update(text: string, iso: string | null) {
    const message = text ? dobError(iso, upper) || (min && iso && iso < String(min) ? "Date of Birth is before the allowed range." : null) : null;
    setDraft(iso && !message ? displayDob(iso) : text);
    setError(message);
    input.current?.setCustomValidity(message || "");
    // An invalid draft must never masquerade as an empty optional DOB or the old date.
    emitted.current = message ? `Invalid DOB: ${text}` : iso || "";
    const target = { value: emitted.current, name: props.name || "" };
    onChange?.({ target, currentTarget: target } as React.ChangeEvent<HTMLInputElement>);
  }
  return <div className="min-w-0">
    <div className="relative">
      <input {...props} ref={input} type="text" inputMode="numeric" placeholder="DD-MM-YYYY or DD/MM/YYYY"
        value={draft} aria-invalid={Boolean(error)} style={{ paddingRight: "3rem", ...props.style }}
        onChange={event => update(event.target.value, parseManualDob(event.target.value))} onBlur={onBlur} />
      <span className="absolute inset-y-0 right-0 flex w-11 items-center justify-center rounded-r border-l border-border">
        <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 11h18"/></svg>
        <input type="date" aria-label="Choose Date of Birth" className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
          disabled={props.disabled || props.readOnly} min={min} max={upper} value={canonicalDob(value) || ""}
          onClick={event => { try { event.currentTarget.showPicker?.(); } catch { /* Native activation remains available. */ } }}
          onChange={event => { if (event.target.value) update(displayDob(event.target.value), canonicalDob(event.target.value)); }} />
      </span>
    </div>
    {error && <p role="alert" className="mt-1 text-xs text-danger">{error}</p>}
  </div>;
}
