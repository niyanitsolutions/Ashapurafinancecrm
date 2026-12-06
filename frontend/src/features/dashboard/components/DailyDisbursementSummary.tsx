import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { usePermissions } from "@/features/access_control/usePermissions";
import { useAuth } from "@/features/auth/useAuth";
import { listRecords } from "@/features/daily_operations/api";
import { ErrorBanner } from "@/components/forms/ErrorBanner";

export function DailyDisbursementSummary() {
  const { can } = usePermissions();
  const { userId } = useAuth();
  const allowed = can("daily_operations:follow-ups", "view");
  const query = useQuery({queryKey:["daily-disbursement-summary",userId], enabled:allowed, refetchInterval:30000,
    queryFn:async()=> {const [disburse,topup,upcoming] = await Promise.all([listRecords("follow-ups","workflow=disburse&page_size=1"),listRecords("follow-ups","workflow=topup&page_size=1"),listRecords("follow-ups","workflow=topup_upcoming&page_size=1")]);return {disburse,topup,upcoming};}});
  if (!allowed) return null;
  const money = (value: number | undefined) => (value ?? 0).toLocaleString("en-IN", {style:"currency",currency:"INR"});
  return <section className="rounded-card border border-border bg-card p-4 sm:p-6" aria-label="Daily Update disbursements and top-up"><h3 className="font-semibold mb-3">Daily Update · all-time disbursements and current top-up eligibility</h3>
    {query.isLoading && <p role="status">Loading totals…</p>}
    {query.error && <ErrorBanner message="Unable to load Daily Update totals." />}
    {query.data && <dl className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-4">
      <div><dt>Disbursed loan cases</dt><dd><Link className="text-primary" to="/daily-operations/follow-ups?workflow=disburse">{query.data.disburse.total}</Link></dd></div>
      <div><dt>Total approved amount</dt><dd>{money(query.data.disburse.disbursement_totals?.approved_amount)}</dd></div>
      <div><dt>Total disbursed amount</dt><dd>{money(query.data.disburse.disbursement_totals?.disbursed_amount)}</dd></div>
      <div><dt>Currently eligible for top-up</dt><dd><Link className="text-primary" to="/daily-operations/follow-ups?workflow=topup">{query.data.topup.total}</Link></dd></div>
      <div><dt>Upcoming top-up eligibility</dt><dd>{query.data.upcoming.total}</dd></div>
    </dl>}
  </section>;
}
