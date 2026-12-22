import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { WhatsAppAction } from "./WhatsAppAction";
const navigate = vi.hoisted(() => vi.fn());
vi.mock("@/shared/whatsapp", async original => ({ ...await original<typeof import("@/shared/whatsapp")>(), openWhatsApp: navigate }));
beforeEach(() => { navigate.mockReset(); navigate.mockReturnValue(true); });
it("opens only the clicked row and updates when the row data changes", () => {
  const view = render(<WhatsAppAction mobile="7338258995" />);
  const link = screen.getByRole("link", { name: "WhatsApp" });
  expect(navigate).not.toHaveBeenCalled();
  expect(fireEvent.click(link)).toBe(false);
  expect(navigate).toHaveBeenCalledWith("https://wa.me/917338258995");
  view.rerender(<WhatsAppAction mobile="8496030064" />);
  expect(link).toHaveAttribute("href", "https://wa.me/918496030064");
});
it.each([null, undefined, "", "wrong", "123"])("disables invalid values %s", mobile => {
  render(<WhatsAppAction mobile={mobile} />);
  expect(screen.getByRole("button", { name: /WhatsApp unavailable/ })).toBeDisabled();
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
  expect(navigate).not.toHaveBeenCalled();
});
it("leaves the real anchor usable when popup opening is blocked", () => {
  navigate.mockReturnValue(false);
  render(<WhatsAppAction mobile="7338258995" />);
  const link = screen.getByRole("link", { name: "WhatsApp" });
  expect(link).toHaveAttribute("href", "https://wa.me/917338258995");
  // No preventDefault: the browser's normal same-tab HTTPS navigation remains.
  expect(fireEvent.click(link)).toBe(true);
});
