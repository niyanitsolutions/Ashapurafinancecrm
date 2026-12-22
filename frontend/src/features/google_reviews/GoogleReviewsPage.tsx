import { formatISTDate, formatISTDateTime } from "@/shared/dateFormat";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/features/auth/useAuth";
import { usePermissions } from "@/features/access_control/usePermissions";
import { apiRequest } from "@/shared/api/client";
import { Modal } from "@/components/overlays/Modal";
import { CommonQR, type QR } from "@/features/public_qr/CommonQR";
import { button, download, input, message, primary } from "@/features/public_qr/ui";
import type { Campaign, Feedback, FeedbackList, Overview, Preview, Settings, Suggestion } from "./types";

const tabs = ["Overview", "Feedback", "QR Codes", "Campaigns", "Comment Suggestions", "Settings"] as const;
type Tab = typeof tabs[number];
const card = "rounded-xl border border-border bg-card p-4";
const request = <T,>(path: string, data: unknown, method = "POST") => apiRequest<T>(`/google-reviews/${path}`, { method, body: JSON.stringify(data) });

export function GoogleReviewsPage() {
  const { role, userId } = useAuth(); const { can } = usePermissions(); const cache = useQueryClient();
  const owner = role === "owner"; const edit = can("google_reviews:feedback", "edit");
  const [tab, setTab] = useState<Tab>("Overview"); const [error, setError] = useState("");
  const [search, setSearch] = useState(""); const [rating, setRating] = useState("");
  const [from, setFrom] = useState(""); const [to, setTo] = useState(""); const [campaign, setCampaign] = useState(""); const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<Feedback | null>(null);
  const filters = new URLSearchParams({ search, page: String(page), page_size: "20" });
  if (rating) filters.set("rating", rating); if (from) filters.set("date_from", from); if (to) filters.set("date_to", to); if (campaign) filters.set("campaign_id", campaign);
  const query = filters.toString();
  const overview = useQuery({ queryKey: ["google-reviews", userId, "overview", query], queryFn: () => apiRequest<Overview>(`/google-reviews/overview?${query}`), enabled: tab === "Overview" });
  const feedback = useQuery({ queryKey: ["google-reviews", userId, "feedback", query], queryFn: () => apiRequest<FeedbackList>(`/google-reviews/feedback?${query}`), enabled: tab === "Feedback" });
  const campaigns = useQuery({ queryKey: ["google-reviews", userId, "campaigns"], queryFn: () => apiRequest<Campaign[]>("/google-reviews/campaigns") });
  function refresh() { void cache.invalidateQueries({ queryKey: ["google-reviews", userId] }); }
  const visibleTabs = tabs.filter(t => owner || !["QR Codes", "Settings", "Comment Suggestions"].includes(t));
  const activeError = error || (tab === "Overview" && overview.error ? message(overview.error) : tab === "Feedback" && feedback.error ? message(feedback.error) : "");
  return <main className="space-y-4 p-4 lg:p-6">
    <h1 className="text-2xl font-bold">Google Reviews</h1>
    <p className="text-sm text-textSecondary">Internal CRM feedback. Google clicks do not represent published or verified Google reviews.</p>
    <nav className="flex flex-wrap gap-2" aria-label="Google Reviews sections">{visibleTabs.map(t => <button key={t} className={tab === t ? primary : button} onClick={() => { setTab(t); setError(""); }}>{t}</button>)}</nav>
    {activeError && <p className="text-red-700" role="alert">{activeError}</p>}
    {campaigns.error && <p role="alert">{message(campaigns.error)}</p>}
    {(tab === "Overview" || tab === "Feedback") && <div className={`${card} grid gap-3 sm:grid-cols-2 xl:grid-cols-6`}>
      <label className="text-sm">Search feedback<input className={input} value={search} onChange={e => { setSearch(e.target.value); setPage(1); }} /></label>
      <label className="text-sm">Rating<select className={input} value={rating} onChange={e => { setRating(e.target.value); setPage(1); }}><option value="">All ratings</option>{[1, 2, 3, 4, 5].map(i => <option key={i} value={i}>{i} stars</option>)}</select></label>
      <label className="text-sm">From<input type="date" className={input} value={from} onChange={e => { setFrom(e.target.value); setPage(1); }} /></label>
      <label className="text-sm">To<input type="date" className={input} value={to} onChange={e => { setTo(e.target.value); setPage(1); }} /></label>
      <label className="text-sm">Campaign<select className={input} value={campaign} onChange={e => { setCampaign(e.target.value); setPage(1); }}><option value="">All campaigns</option>{campaigns.data?.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
      <div className="flex flex-wrap items-end gap-2"><button className={button} onClick={refresh}>Refresh</button>{can("google_reviews:feedback", "export") && (["csv", "xlsx"] as const).map(f => <button className={button} key={f} onClick={() => download(`/google-reviews/export?${query}&format=${f}`, `crm-feedback.${f}`).catch(e => setError(message(e)))}>Export {f.toUpperCase()}</button>)}</div>
    </div>}
    {tab === "Overview" && (overview.isLoading ? <p role="status">Loading overview…</p> : overview.data && <>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[["CRM feedback", overview.data.total], ["Average CRM rating / 5", overview.data.average], ["QR page opens", overview.data.scans], ["Google link clicks", overview.data.google_clicks]].map(([label, value]) => <div className={card} key={label}><p className="text-sm">{label}</p><strong className="text-2xl">{value}</strong></div>)}</div>
      <div className="grid gap-4 md:grid-cols-2"><section className={card}><h2 className="mb-3 font-bold">Rating distribution</h2>{Object.entries(overview.data.distribution).map(([star, count]) => <div key={star} className="my-2 flex items-center gap-3"><span>{star} ★</span><meter className="flex-1" min={0} max={overview.data?.total || 1} value={count} aria-label={`${star} stars`} /><span>{count}</span></div>)}</section><section className={card}><h2 className="font-bold">Feedback trends (latest 90 days with feedback)</h2><div className="mt-3 max-h-48 overflow-auto">{overview.data.trends.length ? overview.data.trends.map(t => <p className="flex justify-between text-sm" key={t.id}><span>{t.id}</span><span>{t.count}</span></p>) : <p>No feedback yet.</p>}</div></section></div>
      <section className={card}><h2 className="mb-3 font-bold">Recent CRM feedback</h2><FeedbackTable rows={overview.data.recent} onOpen={setSelected} /></section>
    </>)}
    {tab === "Feedback" && <section className={card}>{feedback.isLoading ? <p role="status">Loading feedback…</p> : <><FeedbackTable rows={feedback.data?.items ?? []} onOpen={setSelected} /><div className="mt-4 flex items-center gap-3"><button className={button} disabled={page === 1} onClick={() => setPage(p => p - 1)}>Previous</button><span>Page {page} · {feedback.data?.total ?? 0} entries</span><button className={button} disabled={!feedback.data || page * 20 >= feedback.data.total} onClick={() => setPage(p => p + 1)}>Next</button></div></>}</section>}
    {tab === "QR Codes" && owner && <section className={`${card} max-w-2xl`}><CommonQR purpose="reviews" /></section>}
    {tab === "Campaigns" && <Campaigns rows={campaigns.data ?? []} owner={owner} refresh={refresh} />}
    {tab === "Comment Suggestions" && owner && <Suggestions />}
    {tab === "Settings" && owner && <SettingsForm />}
    <Modal open={!!selected} onClose={() => setSelected(null)} title="CRM feedback details" size="lg">{selected && <FeedbackDetails key={selected.id} row={selected} edit={edit} onSave={row => { setSelected(row); refresh(); }} />}</Modal>
  </main>;
}

function FeedbackTable({ rows, onOpen }: { rows: Feedback[]; onOpen: (row: Feedback) => void }) {
  return <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr>{["Date", "Rating", "Name", "Comment", "Follow-up", "Actions"].map(h => <th className="p-2" key={h}>{h}</th>)}</tr></thead><tbody>{rows.map(r => <tr className="border-t border-border" key={r.id}><td className="whitespace-nowrap p-2">{formatISTDate(r.created_at)}</td><td className="p-2">{r.rating} / 5</td><td className="p-2">{r.name || "Not provided"}</td><td className="max-w-sm break-words p-2">{r.comment || "No comment"}</td><td className="p-2">{r.follow_up_status.replaceAll("_", " ")}</td><td className="p-2"><button className={button} onClick={() => onOpen(r)}>View feedback</button></td></tr>)}</tbody></table>{!rows.length && <p className="p-4 text-sm">No feedback matches these filters.</p>}</div>;
}

function FeedbackDetails({ row, edit, onSave }: { row: Feedback; edit: boolean; onSave: (r: Feedback) => void }) {
  const [note, setNote] = useState(""); const [required, setRequired] = useState(row.follow_up_required);
  const [assignee, setAssignee] = useState(row.assignee_id ?? ""); const [status, setStatus] = useState(row.follow_up_status);
  const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const people = useQuery({ queryKey: ["google-reviews-people"], queryFn: () => apiRequest<{id: string; name: string}[]>("/google-reviews/people"), enabled: edit });
  return <div className="space-y-3 text-sm"><p className="font-bold">{row.rating} / 5 · {row.name || "Name not provided"}</p><p>{row.phone}</p><p className="whitespace-pre-wrap break-words">{row.comment}</p>{row.answers?.map(([q, a], i) => <p key={i}><strong>{q}</strong><br />{a || "Not answered"}</p>)}<p>Consent: {row.consent ? "Confirmed" : "Not required / not given"}</p><p className="text-xs">Privacy notice at submission: {row.privacy_notice}</p>
    <h3 className="font-bold">Internal notes</h3>{row.notes?.map((n, i) => <p key={i} className="break-words rounded border border-border p-2">{n.text}<br /><span className="text-xs">{formatISTDateTime(n.created_at)}</span></p>)}
    {error && <p role="alert">{error}</p>}{people.error && <p role="alert">{message(people.error)}</p>}
    {edit && <form className="space-y-3" onSubmit={async e => { e.preventDefault(); setBusy(true); setError(""); try { const updated = await request<Feedback>(`feedback/${row.id}`, { note, follow_up_required: required, assignee_id: assignee || null, follow_up_status: status }, "PATCH"); setNote(""); onSave(updated); } catch (err) { setError(message(err)); } finally { setBusy(false); } }}>
      <label className="block">New internal note<textarea className={input} value={note} maxLength={2000} onChange={e => setNote(e.target.value)} /></label>
      <label className="flex gap-2"><input type="checkbox" checked={required} onChange={e => setRequired(e.target.checked)} />Follow-up required</label>
      <label className="block">Follow-up owner<select className={input} value={assignee} onChange={e => setAssignee(e.target.value)}><option value="">Unassigned</option>{people.data?.map(p => <option value={p.id} key={p.id}>{p.name}</option>)}</select></label>
      <label className="block">Follow-up status<select className={input} value={status} onChange={e => setStatus(e.target.value)}>{["not_started", "in_progress", "resolved"].map(s => <option key={s} value={s}>{s.replaceAll("_", " ")}</option>)}</select></label><button className={primary} disabled={busy}>Save follow-up</button>
    </form>}
  </div>;
}

function SettingsForm() {
  const { userId } = useAuth(); const cache = useQueryClient();
  const query = useQuery({ queryKey: ["google-reviews", userId, "settings"], queryFn: () => apiRequest<Settings>("/google-reviews/settings") });
  return query.isLoading ? <p role="status">Loading settings…</p> : query.error ? <p role="alert">{message(query.error)}</p> : query.data && <SettingsEditor initial={query.data} saved={() => cache.invalidateQueries({ queryKey: ["google-reviews", userId, "settings"] })} />;
}
function SettingsEditor({ initial, saved }: { initial: Settings; saved: () => Promise<unknown> }) {
  const [data, setData] = useState(initial); const [error, setError] = useState(""); const [result, setResult] = useState(""); const [busy, setBusy] = useState(false);
  const texts: [keyof Settings, string][] = [["business_name", "Business name"], ["business_profile_name", "Google Business Profile name"], ["brand_colour", "Brand colour (#hex)"], ["welcome_heading", "Welcome heading"], ["welcome_description", "Welcome description"], ["thank_you", "Thank-you message"], ["google_review_url", "Google review URL"], ["privacy_notice", "Privacy notice"]];
  return <form className={`${card} max-w-3xl space-y-4`} onSubmit={async e => { e.preventDefault(); setError(""); setBusy(true); try { await request("settings", { ...data, questions: data.questions.filter(q => q.trim()) }, "PUT"); setResult("Settings saved."); await saved(); } catch (err) { setError(message(err)); } finally { setBusy(false); } }}>
    <h2 className="text-lg font-bold">Business & feedback settings</h2>
    <p className="text-sm">Logo uses the existing <a className="text-primary underline" href="/settings/company">Company Settings</a> upload. No separate logo storage is created.</p>
    {texts.map(([key, label]) => <label key={key} className="block text-sm">{label}<input className={input} value={String(data[key])} onChange={e => setData(d => ({ ...d, [key]: e.target.value }))} /></label>)}
    <p className="text-xs">Paste the review link from your Google Business Profile: https://g.page/r/…/review or https://search.google.com/local/writereview?placeid=… . No Google posting API is used.</p>
    {([["enabled", "Public feedback enabled"], ["use_company_logo", "Use company logo"], ["show_name", "Offer optional name"], ["show_phone", "Offer optional mobile"], ["consent_required", "Require privacy consent"]] as const).map(([key, label]) => <label className="flex gap-2 text-sm" key={key}><input type="checkbox" checked={data[key]} onChange={e => setData(d => ({ ...d, [key]: e.target.checked }))} />{label}</label>)}
    <label className="block text-sm">Optional questions (one per line, up to 10)<textarea className={input} value={data.questions.join("\n")} onChange={e => setData(d => ({ ...d, questions: e.target.value.split("\n") }))} /></label>
    <p className="text-sm">All five ratings follow identical rules and receive the same optional Google link.</p>
    {error && <p role="alert">{error}</p>}{result && <p role="status">{result}</p>}<button className={primary} disabled={busy}>Save settings</button>
  </form>;
}

function Campaigns({ rows, owner, refresh }: { rows: Campaign[]; owner: boolean; refresh: () => void }) {
  const [form, setForm] = useState({ id: "", name: "", description: "", active: true });
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false); const [url, setUrl] = useState("");
  return <section className={`${card} space-y-4`}><h2 className="font-bold">Campaigns</h2><p className="text-sm">Campaign links share the permanent business review identity. Campaigns label feedback; they do not generate customer-specific QR codes.</p>{error && <p role="alert">{error}</p>}
    {owner && <form className="grid gap-3 sm:grid-cols-2" onSubmit={async e => { e.preventDefault(); setBusy(true); setError(""); try { const { id, ...payload } = form; await request(`campaigns${id ? `/${id}` : ""}`, payload, id ? "PUT" : "POST"); setForm({ id: "", name: "", description: "", active: true }); refresh(); } catch (err) { setError(message(err)); } finally { setBusy(false); } }}>
      <label>Campaign name<input className={input} required maxLength={120} value={form.name} onChange={e => setForm(v => ({ ...v, name: e.target.value }))} /></label><label>Description<input className={input} maxLength={1000} value={form.description} onChange={e => setForm(v => ({ ...v, description: e.target.value }))} /></label><label className="flex items-center gap-2"><input type="checkbox" checked={form.active} onChange={e => setForm(v => ({ ...v, active: e.target.checked }))} />Active</label><button className={primary} disabled={busy}>{form.id ? "Save campaign" : "Create campaign"}</button>
    </form>}
    {rows.map(c => <div key={c.id} className="flex flex-wrap items-center gap-3 border-t border-border py-3"><div className="min-w-0 flex-1"><strong>{c.name}</strong><p className="break-words text-sm">{c.description}</p><span className="text-xs">{c.active ? "Active" : "Disabled"}</span></div>{owner && <><button className={button} onClick={() => setForm({ id: c.id, name: c.name, description: c.description, active: c.active })}>Edit campaign</button><button className={button} onClick={async () => { try { const qr = await apiRequest<QR>("/common-qr/reviews", { method: "POST" }); setUrl(`${qr.url}?campaign=${c.id}`); } catch (e) { setError(message(e)); } }}>Get campaign link</button></>}</div>)}
    {!rows.length && <p>No campaigns yet.</p>}{url && <p className="break-all rounded border border-border p-3 text-sm">{url}</p>}
  </section>;
}

function Suggestions() {
  const { userId } = useAuth(); const cache = useQueryClient();
  const list = useQuery({ queryKey: ["google-reviews", userId, "suggestions"], queryFn: () => apiRequest<Suggestion[]>("/google-reviews/suggestions") });
  const [form, setForm] = useState({ id: "", prompt: "", language: "en", category: "general", active: true });
  const [preview, setPreview] = useState<Preview | null>(null); const [error, setError] = useState(""); const [result, setResult] = useState(""); const [busy, setBusy] = useState(false);
  const refresh = () => cache.invalidateQueries({ queryKey: ["google-reviews", userId, "suggestions"] });
  async function run(fn: () => Promise<void>) { setError(""); setBusy(true); try { await fn(); } catch (e) { setError(message(e)); } finally { setBusy(false); } }
  return <section className={`${card} space-y-4`}><h2 className="font-bold">Neutral comment prompts</h2><p className="text-sm">Use questions or sentence starters. Customers author and confirm their own feedback. Do not upload fabricated reviews.</p>
    {(error || list.error) && <p role="alert">{error || message(list.error)}</p>}{result && <p role="status">{result}</p>}
    <form className="grid gap-3 sm:grid-cols-2" onSubmit={e => { e.preventDefault(); void run(async () => { const { id, ...payload } = form; await request(`suggestions${id ? `/${id}` : ""}`, payload, id ? "PUT" : "POST"); setForm({ id: "", prompt: "", language: "en", category: "general", active: true }); await refresh(); }); }}>
      <label className="sm:col-span-2">Prompt<textarea className={input} value={form.prompt} minLength={3} maxLength={500} required onChange={e => setForm(v => ({ ...v, prompt: e.target.value }))} /></label><label>Language<input className={input} value={form.language} maxLength={30} onChange={e => setForm(v => ({ ...v, language: e.target.value }))} /></label><label>Category<input className={input} value={form.category} maxLength={60} onChange={e => setForm(v => ({ ...v, category: e.target.value }))} /></label><label className="flex gap-2"><input type="checkbox" checked={form.active} onChange={e => setForm(v => ({ ...v, active: e.target.checked }))} />Active</label><button className={primary} disabled={busy}>{form.id ? "Save prompt" : "Add prompt"}</button>
    </form>
    <label className="block text-sm">Preview CSV / XLSX import (1 MB maximum; columns: prompt, language, category)<input type="file" accept=".csv,.xlsx" disabled={busy} className="mt-2 block max-w-full" onChange={e => { const file = e.target.files?.[0]; setPreview(null); if (!file) return; void run(async () => { if (file.size > 1048576) throw new Error("File must be at most 1 MB."); const body = new FormData(); body.append("file", file); setPreview(await apiRequest<Preview>("/google-reviews/suggestions/preview", { method: "POST", body })); }); }} /></label>
    {preview && <div className="space-y-3 rounded border border-border p-3"><p>{preview.total} rows · {preview.rows.length} valid · {preview.duplicate_rows.length} duplicates · {preview.errors.length} errors</p>{preview.errors.map(e => <p key={e.row} className="text-sm">Row {e.row}: {e.message}</p>)}{preview.duplicate_rows.length > 0 && <p className="text-sm">Duplicate rows: {preview.duplicate_rows.join(", ")}</p>}<ul className="max-h-48 overflow-auto text-sm">{preview.rows.map((r, i) => <li className="my-2" key={i}>{r.prompt} ({r.language} / {r.category})</li>)}</ul><button className={primary} disabled={busy || !preview.rows.length} onClick={() => run(async () => { const result = await request<{created: number; duplicates: number}>("suggestions/import", { rows: preview.rows }); setResult(`Imported ${result.created}; skipped ${result.duplicates} duplicates.`); setPreview(null); await refresh(); })}>Import valid rows</button></div>}
    {list.isLoading && <p role="status">Loading prompts…</p>}{list.data?.map(s => <div key={s.id} className="flex flex-wrap items-center gap-2 border-t border-border py-3"><p className="min-w-0 flex-1 break-words text-sm">{s.prompt}<br /><span className="text-xs">{s.language} · {s.category} · {s.active ? "Active" : "Disabled"}</span></p><button className={button} onClick={() => setForm({ id: s.id, prompt: s.prompt, language: s.language, category: s.category, active: s.active })}>Edit prompt</button><button className={button} disabled={busy} onClick={() => { if (window.confirm("Delete this neutral prompt? Saved customer feedback is unchanged.")) void run(async () => { await apiRequest(`/google-reviews/suggestions/${s.id}`, { method: "DELETE" }); await refresh(); }); }}>Delete prompt</button></div>)}
  </section>;
}
