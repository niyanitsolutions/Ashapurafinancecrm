import { useEffect, useState } from "react";
import { BUTTON_BASE_CLASSES, BUTTON_SIZE_CLASSES, BUTTON_VARIANT_CLASSES } from "@/components/buttons/Button";
import { Link } from "react-router-dom";
import { apiRequest } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";
import { money } from "../financeApi";

export function PartnerMetrics({ owner = false }: { owner?: boolean }) {
  const [metrics, setMetrics] = useState<Record<string, number | Record<string, number>> | null>(null); const [error, setError] = useState<string | null>(null);
  useEffect(() => { apiRequest<Record<string, number | Record<string, number>>>(`/referral-partners/${owner ? "portal" : "me"}/metrics`).then(setMetrics).catch(err => setError(getErrorMessage(err))); }, [owner]);
  return <section className="rounded-card border border-border bg-card p-4"><div className="mb-4 flex flex-wrap items-center justify-between gap-3"><h2 className="font-semibold">{owner ? "Partner network" : "My referral activity"} · All time</h2><Link to={owner ? "/referral-partners/reports" : "/referral-portal/referrals"} className={owner ? "text-sm text-primary underline" : `${BUTTON_BASE_CLASSES} ${BUTTON_SIZE_CLASSES.sm} ${BUTTON_VARIANT_CLASSES.primary} no-underline`}>{owner ? "Reports and exceptions" : "View referrals"}</Link></div>
    {error && <p role="alert" className="text-sm text-danger">{error}</p>}{!metrics && !error && <p>Loading Partner metrics...</p>}{metrics && <><div className="grid grid-cols-2 gap-4 md:grid-cols-4">{Object.entries(metrics).filter(([, value]) => typeof value === "number").map(([key, value]) => <div key={key} className="rounded-lg bg-background p-3"><p className="text-xs capitalize text-text/60">{key.replaceAll("_minor", "").replaceAll("_", " ")}</p><strong>{key.endsWith("_minor") ? money(value as number) : String(value)}</strong></div>)}</div>{metrics.partner_counts && typeof metrics.partner_counts === "object" && <div className="mt-4 flex flex-wrap gap-4 text-sm">{Object.entries(metrics.partner_counts).map(([key, value]) => <p key={key}>{key.replaceAll("_", " ").replace(":", " / KYC ")}: {value}</p>)}</div>}</>}
  </section>;
}
