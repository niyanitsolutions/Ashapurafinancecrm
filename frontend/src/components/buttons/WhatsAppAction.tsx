import { openWhatsApp, whatsappHref } from "@/shared/whatsapp";

function WhatsAppIcon() {
  return <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden="true" fill="currentColor"><path d="M12 2a10 10 0 0 0-8.66 15L2 22l5.13-1.34A10 10 0 1 0 12 2Zm0 18a8 8 0 0 1-4.08-1.12l-.29-.17-3.03.79.81-2.95-.19-.31A8 8 0 1 1 12 20Zm4.4-5.98c-.24-.12-1.42-.7-1.64-.78-.22-.08-.38-.12-.54.12-.16.24-.62.78-.76.94-.14.16-.28.18-.52.06-.24-.12-1.02-.38-1.94-1.2-.72-.64-1.21-1.44-1.35-1.68-.14-.24-.02-.37.1-.49.11-.1.24-.28.36-.42.12-.14.16-.24.24-.4.08-.16.04-.3-.02-.42-.06-.12-.54-1.3-.74-1.78-.2-.47-.4-.4-.54-.41h-.46c-.16 0-.42.06-.64.3-.22.24-.84.82-.84 2s.86 2.32.98 2.48c.12.16 1.69 2.58 4.1 3.62.57.25 1.02.4 1.37.51.57.18 1.09.16 1.5.1.45-.07 1.42-.58 1.62-1.14.2-.56.2-1.04.14-1.14-.06-.1-.22-.16-.46-.28Z" /></svg>;
}
export function WhatsAppAction({ mobile }: { mobile: unknown }) {
  const href = whatsappHref(mobile);
  const style = "inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-green-700/25 bg-green-50 text-green-700 hover:bg-green-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-green-700";
  if (!href) return <span title="Valid mobile number unavailable"><button type="button" disabled aria-label="WhatsApp unavailable: Valid mobile number unavailable" className={`${style} cursor-not-allowed opacity-40`}><WhatsAppIcon /></button></span>;
  return <a href={href} aria-label="WhatsApp" title="Open customer conversation on WhatsApp" className={style} referrerPolicy="no-referrer" onClick={event => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    // A blocked open leaves this real HTTPS anchor as the same-tab fallback.
    if (openWhatsApp(href)) event.preventDefault();
  }}><WhatsAppIcon /></a>;
}
