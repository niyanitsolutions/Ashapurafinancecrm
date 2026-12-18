import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "@/shared/api/client";
import { getErrorMessage } from "@/shared/api/errors";
import { ErrorBanner } from "@/components/forms/ErrorBanner";

export function CommissionCoverage({ partnerId, revision }: { partnerId: string; revision?: number }) {
  const [products, setProducts] = useState<{ product_id: string; product_name: string; configured: boolean }[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    setProducts(null); setError(null);
    apiRequest<{ products: NonNullable<typeof products> }>(`/referral-partners/portal/${encodeURIComponent(partnerId)}/commission-coverage`)
      .then(result => { if (active) setProducts(result.products); })
      .catch(err => { if (active) setError(getErrorMessage(err)); });
    return () => { active = false; };
  }, [partnerId, revision]);
  return <section className="my-4 rounded-card border border-border p-4" aria-label="Commission setup">
    <h3 className="font-semibold">Product commission coverage</h3><ErrorBanner message={error} />
    {!products && !error && <p className="text-sm">Checking current contracts...</p>}
    {products && <><ul className="my-3 space-y-1 text-sm">{products.map(product => <li key={product.product_id}>{product.product_name}: {product.configured ? "Configured" : "Setup required"}</li>)}</ul>
      {products.some(product => !product.configured) && <Link className="inline-flex rounded-button bg-primary px-4 py-2 text-sm font-semibold text-black" to={`/commission-rules?partner_id=${encodeURIComponent(partnerId)}`}>Configure commission rules</Link>}
      <p className="mt-2 text-sm text-text/60">New referrals require a valid current product contract. Existing referrals and earnings are preserved.</p></>}
  </section>;
}
