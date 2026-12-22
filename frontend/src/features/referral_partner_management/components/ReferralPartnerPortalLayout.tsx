import { PortalFinancialVisibility } from "@/features/customer/components/PortalFinancialVisibility";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "@/features/auth/useAuth";
import { Modal } from "@/components/overlays/Modal";
import { Icon, type IconName } from "@/theme/icons";
import { getPartnerAccess, PartnerAccessContext, REFERRAL_RESTRICTION, type PartnerAccess } from "../partnerAccess";

const destinations: { label: string; path: string; icon: IconName; creation?: boolean }[] = [
  { label: "Dashboard", path: "", icon: "dashboard" },
  { label: "Complete KYC", path: "/kyc", icon: "shield-check" },
  { label: "My Referrals", path: "/referrals", icon: "referral" },
  { label: "Add Customer", path: "/add-customer", icon: "customers", creation: true },
  { label: "Generate Customer Link", path: "/customer-links", icon: "link", creation: true },
  { label: "Commission Rules", path: "/commission-rules", icon: "documents" },
  { label: "My Commissions", path: "/commissions", icon: "commission" },
  { label: "Payout History", path: "/payouts", icon: "clock" },
  { label: "Profile & Security", path: "/security", icon: "user" },
  { label: "Notifications", path: "/notifications", icon: "bell" },
];
const surface = "flex min-h-11 w-full items-center gap-3 rounded-lg border px-3 py-3 text-left no-underline text-sm font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary";

export function ReferralPartnerPortalLayout({ children }: { children?: ReactNode }) {
  const { logout } = useAuth();
  const { pathname } = useLocation();
  const [access, setAccess] = useState<PartnerAccess | null>(null);
  const [loading, setLoading] = useState(true);
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const closeMenu = () => { setMenuOpen(false); menuButton.current?.focus(); };
  useEffect(() => {
    let mounted = true;
    let sequence = 0;
    const refresh = async () => {
      const request = ++sequence;
      try { const value = await getPartnerAccess(); if (mounted && request === sequence) setAccess(value); }
      catch { if (mounted && request === sequence) setAccess(null); }
      finally { if (mounted && request === sequence) setLoading(false); }
    };
    void refresh();
    const timer = window.setInterval(() => void refresh(), 15000);
    window.addEventListener("focus", refresh);
    return () => { mounted = false; window.clearInterval(timer); window.removeEventListener("focus", refresh); };
  }, [pathname]);
  useEffect(() => {
    const resize = () => { if (window.innerWidth >= 768) setMenuOpen(false); };
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, []);
  const relatedPage = (path: string) => (path === "/kyc" && pathname === "/referral-portal/kyc-history") || (path === "/referrals" && pathname === "/referral-portal/leads");
  const activePage = (path: string) => pathname === `/referral-portal${path}` || (path !== "" && pathname.startsWith(`/referral-portal${path}/`)) || relatedPage(path);
  const navigation = <nav aria-label="Partner navigation" className="space-y-2">
    {destinations.map(item => item.creation && !access?.allowed ? <button key={item.path} type="button" disabled title={REFERRAL_RESTRICTION} className={`${surface} cursor-not-allowed border-border bg-background text-text/40`}><Icon name={item.icon} className="h-5 w-5 shrink-0" />{item.label}</button> :
      <Link key={item.path} to={`/referral-portal${item.path}`} aria-current={activePage(item.path) ? "page" : undefined} onClick={closeMenu} className={`${surface} ${activePage(item.path) ? "border-primary bg-primary text-text font-semibold" : "border-border bg-background text-text/80 hover:border-primary/40 hover:bg-primary/10 hover:text-text"}`}><Icon name={item.icon} className="h-5 w-5 shrink-0" />{item.label}</Link>)}
    <button type="button" onClick={() => { closeMenu(); logout(); }} className={`${surface} border-danger/20 bg-danger/5 text-danger hover:bg-danger/10`}><Icon name="logout" className="h-5 w-5 shrink-0" />Logout</button>
  </nav>;
  return <PartnerAccessContext.Provider value={{ access, loading }}>
    <div className="min-h-screen bg-background text-text md:flex">
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 overflow-y-auto border-r border-border bg-card p-4 md:block">
        <Link to="/referral-portal" className="mb-6 block rounded-lg px-3 py-2 focus-visible:outline focus-visible:outline-primary"><img src="/brand/ashapura-logo.png" alt="Ashapura Financial Services" className="mb-2 h-16 w-28 object-contain" /><span className="block text-sm font-semibold">Ashapura Financial Services</span><span className="mt-1 block text-xs text-textSecondary">Referral Partner Portal</span></Link>
        {navigation}
      </aside>
      <div className="min-w-0 flex-1">
        <header className="flex items-center justify-between gap-3 border-b border-border bg-card p-4 md:hidden"><Link to="/referral-portal" className="flex items-center gap-2 text-sm font-semibold"><img src="/brand/ashapura-logo.png" alt="Ashapura Financial Services" className="h-10 w-14 object-contain" /><span>Ashapura Financial Services</span></Link><button ref={menuButton} type="button" aria-label="Open partner navigation" aria-expanded={menuOpen} aria-haspopup="dialog" onClick={() => setMenuOpen(true)} className="min-h-11 rounded-lg border border-border p-3 focus-visible:outline focus-visible:outline-primary"><Icon name="menu" className="h-5 w-5" /></button></header>
        <main id="partner-content" className="min-w-0 p-4 sm:p-6"><PortalFinancialVisibility>{children ?? <Outlet />}</PortalFinancialVisibility></main>
      </div>
      <Modal solid open={menuOpen} onClose={closeMenu} title="Partner navigation" size="sm">{navigation}</Modal>
    </div>
  </PartnerAccessContext.Provider>;
}
