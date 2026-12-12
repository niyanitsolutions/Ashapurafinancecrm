import { apiBlob, apiRequest } from "@/shared/api/client";

export const stages = {
  development: "Development", unit_testing: "Unit Testing", developer_approval: "Developer Approval",
  owner_approval: "Owner Approval", final_result: "Final Result",
} as const;
export type StageType = keyof typeof stages;
export const statuses = ["Not Started", "Pending", "In Progress", "Completed", "Failed", "On Hold", "Rejected", "Approved"];
export const overallStatuses = ["Not Started", "In Progress", "Pending Approval", "Failed", "Rejected", "On Hold", "Completed"];
export interface Stage { id: string; type: StageType; status: string; due_date: string | null; completed_date: string | null; responsible_id: string | null; version: number; comment_count: number }
export interface Task { id: string; name: string; description: string; developer_id: string | null; developer_name: string; overall_status: string; version: number; stages: Stage[] }
export interface Person { id: string; name: string }
export interface Comment { id: string; text: string; author_id: string; author_name: string; created_at: string }
export interface Activity { id: string; action: string; stage_id: string | null; actor_name: string; created_at: string; before: unknown; after: unknown }
export interface List { items: Task[]; total: number; summary: Record<string, number> }
export interface Timeline<T> { items: T[]; total: number }
export const base = "/dev-tracker";
export const listTasks = (query: string) => apiRequest<List>(`${base}?${query}`);
export const people = () => apiRequest<Person[]>(`${base}/people`);
export const saveTask = (data: unknown, id?: string) => apiRequest<Task>(`${base}${id ? `/${id}` : ""}`, { method: id ? "PATCH" : "POST", body: JSON.stringify(data) });
export const saveStage = (task: string, stage: StageType, data: unknown) => apiRequest<Task>(`${base}/${task}/stages/${stage}`, { method: "PATCH", body: JSON.stringify(data) });
export const comments = (task: string, stage: StageType, page: number) => apiRequest<Timeline<Comment>>(`${base}/${task}/stages/${stage}/comments?page=${page}`);
export const addComment = (task: string, stage: StageType, data: unknown) => apiRequest<Timeline<Comment>>(`${base}/${task}/stages/${stage}/comments`, { method: "POST", body: JSON.stringify(data) });
export const activity = (task: string, page: number) => apiRequest<Timeline<Activity>>(`${base}/${task}/activity?page=${page}`);
export async function exportTasks(query: string, format: "xlsx" | "pdf", history: boolean) {
  const blob = await apiBlob(`${base}/export?${query}&format=${format}&include_history=${history}`);
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a"); link.href = url; link.download = `dev-tracker.${format}`; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
