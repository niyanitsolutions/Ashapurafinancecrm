import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { NAV_SECTIONS } from "@/components/layout/navConfig";
import { DevTrackerPage } from "./DevTrackerPage";
import * as api from "./api";
import type { Task } from "./api";

const mocks = vi.hoisted(() => ({ list: vi.fn(), people: vi.fn(), save: vi.fn(), stage: vi.fn(), comments: vi.fn(), add: vi.fn(), activity: vi.fn(), export: vi.fn(), can: vi.fn(), loading: false }));
vi.mock("@/features/auth/useAuth", () => ({ useAuth: () => ({ userId: "owner" }) }));
vi.mock("@/features/access_control/usePermissions", () => ({ usePermissions: () => ({ can: mocks.can, loading: mocks.loading }) }));
vi.mock("./api", async original => ({ ...await original<typeof import("./api")>(), listTasks: mocks.list, people: mocks.people, saveTask: mocks.save, saveStage: mocks.stage, comments: mocks.comments, addComment: mocks.add, activity: mocks.activity, exportTasks: mocks.export }));
let task: Task;
function mount(path = "/dev-tracker") { return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[path]}><DevTrackerPage /></MemoryRouter></QueryClientProvider>); }
beforeEach(() => {
  vi.clearAllMocks(); mocks.loading = false; mocks.can.mockReturnValue(true);
  task = { id: "task", name: "Customer Portal Development", description: "Original description", developer_id: "dev", developer_name: "Vijay", overall_status: "In Progress", version: 1, stages: Object.keys(api.stages).map((type, index) => ({ id: `stage${index}`, type: type as api.StageType, status: index === 0 ? "In Progress" : "Pending", due_date: "2026-12-12T00:00:00Z", completed_date: null, responsible_id: "dev", version: 1, comment_count: index === 1 ? 2 : 0 })) };
  mocks.list.mockResolvedValue({ items: [task], total: 1, summary: { total: 1, in_progress: 1, pending: 0, pending_approval: 0, overdue: 1, completed: 0 } });
  mocks.people.mockResolvedValue([{ id: "dev", name: "Vijay" }]); mocks.save.mockResolvedValue(task); mocks.stage.mockResolvedValue(task); mocks.add.mockResolvedValue({});
  mocks.comments.mockResolvedValue({ items: [{ id: "latest", text: "Latest testing comment", author_name: "Vijay", created_at: "2026-12-12T10:00:00Z" }, { id: "old", text: "First testing comment", author_name: "Reviewer", created_at: "2026-12-11T10:00:00Z" }], total: 2 });
  mocks.activity.mockResolvedValue({ items: [{ id: "event", action: "stage_status_changed", actor_name: "Owner", created_at: "2026-12-12T10:00:00Z", before: "Pending", after: "Approved", stage_id: "stage2" }], total: 1 });
});

it("adds the permission-backed navigation entry immediately below Daily Update", () => {
  const items = NAV_SECTIONS.flatMap(section => section.items);
  const daily = items.findIndex(item => item.label === "Daily Update");
  expect(items[daily + 1]).toMatchObject({ label: "Dev Tracker", to: "/dev-tracker", matchKey: "dev_tracker", icon: "tasks" });
});
it("renders real summary data and all five independent stage columns", async () => {
  mount(); await screen.findByText(task.name);
  expect(screen.getByLabelText("Total Tasks count")).toHaveTextContent("1");
  for (const label of Object.values(api.stages)) expect(screen.getByRole("columnheader", { name: label })).toBeVisible();
  expect(screen.getByRole("button", { name: /Unit Testing comments/ })).toHaveTextContent("Comments: 2");
  expect(within(screen.getByRole("table")).getByText("Vijay")).toBeVisible();
});
it("sends search, developer, status, overdue, dates and pagination without discarding filters", async () => {
  mount("/dev-tracker?search=Portal&page_size=1"); await screen.findByText(task.name);
  expect(mocks.list.mock.calls[0][0]).toContain("search=Portal");
  expect(screen.getByRole("textbox", { name: "Developer" })).not.toHaveAttribute("list");
  expect(screen.queryByRole("combobox", { name: "Developer" })).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Developer"), { target: { value: "vI" } });
  fireEvent.change(screen.getByLabelText("Overall task status"), { target: { value: "In Progress" } });
  fireEvent.click(screen.getByLabelText("Overdue only"));
  await waitFor(() => expect(mocks.list.mock.calls.at(-1)?.[0]).toContain("overdue=true"));
  expect(mocks.list.mock.calls.at(-1)?.[0]).toContain("search=Portal");
  expect(mocks.list.mock.calls.at(-1)?.[0]).toContain("developer_name=vI");
});
it("creates one task with five independent initial due dates and a request key", async () => {
  mount(); fireEvent.click(await screen.findByRole("button", { name: "Add Item" }));
  const form = screen.getByRole("dialog", { name: "Add development task" });
  fireEvent.change(within(form).getByLabelText("Task Name"), { target: { value: "New module" } });
  fireEvent.change(within(form).getByLabelText("Development Due Date"), { target: { value: "10/12/2026" } });
  fireEvent.click(within(form).getByRole("button", { name: "Save task" }));
  await waitFor(() => expect(mocks.save).toHaveBeenCalledWith(expect.objectContaining({ name: "New module", request_key: expect.any(String), due_dates: { development: "2026-12-10" } }), undefined));
  expect(mocks.save).toHaveBeenCalledTimes(1);
});
it("offers calendar selection alongside manual entry for every initial due date", async () => {
  mount(); fireEvent.click(await screen.findByRole("button", { name: "Add Item" }));
  const form = within(screen.getByRole("dialog", { name: "Add development task" }));
  fireEvent.change(form.getByLabelText("Task Name"), { target: { value: "Calendar task" } });
  for (const label of Object.values(api.stages)) {
    const manual = form.getByLabelText(`${label} Due Date`);
    const calendar = form.getByLabelText(`Select ${label} Due Date from calendar`);
    expect(calendar).toHaveAttribute("type", "date");
    fireEvent.change(manual, { target: { value: "invalid" } });
    fireEvent.change(calendar, { target: { value: "2026-12-20" } });
    expect(manual).toHaveValue("20/12/2026");
    expect(manual).toBeValid();
  }
  fireEvent.change(form.getByLabelText("Development Due Date"), { target: { value: "21/12/2026" } });
  expect(form.getByLabelText("Select Development Due Date from calendar")).toHaveValue("2026-12-21");
  fireEvent.click(form.getByRole("button", { name: "Save task" }));
  await waitFor(() => expect(mocks.save).toHaveBeenCalledWith(expect.objectContaining({ due_dates: {
    development: "2026-12-21", unit_testing: "2026-12-20", developer_approval: "2026-12-20", owner_approval: "2026-12-20", final_result: "2026-12-20",
  } }), undefined));
});
it.each(["Vijay", "External contractor", "  vIjAy  ", ""]) ("saves the exact independent responsible name %j without employee lookup", async value => {
  mocks.people.mockRejectedValue(new Error("Employee directory is unavailable"));
  mount(); await screen.findByText(task.name);
  fireEvent.click(screen.getByRole("button", { name: "Add Item" }));
  const form = screen.getByRole("dialog", { name: "Add development task" });
  const field = within(form).getByRole("textbox", { name: "Assigned Developer / Responsible Person" });
  expect(field).not.toHaveAttribute("list");
  expect(within(form).queryByRole("combobox", { name: "Assigned Developer / Responsible Person" })).not.toBeInTheDocument();
  fireEvent.change(within(form).getByLabelText("Task Name"), { target: { value: "Independent developer" } });
  fireEvent.change(field, { target: { value } });
  fireEvent.click(within(form).getByRole("button", { name: "Save task" }));
  await waitFor(() => expect(mocks.save).toHaveBeenCalledWith(expect.objectContaining({ developer_name: value }), undefined));
  expect(mocks.save.mock.calls[0][0]).not.toHaveProperty("developer_id");
  expect(mocks.people).not.toHaveBeenCalled();
});
it("displays and edits the stored name on legacy ID-based tasks without directory resolution", async () => {
  mocks.people.mockRejectedValue(new Error("Directory offline"));
  mount(); fireEvent.click(await screen.findByRole("button", { name: "Edit task" }));
  expect(screen.getByLabelText("Assigned Developer / Responsible Person")).toHaveValue("Vijay");
  fireEvent.click(screen.getByRole("button", { name: "Save task" }));
  await waitFor(() => expect(mocks.save).toHaveBeenCalledWith(expect.objectContaining({ developer_name: "Vijay", version: 1 }), "task"));
  expect(mocks.people).not.toHaveBeenCalled();
});
it.each(Object.entries(api.stages))("updates only the selected %s stage with its own version", async (type, label) => {
  mount(); fireEvent.click(await screen.findByRole("button", { name: `Edit ${label} for ${task.name}` }));
  const form = screen.getByRole("dialog", { name: `Edit ${label}` });
  fireEvent.change(within(form).getByLabelText("Status"), { target: { value: "Completed" } });
  expect(within(form).getByLabelText("Completed Date")).toBeRequired();
  fireEvent.change(within(form).getByLabelText("Completed Date"), { target: { value: "09/12/2026" } });
  fireEvent.click(within(form).getByRole("button", { name: "Save stage" }));
  await waitFor(() => expect(mocks.stage).toHaveBeenCalledWith("task", type, expect.objectContaining({ version: 1, status: "Completed", due_date: "2026-12-12", completed_date: "2026-12-09" })));
  expect(mocks.save).not.toHaveBeenCalled();
});
it("shows latest-first comments in the right panel and appends without replacing stage state", async () => {
  mount(); fireEvent.click(await screen.findByRole("button", { name: /Unit Testing comments/ }));
  const panel = screen.getByRole("dialog", { name: "Comments history" });
  await within(panel).findByText("Latest testing comment");
  expect(within(panel).getAllByRole("listitem")[0]).toHaveTextContent("Latest testing comment");
  expect(within(panel).getByText("First testing comment")).toBeVisible();
  fireEvent.change(within(panel).getByLabelText("New comment"), { target: { value: "Third historical comment" } });
  fireEvent.click(within(panel).getByRole("button", { name: "Add Comment" }));
  await waitFor(() => expect(mocks.add).toHaveBeenCalledWith("task", "unit_testing", { text: "Third historical comment", request_key: expect.any(String) }));
  expect(mocks.stage).not.toHaveBeenCalled();
});
it("renders activity independently from comments", async () => {
  mount(); fireEvent.click(await screen.findByRole("button", { name: "Activity" }));
  const panel = screen.getByRole("dialog", { name: "Task activity" });
  expect(await within(panel).findByText("stage status changed")).toBeVisible();
  expect(within(panel).getByText("Developer Approval")).toBeVisible();
  expect(within(panel).queryByRole("button", { name: "Add Comment" })).not.toBeInTheDocument();
});
it("hides approval and delivery editing when ordinary work editing is granted", async () => {
  mocks.can.mockImplementation((resource: string) => !["dev_tracker:developer_approval", "dev_tracker:owner_approval", "dev_tracker:final_result"].includes(resource));
  mount(); await screen.findByText(task.name);
  expect(screen.queryByRole("button", { name: /^Edit Owner Approval/ })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^Edit Developer Approval/ })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Edit Development for/ })).toBeVisible();
});
it("exports the active filters and explicitly requested history", async () => {
  mount("/dev-tracker?search=Portal");
  fireEvent.click(await screen.findByLabelText("Include comments & activity"));
  fireEvent.click(screen.getByRole("button", { name: "Export PDF" }));
  await waitFor(() => expect(mocks.export).toHaveBeenCalledWith("search=Portal", "pdf", true));
});
it("keeps typed values and shows an API save error", async () => {
  mocks.save.mockRejectedValue(new Error("Save was rejected")); mount();
  fireEvent.click(await screen.findByRole("button", { name: "Add Item" }));
  fireEvent.change(screen.getByLabelText("Task Name"), { target: { value: "Keep this draft" } });
  fireEvent.click(screen.getByRole("button", { name: "Save task" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Save was rejected");
  expect(screen.getByLabelText("Task Name")).toHaveValue("Keep this draft");
});
it("shows loading and denied states without requesting inaccessible records", async () => {
  mocks.loading = true; const first = mount(); expect(screen.getByRole("status")).toHaveTextContent("Loading permissions"); expect(mocks.list).not.toHaveBeenCalled(); first.unmount();
  mocks.loading = false; mocks.can.mockReturnValue(false); mount(); expect(screen.getByRole("alert")).toHaveTextContent("not granted"); expect(mocks.list).not.toHaveBeenCalled();
});
it("shows list errors and an empty state with a contained scrollable table", async () => {
  mocks.list.mockRejectedValueOnce(new Error("Network unavailable")); const first = mount();
  expect(await screen.findByRole("alert")).toHaveTextContent("Network unavailable"); first.unmount();
  mocks.list.mockResolvedValue({ items: [], total: 0, summary: {} }); mount();
  expect(await screen.findByText("No development tasks match these filters.")).toBeVisible();
  expect(screen.getByRole("table").parentElement).toHaveClass("overflow-x-auto", "max-w-full");
});

it("replaces the content heading with ordered live-count tabs while retaining filters and actions", async () => {
  mount("/dev-tracker?search=Portal&page=2"); await screen.findByText(task.name);
  expect(screen.queryByRole("heading", { name: "Dev Tracker" })).not.toBeInTheDocument();
  expect(screen.queryByText("Track development tasks, testing, approvals and final delivery.")).not.toBeInTheDocument();
  const views = screen.getByLabelText("Task views");
  expect(within(views).getAllByRole("button").map(button => button.textContent)).toEqual(["All (1)", "In Progress (1)", "Completed (0)", "Pending (0)"]);
  expect(within(views).getByRole("button", { name: "All (1)" })).toHaveAttribute("aria-pressed", "true");
  for (const [label, tab] of [["In Progress (1)", "in_progress"], ["Completed (0)", "completed"], ["Pending (0)", "pending"], ["All (1)", "all"]]) {
    fireEvent.click(within(views).getByRole("button", { name: label }));
    await waitFor(() => expect(mocks.list.mock.calls.at(-1)?.[0]).toContain(`tab=${tab}`));
    expect(mocks.list.mock.calls.at(-1)?.[0]).toContain("search=Portal");
  }
  for (const label of ["Search task name", "Developer", "Overall task status", "Due date from", "Due date to", "Overdue only"]) expect(screen.getByLabelText(label)).toBeVisible();
  for (const label of ["Export Excel", "Export PDF", "Add Item", "Clear filters"]) expect(screen.getByRole("button", { name: label })).toBeVisible();
});
it.each(Object.entries(api.stages))("offers both calendars in %s without changing status or date payload format", async (type, label) => {
  const original = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "showPicker");
  const show = vi.fn(); Object.defineProperty(HTMLInputElement.prototype, "showPicker", { configurable: true, value: show });
  try {
    mount(); fireEvent.click(await screen.findByRole("button", { name: `Edit ${label} for ${task.name}` }));
    const form = within(screen.getByRole("dialog", { name: `Edit ${label}` }));
    fireEvent.click(form.getByLabelText("Due Date"));
    expect(show).toHaveBeenCalledTimes(1);
    fireEvent.change(form.getByLabelText("Select Due Date from calendar"), { target: { value: "2028-02-29" } });
    expect(form.getByLabelText("Due Date")).toHaveValue("29/02/2028");
    fireEvent.click(form.getByLabelText("Completed Date"));
    expect(show).toHaveBeenCalledTimes(2);
    fireEvent.change(form.getByLabelText("Select Completed Date from calendar"), { target: { value: "2028-03-01" } });
    expect(form.getByLabelText("Completed Date")).toHaveValue("01/03/2028");
    expect(form.getByLabelText("Status")).toHaveValue(task.stages.find(stage => stage.type === type)!.status);
    fireEvent.change(form.getByLabelText("Completed Date"), { target: { value: "" } });
    fireEvent.click(form.getByRole("button", { name: "Save stage" }));
    await waitFor(() => expect(mocks.stage).toHaveBeenCalledWith(task.id, type, expect.objectContaining({ due_date: "2028-02-29", completed_date: null, status: task.stages.find(stage => stage.type === type)!.status })));
  } finally {
    if (original) Object.defineProperty(HTMLInputElement.prototype, "showPicker", original);
    else Reflect.deleteProperty(HTMLInputElement.prototype, "showPicker");
  }
});

it("keeps every stage date, comment count and action visible in fully populated compact rows", async () => {
  task.overall_status = "Completed";
  task.stages = task.stages.map((stage, index) => ({ ...stage, status: "Completed", completed_date: "2026-12-12T00:00:00Z", comment_count: index + 1 }));
  mount(); await screen.findByText(task.name);
  const row = within(screen.getByRole("row", { name: new RegExp(task.name) }));
  expect(row.getAllByText("Due: 12/12/2026")).toHaveLength(5);
  expect(row.getAllByText("Done: 12/12/2026")).toHaveLength(5);
  for (const [index, label] of Object.values(api.stages).entries()) {
    expect(row.getByRole("button", { name: `${label} comments for ${task.name}` })).toHaveTextContent(`Comments: ${index + 1}`);
    expect(row.getByRole("button", { name: `Edit ${label} for ${task.name}` })).toBeVisible();
  }
  expect(row.getByRole("button", { name: "Activity" })).toBeVisible();
  expect(row.getByRole("button", { name: "Edit task" })).toBeVisible();
  expect(row.getByText(task.developer_name)).toBeVisible();
});
