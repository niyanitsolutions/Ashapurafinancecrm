import { apiBlob, apiRequest, apiRequestRaw } from "@/shared/api/client";

export interface FinancialRule {
  id: string; label: string; partner_id: string | null; product_id: string | null; partner_name?:string; product_name?:string; amount_basis?:"approved_amount"|"disbursed_amount";
  calculation_type: "percentage" | "flat"; rate_or_amount: string; effective_from: string;
  effective_until: string | null; terms: string; status: string; rule_version: number; superseded_at?: string;
}
export interface Posting { customer_name?:string; partner_name?:string; product_name?:string; application_code?:string; rule_name?:string; approved_amount_minor?:number|null; amount_basis?:"approved_amount"|"disbursed_amount"; calculation_amount_minor?:number; calculation_type?:string; posting_id: string; event_id: string; amount_minor: number; eligible_amount_minor?: number; rate: string; rule_id: string; rule_version: number; calculated_at: string; application_id: string; product_id: string }
export interface Payment { payment_id: string; amount_minor: number; reference: string; method: string; payment_date: string }
export interface Ledger {
  application_code?:string; commission_rule_name?:string; commission_status_label?:string; payment_status_label?:string;
  id: string; case_id: string; partner_id: string; version: number; partner_name?:string; product_name?:string; customer_name?:string; portal_ledger?: boolean;
  earned_minor?: number; approved_minor?: number; paid_minor?: number; on_hold?: boolean;
  commission_amount: number; status: string; postings?: Posting[]; payments?: Payment[];
  decisions?: { action: string; amount_minor: number; created_at: string; reason?: string }[];
}
export const money = (value = 0) => (value / 100).toLocaleString("en-IN", { style: "currency", currency: "INR" });
export const financialRules = (owner: boolean, page: number) => apiRequestRaw<FinancialRule[]>(`/referral-partners/${owner ? "portal" : "me"}/financial-rules?page=${page}&page_size=20`);
export const financialLedger = (owner: boolean, page: number) => apiRequestRaw<Ledger[]>(`/referral-partners/${owner ? "portal" : "me"}/ledger?page=${page}&page_size=20`, {cache:"no-store"});
export const publishFinancialRule = (body: Record<string, unknown>) => apiRequest<FinancialRule>("/referral-partners/portal/financial-rules", { method: "POST", body: JSON.stringify(body) });
export const financialAction = (entry: Ledger, body: Record<string, unknown>, payment = false) => apiRequest<Ledger>(`/referral-partners/portal/ledger/${entry.id}/${payment ? "payments" : "action"}`, { method: "POST", body: JSON.stringify({ ...body, version: entry.version }) });
export async function downloadCommissionStatement(id: string) {
  const blob = await apiBlob(`/referral-partners/me/ledger/${id}/statement`);
  const url = URL.createObjectURL(blob); const link = document.createElement("a");
  link.href = url; link.download = "commission-statement.csv"; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
}
