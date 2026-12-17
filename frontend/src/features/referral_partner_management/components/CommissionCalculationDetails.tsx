import { useFinancialPolicy } from "@/features/customer/financialPolicyContext";
import { formatISTDateTime } from "@/shared/dateFormat";
import { money, type Ledger, type Posting } from "../financeApi";

export function CommissionCalculationDetails({posting,entry}:{posting:Posting;entry:Ledger}) {
  const policy=useFinancialPolicy();
  const approvedVisible=!policy || policy.show_approved_amount;
  const disbursedVisible=!policy || policy.show_disbursed_amount;
  const basis=posting.amount_basis === "approved_amount" ? "Approved Amount" : "Disbursed Amount";
  const approved=posting.approved_amount_minor ?? (posting.amount_basis === "approved_amount" ? posting.calculation_amount_minor : undefined);
  const calculation=posting.calculation_amount_minor ?? (posting.amount_basis !== "approved_amount" ? posting.eligible_amount_minor : undefined);
  const rate=`${posting.rate}${posting.calculation_type === "flat" ? " INR fixed" : "%"}`;
  return <section className="my-3 min-w-0 break-words border-t border-border pt-3" aria-label="Commission Calculation Details">
    <h3 className="font-semibold">Commission Calculation Details</h3>
    <dl className="mt-3 grid gap-3 sm:grid-cols-2">
      <div><dt>Customer Name</dt><dd>{posting.customer_name ?? entry.customer_name ?? "Customer record unavailable"}</dd></div>
      <div><dt>Partner Name</dt><dd>{posting.partner_name ?? entry.partner_name ?? "Partner record unavailable"}</dd></div>
      <div><dt>Application ID</dt><dd>{posting.application_code ?? entry.application_code ?? "Application record unavailable"}</dd></div>
      <div><dt>Product Name</dt><dd>{posting.product_name ?? entry.product_name ?? "Product record unavailable"}</dd></div>
      <div><dt>Commission Rule</dt><dd>{posting.rule_name ?? entry.commission_rule_name ?? "Rule record unavailable"} · Version {posting.rule_version}</dd></div>
      <div><dt>Calculation Basis</dt><dd>{basis}</dd></div>
      {approvedVisible && approved != null && <div><dt>Approved Amount</dt><dd>{money(approved)}</dd></div>}
      {disbursedVisible && posting.eligible_amount_minor != null && <div><dt>Disbursed Amount</dt><dd>{money(posting.eligible_amount_minor)}</dd></div>}
      <div><dt>Commission Rate</dt><dd>{rate}</dd></div>
      <div><dt>Calculated Commission</dt><dd>{money(posting.amount_minor)}</dd></div>
      <div><dt>Calculation Date</dt><dd>{formatISTDateTime(posting.calculated_at)}</dd></div>
      <div><dt>Commission Status</dt><dd>{entry.commission_status_label ?? "Pending Approval"}</dd></div>
      <div><dt>Payment Status</dt><dd>{entry.payment_status_label ?? "Unpaid"}</dd></div>
    </dl>
    {calculation != null && (posting.amount_basis === "approved_amount" ? approvedVisible : disbursedVisible) && <p className="mt-3">Calculation explanation: {posting.calculation_type === "flat" ? `Fixed commission → ${money(posting.amount_minor)}` : `${money(calculation)} × ${rate} → ${money(posting.amount_minor)}`} (recorded result after applicable rule limits).</p>}
  </section>;
}
