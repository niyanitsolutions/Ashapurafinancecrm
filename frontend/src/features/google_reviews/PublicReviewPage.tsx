import { useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { Modal } from "@/components/overlays/Modal";
import { apiRequest } from "@/shared/api/client";
import { button, input, message, primary } from "@/features/public_qr/ui";
import type { PublicReview } from "./types";

export function PublicReviewPage() {
  const { identity } = useParams(); const [params] = useSearchParams();
  const [config, setConfig] = useState<PublicReview | null>(null);
  const [rating, setRating] = useState(0); const [comment, setComment] = useState("");
  const [name, setName] = useState(""); const [phone, setPhone] = useState("");
  const [website, setWebsite] = useState("");
  const [answers, setAnswers] = useState<string[]>([]); const [consent, setConsent] = useState(false);
  const [error, setError] = useState(""); const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false); const [thanks, setThanks] = useState(false);
  const requestKey = useRef(crypto.randomUUID());
  const base = `/public/reviews/${identity}`;
  const campaign = params.get("campaign");
  useEffect(() => {
    let current = true;
    apiRequest<PublicReview>(`${base}${campaign ? `?campaign=${encodeURIComponent(campaign)}` : ""}`).then(data => {
      if (current) { setConfig(data); setAnswers(data.questions.map(() => "")); }
    }).catch(e => { if (current) setError(message(e)); });
    return () => { current = false; };
  }, [base, campaign]);
  async function google() {
    if (!config) return;
    // Use the prevalidated configured destination directly in the gesture, so mobile
    // popup blockers do not swallow it. Click tracking never means publication.
    window.open(config.google_review_url, "_blank", "noopener,noreferrer");
    apiRequest(`${base}/google-click`, { method: "POST", body: JSON.stringify({ visit_token: config.visit_token }) }).catch(() => { /* Optional analytics must not block the Google destination. */ });
  }
  return <main className="min-h-screen bg-background px-4 py-8"><section className="mx-auto max-w-lg rounded-2xl border border-border bg-card p-5 sm:p-8">
    {error && <p role="alert" className="mb-4 text-red-700">{error}</p>}
    {!config && !error && <p role="status">Loading feedback page…</p>}
    {config && <>
      {config.logo_url && <img src={config.logo_url} alt={config.business_name} className="mb-4 h-14 max-w-full object-contain" />}
      <p className="font-semibold" style={{ color: config.brand_colour }}>{config.business_name}</p>
      <h1 className="my-3 text-2xl font-bold">{config.welcome_heading}</h1>
      <p className="mb-4 text-sm text-textSecondary">{config.welcome_description}</p>
      {config.google_review_url && <button className={`${button} mb-4`} onClick={google}>Optionally review on Google</button>}
      <p className="mb-5 text-xs text-textSecondary">Feedback here is saved in our CRM. Google reviews are voluntary and posted separately by you on Google.</p>
      {saved ? <p role="status">{config.thank_you}</p> : <form className="space-y-4" onSubmit={async event => {
        event.preventDefault(); if (busy) return; setBusy(true); setError("");
        try {
          await apiRequest(base, { method: "POST", body: JSON.stringify({ visit_token: config.visit_token, request_key: requestKey.current, rating, comment, name, phone, answers, consent, website }) });
          setSaved(true); setThanks(true);
        } catch (e) { setError(message(e)); } finally { setBusy(false); }
      }}>
        <div className="absolute -left-[10000px]" aria-hidden="true"><label>Website<input name="website" autoComplete="off" tabIndex={-1} value={website} onChange={e => setWebsite(e.target.value)} /></label></div>
        <fieldset><legend className="mb-2 font-medium">Your rating (1–5 stars)</legend><div className="flex gap-2" role="radiogroup" aria-label="Rating">{[1, 2, 3, 4, 5].map(value => <button key={value} type="button" role="radio" aria-checked={rating === value} aria-label={`${value} star${value === 1 ? "" : "s"}`} onClick={() => setRating(value)} className={`${button} text-xl ${value <= rating ? "text-primary" : "text-textSecondary"}`}>★</button>)}</div></fieldset>
        {config.show_name && <label className="block">Name (optional)<input className={input} value={name} onChange={e => setName(e.target.value)} maxLength={120} autoComplete="name" /></label>}
        {config.show_phone && <label className="block">Mobile (optional)<input className={input} value={phone} onChange={e => setPhone(e.target.value)} pattern="[6-9][0-9]{9}" inputMode="tel" maxLength={10} /></label>}
        {config.questions.map((question, index) => <label key={index} className="block">{question}<input className={input} maxLength={1000} value={answers[index] ?? ""} onChange={e => setAnswers(previous => previous.map((v, i) => i === index ? e.target.value : v))} /></label>)}
        {config.suggestions.length > 0 && <details><summary className="cursor-pointer text-sm">Ideas to help describe your experience</summary><p className="my-2 text-xs">Neutral prompts, not reviews. Write and confirm your own honest experience.</p><div className="flex flex-wrap gap-2">{config.suggestions.map((s, i) => <button className={button} key={i} type="button" onClick={() => setComment(s.prompt)}>{s.prompt} <span className="text-xs">({s.language})</span></button>)}</div></details>}
        <label className="block">Your genuine feedback (optional)<textarea aria-label="Your genuine feedback (optional)" className={input} rows={4} value={comment} maxLength={4000} onChange={e => setComment(e.target.value)} /></label>
        <p className="text-xs text-textSecondary">You may edit, replace or remove any suggested text before submitting.</p>
        <p className="text-sm">{config.privacy_notice}</p>
        <label className="flex items-start gap-2 text-sm"><input type="checkbox" checked={consent} required={config.consent_required} onChange={e => setConsent(e.target.checked)} />I confirm this is my feedback and agree to the privacy notice{config.consent_required ? " (required)" : " (optional)"}.</label>
        <button className={primary} disabled={busy || !rating || (config.consent_required && !consent)} style={{ backgroundColor: config.brand_colour }}>{busy ? "Saving…" : "Submit feedback"}</button>
      </form>}
      <Modal open={thanks} onClose={() => setThanks(false)} title="Thank you"><p>{config.thank_you}</p><p className="my-4 text-sm">Your feedback was saved to our CRM. It has not been published on Google.</p>{config.google_review_url && <button className={primary} onClick={google}>Optionally review on Google</button>}</Modal>
    </>}
  </section></main>;
}
