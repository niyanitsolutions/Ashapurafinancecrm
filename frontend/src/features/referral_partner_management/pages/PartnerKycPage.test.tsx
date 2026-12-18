import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PartnerKycPage } from "./PartnerKycPage";
import { ApiError } from "@/shared/api/client";

const mocks = vi.hoisted(() => ({ get: vi.fn(), begin: vi.fn(), form: vi.fn(), terms: vi.fn(), upload: vi.fn(), save: vi.fn(), open: vi.fn() }));
vi.mock("../kycApi", async importOriginal => ({ ...await importOriginal<typeof import("../kycApi")>(), getKyc: mocks.get, beginKycUpdate: mocks.begin, getKycForm: mocks.form, getPartnerAgreements: mocks.terms, uploadKycFile: mocks.upload, saveKyc: mocks.save, openKycFile: mocks.open }));
const field = (key: string, label: string, field_type: string, extra = {}) => ({ key, label, field_type, required: false, hidden: false, help_text: "", options: [], allowed_types: ["application/pdf"], max_size_mb: 5, ...extra });
const record = { version: 1, status: "pending", partner_id: "partner", answers: {upi_id:"synthetic@upi",}, document_ids: {}, accepted_agreement_ids: [], documents: [], history: [], identity: { full_name: "Synthetic Partner", mobile: "9700011000", email: null } };
beforeEach(() => {
  vi.clearAllMocks(); mocks.get.mockResolvedValue(record); mocks.form.mockResolvedValue({ id: "form-1", form_version: 1, aadhaar_format: "pdf", retention_policy: "Synthetic private retention", agreement_ids: ["agreement-1"], fields: [field("full_name", "Full Name", "text"), field("consent", "Private KYC consent", "checkbox"), field("aadhaar_type", "Aadhaar Document Type", "dropdown", { options: ["pdf", "images"] }), field("aadhaar_pdf", "Masked Aadhaar", "pdf"), field("current_address", "Current Address", "address"), field("same_address", "Same address", "checkbox"), field("permanent_address", "Permanent Address", "address")] });
  mocks.terms.mockResolvedValue({ form_version_id: "form-1", agreement_ids: ["agreement-1"], accepted_agreement_ids: [] }); mocks.open.mockResolvedValue(undefined); mocks.upload.mockResolvedValue({ id: "document-1", field_key: "aadhaar_pdf", content_type: "application/pdf", review_status: "pending", version: 1 }); mocks.save.mockResolvedValue(record);
});
describe("Private Partner KYC", () => {
  it("keeps account identity canonical when beginning an approved KYC update", async () => {
    mocks.get.mockResolvedValue({ ...record, status: "approved", answers: { full_name: "Old approved name", mobile: "9700011000" } });
    mocks.begin.mockResolvedValue({ ...record, version: 2, has_approved_baseline: true, answers: { full_name: "Old approved name", mobile: "9700011000" } });
    mocks.save.mockResolvedValue({ ...record, version: 3, has_approved_baseline: true });
    render(<MemoryRouter><PartnerKycPage /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "Update KYC Details" }));
    expect(await screen.findByLabelText("Full Name")).toHaveValue("Synthetic Partner");
    await userEvent.click(screen.getByRole("button", { name: "Save Draft" }));
    await waitFor(() => expect(mocks.save).toHaveBeenCalledWith(expect.objectContaining({ version: 2, answers: expect.objectContaining({ full_name: "Synthetic Partner", mobile: "9700011000" }) }), "form-1", false));
    expect(screen.getByText(/KYC update in progress/)).toBeVisible();
  });

  it("shows selected filename, size and processing state, then confirms backend success", async () => {
    let finish!: (value: unknown) => void;
    mocks.upload.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
    render(<MemoryRouter><PartnerKycPage /></MemoryRouter>);
    await userEvent.click(await screen.findByLabelText(/Private KYC consent/));
    const file = new File(["%PDF-test"], "scan.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Upload Masked Aadhaar"), { target: { files: [file] } });
    expect(await screen.findByText(/scan.pdf.*KB.*Uploading/)).toBeVisible();
    expect(screen.queryByText(/Uploaded for review/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Upload Masked Aadhaar")).toBeDisabled();
    finish({ id: "new-doc", field_key: "aadhaar_pdf", filename: "scan.pdf", review_status: "pending", content_type: "application/pdf", version: 1 });
    expect(await screen.findByText(/scan.pdf.*Uploaded for review/)).toBeVisible();
  });
  it("keeps entered values on upload failure and clears the field error after correction", async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    mocks.upload.mockRejectedValueOnce(new ApiError("validation_error", "Malformed PDF document."));
    render(<MemoryRouter><PartnerKycPage /></MemoryRouter>);
    await userEvent.type(await screen.findByLabelText("Current Address"), "Keep this address");
    await userEvent.click(screen.getByLabelText(/Private KYC consent/));
    const file = new File(["%PDF"], "scan.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Upload Masked Aadhaar"), { target: { files: [file] } });
    expect(await screen.findByText("Malformed PDF document.")).toBeVisible();
    expect(screen.getByLabelText("Current Address")).toHaveValue("Keep this address");
    await waitFor(() => expect(scroll).toHaveBeenCalled());
    await userEvent.click(screen.getByRole("button", { name: "Retry Upload" }));
    expect(await screen.findByText(/Uploaded for review/)).toBeVisible();
    expect(screen.queryByText("Malformed PDF document.")).not.toBeInTheDocument();
  });
  it("detects a new configuration on focus and preserves compatible values and uploads after review", async () => {
    mocks.get.mockResolvedValue({ ...record, answers: { current_address: "Existing address", consent: true }, document_ids: { aadhaar_pdf: "document-1" }, documents: [{ id: "document-1", field_key: "aadhaar_pdf", filename: "existing.pdf", content_type: "application/pdf", review_status: "pending", file_size_bytes: 100 }] });
    render(<MemoryRouter><PartnerKycPage /></MemoryRouter>);
    expect(await screen.findByLabelText("Current Address")).toHaveValue("Existing address");
    await waitFor(() => expect(mocks.form).toHaveBeenCalledTimes(2));
    const previous = await mocks.form.mock.results[0].value;
    mocks.form.mockResolvedValue({ ...previous, id: "form-2", form_version: 2, agreement_ids: ["agreement-2"], fields: [...previous.fields, field("new_required", "New required field", "text", { required: true })] });
    fireEvent(window, new Event("focus"));
    expect(await screen.findByText(/KYC configuration version 2 is available/)).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Review and Apply Updated Form" }));
    expect(screen.getByLabelText("Current Address")).toHaveValue("Existing address");
    expect(screen.getByText(/existing.pdf.*Uploaded/)).toBeVisible();
    expect(await screen.findByText("New required field is required.")).toBeVisible();
    expect(screen.getByLabelText("I have read and accept this version")).not.toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Save Draft" }));
    await waitFor(() => expect(mocks.save).toHaveBeenCalledWith(expect.objectContaining({ document_ids: { aadhaar_pdf: "document-1" }, accepted_agreement_ids: [] }), "form-2", false));
  });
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


it("shows individual corrections above the form and replaces one current draft slot", async () => {
  const documents = [
    { id: "approved-pan", field_key: "pan_document", filename: "pan.png", content_type: "image/png", review_status: "approved", version: 2 },
    { id: "old-selfie", field_key: "aadhaar_pdf", filename: "unclear.pdf", content_type: "application/pdf", review_status: "rejected", review_reason: "Photo is not clear. Please upload a new photograph.", version: 2 },
  ];
  mocks.get.mockResolvedValue({ ...record, status: "reupload_required", submission_number: 1, answers: { consent: true }, document_ids: { pan_document: "approved-pan", aadhaar_pdf: "old-selfie" }, documents, submitted_documents: documents });
  mocks.upload.mockResolvedValue({ id: "new-selfie", field_key: "aadhaar_pdf", filename: "clear.pdf", content_type: "application/pdf", review_status: "pending", version: 1, file_size_bytes: 100 });
  render(<MemoryRouter><PartnerKycPage /></MemoryRouter>);
  expect(await screen.findByText("Action Required - Please update your KYC documents.")).toBeVisible();
  expect(screen.getByText("Photo is not clear. Please upload a new photograph.")).toBeVisible();
  expect(screen.getByText("Latest submitted KYC - Version 1")).toBeVisible();
  expect(screen.getByText("Approved", { exact: true })).toBeVisible();
  const file = new File(["%PDF-test"], "clear.pdf", { type: "application/pdf" });
  fireEvent.change(screen.getByLabelText("Upload Masked Aadhaar"), { target: { files: [file] } });
  expect(await screen.findByText(/clear.pdf.*Uploaded for review/)).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Save Draft" }));
  await waitFor(() => expect(mocks.save).toHaveBeenCalledWith(expect.objectContaining({ document_ids: { pan_document: "approved-pan", aadhaar_pdf: "new-selfie" }, documents: expect.arrayContaining([expect.objectContaining({ id: "approved-pan" }), expect.objectContaining({ id: "new-selfie" })]) }), "form-1", false));
  expect(mocks.save.mock.calls.at(-1)?.[0].documents.some((doc: { id: string }) => doc.id === "old-selfie")).toBe(false);
});
