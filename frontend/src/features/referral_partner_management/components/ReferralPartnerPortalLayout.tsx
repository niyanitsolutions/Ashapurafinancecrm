import type { ReactNode } from "react";
import { Link, Outlet } from "react-router-dom";
import { useAuth } from "@/features/auth/useAuth";

// Its own shell, not Dashboard's AppShell/Sidebar or CustomerPortalLayout — a Referral
// Partner is a distinct external actor with its own, simpler chrome, mirroring exactly
// how Module 6B gave Customer its own portal shell rather than reusing Dashboard's.
export function ReferralPartnerPortalLayout({ children }: { children?: ReactNode }) {
  const { logout } = useAuth();

  const onLogout = () => {
    logout();
  };

  return (
    <div className="min-h-screen bg-background">
      <header className="bg-card border-b border-border flex flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
        <Link to="/referral-portal" className="text-lg font-semibold text-primary">
          AFS Referral Partner Portal
        </Link>
        <nav className="flex flex-wrap items-center gap-4 text-sm">
          <Link to="/referral-portal" className="text-text/70 hover:text-primary">
            Dashboard
          </Link>
          <Link to="/referral-portal/kyc" className="text-text/70 hover:text-primary">Complete KYC</Link>
          <Link to="/referral-portal/referrals" className="text-text/70 hover:text-primary">My Referrals</Link>
          <Link to="/referral-portal/add-customer" className="text-text/70 hover:text-primary">Add Customer</Link>
          <Link to="/referral-portal/customer-links" className="text-text/70 hover:text-primary">Generate Customer Link</Link>
          <Link to="/referral-portal/commission-rules" className="text-text/70 hover:text-primary">Commission Rules</Link>
          <Link to="/referral-portal/commissions" className="text-text/70 hover:text-primary">
            My Commissions
          </Link>
          <Link to="/referral-portal/payouts" className="text-text/70 hover:text-primary">Payout History</Link>
          <Link to="/referral-portal/security" className="text-text/70 hover:text-primary">Profile &amp; Security</Link>
          <Link to="/referral-portal/notifications" className="text-text/70 hover:text-primary">Notifications</Link>
          <button type="button" onClick={onLogout} className="text-danger hover:underline">
            Logout
          </button>
        </nav>
      </header>
      <main className="p-6">{children ?? <Outlet />}</main>
    </div>
  );
}
