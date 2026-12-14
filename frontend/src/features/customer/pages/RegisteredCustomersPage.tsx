import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Button } from "@/components/buttons/Button";
import { ErrorBanner } from "@/components/forms/ErrorBanner";
import { FormField } from "@/components/forms/FormField";
import { SimplePageLayout } from "@/components/layout/SimplePageLayout";
import { Modal } from "@/components/overlays/Modal";
import { Pagination } from "@/components/tables/Pagination";
import { useAuth } from "@/features/auth/useAuth";
import { apiRequest } from "@/shared/api/client";
import { formatISTDate } from "@/shared/dateFormat";
import { getErrorMessage } from "../errors";

type Account = { user_id: string; customer_id: string | null; customer_code: string | null; name: string; mobile: string; email: string | null; created_at: string; status: string; application_count: number; active_applications: number };
type Impact = { name: string; mobile: string; customer_code: string | null; application_count: number; eligible_applications: number; retained_applications: number; blocked_reason: string | null; warning: string };
const base = "/registered-customers";

export function RegisteredCustomersPage() {
  const { role, userId } = useAuth();
  const cache = useQueryClient();
  const [search, setSearch] = useState(""); const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Account | null>(null); const [adding, setAdding] = useState(false);
  const [confirmation, setConfirmation] = useState(""); const [name, setName] = useState(""); const [mobile, setMobile] = useState(""); const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false); const [error, setError] = useState<string | null>(null); const [notice, setNotice] = useState<string | null>(null);
  const list = useQuery({ queryKey: ["registered-customers", userId, search, page], enabled: role === "owner", queryFn: () => apiRequest<{ items: Account[]; total: number }>(`${base}?page=${page}&search=${encodeURIComponent(search)}`) });
  const preview = useQuery({ queryKey: ["registered-customer-impact", userId, selected?.user_id], enabled: role === "owner" && !!selected, queryFn: () => apiRequest<Impact>(`${base}/${selected!.user_id}`) });
  if (role !== "owner") return <p role="alert">Owner access is required.</p>;
  const refresh = () => cache.invalidateQueries({ queryKey: ["registered-customers"] });
  return <SimplePageLayout title="Registered Customers" subtitle="Registered login identities and their existing customer profiles." actions={<><Button variant="secondary" onClick={() => void list.refetch()}>Refresh</Button><Button onClick={() => { setAdding(true); setName(""); setMobile(""); setEmail(""); setError(null); }}>+ Add Customer</Button></>}>
    <ErrorBanner message={error ?? (list.isError ? getErrorMessage(list.error) : null)} />{notice && <p role="status" className="mb-4 text-sm">{notice}</p>}
    <div className="max-w-xl"><FormField label="Search by customer name, mobile or Customer ID" value={search} onChange={event => { setSearch(event.target.value); setPage(1); }} /></div>
    {list.isFetching && <p role="status">Loading registered customers...</p>}
    <div className="max-w-full overflow-x-auto rounded-xl border border-border bg-card"><table className="w-full min-w-[950px] text-left text-sm"><thead><tr>{["#", "Customer ID", "Customer Name", "Mobile Number", "Email", "Registration Date", "Applications", "Account Status", "Actions"].map(label => <th key={label} className="p-3">{label}</th>)}</tr></thead><tbody>{list.data?.items.map((account, index) => <tr key={account.user_id} className="border-t border-border"><td className="p-3">{(page-1)*20+index+1}</td><td className="p-3">{account.customer_code ?? "Profile pending"}<p className="text-xs text-textSecondary">{account.user_id}</p></td><td className="p-3">{account.name}</td><td className="p-3">{account.mobile}</td><td className="p-3">{account.email || "-"}</td><td className="p-3">{formatISTDate(account.created_at)}</td><td className="p-3">{account.application_count} total / {account.active_applications} active</td><td className="p-3">{account.status}</td><td className="p-3"><div className="flex flex-wrap gap-2"><Button size="sm" variant="secondary" onClick={() => { setSelected(account); setConfirmation(""); setError(null); }}>View Details / Delete Account</Button>{account.customer_id && <Link className="text-primary" to={`/customers/${account.customer_id}`}>Customer profile</Link>}</div></td></tr>)}</tbody></table>{list.data?.total === 0 && <p className="p-6">No registered customers match this search.</p>}</div>
    <Pagination page={page} pageSize={20} totalItems={list.data?.total ?? 0} totalPages={Math.max(1,Math.ceil((list.data?.total ?? 0)/20))} onPageChange={setPage} />
    {selected && <Modal solid open title="Delete Registered Customer Account?" onClose={() => { if(!busy) setSelected(null); }}><ErrorBanner message={preview.isError ? getErrorMessage(preview.error) : error} />{preview.isPending && <p>Loading account impact...</p>}{preview.data && <><p className="font-semibold">{preview.data.name} / {preview.data.mobile}</p><p className="my-3">{preview.data.customer_code || selected.user_id}</p><p>Applications linked: {preview.data.application_count}</p><p>Applications moving to Bin: {preview.data.eligible_applications}</p><p>Processed applications retained internally: {preview.data.retained_applications}</p><p className="my-4 text-sm">{preview.data.warning}</p><ErrorBanner message={preview.data.blocked_reason} /><FormField label="Type DELETE to move this account to Bin" value={confirmation} autoComplete="off" onChange={event=>setConfirmation(event.target.value)} /><div className="flex flex-wrap gap-3"><Button variant="secondary" disabled={busy} onClick={()=>setSelected(null)}>Cancel</Button><Button disabled={confirmation!=="DELETE" || !!preview.data.blocked_reason} loading={busy} onClick={async()=>{
      if(busy || confirmation!=="DELETE")return;setBusy(true);setError(null);
      try{await apiRequest(`${base}/${selected.user_id}/delete`,{method:"POST",body:JSON.stringify({confirmation})});setSelected(null);setNotice("Account and eligible records moved to Bin. Login is disabled; protected records remain retained.");await refresh();}catch(caught){setError(getErrorMessage(caught));}finally{setBusy(false);}
    }}>Delete Account</Button></div></>}</Modal>}
    {adding && <Modal solid open title="Add Registered Customer" onClose={()=>{if(!busy)setAdding(false);}}><form onSubmit={async event=>{
      event.preventDefault();if(busy)return;setBusy(true);setError(null);
      try{const result=await apiRequest<{customer_code:string;activation:string}>(base,{method:"POST",body:JSON.stringify({full_name:name,mobile,email:email||null})});setNotice(`${result.customer_code} created. ${result.activation}`);setAdding(false);setPage(1);await refresh();}catch(caught){setError(getErrorMessage(caught));}finally{setBusy(false);}
    }}><ErrorBanner message={error}/><FormField label="Customer Name" required maxLength={200} value={name} onChange={event=>setName(event.target.value)}/><FormField label="Mobile Number" required pattern="[6-9][0-9]{9}" maxLength={10} inputMode="numeric" value={mobile} onChange={event=>setMobile(event.target.value)}/><FormField label="Email (optional)" type="email" value={email} onChange={event=>setEmail(event.target.value)}/><p className="mb-4 text-sm">No loan application is created. The customer uses the existing first-time Create PIN and OTP flow to activate portal access.</p><div className="flex gap-3"><Button variant="secondary" disabled={busy} onClick={()=>setAdding(false)}>Cancel</Button><Button type="submit" loading={busy}>Add Customer</Button></div></form></Modal>}
  </SimplePageLayout>;
}
