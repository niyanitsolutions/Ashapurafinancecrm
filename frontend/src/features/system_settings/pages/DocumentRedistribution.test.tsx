import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import { DocumentRedistribution } from "./DocumentRedistribution";
import { apiRequest } from "@/shared/api/client";
vi.mock("@/shared/api/client", () => ({ apiRequest: vi.fn() }));
const api = vi.mocked(apiRequest);
const root = "/leads/auto-assignment/redistribution";
const plan = { completed: false, preview_hash: "a".repeat(64), configuration: { employee_ids: ["one", "two"] }, starting_cursor: { sequence: 21, next_employee_id: "two" }, summary: { eligible: 20, currently_assigned: 16, currently_unassigned: 4, employee_changes: 12, daily_synchronized: 14, excluded: 1, registration_only_excluded: 2, old_counts: { two: 16, unassigned: 4 }, new_counts: { one: 10, two: 10 } }, items: [{ collection: "applications", id: "app-one", kind: "redistribute", old_employee_id: "two", employee_id: "one", reference: "APP-ONE" }], excluded: [{ collection: "daily_follow_ups", id: "ambiguous", reason: "conflicting_application_lead" }] };
function mount() { return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><DocumentRedistribution employeeName={id => ({ one: "Anand", two: "Lucky" }[id] ?? id)} /></QueryClientProvider>); }
beforeEach(() => { api.mockReset(); api.mockImplementation(async path => path === root ? null : plan); });
it("loads status without previewing or executing on mount, and previews read-only on request", async () => {
  mount(); const user = userEvent.setup();
  await waitFor(() => expect(api).toHaveBeenCalledWith(root));
  expect(api.mock.calls.some(([, options]) => options?.method === "POST")).toBe(false);
  await user.click(screen.getByRole("button", { name: "Preview redistribution" }));
  expect(await screen.findByText(/Document cursor: 21/)).toBeVisible();
  expect(screen.getByText("Daily rows to synchronize")).toBeVisible();
  expect(api.mock.calls.some(([, options]) => options?.method === "POST")).toBe(false);
});
it("requires explicit checkbox approval before confirming and stepping the reviewed plan", async () => {
  mount(); const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Preview redistribution" }));
  await user.click(await screen.findByRole("button", { name: "Review execution confirmation" }));
  expect(screen.getByRole("button", { name: "Confirm redistribution" })).toBeDisabled();
  await user.click(screen.getByRole("checkbox"));
  await user.click(screen.getByRole("button", { name: "Confirm redistribution" }));
  await waitFor(() => expect(api).toHaveBeenCalledWith(root + "/confirm", { method: "POST", body: JSON.stringify({ preview_hash: plan.preview_hash, confirm: true }) }));
  expect(api).toHaveBeenCalledWith(root + "/step", { method: "POST", body: JSON.stringify({ preview_hash: plan.preview_hash, confirm: true }) });
});
it("preserves a stale preview error and does not step an unconfirmed plan", async () => {
  api.mockImplementation(async (path) => { if (path.endsWith("/confirm")) throw new Error("Preview changed; review again"); return path === root ? null : plan; });
  mount(); const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Preview redistribution" }));
  await user.click(await screen.findByRole("button", { name: "Review execution confirmation" }));
  await user.click(screen.getByRole("checkbox"));
  await user.click(screen.getByRole("button", { name: "Confirm redistribution" }));
  expect(await screen.findByText("Preview changed; review again")).toBeVisible();
  expect(api.mock.calls.some(([path]) => path.endsWith("/step"))).toBe(false);
});
it("resumes the durable approved hash without registering another redistribution", async () => {
  api.mockImplementation(async path => path === root ? { _id: "run", status: "failed", processed: 2, total: 21, preview_hash: plan.preview_hash, error: "Batch stopped" } : {});
  mount(); const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Retry confirmed remainder" }));
  await waitFor(() => expect(api).toHaveBeenCalledWith(root + "/step", { method: "POST", body: JSON.stringify({ preview_hash: plan.preview_hash, confirm: true }) }));
  expect(api.mock.calls.some(([path]) => path.endsWith("/confirm"))).toBe(false);
});
it("does not offer a second execution once the one-time run is complete", async () => {
  api.mockResolvedValue({ _id: "run", status: "completed", processed: 21, total: 21, preview_hash: plan.preview_hash });
  mount();
  expect(await screen.findByText(/Execution: completed/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Preview redistribution" })).not.toBeInTheDocument();
});
