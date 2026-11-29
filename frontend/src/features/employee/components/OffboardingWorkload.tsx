import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/buttons/Button";
import { TransferCheck, TransferScope, type TransferCollection } from "@/features/daily_operations/HandoverTools";
import { apiRequest } from "@/shared/api/client";
import { formatISTDate } from "@/shared/dateFormat";

type Workload = Record<string, { total: number; items: { id: string; label: string; status?: string; due_date?: string }[] }>;

const groups = {
  leads: "Assigned leads",
  applications: "Assigned applications",
  application_workflows: "Incomplete loan cases",
  daily_follow_ups: "Pending follow-ups",
} satisfies Partial<Record<TransferCollection, string>>;

export function OffboardingWorkload({ id, deactivate }: { id: string; deactivate: () => Promise<void> }) {
  const query = useQuery({
    queryKey: ["employee-offboarding", id],
    queryFn: () => apiRequest<Workload>(`/employees/${id}/offboarding`),
  });
  if (query.isPending) return <p role="status">Loading assigned work…</p>;
  if (query.error) return <><p role="alert">{query.error.message}</p><Button onClick={() => void query.refetch()}>Retry</Button></>;
  const data = query.data ?? {};
  const count = Object.values(data).reduce((sum, group) => sum + group.total, 0);
  return <div className="space-y-4">
    {Object.entries(groups).map(([key, label]) => {
      const group = data[key];
      if (!group?.total) return <p key={key}>{label} · 0</p>;
      return <section key={key}>
        <h3 className="font-medium">{label} · {group.total}</h3>
        <TransferScope collection={key as TransferCollection} ids={group.items.map(row => row.id)}
          allowed onTransferred={() => void query.refetch()}>
          <ul className="space-y-2">{group.items.map(row => <li key={row.id}>
            <TransferCheck id={row.id} /> {row.label} {row.status} {row.due_date && formatISTDate(row.due_date)}
          </li>)}</ul>
        </TransferScope>
        {group.items.length < group.total && <p>Showing the first {group.items.length} records. The list refreshes after each transfer.</p>}
      </section>;
    })}
    <Button disabled={count > 0 || query.isFetching} onClick={() => void deactivate()}>Confirm deactivation</Button>
  </div>;
}
