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
  const [savedComment, setSavedComment] = useState("");
  const [savedRating, setSavedRating] = useState(0);
  const [copyStatus, setCopyStatus] = useState(""); const [manualCopy, setManualCopy] = useState(false);
  const [navigationHelp, setNavigationHelp] = useState(false);
  const submitting = useRef(false);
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
  function google(text = savedComment, reservedWindow?: Window | null) {
    if (!config) return;
    // Copy failures never block navigation; the initial window is reserved in the gesture.
    {
      setManualCopy(true);
      setCopyStatus("You can copy your review below.");
      try {
        if (navigator.clipboard?.writeText) {
          void navigator.clipboard.writeText(text).then(() => {
            setCopyStatus("Review copied. Paste it on Google and choose your own star rating.");
            setManualCopy(false);
          }).catch(() => setCopyStatus("Automatic copy was unavailable. Select and copy your review below."));
        }
      } catch { setCopyStatus("Automatic copy was unavailable. Select and copy your review below."); }
    }
    setNavigationHelp(true);
    if (!config.google_review_url) return;
    try {
      const popup = reservedWindow === undefined ? window.open("about:blank", "_blank") : reservedWindow;
      if (popup) { popup.opener = null; popup.location.replace(config.google_review_url); }
    } catch { /* The direct link remains available, including after navigation failure. */ }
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
      {saved ? <p role="status">{config.thank_you}</p> : <form className="space-y-4" onSubmit={async event => {
        event.preventDefault(); if (submitting.current) return; submitting.current = true; setBusy(true); setError("");
        const submittedComment = comment;
        const submittedRating = rating;
        let reviewWindow: Window | null = null;
        if (submittedRating >= 4 && config.google_review_url) {
          try { reviewWindow = window.open("about:blank", "_blank") ?? null; if (reviewWindow) reviewWindow.opener = null; }
          catch { /* A direct link is available after successful storage. */ }
        }
        try {
          await apiRequest(base, { method: "POST", body: JSON.stringify({ visit_token: config.visit_token, request_key: requestKey.current, rating, comment, name, phone, answers, consent, website }) });
          setSavedComment(submittedComment); setSavedRating(submittedRating); setSaved(true); setThanks(true);
          if (submittedRating >= 4) google(submittedComment, reviewWindow);
        } catch (e) { try { reviewWindow?.close(); } catch { /* Already closed. */ } setError(message(e)); } finally { submitting.current = false; setBusy(false); }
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
        <button className={primary} disabled={busy || !rating || (config.consent_required && !consent)} style={{ backgroundColor: config.brand_colour }}>{busy ? "Saving…" : rating >= 4 ? "Copy Review & Continue" : "Submit feedback"}</button>
      </form>}
      <Modal open={thanks} onClose={() => setThanks(false)} title="Thank you!" centered>
        <p>Thank you for sharing your experience with {config.business_name}.</p>
        <p className="my-4 text-sm">Your feedback has been received.</p>
        {savedRating >= 4 && <><p className="mb-4 text-sm">You choose your rating and publish the review yourself on Google.</p>
        <button className={primary} onClick={() => google()}>Copy Review &amp; Continue</button>
        {copyStatus && <p role="status" className="my-3 text-sm">{copyStatus}</p>}
        {manualCopy && <label className="mt-3 block text-sm">Your review — select and copy<textarea className={input} readOnly value={savedComment} rows={4} onFocus={event => event.target.select()} /></label>}
        {navigationHelp && <p className="mt-3 text-sm">{config.google_review_url ? <>If Google did not open, <a className="text-primary underline" href={config.google_review_url} target="_blank" rel="noopener noreferrer">open Google reviews</a>. Paste your comment and select your own rating.</> : "Google reviews are currently unavailable. Your feedback has still been received."}</p>}</>}
      </Modal>
    </>}
  </section></main>;
}
