# Team Operations metrics

Lead workload counts leads created in the selected period. Tab badges use current Lead tab rules. Application cohort counts use creation date. The existing Daily Follow-up summary uses current workspace scope and overdue rules.

Today, Yesterday and Last 30 Days use IST calendar boundaries. Last 30 Days includes today and the previous 29 calendar days. Assigned and unassigned Lead totals come from the selected cohort before workload pagination. These counts describe current ownership for Leads created in the selected period.

The three Lead cohort counts open paginated records from the same server query. Employee summaries include their assignments and explicit Owner-granted reporting teams. A reporting team contains its current lead and direct reports, keyed by Employee IDs. Changing an Employee's manager changes membership for subsequent requests. Deleted or inactive team leads cannot be selected. Historical assignments are retained.

The reporting scope applies to Team Operations Lead, application cohort and disbursement aggregations and their paginated drill-downs. It requires the normal module permissions. Submitted and draft application rows use the same creation cohort as their count cards. Disbursement rows use the same confirmed event aggregation as the total, with one row per case. Delegated rows show reference and relevant status or amount. Operational detail and private documents keep their existing assignee authorization. Daily Follow-up and live Lead tab counts are separate. Other module exports, departmental scopes, remaining KPI drill-downs and combined filters are outstanding.

Confirmed loan disbursements use the selected business date interval and current case assignment. Count each case once and sum qualifying confirmed tranches separately. A legacy case without tranche history contributes its confirmed amount and date once. Lead source and stage filters resolve through the originating application and lead. Loan viewing permission gates these financial totals.
