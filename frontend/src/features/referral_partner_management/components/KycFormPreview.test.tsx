import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { KycField, KycForm } from "../kycApi";
import { KycFormPreview } from "./KycFormPreview";

const field = (key: string, label: string, field_type: string, extra = {}): KycField => ({ key, label, field_type, required: true, hidden: false, options: [], allowed_types: ["application/pdf"], help_text: "", max_size_mb: 5, ...extra });
const form: KycForm = { id: "preview", form_version: 1, agreement_ids: [], retention_days: 365, retention_policy: "Synthetic policy", retention_policy_approved: true, aadhaar_format: "either", fields: [field("residence", "Residence", "radio", { options: ["own", "rented"] }), field("own_proof", "Own proof", "file", { visible_when: { field_key: "residence", operator: "equals", value: "own" } }), field("rent_proof", "Rental agreement", "pdf", { visible_when: { field_key: "residence", operator: "equals", value: "rented" } }), field("note", "Custom note", "text"), field("hidden", "Hidden internal preview field", "text", { hidden: true })] };
describe("Owner KYC form preview", () => {
  it("evaluates residence conditions without enabling private uploads", async () => {
    render(<KycFormPreview form={form} />);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /Residence/ }), "own");
    expect(screen.getByLabelText("Preview Own proof")).toBeDisabled();
    expect(screen.queryByLabelText("Preview Rental agreement")).not.toBeInTheDocument();
    await userEvent.selectOptions(screen.getByRole("combobox", { name: /Residence/ }), "rented");
    expect(screen.getByLabelText("Preview Rental agreement")).toBeDisabled();
    expect(screen.queryByLabelText("Preview Own proof")).not.toBeInTheDocument();
  });
  it("allows transient preview values and keeps hidden fields absent", async () => {
    render(<KycFormPreview form={form} />);
    const note = screen.getByLabelText("Custom note *");
    await userEvent.type(note, "Preview only"); expect(note).toHaveValue("Preview only");
    expect(note).not.toBeRequired();
    expect(screen.queryByLabelText(/Hidden internal/)).not.toBeInTheDocument();
  });
});
