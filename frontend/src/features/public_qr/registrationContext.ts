const key = "afs_registration_qr_entry";
const expiry = "afs_registration_qr_entry_expires";
export function rememberRegistrationQR(token: string) {
  sessionStorage.setItem(key, token);
  sessionStorage.setItem(expiry, String(Date.now() + 2 * 60 * 60 * 1000));
}
export function registrationQRToken(): string | undefined {
  if (Number(sessionStorage.getItem(expiry) ?? 0) <= Date.now()) {
    sessionStorage.removeItem(key); sessionStorage.removeItem(expiry);
    return undefined;
  }
  return sessionStorage.getItem(key) || undefined;
}
