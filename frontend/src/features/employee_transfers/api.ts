import { apiRequest } from "@/shared/api/client";
export const base = "/leads/employee-transfers";
export interface Ref {
    entity: "lead" | "application" | "daily";
    record_id: string;
    version?: number;
}
export interface Eligible extends Ref {
    requested_id: string;
    requested_entity: Ref["entity"];
    eligible: boolean;
    reason?: string;
    code?: string;
    name?: string;
}
export interface Transfer {
    id: string;
    entity: Ref["entity"];
    record_id: string;
    code: string;
    customer_name: string;
    direction: string;
    sender_name: string;
    recipient_name: string;
    created_at: string;
    accepted_at?: string;
    reason: string;
    status: string;
    sequence: number;
    can_update: boolean;
    can_transfer: boolean;
    source_module?: string;
    original_employee_id?: string;
    daily?: {
        customer_number?: string;
        loan_type?: string;
        bank?: string;
        status?: string;
        remarks?: string;
        due_date?: string;
        date?: string;
        reeligible_date?: string;
        employee_name?: string;
    };
    events?: {
        event: string;
        created_at: string;
    }[];
}
export const eligibility = (records: Ref[]) => apiRequest<Eligible[]>(`${base}/eligibility`, { method: "POST", body: JSON.stringify({ records }) });
export const refKey = (record: Ref) => `${record.entity}:${record.record_id}`;
export const refOnly = (record: Ref): Ref => ({ entity: record.entity, record_id: record.record_id, ...(record.version ? { version: record.version } : {}) });
