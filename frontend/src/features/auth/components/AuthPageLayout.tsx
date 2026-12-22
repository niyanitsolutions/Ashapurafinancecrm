import type { ReactNode } from "react";
import loginBackground from "@/assets/images/login-bg.jpg";
import { Icon } from "@/theme/icons";
import "./login-brand.css";

// Full-screen glassmorphism over a real dark-navy fintech/network background photo (free,
// standard-license Unsplash image — see src/assets/images/ — chosen deliberately over an
// abstract data-network/security look rather than a trading floor or crypto-chart shot).
// Layered gradients on top keep the glass card readable against it at every viewport width.
// `title` is optional: LoginPage renders its own tab-driven heading instead of a static one
// (see LoginPage.tsx) and passes no title, while ForgotPassword/OtpVerification/
// ResetPassword keep using the built-in heading unchanged.
export function AuthPageLayout({ title, subtitle, children, navigation }: { title?: string; subtitle?: string; children: ReactNode; navigation?: ReactNode }) {
  if (navigation) return <main className="ashapura-login">
    <header className="ashapura-login-header">
      <img src="/brand/ashapura-logo.png" alt="Ashapura Financial Services" className="ashapura-login-logo" />
      <nav aria-label="Login mode">{navigation}</nav>
    </header>
    <section className="ashapura-login-shell">
      <aside className="ashapura-login-story" aria-label="Loan assistance">
        <div className="ashapura-story-copy">
          <p className="ashapura-eyebrow">Loan assistance</p>
          <h1>Loans designed for <em>your success.</em></h1>
          <p className="ashapura-story-description">Simple, transparent loan guidance connecting you with the right banking partners.</p>
        </div>
        <picture><source media="(max-width: 767px)" srcSet="/brand/loan-assistance-mobile.png" /><img className="ashapura-adviser-photo" src="/brand/loan-assistance.png" alt="A financial adviser helping customers with their loan journey" /></picture>
        <div className="ashapura-trust"><span><Icon name="shield-check" />Trusted<br />Process</span><span><Icon name="trending-up" />Fast<br />Assistance</span><span><Icon name="referral" />Best Partner<br />Network</span></div>
      </aside>
      <div className="ashapura-login-card">{children}<p className="ashapura-powered">Powered By <span aria-label="love">♥️</span> Niyan IT Solutions</p></div>
    </section>
    <div className="ashapura-login-wave" aria-hidden="true" />
  </main>;
  return (
    <div className={`relative min-h-screen overflow-hidden bg-navy flex items-center justify-center px-4 py-10${navigation ? " login-screen" : ""}`}>
      <div
        className="absolute inset-0 bg-cover bg-center"
        style={{ backgroundImage: `url(${loginBackground})` }}
        aria-hidden="true"
      />
      <div className="absolute inset-0 bg-gradient-to-br from-navy/90 via-navy/85 to-[#1E293B]/90" />
      <div
        className="absolute inset-0 opacity-60"
        style={{ background: "radial-gradient(circle at 15% 20%, rgba(249,115,22,0.16), transparent 45%), radial-gradient(circle at 85% 75%, rgba(37,99,235,0.22), transparent 45%)" }}
      />

      {navigation && <nav aria-label="Login mode" className="absolute right-4 top-4 z-20 flex gap-2">{navigation}</nav>}
      <div className="relative z-10 w-full max-w-md animate-fade-in">
        <div className="text-center mb-8">
          <div className="inline-flex h-14 w-14 items-center justify-center rounded-2xl bg-primary text-white font-bold text-xl shadow-glass mb-4">
            AFS
          </div>
          <h1 className="text-xl font-bold text-white tracking-tight">AFS Financial CRM</h1>
          <p className="text-sm text-white/60 mt-1">Secure Financial Relationship Platform</p>
        </div>

        <div className="rounded-card border border-white/15 bg-white/10 backdrop-blur-xl shadow-glass p-8 animate-slide-up">
          {title && (
            <>
              <h2 className="text-lg font-semibold text-white">{title}</h2>
              {subtitle && <p className="text-sm text-white/60 mt-1">{subtitle}</p>}
            </>
          )}
          <div className={title ? "mt-6" : ""}>{children}</div>
        </div>

        <p className="text-center text-xs text-white/40 mt-6 tracking-wide">Secure · Fast · Trusted</p>
      </div>
    </div>
  );
}
