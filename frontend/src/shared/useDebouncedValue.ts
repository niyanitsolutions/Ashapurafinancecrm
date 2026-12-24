import { useEffect, useState } from "react";

/** Delay requests while typing; the input/URL itself stays immediately responsive. */
export function useDebouncedValue(value: string, delay = 300) {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    if (settled === value) return;
    const timer = window.setTimeout(() => setSettled(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, settled, delay]);
  return settled;
}
