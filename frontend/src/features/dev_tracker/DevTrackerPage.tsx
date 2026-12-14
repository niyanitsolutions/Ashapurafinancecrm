import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { FormField } from "@/components/forms/FormField";
import { SelectField } from "@/components/forms/SelectField";
import { TextareaField } from "@/components/forms/TextareaField";
import "./dev-tracker.css";
import { Drawer } from "@/components/overlays/Drawer";
import { Modal } from "@/components/overlays/Modal";
import { Pagination } from "@/components/tables/Pagination";
import { usePermissions } from "@/features/access_control/usePermissions";
import { useAuth } from "@/features/auth/useAuth";
import { formatISTDate, formatISTDateTime } from "@/shared/dateFormat";
import { Icon } from "@/theme/icons";
import * as api from "./api";
import type { Person, Stage, StageType, Task } from "./api";

const stageEntries = Object.entries(api.stages) as [StageType, string][];
const date = (value: string | null) => value ? formatISTDate(value) : "—";
const iso = (value: string | null) => value?.slice(0, 10) ?? "";
const message = (error: unknown) => error instanceof Error ? error.message : "Unable to save. Please retry.";
const successful = (status: string) => ["Completed", "Approved"].includes(status);
const canStage = (can: (key: string, action: string) => boolean, type: StageType) => can(`dev_tracker:${type}`, type.endsWith("approval") ? "approve" : "edit");
const palette: Record<string, string> = {
  "Not Started": "bg-slate-200 text-slate-800", Pending: "bg-amber-200 text-amber-950",
  "In Progress": "bg-blue-700 text-white", Completed: "bg-green-700 text-white", Approved: "bg-green-700 text-white",
  Failed: "bg-red-700 text-white", Rejected: "bg-red-700 text-white", "On Hold": "bg-orange-200 text-orange-950",
  "Pending Approval": "bg-amber-700 text-white",
};
function Badge({ status }: { status: string }) { return <span className={`inline-block rounded-md px-2 py-0.5 text-xs font-semibold ${palette[status] ?? palette.Pending}`}>{status}</span>; }

export function DevTrackerPage() {
  const { can, loading } = usePermissions();
  const { userId } = useAuth();
  const cache = useQueryClient();
  const [params, setParams] = useSearchParams();
  const allowed = !loading && can("dev_tracker:tasks", "view");
  const query = params.toString();
  const tasks = useQuery({ queryKey: ["dev-tracker", userId, query], queryFn: () => api.listTasks(query), enabled: allowed, retry: false });
  const [taskForm, setTaskForm] = useState<Task | "new" | null>(null);
  const [stageForm, setStageForm] = useState<{ task: Task; stage: Stage } | null>(null);
  const employees = useQuery({ queryKey: ["dev-tracker-people", userId], queryFn: api.people, enabled: allowed && !!stageForm, retry: false });
  const [panel, setPanel] = useState<{ task: Task; stage?: Stage } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [includeHistory, setIncludeHistory] = useState(false);
  const refresh = () => cache.invalidateQueries({ queryKey: ["dev-tracker"] });
  function filter(key: string, value: string) { const next = new URLSearchParams(params); if (value) next.set(key, value); else next.delete(key); if (key === "developer_name") next.delete("developer_id"); if (key !== "page") next.delete("page"); setParams(next); }
  const page = Math.max(1, Number(params.get("page")) || 1);
  const size = Math.max(1, Number(params.get("page_size")) || 20);
  async function download(format: "xlsx" | "pdf") {
    setExporting(true); setError(null);
    try { await api.exportTasks(query, format, includeHistory); } catch (caught) { setError(message(caught)); } finally { setExporting(false); }
  }
  return <section className="dev-tracker min-w-0 bg-background p-4 sm:p-5 lg:px-6" aria-label="Development task tracker">
    {allowed && <div className="dev-tracker-toolbar">
      <div aria-label="Task views" className="flex flex-wrap gap-2">{[["all", "All", "total"], ["in_progress", "In Progress", "in_progress"], ["completed", "Completed", "completed"], ["pending", "Pending", "pending"]].map(([tab, label, count]) => <Button size="sm" key={tab} variant={(params.get("tab") ?? "all") === tab ? "primary" : "secondary"} aria-pressed={(params.get("tab") ?? "all") === tab} onClick={() => filter("tab", tab)}>{label} ({tasks.data?.summary[count] ?? 0})</Button>)}</div>
      <div className="flex flex-wrap items-center gap-2">
        {can("dev_tracker:tasks", "export") && <><label className="flex items-center gap-1.5 text-xs"><input type="checkbox" checked={includeHistory} onChange={event => setIncludeHistory(event.target.checked)} /> Include comments &amp; activity</label><Button size="sm" variant="secondary" disabled={exporting} onClick={() => void download("xlsx")}>Export Excel</Button><Button size="sm" variant="secondary" disabled={exporting} onClick={() => void download("pdf")}>Export PDF</Button></>}
        {can("dev_tracker:tasks", "create") && <Button size="sm" icon={<Icon name="plus" />} onClick={() => setTaskForm("new")}>Add Item</Button>}
      </div>
    </div>}
    <ErrorBanner message={error ?? (tasks.error ? message(tasks.error) : employees.error ? message(employees.error) : null)} />
    {loading ? <p role="status">Loading permissions…</p> : !allowed ? <p role="alert">Dev Tracker access is not granted.</p> : <>
      <div className="dev-tracker-summary">{[["total", "Total Tasks"], ["in_progress", "In Progress"], ["pending_approval", "Pending Approval"], ["overdue", "Overdue"], ["completed", "Completed"]].map(([key, label]) => <article key={key} className="flex items-center justify-between gap-2 rounded-lg border border-border bg-card px-3 py-2"><p className="text-xs text-textSecondary">{label}</p><p aria-label={label + " count"} className="text-lg font-semibold">{tasks.data ? tasks.data.summary[key] ?? 0 : "—"}</p></article>)}</div>
      <div className="my-3 rounded-xl border border-border bg-card p-3">
        <div className="dev-tracker-filters"><FormField label="Search task name" value={params.get("search") ?? ""} onChange={event => filter("search", event.target.value)} /><FormField label="Developer" type="text" maxLength={200} placeholder="Type a full or partial name" value={params.get("developer_name") ?? tasks.data?.items.find(task => task.developer_id === params.get("developer_id"))?.developer_name ?? ""} onChange={event => filter("developer_name", event.target.value)} /><SelectField label="Overall task status" value={params.get("status") ?? ""} options={[{ value: "", label: "All statuses" }, ...api.overallStatuses.map(value => ({ value, label: value }))]} onChange={event => filter("status", event.target.value)} /><FormField label="Due date from" type="date" value={params.get("date_from") ?? ""} onChange={event => filter("date_from", event.target.value)} /><FormField label="Due date to" type="date" value={params.get("date_to") ?? ""} onChange={event => filter("date_to", event.target.value)} /><label className="flex min-h-10 items-center gap-2 whitespace-nowrap text-sm"><input type="checkbox" checked={params.get("overdue") === "true"} onChange={event => filter("overdue", event.target.checked ? "true" : "")} /> Overdue only</label></div>
        <Button variant="ghost" onClick={() => setParams({})}>Clear filters</Button>
      </div>
      {tasks.isFetching && <p role="status" className="my-4">Loading development tasks…</p>}
      {tasks.isError && <Button variant="secondary" onClick={() => void tasks.refetch()}>Retry loading tasks</Button>}
      <div className="mt-3 max-w-full overflow-x-auto rounded-xl border border-border bg-card"><table className="dev-tracker-table w-full min-w-[1000px] text-left text-sm"><thead className="bg-background"><tr>{["#", "Name", ...Object.values(api.stages), "Actions"].map(label => <th key={label} scope="col" className="px-3 py-2.5 font-semibold">{label}</th>)}</tr></thead><tbody>{tasks.data?.items.map((task, index) => <tr key={task.id} className="border-t border-border align-top"><td className="px-3 py-2.5">{(page - 1) * size + index + 1}</td><td className="w-[190px] max-w-[240px] [overflow-wrap:anywhere] px-3 py-2.5"><p className="dev-tracker-task-title break-words font-semibold">{task.name}</p><p className="dev-tracker-developer text-xs text-textSecondary">{task.developer_name || "Unassigned"}</p><Badge status={task.overall_status} /></td>{stageEntries.map(([type, label]) => {
        const stage = task.stages.find(item => item.type === type);
        return <td key={type} className="px-3 py-2.5">{stage && <div className="dev-tracker-stage"><Badge status={stage.status} /><div className="dev-tracker-stage-dates text-textSecondary"><p>Due: {date(stage.due_date)}</p><p>Done: {date(stage.completed_date)}</p></div><div className="dev-tracker-stage-actions"><button type="button" className="dev-tracker-comment-button flex items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2 text-xs font-medium text-blue-800 hover:bg-blue-100" aria-label={`${label} comments for ${task.name}`} onClick={() => setPanel({ task, stage })}>Comments: {stage.comment_count}</button>{canStage(can, type) && <Button size="sm" className="dev-tracker-compact-button border-primary/40 bg-primary/10" variant="secondary" aria-label={`Edit ${label} for ${task.name}`} onClick={() => setStageForm({ task, stage })}>{type.endsWith("approval") ? "Review" : "Update"}</Button>}</div></div>}</td>;
      })}<td className="dev-tracker-row-actions px-3 py-2.5"><Button size="sm" className="dev-tracker-compact-button" variant="secondary" onClick={() => setPanel({ task })}>Activity</Button>{can("dev_tracker:tasks", "edit") && <Button size="sm" className="dev-tracker-compact-button" variant="secondary" onClick={() => setTaskForm(task)}>Edit task</Button>}</td></tr>)}</tbody></table>{tasks.data?.total === 0 && <p className="p-8 text-center text-textSecondary">No development tasks match these filters.</p>}</div>
      <Pagination page={page} pageSize={size} totalItems={tasks.data?.total ?? 0} totalPages={Math.max(1, Math.ceil((tasks.data?.total ?? 0) / size))} onPageChange={value => filter("page", String(value))} onPageSizeChange={value => filter("page_size", String(value))} />
    </>}
    {taskForm && <TaskForm record={taskForm === "new" ? undefined : taskForm} onClose={() => setTaskForm(null)} onSaved={() => { setTaskForm(null); void refresh(); }} />}
    {stageForm && <StageForm {...stageForm} people={employees.data ?? []} onClose={() => setStageForm(null)} onSaved={() => { setStageForm(null); void refresh(); }} />}
    {panel && <HistoryPanel key={`${panel.task.id}:${panel.stage?.type ?? "activity"}`} task={panel.task} stage={panel.stage} writable={can("dev_tracker:comments", "create")} onClose={() => setPanel(null)} onComment={() => void refresh()} />}
  </section>;
}

function TaskDueDate({ label, value, onChange, required }: { label: string; value: string; onChange: (value: string) => void; required?: boolean }) {
  const container = useRef<HTMLDivElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  function openCalendar() {
    try { picker.current?.showPicker?.(); } catch { /* The native icon remains available if programmatic opening is unsupported. */ }
  }
  return <div ref={container} className="relative">
    <FormField label={label} type="date" className="pr-14" required={required} onClick={openCalendar} value={value} onChange={event => onChange(event.target.value)} />
    <div className="absolute right-1 top-8 flex h-9 w-10 items-center justify-center rounded-md text-primary focus-within:ring-2 focus-within:ring-primary/30">
      <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><rect x="3" y="5" width="18" height="16" rx="2" /><path d="M16 3v4M8 3v4M3 11h18" /></svg>
      <input ref={picker} type="date" aria-label={`Select ${label} from calendar`} title={`Select ${label} from calendar`} value={value} className="absolute inset-0 h-full w-full cursor-pointer opacity-0" onClick={openCalendar} onChange={event => {
        container.current?.querySelector<HTMLInputElement>('input[type="text"]')?.setCustomValidity("");
        onChange(event.target.value);
      }} />
    </div>
  </div>;
}

function TaskForm({ record, onClose, onSaved }: { record?: Task; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(record?.name ?? ""); const [description, setDescription] = useState(record?.description ?? "");
  const [developer, setDeveloper] = useState(record?.developer_name ?? ""); const [dates, setDates] = useState<Record<string, string>>({});
  const [key] = useState(() => crypto.randomUUID()); const [busy, setBusy] = useState(false); const lock = useRef(false); const [error, setError] = useState<string | null>(null);
  async function submit(event: FormEvent) { event.preventDefault(); if (lock.current) return; lock.current = true; setBusy(true); setError(null); try {
    await api.saveTask({ name, description, developer_name: developer, ...(record ? { version: record.version } : { request_key: key, due_dates: Object.fromEntries(Object.entries(dates).map(([type, value]) => [type, value || null])) }) }, record?.id); onSaved(); } catch (caught) { setError(message(caught)); } finally { lock.current = false; setBusy(false); } }
  return <Modal solid open title={record ? "Edit development task" : "Add development task"} size="lg" onClose={() => { if (!busy) onClose(); }}><form onSubmit={submit}><ErrorBanner message={error} /><FormField label="Task Name" required maxLength={200} value={name} onChange={event => setName(event.target.value)} /><TextareaField label="Description" value={description} maxLength={10000} onChange={event => setDescription(event.target.value)} /><FormField label="Assigned Developer / Responsible Person" type="text" maxLength={200} autoComplete="off" placeholder="Type any developer or responsible person name" value={developer} onChange={event => setDeveloper(event.target.value)} />{!record && <div className="grid gap-x-4 sm:grid-cols-2">{stageEntries.map(([type, label]) => <TaskDueDate key={type} label={`${label} Due Date`} value={dates[type] ?? ""} onChange={value => setDates(old => ({ ...old, [type]: value }))} />)}</div>}<div className="flex flex-wrap gap-3"><Button variant="secondary" disabled={busy} onClick={onClose}>Cancel</Button><Button type="submit" loading={busy}>Save task</Button></div></form></Modal>;
}

function StageForm({ task, stage, people, onClose, onSaved }: { task: Task; stage: Stage; people: Person[]; onClose: () => void; onSaved: () => void }) {
  const [status, setStatus] = useState(stage.status); const [due, setDue] = useState(iso(stage.due_date)); const [completed, setCompleted] = useState(iso(stage.completed_date)); const [responsible, setResponsible] = useState(stage.responsible_id ?? ""); const [clear, setClear] = useState(false);
  const [busy, setBusy] = useState(false); const lock = useRef(false); const [error, setError] = useState<string | null>(null);
  async function submit(event: FormEvent) { event.preventDefault(); if (lock.current) return; lock.current = true; setBusy(true); setError(null); try { await api.saveStage(task.id, stage.type, { status, due_date: due || null, completed_date: completed || null, responsible_id: responsible || null, clear_completed_date: clear, version: stage.version }); onSaved(); } catch (caught) { setError(message(caught)); } finally { lock.current = false; setBusy(false); } }
  return <Modal solid open title={`Edit ${api.stages[stage.type]}`} description={task.name} onClose={() => { if (!busy) onClose(); }}><form onSubmit={submit}><ErrorBanner message={error} /><SelectField label="Status" options={api.statuses.map(value => ({ value, label: value }))} value={status} onChange={event => setStatus(event.target.value)} /><TaskDueDate label="Due Date" value={due} onChange={setDue} /><TaskDueDate label="Completed Date" required={successful(status)} value={completed} onChange={setCompleted} /><SelectField label="Responsible Person" value={responsible} options={[{ value: "", label: "Unassigned" }, ...people.map(person => ({ value: person.id, label: person.name }))]} onChange={event => setResponsible(event.target.value)} />{stage.completed_date && <label className="mb-4 flex items-center gap-2 text-sm"><input type="checkbox" checked={clear} onChange={event => { setClear(event.target.checked); setCompleted(event.target.checked ? "" : iso(stage.completed_date)); }} /> Explicitly clear the saved completion date</label>}<div className="flex flex-wrap gap-3"><Button variant="secondary" disabled={busy} onClick={onClose}>Cancel</Button><Button loading={busy} type="submit">Save stage</Button></div></form></Modal>;
}

function HistoryPanel({ task, stage, writable, onClose, onComment }: { task: Task; stage?: Stage; writable: boolean; onClose: () => void; onComment: () => void }) {
  const [page, setPage] = useState(1); const [text, setText] = useState(""); const [key, setKey] = useState(() => crypto.randomUUID()); const [busy, setBusy] = useState(false); const lock = useRef(false); const [error, setError] = useState<string | null>(null);
  const { userId } = useAuth();
  const history = useQuery<api.Timeline<api.Comment | api.Activity>>({ queryKey: ["dev-tracker-history", userId, task.id, stage?.type, page], queryFn: () => stage ? api.comments(task.id, stage.type, page) : api.activity(task.id, page), retry: false });
  async function submit(event: FormEvent) { event.preventDefault(); if (!stage || lock.current) return; lock.current = true; setBusy(true); setError(null); try { await api.addComment(task.id, stage.type, { text, request_key: key }); setText(""); setKey(crypto.randomUUID()); setPage(1); await history.refetch(); onComment(); } catch (caught) { setError(message(caught)); } finally { lock.current = false; setBusy(false); } }
  return <Drawer open title={stage ? "Comments history" : "Task activity"} description={`${task.name}${stage ? ` · ${api.stages[stage.type]}` : ""}`} onClose={() => { if (!busy) onClose(); }}><div className="min-w-0"><ErrorBanner message={error ?? (history.error ? message(history.error) : null)} />{history.isFetching && <p role="status">Loading history…</p>}{history.isError && <Button variant="secondary" onClick={() => void history.refetch()}>Retry history</Button>}{stage && writable && <form onSubmit={submit}><TextareaField label="New comment" required maxLength={10000} value={text} onChange={event => setText(event.target.value)} /><Button type="submit" loading={busy}>Add Comment</Button></form>}<p className="my-4 text-xs text-textSecondary">Latest first · India Standard Time</p>{history.data?.total === 0 && <p>No history yet.</p>}<ol aria-label={stage ? "Stage comments" : "Activity timeline"} className="space-y-4">{history.data?.items.map(entry => <li key={entry.id} className="break-words rounded-lg border border-border bg-background p-4"><p className="text-sm font-semibold">{"author_name" in entry ? entry.author_name : entry.actor_name}</p><time className="text-xs text-textSecondary">{formatISTDateTime(entry.created_at)}</time>{"text" in entry ? <p className="mt-2 whitespace-pre-wrap">{entry.text}</p> : <><p className="mt-2 font-medium">{entry.action.replaceAll("_", " ")}</p>{entry.stage_id && <p className="text-xs">{api.stages[task.stages.find(item => item.id === entry.stage_id)?.type ?? "development"]}</p>}<p className="mt-1 whitespace-pre-wrap text-xs">{JSON.stringify(entry.before)} → {JSON.stringify(entry.after)}</p></>}</li>)}</ol><Pagination page={page} pageSize={50} totalItems={history.data?.total ?? 0} totalPages={Math.max(1, Math.ceil((history.data?.total ?? 0) / 50))} onPageChange={setPage} /></div></Drawer>;
}
