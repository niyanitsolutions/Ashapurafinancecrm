# Login and branding UI update

22 December 2026. UI-only implementation. No commit, push, deployment, production restart or production data change.

## Changes

- Customer, Employee and Partner login share the reference-inspired Ashapura design: gold branding, navy/orange palette, loan-assistance imagery and white form card.
- Mobile uses a stacked hero and rounded card, trust tiles, pill controls, an orange **Register** button and navy Login action. Tablet/desktop retain the requested side-by-side navy marketing panel and light form panel.
- Customer account-access footer text is replaced by **Powered By ♥️ Niyan IT Solutions**. This footer appears in all three login modes.
- Browser title is **Ashapura Financial services**. The local logo asset supplies the favicon and Apple touch icon.
- The staff sidebar header now displays the logo and **Ashapura Financial Services**. Customer and Partner portal branding also uses the logo; Partner header/sidebar naming is consistent.
- The existing Customer registration action displays **Register**; password migration displays **Sign in with password**. Their routes, handlers, existing accessible names and policy conditions remain intact. PIN visibility is presented as an eye icon using the existing toggle state.

Role-specific controls were preserved. Employee/Partner password login was not converted to PIN login, and no employee registration action was invented. The Employee access checkbox remains available under its existing rules. Customer password migration remains conditional on the existing policy. Registration, OTP, recovery, referral consent/return paths, geofencing, role checks, session handling and APIs were not changed.

## Files

| File | Purpose |
|---|---|
| `frontend/src/features/auth/components/AuthPageLayout.tsx` | Shared login-only responsive shell; standalone registration/recovery layouts remain unchanged |
| `frontend/src/features/auth/components/login-brand.css` | New scoped login styling |
| `frontend/src/features/auth/pages/LoginPage.tsx` | Mode-button presentation, welcome heading and subtitle |
| `frontend/src/features/auth/components/PinAuthPanel.tsx` | Presentation-only field/action arrangement, placeholders, eye icon and labels |
| `frontend/src/components/layout/Sidebar.tsx` | Staff sidebar logo and name |
| `frontend/src/features/customer/components/CustomerPortalLayout.tsx` | Customer header logo |
| `frontend/src/features/referral_partner_management/components/ReferralPartnerPortalLayout.tsx` | Partner header/sidebar logo and company name |
| `frontend/index.html` | Title and icon links |
| `frontend/public/brand/ashapura-logo.png` | New reference-derived transparent logo asset |
| `frontend/public/brand/loan-assistance.png` | New desktop/tablet hero photo asset |
| `frontend/public/brand/loan-assistance-mobile.png` | New mobile couple/laptop cutout |
| `scripts/login-brand-browser-check.mjs` | Local browser presentation/controls checks |
| `docs/AFS_LOGIN_BRANDING_UI_REPORT.md` | This report |

The working tree was clean at the start. No existing user changes were overwritten. No backend, database, permission, environment file, package or unrelated module was modified. Existing tests and their assertions were retained.

The imagegen skill prepared raster assets from the supplied visual references; these are reference-derived assets, not byte-identical copies of original uploaded image files. They are stored locally in the project, with no runtime image-service dependency. The layout recreates the references responsively rather than embedding a screenshot as a nonfunctional page.

## Validation

| Check | Result |
|---|---|
| Existing auth/PIN/referral tests | **18 passed**, four files |
| Initial TypeScript | Passed, exit 0 |
| Initial repository ESLint | Passed, no errors; eight existing fast-refresh warnings |
| Final production build with all assets | Passed, exit 0 |
| Chrome responsive scenarios | **15 passed**: Customer/Employee/Partner at 320/390/768/1024/1440 px |
| Full frontend regression | **144 files, 863 tests passed**, 385.75 seconds |
| Final TypeScript | Passed, exit 0 |
| Final repository ESLint | Passed, exit 0; eight existing fast-refresh warnings |
| Git whitespace/scope review | Passed |

Browser checks verify loaded logo/hero assets, title/favicon links, footer, absence of the old account-access line, orange Customer Register action, original registration route, PIN show/hide and the existing form controls, with no horizontal overflow or JavaScript page errors. The local preview uses controlled API responses and blocks external hosts; no production credentials or customer records are used. Initial browser screenshots exposed a missing `success` field in the test's policy response; the test fixture was corrected and rerun. Final screenshots wait for finite UI animations before capture.

Mobile and tablet screenshots were inspected. The full frontend suite is run because shared portal brand headers were updated. Backend tests are not rerun for this frontend-only task; no backend logic or API contract changed. Browser tests do not claim live production authentication or SMS delivery.

Logs: ignored `frontend/node_modules/.cache/login-brand-*.log`. Screenshots and results: ignored `frontend/node_modules/.cache/login-brand-validation/`.

Existing build warnings about annotation placement/chunk size and existing ESLint fast-refresh warnings are unrelated to this change. No migrations or external configuration are required.

## Follow-up: fit login within the viewport

The fixed 650px card minimum, large mobile hero and generous margins caused scrolling on shorter screens. The follow-up changes only `login-brand.css`, the existing browser check and this report. Branding, form handlers and workflows remain unchanged.

The normal login now uses dynamic viewport height, a height-aware header/card, and compact spacing on short screens. Mobile hero height uses the space remaining after the form. On screens up to 760px high, Login/Register share one row to keep every control visible. Taller phones retain stacked buttons. Scrollbars are not merely hidden: browser assertions verify document height, card/shell overflow, footer position, control bounds and non-overlapping marketing text/trust badges.

**Executed follow-up validation:** 18 existing authentication/referral tests passed; ESLint passed with the same eight existing warnings; production build passed. The expanded Chrome check passed **33 scenarios** across all three modes at 320×568, 360×640, 390×667, 390×844, 430×803, 768×1024, 1024×768, 1366×650, 1366×768, 1440×900 and 1920×909. All normal login controls and the footer fit without horizontal/vertical scrolling or clipping. Mobile screenshots at 320×568 and 430×803 were visually inspected.

Long validation messages, recovery steps and very short viewports below 500px (including keyboard/landscape situations) may expand naturally so essential controls cannot become inaccessible. The no-scroll result applies to the tested normal login states with the keyboard closed. No global body scroll lock was introduced.

Follow-up logs: `login-fit-tests.log`, `login-fit-eslint.log`, `login-fit-build.log`, `login-fit-browser.log` in the ignored frontend cache. TypeScript/full frontend and backend tests were not rerun for this CSS-only follow-up. No commit, push, deployment or production change was performed.

## Follow-up: mobile lift and desktop alignment

The mobile card now sits up to 40px higher when viewport height permits; very short screens retain the space needed to keep all controls visible. On desktop/tablet, the welcome heading and subtitle are centered, and the entire form block is vertically centered in its panel, moving it downward into the previously unused bottom space. No fields, branding or workflow logic changed.

Only the scoped login stylesheet, existing browser check and this report changed. The production build passed. All **33 browser scenarios** passed again, including added assertions for desktop heading/content centering and the mobile card lift, while retaining overflow, footer, control visibility and hero-overlap checks. Mobile 430×803 and desktop 1920×909 screenshots were visually inspected. Logs: `login-position-build.log` and `login-position-browser.log`. No commit, push or deployment.

## Follow-up: remove mobile trust tiles and overlap the laptop

The three trust tiles are now hidden on mobile, and the login card is raised another 20–36px to overlap approximately the middle of the laptop image. Desktop rules, assets and authentication logic remain unchanged. Only the mobile stylesheet rules, browser assertions and this report changed.

The production build and all **33 browser scenarios** passed. New assertions verify hidden mobile trust tiles, card/photo overlap, no covered marketing text, and retained viewport fit/control visibility. Desktop centering checks still pass. The 430×803 mobile screenshot was visually inspected. Logs: `login-mobile-overlap-build.log`, `login-mobile-overlap-browser.log`. No commit, push or deployment.
