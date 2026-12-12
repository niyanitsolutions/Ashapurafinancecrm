import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { Sidebar } from "@/components/layout/Sidebar";
import { router } from "@/app/router";
import { RequirePermission } from "@/features/access_control/components/RequirePermission";
import { DevTrackerPage } from "./DevTrackerPage";

const state = vi.hoisted(() => ({ keys: new Set(["dashboard", "daily_follow-ups", "dev_tracker", "invoices"]) }));
vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => ({ role: "owner", userId: "synthetic-owner" }) }));
vi.mock("@/features/auth/useProfile", () => ({ useProfile: () => ({ data: { name: "Owner", mobile: "" } }) }));
vi.mock("@/features/owner/useOwnOwnerAccount", () => ({ useOwnOwnerAccount: () => ({ data: null }) }));
vi.mock("@/components/layout/useNavKeys", () => ({ useNavKeys: () => state.keys }));
beforeEach(() => { state.keys = new Set(["dashboard", "daily_follow-ups", "dev_tracker", "invoices"]); });
it("preserves sidebar order and the existing orange active style", () => {
  render(<MemoryRouter initialEntries={["/dev-tracker"]}><Sidebar isOpen isCollapsed={false} onClose={vi.fn()} onToggleCollapsed={vi.fn()} /></MemoryRouter>);
  const links = screen.getAllByRole("link");
  const daily = links.findIndex(link => link.textContent?.includes("Daily Update"));
  expect(links[daily + 1]).toHaveTextContent("Dev Tracker");
  const active = screen.getByRole("link", { name: "Dev Tracker" });
  expect(active).toHaveAttribute("aria-current", "page");
  expect(active.className).toContain("primary");
});
it("does not bypass server-filtered navigation keys", () => {
  state.keys.delete("dev_tracker");
  render(<MemoryRouter><Sidebar isOpen isCollapsed={false} onClose={vi.fn()} onToggleCollapsed={vi.fn()} /></MemoryRouter>);
  expect(screen.queryByRole("link", { name: "Dev Tracker" })).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Daily Update" })).toBeVisible();
});
it("registers the actual route behind its own existing permission guard", () => {
  type Entry = { path?: string; element?: unknown; children?: Entry[] };
  function search(entries: Entry[]): Entry | undefined {
    for (const entry of entries) {
      if (entry.children?.some(child => child.path === "/dev-tracker")) return entry;
      const nested = search(entry.children ?? []); if (nested) return nested;
    }
  }
  const parent = search(router.routes);
  const guard = parent?.element as { type: unknown; props: Record<string, unknown> };
  expect(guard.type).toBe(RequirePermission);
  expect(guard.props).toMatchObject({ module: "dev_tracker", resource: "tasks", action: "view" });
  expect((parent?.children?.find(child => child.path === "/dev-tracker")?.element as { type: unknown }).type).toBe(DevTrackerPage);
});
