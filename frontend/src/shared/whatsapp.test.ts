import { beforeEach, expect, it, vi } from "vitest";
import { normalizeWhatsAppPhone, whatsappHref } from "./whatsapp";

it.each(["7338258995", "+91 7338258995", "91 7338258995", " 73382-58995 ", "+91 (733) 825-8995"])("normalizes Indian formatting %s", value => {
  expect(normalizeWhatsAppPhone(value)).toBe("917338258995");
  expect(whatsappHref(value)).toBe("https://wa.me/917338258995");
});
it.each(["", " ", null, undefined, 7338258995, "123", "0123456789", "1234567890", "7338258995x12", "+999123456789", "14155552671", "00442079460958", "7338/258995", "++917338258995", "javascript:alert(1)"])("rejects unusable or ambiguous values %s", value => expect(whatsappHref(value)).toBeNull());
it("uses explicit international country information without prepending India", () => {
  expect(normalizeWhatsAppPhone("+1 (415) 555-2671")).toBe("14155552671");
  expect(normalizeWhatsAppPhone("+44 20 7946 0958")).toBe("442079460958");
  expect(normalizeWhatsAppPhone("2079460958", "44")).toBe("442079460958");
  expect(normalizeWhatsAppPhone("+44 20 7946 0958", "91")).toBeNull();
  expect(normalizeWhatsAppPhone("2079460958")).toBeNull();
  expect(normalizeWhatsAppPhone("+971 50 123 4567")).toBe("971501234567");
  expect(normalizeWhatsAppPhone("+61 412 345 678")).toBe("61412345678");
  expect(normalizeWhatsAppPhone("(7338258995")).toBeNull();
});
beforeEach(() => vi.resetModules());
it("reuses a retained browser target for the fixed trusted destination", async () => {
  const { openWhatsApp, WHATSAPP_TARGET } = await import("./whatsapp");
  const popup = { closed: false, opener: {}, location: { href: "" }, focus: vi.fn() };
  const open = vi.fn(() => popup); vi.stubGlobal("open", open);
  expect(openWhatsApp("https://wa.me/917338258995")).toBe(true);
  expect(open).toHaveBeenCalledWith("https://wa.me/917338258995", WHATSAPP_TARGET);
  expect(openWhatsApp("https://wa.me/918496030064")).toBe(true);
  expect(open).toHaveBeenCalledTimes(1);
  expect(popup.location.href).toBe("https://wa.me/918496030064");
  popup.closed = true;
  openWhatsApp("https://wa.me/917338258995");
  expect(open).toHaveBeenCalledTimes(2);
});
it("allows HTTPS fallback when opening is blocked or throws", async () => {
  const { openWhatsApp } = await import("./whatsapp");
  vi.stubGlobal("open", vi.fn(() => null));
  expect(openWhatsApp("https://wa.me/917338258995")).toBe(false);
  vi.stubGlobal("open", vi.fn(() => { throw new Error("blocked"); }));
  expect(openWhatsApp("https://wa.me/917338258995")).toBe(false);
  expect(openWhatsApp("https://evil.test/917338258995")).toBe(false);
});
