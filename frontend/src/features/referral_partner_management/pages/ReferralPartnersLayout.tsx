import { Outlet } from "react-router-dom";
import { ModuleTabs } from "@/components/layout/ModuleTabs";
import { usePermissions } from "@/features/access_control/usePermissions";

const TABS = [
  { label: "Partners", to: "/referral-partners", matchKey: "referral_partners" },
  { label: "Commission Rules", to: "/commission-rules", matchKey: "commission_rules" },
  { label: "Commission Payouts", to: "/commission-ledger", matchKey: "commission_ledger" },
];

export function ReferralPartnersLayout() {
  const { isOwner } = usePermissions();
  const tabs = isOwner ? [...TABS,
    { label: "KYC Review", to: "/referral-partners/kyc-review", matchKey: "referral_partners" },
    { label: "KYC Configuration", to: "/referral-partners/kyc-configuration", matchKey: "referral_partners" },
    { label: "Partner Reports", to: "/referral-partners/reports", matchKey: "referral_partners" },
  ] : TABS;
  return (
    <>
      <ModuleTabs tabs={tabs} />
      <Outlet />
    </>
  );
}
