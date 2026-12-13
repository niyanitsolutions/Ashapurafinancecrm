import { MemoryRouter } from "react-router-dom";
import { ProfilePage } from "../pages/ProfilePage";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, expect, it, vi } from "vitest";
import { CustomerDeletionSettings, OwnerAccountDeletion, PortalAccountDeletion, PortalDeletionSettingsLink } from "./AccountDeletion";
const mocks = vi.hoisted(() => ({ role: "owner", userId: "dummy-user", api: vi.fn() }));
vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => ({ role: mocks.role, userId: mocks.userId }) }));
vi.mock("@/shared/api/client", () => ({ apiRequest: mocks.api }));
function mount(element: React.ReactNode, path = "/") { return render(<MemoryRouter initialEntries={[path]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{element}</QueryClientProvider></MemoryRouter>); }
const preview = { user_id: "account", name: "Dummy Customer", mobile: "9800000001", account_deleted: false, retained_counts: { applications: 3, payments: 2 }, retention_warning: "Financial records are retained. No files erased." };
beforeEach(() => { mocks.role = "owner"; mocks.userId = "dummy-user"; mocks.api.mockReset(); });
it("hides the request action when disabled", async () => {
  mocks.api.mockResolvedValue({ enabled: false, request: null });
  mount(<PortalAccountDeletion />);
  await screen.findByText("Account Settings");
  expect(screen.queryByRole("button", { name: "Delete My Account" })).not.toBeInTheDocument();
});
it("requires typed confirmation and submits only the authenticated customer's request", async () => {
  mocks.api.mockResolvedValue({ enabled: true, request: null });
  mount(<PortalAccountDeletion />);
  fireEvent.click(await screen.findByRole("button", { name: "Delete My Account" }));
  expect(screen.getByText(/does not immediately delete/)).toBeVisible();
  const save = screen.getByRole("button", { name: "Submit deletion request" });
  expect(save).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Type DELETE to confirm your request"), { target: { value: "DELETE" } });
  fireEvent.change(screen.getByLabelText("Reason (optional)"), { target: { value: "External test reason" } });
  fireEvent.click(save);
  await waitFor(() => expect(mocks.api).toHaveBeenCalledWith("/me/account-deletion", { method: "POST", body: JSON.stringify({ confirmation: "DELETE", reason: "External test reason" }) }));
});
it("shows pending status without allowing a duplicate request", async () => {
  mocks.api.mockResolvedValue({ enabled: true, request: { status: "Pending", review_notes: "" } });
  mount(<PortalAccountDeletion />);
  await screen.findByText("Pending");
  expect(screen.queryByRole("button", { name: "Delete My Account" })).not.toBeInTheDocument();
});
it("does not fetch or expose Owner controls to an employee", () => {
  mocks.role = "employee";
  mount(<><CustomerDeletionSettings /><OwnerAccountDeletion customerId="customer" /></>);
  expect(mocks.api).not.toHaveBeenCalled();
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
});
it("previews the exact customer and retained records before confirmed Owner closure", async () => {
  mocks.api.mockResolvedValue(preview);
  mount(<OwnerAccountDeletion customerId="customer" />);
  expect(mocks.api).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Permanently Delete Customer Account" }));
  const dialog = within(screen.getByRole("dialog"));
  await dialog.findByText(/Dummy Customer/);
  expect(dialog.getByText(/Financial records are retained/)).toBeVisible();
  expect(dialog.getByText("payments: 2 retained")).toBeVisible();
  const action = dialog.getByRole("button", { name: "Permanently close portal account" });
  expect(action).toBeDisabled();
  fireEvent.change(dialog.getByLabelText("Type DELETE to confirm the account action"), { target: { value: "DELETE" } });
  fireEvent.click(action);
  await waitFor(() => expect(mocks.api).toHaveBeenCalledWith("/customer-account-deletion/accounts/account", { method: "POST", body: JSON.stringify({ confirmation: "DELETE", reason: "" }) }));
  expect(await screen.findByText(/Linked records retained/)).toBeVisible();
});
it("requires rejection notes and uses the pending request's version", async () => {
  mocks.api.mockResolvedValue(preview);
  const request = { id: "account", user_id: "account", name: "Dummy", mobile: "9800000001", requested_at: "2026-12-13", reason: "Requested", status: "Pending", version: 3, review_notes: "", history: [] };
  mount(<OwnerAccountDeletion request={request} />);
  fireEvent.click(screen.getByRole("button", { name: "Review account deletion request" }));
  await screen.findByText(/Dummy Customer/);
  fireEvent.change(screen.getByLabelText("Type DELETE to confirm the account action"), { target: { value: "DELETE" } });
  expect(screen.getByRole("button", { name: "Reject request" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Review notes / rejection reason"), { target: { value: "Needs review" } });
  fireEvent.click(screen.getByRole("button", { name: "Reject request" }));
  await waitFor(() => expect(mocks.api).toHaveBeenCalledWith("/customer-account-deletion/requests/account/review", { method: "POST", body: JSON.stringify({ confirmation: "DELETE", reason: "Needs review", decision: "reject", version: 3 }) }));
});
it("persists the Owner setting and renders request history and pagination", async () => {
  mocks.api.mockImplementation(async path => path.endsWith("/settings") ? { enabled: false } : { items: [], total: 21 });
  mount(<CustomerDeletionSettings />);
  const setting = await screen.findByRole("checkbox", { name: /Allow Customers/ });
  await waitFor(() => expect(setting).toBeEnabled());
  expect(setting).not.toBeChecked();
  fireEvent.click(setting);
  await waitFor(() => expect(mocks.api).toHaveBeenCalledWith("/customer-account-deletion/settings", { method: "PUT", body: JSON.stringify({ enabled: true }) }));
  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  await waitFor(() => expect(mocks.api).toHaveBeenCalledWith("/customer-account-deletion/requests?page=2&status=Pending"));
});

it("blocks closure of a shared staff identity while showing the exact review blocker", async () => {
  mocks.api.mockResolvedValue({ ...preview, closure_blocked_reason: "Shared employee identity requires separate Owner review." });
  mount(<OwnerAccountDeletion customerId="customer" />);
  fireEvent.click(screen.getByRole("button", { name: "Permanently Delete Customer Account" }));
  await screen.findByText("Shared employee identity requires separate Owner review.");
  fireEvent.change(screen.getByLabelText("Type DELETE to confirm the account action"), { target: { value: "DELETE" } });
  expect(screen.getByRole("button", { name: "Permanently close portal account" })).toBeDisabled();
  expect(mocks.api.mock.calls.every(([, options]) => !options)).toBe(true);
});

it("shows the account-settings entry only when enabled", async () => {
  mocks.api.mockResolvedValue({ enabled: true, request: null });
  mount(<PortalDeletionSettingsLink />);
  expect(await screen.findByRole("link", { name: "Account settings" })).toHaveAttribute("href", "/portal/profile?account-settings=1");
});
it("allows a profile-pending registration to request deletion without adding a profile step", async () => {
  mocks.api.mockImplementation(async path => path === "/customers/me" ? null : path === "/customers/me/dashboard" ? { application_profile_pending: true } : { enabled: true, request: null });
  mount(<ProfilePage />, "/portal/profile?account-settings=1");
  expect(await screen.findByRole("button", { name: "Delete My Account" })).toBeVisible();
  expect(screen.queryByLabelText("Full Name")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Back/ })).toHaveAttribute("href", "/portal/applications/new");
});

it("never reuses another customer's cached request when the signed-in identity changes", async () => {
  mocks.api.mockResolvedValue({ enabled: true, request: { status: "Rejected", review_notes: "First customer's private notes" } });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const tree = () => <MemoryRouter><QueryClientProvider client={client}><PortalAccountDeletion /></QueryClientProvider></MemoryRouter>;
  const view = render(tree());
  await screen.findByText("First customer's private notes");
  mocks.userId = "another-customer";
  mocks.api.mockReturnValue(new Promise(() => {}));
  view.rerender(tree());
  expect(screen.queryByText("First customer's private notes")).not.toBeInTheDocument();
});
