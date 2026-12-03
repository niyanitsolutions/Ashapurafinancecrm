import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReferralPartnerListPage } from "./ReferralPartnerListPage";
import { ApiError } from "@/shared/api/client";

const mocks = vi.hoisted(() => ({
  isOwner: true,
  create: vi.fn(),
  list: vi.fn(),
}));

vi.mock("@/features/access_control/usePermissions", () => ({
  usePermissions: () => ({ isOwner: mocks.isOwner, can: () => true }),
}));
vi.mock("@/features/bin/useListDelete", () => ({
  useListDelete: () => ({ enabled: false, error: null, bulkBar: null, dialog: null }),
}));
vi.mock("@/features/referral_partner_management/api", () => ({
  createReferralPartner: mocks.create, listReferralPartners: mocks.list,
  approveReferralPartner: vi.fn(), deactivateReferralPartner: vi.fn(),
}));

beforeEach(() => {
  vi.clearAllMocks();
  mocks.isOwner = true;
  mocks.list.mockResolvedValue({ data: [], pagination: null });
  mocks.create.mockResolvedValue({ id: "partner" });
});

async function openForm() {
  render(<MemoryRouter><ReferralPartnerListPage /></MemoryRouter>);
  await screen.findByText("No channel partners yet");
  await userEvent.click(screen.getAllByRole("button", { name: "+ Create Partner Account" })[0]);
  await userEvent.type(screen.getByLabelText("Full Name"), "Partner Name");
  await userEvent.type(screen.getByLabelText("Mobile Number"), "9700000200");
}

describe("Owner Partner account creation", () => {
  it("removes creation from Employees even with historical create permission", async () => {
    mocks.isOwner = false;
    render(<MemoryRouter><ReferralPartnerListPage /></MemoryRouter>);
    await screen.findByText("No channel partners yet");
    expect(screen.queryByRole("button", { name: /Create/ })).not.toBeInTheDocument();
    expect(mocks.list).toHaveBeenCalled();
  });

  it("creates with confirmed password, toggles visibility and clears the modal", async () => {
    await openForm();
    const password = screen.getByLabelText("Initial Password");
    expect(password).toHaveAttribute("type", "password");
    await userEvent.type(password, "PartnerPass1!");
    await userEvent.type(screen.getByLabelText("Confirm Password"), "PartnerPass1!");
    await userEvent.click(screen.getByRole("button", { name: "Show passwords" }));
    expect(password).toHaveAttribute("type", "text");
    await userEvent.click(screen.getByRole("button", { name: "Hide passwords" }));
    expect(password).toHaveAttribute("type", "password");
    await userEvent.click(screen.getByRole("button", { name: "Create Account" }));
    await waitFor(() => expect(mocks.create).toHaveBeenCalledWith({
      full_name: "Partner Name", mobile: "9700000200", email: undefined,
      initial_password: "PartnerPass1!", confirm_password: "PartnerPass1!", temporary_password: false,
    }));
    expect(await screen.findByText(/Partner account created/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Initial Password")).not.toBeInTheDocument();
    expect(screen.queryByText("PartnerPass1!")).not.toBeInTheDocument();
  });

  it("rejects weak and mismatched passwords without an API call", async () => {
    await openForm();
    await userEvent.type(screen.getByLabelText("Initial Password"), "weak");
    await userEvent.type(screen.getByLabelText("Confirm Password"), "different");
    fireEvent.submit(document.getElementById("create-partner-form")!);
    expect(await screen.findByText(/Password must meet/)).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("Initial Password"));
    await userEvent.type(screen.getByLabelText("Initial Password"), "PartnerPass1!");
    fireEvent.submit(document.getElementById("create-partner-form")!);
    expect(await screen.findByText("Password confirmation does not match.")).toBeInTheDocument();
    expect(mocks.create).not.toHaveBeenCalled();
  });

  it("generates a temporary password and requests a first-login change", async () => {
    await openForm();
    await userEvent.click(screen.getByRole("button", { name: "Generate Temporary Password" }));
    const password = (screen.getByLabelText("Initial Password") as HTMLInputElement).value;
    expect(password.length).toBeGreaterThanOrEqual(20);
    expect(screen.getByLabelText("Confirm Password")).toHaveValue(password);
    await userEvent.click(screen.getByRole("button", { name: "Create Account" }));
    await waitFor(() => expect(mocks.create).toHaveBeenCalledWith(expect.objectContaining({
      initial_password: password, confirm_password: password, temporary_password: true,
    })));
    expect(await screen.findByText(/password change is required on first login/)).toBeInTheDocument();
  });

  it("shows failures and allows retry", async () => {
    mocks.create.mockRejectedValueOnce(new ApiError("conflict", "This mobile belongs to an existing identity."));
    await openForm();
    await userEvent.type(screen.getByLabelText("Initial Password"), "PartnerPass1!");
    await userEvent.type(screen.getByLabelText("Confirm Password"), "PartnerPass1!");
    await userEvent.click(screen.getByRole("button", { name: "Create Account" }));
    expect(await screen.findByText(/This mobile belongs/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create Account" })).toBeEnabled();
  });
});
