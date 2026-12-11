import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AutoAssignmentPage } from "./AutoAssignmentPage";
import { apiRequest } from "@/shared/api/client";

let owner = true;
vi.mock("@/features/access_control/usePermissions", () => ({ usePermissions: () => ({ isOwner: owner }) }));
vi.mock("@/shared/api/client", () => ({ apiRequest: vi.fn() }));
const api = vi.mocked(apiRequest);
function mount() { return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><AutoAssignmentPage /></MemoryRouter></QueryClientProvider>); }
beforeEach(() => {
  owner = true; api.mockReset();
  api.mockImplementation(async (path) => path.endsWith("auto-assignment") ? {
    enabled: false, employee_ids: [], version: 4, sequence: 0,
    employees: [{ id: "one", name: "Rahul", active: true }, { id: "two", name: "Priya", active: true }],
  } : { items: [], total: 0 });
});

function diagnosticFixture() {
  const settings = { enabled: true, employee_ids: ["one", "two"], version: 4, employees: [{ id: "one", name: "Rahul", active: true }, { id: "two", name: "Priya", active: true }] };
  const stream = { sequence: 7, stored_next_employee_id: "one", next_employee_id: "two", employees: [{ id: "one", eligible: false, reasons: ["customer_view_required"] }, { id: "two", eligible: true, reasons: [] }], last_assignment: null, legacy_pending: false };
  const status = { enabled: true, saved_pool: settings.employee_ids, settings_version: 4, checked_at: "2026-12-11T06:00:00Z", engine_version: "transactional-explained-v2", database_scope: "isolated-test", snapshot_consistent: true, health: { state: "ready", transactions: "supported" }, queues: { new: 0, historical: 0 }, streams: { fresh_leads: { ...stream, next_employee_id: "one", employees: [] }, document_collection: stream } };
  return { settings, status };
}

describe("Backend assignment diagnostics", () => {
  it("shows linked available employee access separately from pending verification and workflow permissions", async () => {
    const data = diagnosticFixture();
    const account = { user_id: "user-one", login_linked: true, login_available: true, employee_active: true, verification_status: "pending_verification" };
    Object.assign(data.status.streams.fresh_leads, { employees: [{ id: "one", eligible: true, reasons: [], identity: account }] });
    Object.assign(data.status.streams.document_collection.employees[0], { identity: account });
    api.mockImplementation(async path => path.includes("/status?") ? data.status : path.endsWith("auto-assignment") ? data.settings : { items: [], total: 0 });
    mount();
    expect(await screen.findByText("Login account: Linked · Available")).toBeVisible();
    expect(screen.getByText("Verification: pending verification")).toBeVisible();
    expect(screen.getByText("Fresh Leads: Eligible")).toBeVisible();
    expect(screen.getByText("Document Collection: Customer viewing access is missing for this scope")).toBeVisible();
    expect(screen.queryByText(/Employee login required/)).not.toBeInTheDocument();
  });
  it("explains a disabled employee login without confusing it with verification", async () => {
    const data = diagnosticFixture();
    const decision = { id: "one", eligible: false, reasons: ["employee_access_disabled"], identity: { user_id: "user-one", login_linked: true, login_available: false, employee_active: true, verification_status: "verified" } };
    Object.assign(data.status.streams.fresh_leads, { employees: [decision] });
    Object.assign(data.status.streams.document_collection, { employees: [decision] });
    api.mockImplementation(async path => path.includes("/status?") ? data.status : path.endsWith("auto-assignment") ? data.settings : { items: [], total: 0 });
    mount();
    expect(await screen.findByText("Login account: Linked · Unavailable")).toBeVisible();
    expect(screen.getByText("Verification: verified")).toBeVisible();
    expect(screen.getByText("Fresh Leads: Employee login access is disabled")).toBeVisible();
    expect(screen.getByText("Document Collection: Employee login access is disabled")).toBeVisible();
  });
  it("requires review of an unproven legacy cursor without claiming the pool is duplicated", async () => {
    const data = diagnosticFixture();
    Object.assign(data.status, { configuration_errors: ["legacy_cursor_review_required"] });
    data.status.health.state = "attention";
    Object.assign(data.status.streams.document_collection, { next_employee_id: null, employees: [] });
    api.mockImplementation(async path => path.includes("/status?") ? data.status : path.endsWith("auto-assignment") ? data.settings : { items: [], total: 0 });
    mount();
    expect(await screen.findByText(/A legacy rotation position has no verifiable/)).toBeVisible();
    expect(screen.queryByText(/contains duplicate IDs/)).not.toBeInTheDocument();
    expect(screen.getByRole("article", { name: "Document Collection rotation" })).toHaveTextContent("No available assignee");
  });
  it("exposes a duplicate stored pool and lets the Owner repair it without silent deduplication", async () => {
    const data = diagnosticFixture();
    data.settings.employee_ids = ["one", "two", "two"];
    data.status.saved_pool = data.settings.employee_ids;
    Object.assign(data.status, { configuration_errors: ["duplicate_employee_ids"] });
    data.status.health.state = "attention";
    Object.assign(data.status.streams.document_collection, { next_employee_id: null, employees: [] });
    api.mockImplementation(async (path, options) => {
      if (options?.method === "PUT") {
        Object.assign(data.settings, JSON.parse(String(options.body)), { version: 5 });
        data.status.settings_version = 5;
        Object.assign(data.status, { configuration_errors: [] });
        return data.settings;
      }
      return path.includes("/status?") ? data.status : path.endsWith("auto-assignment") ? data.settings : { items: [], total: 0 };
    });
    mount(); const user = userEvent.setup();
    expect(await screen.findByText(/The saved employee pool contains duplicate IDs/)).toBeVisible();
    expect(screen.getByText("Rahul / Priya / Priya")).toBeVisible();
    expect(screen.getByRole("article", { name: "Document Collection rotation" })).toHaveTextContent("No available assignee");
    await user.click(screen.getByRole("checkbox", { name: "Priya" }));
    await user.click(screen.getByRole("checkbox", { name: "Priya" }));
    await user.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/leads/auto-assignment", { method: "PUT", body: JSON.stringify({ enabled: true, employee_ids: ["one", "two"], version: 4 }) }));
    expect(await screen.findByText("Assignment settings saved.")).toBeVisible();
  });
  it("explains an active selected employee being skipped and displays the backend next owner", async () => {
    const data = diagnosticFixture();
    api.mockImplementation(async path => path.includes("/status?") ? data.status : path.endsWith("auto-assignment") ? data.settings : { items: [], total: 0 });
    mount();
    const document = await screen.findByRole("article", { name: "Document Collection rotation" });
    await waitFor(() => expect(document).toHaveTextContent("Rahul is skipped: Customer viewing access is missing"));
    expect(document).toHaveTextContent("Priya");
    expect(document).toHaveTextContent("7");
    expect(screen.getByText(/Transactions: supported/)).toBeVisible();
  });
  it("keeps backend status separate from unsaved reorder and submits the exact new order", async () => {
    const data = diagnosticFixture();
    api.mockImplementation(async (path, options) => {
      if (options?.method === "PUT") { Object.assign(data.settings, JSON.parse(String(options.body)), { version: 5 }); data.status.settings_version = 5; return data.settings; }
      return path.includes("/status?") ? data.status : path.endsWith("auto-assignment") ? data.settings : { items: [], total: 0 };
    });
    mount(); const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Move Priya up" }));
    expect(screen.getByText("Unsaved changes")).toBeVisible();
    expect(within(screen.getByRole("article", { name: "Document Collection rotation" })).getByText("Priya")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/leads/auto-assignment", { method: "PUT", body: JSON.stringify({ enabled: true, employee_ids: ["two", "one"], version: 4 }) }));
    expect(await screen.findByText("Assignment settings saved.")).toBeVisible();
    expect(screen.queryByText("Unsaved changes")).not.toBeInTheDocument();
  });
  it("keeps a failed save visible and preserves the unsaved draft", async () => {
    const data = diagnosticFixture();
    api.mockImplementation(async (path, options) => {
      if (options?.method === "PUT") throw new Error("Settings changed; reload before saving");
      return path.includes("/status?") ? data.status : path.endsWith("auto-assignment") ? data.settings : { items: [], total: 0 };
    });
    mount(); const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Move Priya up" }));
    await user.click(screen.getByRole("button", { name: "Save settings" }));
    expect(await screen.findByText("Settings changed; reload before saving")).toBeVisible();
    expect(screen.getByText("Unsaved changes")).toBeVisible();
    expect(screen.queryByText("Assignment settings saved.")).not.toBeInTheDocument();
  });
  it("does not invent service health when status requests fail", async () => {
    const data = diagnosticFixture();
    api.mockImplementation(async path => {
      if (path.includes("/status?")) throw new Error("Status request failed");
      return path.endsWith("auto-assignment") ? data.settings : { items: [], total: 0 };
    });
    mount();
    expect(await screen.findByText(/Assignment status unavailable/)).toBeVisible();
    expect(screen.queryByText("Ready")).not.toBeInTheDocument();
    expect(screen.getByRole("article", { name: "Document Collection rotation" })).toHaveTextContent("Not verified");
  });
  it("loads historical review without automatically retrying records", async () => {
    const data = diagnosticFixture();
    api.mockImplementation(async path => path.includes("/status?") ? data.status : path.endsWith("auto-assignment") ? data.settings : { items: [], total: 0 });
    mount(); const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /Historical \/ unmarked \(/ }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/leads/auto-assignment/pending?page=1&kind=historical"));
    expect(api.mock.calls.filter(([path]) => path.includes("bulk-retry"))).toHaveLength(0);
  });
});
describe("Owner auto assignment controls", () => {
  it("requires preview and explicit confirmation before retrying historical intake", async () => {
    api.mockImplementation(async (path, options) => {
      if (path.endsWith("auto-assignment")) return { enabled: true, employee_ids: ["one"], version: 1, employees: [] };
      if (path.includes("/pending")) return { items: [{ id: "old-record", collection: "leads", route: "/leads/old-record" }], total: 1 };
      if (path.endsWith("/bulk-retry")) return { preview: !JSON.parse(String(options?.body)).preview_id, preview_id: "preview", total: 1, eligible: 1, assigned: JSON.parse(String(options?.body)).preview_id ? 1 : 0, skipped: 0, failed: 0, results: [] };
      return { items: [], total: 0 };
    });
    mount(); const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Preview retry for this page" }));
    expect(await screen.findByRole("dialog", { name: "Confirm unassigned intake retry" })).toBeVisible();
    expect(api.mock.calls.filter(([path]) => path.endsWith("/bulk-retry"))).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Confirm retry" }));
    expect(await screen.findByText(/Successfully assigned: 1/)).toBeVisible();
  });
  it("saves the selected employee order with the loaded settings version", async () => {
    mount(); const user = userEvent.setup();
    await user.click(await screen.findByRole("checkbox", { name: "Priya" }));
    await user.click(screen.getByRole("checkbox", { name: "Rahul" }));
    await user.click(screen.getByRole("checkbox", { name: "Enable automatic assignment" }));
    await user.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => expect(api).toHaveBeenCalledWith("/leads/auto-assignment", { method: "PUT", body: JSON.stringify({ enabled: true, employee_ids: ["two", "one"], version: 4 }) }));
    expect(await screen.findByText("Assignment settings saved.")).toBeVisible();
  });
  it("does not load company assignment controls for an employee", () => {
    owner = false; mount();
    expect(screen.getByText("Only an Owner can manage automatic assignment.")).toBeVisible();
    expect(api).not.toHaveBeenCalled();
  });
});
