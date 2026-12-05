import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PartnerKycPage } from "./PartnerKycPage";

const mocks = vi.hoisted(() => ({ get: vi.fn(), form: vi.fn(), terms: vi.fn(), upload: vi.fn(), save: vi.fn(), open: vi.fn() }));
vi.mock("../kycApi", async importOriginal => ({ ...await importOriginal<typeof import("../kycApi")>(), getKyc: mocks.get, getKycForm: mocks.form, getPartnerAgreements: mocks.terms, uploadKycFile: mocks.upload, saveKyc: mocks.save, openKycFile: mocks.open }));
const field = (key: string, label: string, field_type: string, extra = {}) => ({ key, label, field_type, required: false, hidden: false, help_text: "", options: [], allowed_types: ["application/pdf"], max_size_mb: 5, ...extra });
const record = { version: 1, status: "pending", partner_id: "partner", answers: {}, document_ids: {}, accepted_agreement_ids: [], documents: [], history: [], identity: { full_name: "Synthetic Partner", mobile: "9700011000", email: null } };
beforeEach(() => {
  vi.clearAllMocks(); mocks.get.mockResolvedValue(record); mocks.form.mockResolvedValue({ id: "form-1", form_version: 1, aadhaar_format: "pdf", retention_policy: "Synthetic private retention", agreement_ids: ["agreement-1"], fields: [field("full_name", "Full Name", "text"), field("consent", "Private KYC consent", "checkbox"), field("aadhaar_type", "Aadhaar Document Type", "dropdown", { options: ["pdf", "images"] }), field("aadhaar_pdf", "Masked Aadhaar", "pdf"), field("current_address", "Current Address", "address"), field("same_address", "Same address", "checkbox"), field("permanent_address", "Permanent Address", "address")] });
  mocks.terms.mockResolvedValue({ form_version_id: "form-1", agreement_ids: ["agreement-1"], accepted_agreement_ids: [] }); mocks.open.mockResolvedValue(undefined); mocks.upload.mockResolvedValue({ id: "document-1", field_key: "aadhaar_pdf", content_type: "application/pdf", review_status: "pending", version: 1 }); mocks.save.mockResolvedValue(record);
});
describe("Private Partner KYC", () => {
  it("locks identity, requires consent before uploads, and clears PDF passwords after upload", async () => {
    render(<MemoryRouter><PartnerKycPage /></MemoryRouter>);
    expect(await screen.findByLabelText("Full Name")).toHaveAttribute("readonly");
    const input = await screen.findByLabelText("Upload Masked Aadhaar"); expect(input).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/Private KYC consent/));
    expect(input).toBeEnabled();
    await userEvent.type(screen.getByLabelText("PDF password (only for encrypted PDFs)"), "transient-secret");
    const file = new File(["%PDF-test"], "masked.pdf", { type: "application/pdf" });
    fireEvent.change(input, { target: { files: [file] } });
    await waitFor(() => expect(mocks.upload).toHaveBeenCalledWith(file, "aadhaar_pdf", "form-1", "transient-secret", false, true));
    await waitFor(() => expect(screen.getByLabelText("PDF password (only for encrypted PDFs)")).toHaveValue(""));
    expect(screen.queryByRole("option", { name: "images" })).not.toBeInTheDocument();
  });
  it("copies the current address and requires opening agreements before acceptance", async () => {
    render(<MemoryRouter><PartnerKycPage /></MemoryRouter>);
    await userEvent.type(await screen.findByLabelText("Current Address"), "Synthetic address");
    await userEvent.click(screen.getByLabelText("Same address"));
    expect(screen.getByLabelText("Permanent Address")).toHaveValue("Synthetic address");
    expect(screen.getByLabelText("Permanent Address")).toHaveAttribute("readonly");
    const acceptance = screen.getByLabelText("I have read and accept this version"); expect(acceptance).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Open Agreement 1" }));
    await waitFor(() => expect(acceptance).toBeEnabled());
    await userEvent.click(screen.getByRole("button", { name: "Save Draft" }));
    await waitFor(() => expect(mocks.save).toHaveBeenCalledWith(expect.objectContaining({ answers: expect.objectContaining({ permanent_address: "Synthetic address" }) }), "form-1", false));
  });
});
