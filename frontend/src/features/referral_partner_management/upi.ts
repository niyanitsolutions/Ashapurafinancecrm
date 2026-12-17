// Structural validation only; it does not verify beneficiary ownership.
export function validUpi(value:unknown):boolean {
  if(typeof value!=="string")return false;
  const normalized=value.trim().toLowerCase();
  return normalized.length<=255 && /^[a-z0-9][a-z0-9._-]*@[a-z0-9][a-z0-9.-]*$/.test(normalized);
}
