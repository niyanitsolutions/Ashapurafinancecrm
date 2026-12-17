import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PartnerFinancialLedgerPage } from "./PartnerFinancialLedgerPage";

const mocks = vi.hoisted(() => ({ ledger: vi.fn(), action: vi.fn(), statement: vi.fn(), request: vi.fn() }));
vi.mock("@/shared/api/client", async importOriginal => ({ ...await importOriginal<typeof import("@/shared/api/client")>(), apiRequest: mocks.request }));
vi.mock("../financeApi", async importOriginal => ({ ...await importOriginal<typeof import("../financeApi")>(), financialLedger: mocks.ledger, financialAction: mocks.action, downloadCommissionStatement: mocks.statement }));
const entry = { id: "ledger-1", case_id: "case-1", application_code: "AFS-APP-000021", partner_id: "partner-1", version: 4, portal_ledger: true, earned_minor: 1500000, approved_minor: 1200000, paid_minor: 500000, on_hold: false, commission_amount: 15000, status: "pending", postings: [{ posting_id: "post-1", event_id: "disbursement-1", amount_minor: 1500000, eligible_amount_minor: 50000000, rate: "3", rule_id: "rule-1", rule_version: 2, calculated_at: "2026-12-01T10:00:00Z", application_id: "app-1", product_id: "product-1" }], payments: [{ payment_id: "pay-1", amount_minor: 500000, reference: "BANK-REF-1", method: "bank_transfer", payment_date: "2026-12-02T10:00:00Z" }], decisions: [] };
beforeEach(() => { vi.clearAllMocks(); mocks.ledger.mockResolvedValue({ data: [entry], meta: { pagination: { total: 1 } } }); mocks.action.mockResolvedValue(entry); mocks.statement.mockResolvedValue(undefined); });

it("keeps calculation details expanded when a visibility change revalidates the ledger",async()=>{
  render(<MemoryRouter><PartnerFinancialLedgerPage/></MemoryRouter>);
  const summary=await screen.findByText("Commission calculation details");
  const details=summary.closest("details")!;
  details.open=true;
  fireEvent(window,new Event("afs-financial-visibility-changed"));
  await waitFor(()=>expect(mocks.ledger).toHaveBeenCalledTimes(2));
  expect(summary.closest("details")).toBe(details);
  expect(details.open).toBe(true);
});

describe("Event-based Partner ledger", () => {
  it("keeps Partner statements read-only and offers their authorized download", async () => {
    render(<MemoryRouter><PartnerFinancialLedgerPage /></MemoryRouter>);
    await screen.findByRole("heading",{name:"AFS-APP-000021"});
    expect(mocks.ledger).toHaveBeenCalledWith(false, 1);
    expect(screen.queryByRole("button", { name: "Record Confirmed Payment" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve Pending Balance" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Download Statement" }));
    expect(mocks.statement).toHaveBeenCalledWith("ledger-1");
  });
  it("requires payment confirmation and submits the ledger version and a stable request key", async () => {
    mocks.request.mockResolvedValue({version:entry.version,outstanding_minor:700000,paid_minor:entry.paid_minor,earned_minor:entry.earned_minor,on_hold:false,beneficiary:{account_holder:"Synthetic Partner",bank_name:"Synthetic Bank",masked_account_number:"****9012",ifsc:"SBIN0000001",upi_id:null,upi_qr:null,bank_qr:null,bank_qr_unavailable_reason:"Provider unavailable",upi_qr_unavailable_reason:"UPI missing"}});
    render(<MemoryRouter><PartnerFinancialLedgerPage owner /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "Record Confirmed Payment" }));
    expect(await screen.findByDisplayValue("7000.00")).toBeVisible();
    await userEvent.selectOptions(screen.getByLabelText("Payment Type"),"partial");
    await userEvent.clear(screen.getByLabelText("Payment Amount (INR)"));
    await userEvent.type(screen.getByLabelText("Payment Amount (INR)"), "1000");
    await userEvent.type(screen.getByLabelText("Bank / Payment Reference"), "BANK-REF-2");
    const date = screen.getByLabelText("Payment Date");
    const { fireEvent } = await import("@testing-library/react");
    fireEvent.change(date, { target: { value: "2026-12-02T10:00" } });
    await userEvent.click(screen.getByLabelText(/I confirm that payment was completed/));
    await userEvent.click(screen.getByRole("button", { name: "Confirm and Record" }));
    await waitFor(() => expect(mocks.action).toHaveBeenCalledWith(entry, expect.objectContaining({ amount: "1000", reference: "BANK-REF-2", confirmed: true, request_key: expect.any(String) }), true));
  });
  it("disables payments while on hold", async () => {
    mocks.ledger.mockResolvedValue({ data: [{ ...entry, on_hold: true }], meta: null });
    render(<MemoryRouter><PartnerFinancialLedgerPage owner /></MemoryRouter>);
    expect(await screen.findByRole("button", { name: "Record Confirmed Payment" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Release Hold" })).toBeInTheDocument();
  });
  it("records one confirmed transfer with explicit allocations across selected ledgers", async () => {
    mocks.ledger.mockResolvedValue({ data: [entry, { ...entry, id: "ledger-2", case_id: "case-2" }], meta: null }); mocks.request.mockResolvedValue({ batch_id: "batch" });
    render(<MemoryRouter><PartnerFinancialLedgerPage owner /></MemoryRouter>);
    const choices = await screen.findAllByRole("checkbox", { name: "Include in grouped payment" });
    for (const choice of choices) await userEvent.click(choice);
    await userEvent.click(screen.getByRole("button", { name: "Record One Payment Across Selected Ledgers" }));
    await userEvent.type(screen.getByLabelText("Payment Amount (INR)"), "14000");
    await userEvent.type(screen.getByLabelText("Bank / Payment Reference"), "BANK-BATCH-1");
    const { fireEvent } = await import("@testing-library/react"); fireEvent.change(screen.getByLabelText("Payment Date"), { target: { value: "2026-12-02T10:00" } });
    await userEvent.click(screen.getByLabelText(/I confirm that payment was completed/)); await userEvent.click(screen.getByRole("button", { name: "Confirm and Record" }));
    await waitFor(() => expect(mocks.request).toHaveBeenCalled());
    expect(mocks.request.mock.calls[0][0]).toBe("/referral-partners/portal/payments");
    const body = JSON.parse(mocks.request.mock.calls[0][1].body);
    expect(body.allocations).toEqual([{ entry_id: "ledger-1", version: 4, amount: "7000.00" }, { entry_id: "ledger-2", version: 4, amount: "7000.00" }]);
    expect(body.confirmed).toBe(true);
  });
});

it("shows customer/product names and the immutable calculation basis",async()=>{
 mocks.ledger.mockResolvedValue({data:[{...entry,partner_name:"P1",customer_name:"Customer One",product_name:"Personal Loan",postings:[{...entry.postings[0],amount_basis:"approved_amount",calculation_amount_minor:50000000,eligible_amount_minor:40000000,rate:"1",amount_minor:500000}]}]});
 render(<MemoryRouter><PartnerFinancialLedgerPage owner/></MemoryRouter>);await screen.findByText("Partner: P1");expect(screen.getByText("Customer: Customer One | Product: Personal Loan")).toBeVisible();await userEvent.click(screen.getByText("Commission calculation details"));expect(screen.getByText("Commission Rate").nextElementSibling).toHaveTextContent("1%"); expect(screen.getByText("Calculation Basis").nextElementSibling).toHaveTextContent("Approved Amount"); expect(screen.queryByText("case-1")).not.toBeInTheDocument(); expect(screen.queryByText("disbursement-1")).not.toBeInTheDocument();expect(screen.queryByText(/Product product-1/)).not.toBeInTheDocument();
});
it("handles unavailable product relationships without exposing an internal ID",async()=>{render(<MemoryRouter><PartnerFinancialLedgerPage/></MemoryRouter>);await screen.findByText(/Product: Unavailable product/);expect(screen.queryByText(/Product product-1/)).not.toBeInTheDocument();});
