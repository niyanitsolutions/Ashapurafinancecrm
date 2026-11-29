import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Button } from "@/components/buttons/Button";
import { getEmployee, listEmployees, updateEmployee } from "@/features/employee/api";
import { apiRequest } from "@/shared/api/client";

type Scope = { team_leads: string[] };

export function ReportingScopeEditor({ employeeId }: { employeeId: string }) {
  const path = `/employees/${employeeId}/reporting-scope`;
  const [search, setSearch] = useState("");
  const [draft, setDraft] = useState<string[] | null>(null);
  const current = useQuery({ queryKey: [path], queryFn: () => apiRequest<Scope>(path) });
  const membership = useQuery({ queryKey: ["reporting-membership", employeeId], queryFn: () => getEmployee(employeeId) });
  const [manager, setManager] = useState<string | null>(null);
  const saveMembership = useMutation({
    mutationFn: (id: string) => updateEmployee(employeeId, { reporting_manager_id: id || null }),
    onSuccess: async () => { await membership.refetch(); setManager(null); },
  });
  const choices = useQuery({
    queryKey: ["reporting-team-leads", search],
    queryFn: () => listEmployees({ status: "active", search, page_size: 25 }),
  });
  const save = useMutation({
    mutationFn: (team_leads: string[]) => apiRequest<Scope>(path, { method: "PUT", body: JSON.stringify({ team_leads }) }),
    onSuccess: async () => { await current.refetch(); setDraft(null); },
  });
  const selected = draft ?? current.data?.team_leads ?? [];
  return <section className="space-y-3 rounded-card border border-border bg-card p-4">
    <h2 className="font-semibold">Team Operations reporting scope</h2>
    <p className="text-sm">A reporting team includes its lead and direct reports. Module permissions still apply.</p>
    {(current.error || choices.error || save.error || saveMembership.error || membership.error) &&
      <p role="alert">{(current.error || choices.error || save.error || saveMembership.error || membership.error)?.message}</p>}
    {current.isPending && <p role="status">Loading reporting scope…</p>}
    {current.data && <>
      <label className="block text-sm">Find a team lead
        <input className="ml-2 rounded border border-border p-2" value={search} onChange={event => setSearch(event.target.value)} />
      </label>
      {membership.data && <div className="flex flex-wrap items-end gap-2">
        <label className="grid gap-1 text-sm">This employee reports to
          <select className="rounded border border-border p-2" value={manager ?? membership.data.reporting_manager_id ?? ""}
            onChange={event => setManager(event.target.value)}>
            <option value="">No reporting manager</option>
            {membership.data.reporting_manager_id && !choices.data?.data.some(row => row.id === membership.data?.reporting_manager_id) &&
              <option value={membership.data.reporting_manager_id}>Current reporting manager</option>}
            {choices.data?.data.filter(row => row.id !== employeeId).map(row =>
              <option key={row.id} value={row.id}>{row.display_name}</option>)}
          </select>
        </label>
        <Button variant="secondary" disabled={manager === null || saveMembership.isPending}
          onClick={() => { if (manager !== null) saveMembership.mutate(manager); }}>Save reporting manager</Button>
      </div>}
      <div className="grid gap-1 sm:grid-cols-2">
        {choices.data?.data.map(employee => <label key={employee.id} className="text-sm">
          <input type="checkbox" checked={selected.includes(employee.id)} disabled={save.isPending}
            onChange={event => setDraft(event.target.checked ? [...selected, employee.id] : selected.filter(id => id !== employee.id))} />
          {" "}{employee.display_name} · {employee.employee_code}
        </label>)}
      </div>
      <p className="text-sm">{selected.length} teams selected</p>
      {selected.length > 0 && <Button variant="secondary" disabled={save.isPending} onClick={() => setDraft([])}>Clear all teams</Button>}
      {" "}<Button disabled={!draft || save.isPending || selected.length > 30} onClick={() => save.mutate(selected)}>Save reporting scope</Button>
      {save.isSuccess && !draft && <p role="status">Reporting scope saved.</p>}
    </>}
  </section>;
}
