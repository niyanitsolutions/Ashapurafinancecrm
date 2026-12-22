import { RegistrationQRButton } from "@/features/public_qr/CommonQR";
import { Link, useLocation } from "react-router-dom";
import { DateScopePill, FiltersButton } from "@/components/layout/HeaderControls";
import { QuickAddMenu } from "@/components/layout/QuickAddMenu";
import { useProfile } from "@/features/auth/useProfile";
import { useAuth } from "@/features/auth/useAuth";
import { NotificationBell } from "@/features/dashboard/components/NotificationBell";
import { ProfileMenu } from "@/features/dashboard/components/ProfileMenu";
import { QuickSearch } from "@/features/dashboard/components/QuickSearch";
import { currentISTHour } from "@/shared/dateFormat";
import { Icon } from "@/theme/icons";

function greetingForHour(hour: number) {
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

const ROLE_LABELS: Record<string, string> = { owner: "Owner", employee: "Team Member" };

export function Topbar({ onMenuClick }: { onMenuClick: () => void }) {
  const { role } = useAuth();
  // /auth/profile (not /employees/me) — the latter 404s for Owner, who has no Employee
  // row; this needs to work identically for both roles. Cached via useProfile() —
  // Sidebar's profile card reads the same query, one request total.
  const { data: profile } = useProfile();
  const location = useLocation();
  const mobile = profile?.mobile ?? "";
  const firstName = profile?.name?.trim().split(/\s+/)[0];

  // India business hours, not the viewer's own browser timezone — see
  // frontend/src/shared/dateFormat.ts.
  const greeting = greetingForHour(currentISTHour());
  const roleLabel = (role && ROLE_LABELS[role]) || null;
  const showSearch = role === "owner" || role === "employee";

  return (
    <header className="bg-card border-b border-border px-4 py-4 lg:px-8 lg:py-5">
      <div className="flex items-center gap-4">
        <button type="button" className="lg:hidden text-text/70 shrink-0" onClick={onMenuClick} aria-label="Open menu">
          <Icon name="menu" className="h-5 w-5" />
        </button>

        <div className="min-w-0 flex-1">
          <h1 className="text-lg font-bold text-text truncate">
            {greeting}
            {firstName ? `, ${firstName}` : roleLabel ? `, ${roleLabel}` : ""} <span aria-hidden="true">👋</span>
          </h1>
          <p className="text-2xs text-textSecondary mt-0.5 hidden sm:block">Here&apos;s what&apos;s happening with your business today.</p>
        </div>

        {showSearch && (
          <div className="hidden xl:flex items-center w-64 shrink-0">
            <QuickSearch />
          </div>
        )}

        <div className="flex items-center gap-2 shrink-0">
          {location.pathname === "/dashboard" && <div className="hidden sm:flex items-center gap-2"><DateScopePill /><FiltersButton /></div>}
          {location.pathname.startsWith("/leads") && <RegistrationQRButton />}
          <QuickAddMenu />
          <NotificationBell />
          <Link
            to="/settings"
            className="hidden sm:flex w-9 h-9 rounded-full hover:bg-background items-center justify-center text-text/70"
            aria-label="Settings"
            title="Settings"
          >
            <Icon name="settings" className="h-5 w-5" />
          </Link>
          <div className="w-px h-6 bg-border mx-1 hidden sm:block" />
          <ProfileMenu displayName={profile?.name || mobile || "Account"} />
        </div>
      </div>
      {showSearch && <div className="mt-3 xl:hidden"><QuickSearch /></div>}
      {location.pathname === "/dashboard" && <div className="mt-3 flex flex-wrap items-center justify-between gap-2 sm:hidden"><DateScopePill /><FiltersButton /></div>}
    </header>
  );
}
