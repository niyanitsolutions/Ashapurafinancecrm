// Keep unresolved creation requests stable across reloads. Only opaque digests and
// random request keys are stored; customer names, mobile numbers and tokens are not.
export async function pendingApplicationIntent(scope: string) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(scope));
  const storageKey = `afs_application_intent_${Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, "0")).join("")}`;
  let requestKey = sessionStorage.getItem(storageKey);
  if (!requestKey) {
    requestKey = crypto.randomUUID();
    sessionStorage.setItem(storageKey, requestKey);
  }
  return { requestKey, complete: () => { if (sessionStorage.getItem(storageKey) === requestKey) sessionStorage.removeItem(storageKey); } };
}
