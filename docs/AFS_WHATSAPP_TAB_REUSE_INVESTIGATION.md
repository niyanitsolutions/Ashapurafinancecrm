# WhatsApp multiple-tab investigation

22 December 2026. **Implemented the explicitly approved fallback: reuse a controllable managed tab; after control is lost, use the existing current-tab HTTPS anchor without opening another tab.**

## Confirmed findings

The existing helper already has one fixed `afs-crm-whatsapp` target and one module-level handle shared by all ten sections. It does not generate customer-specific names or use `noopener`. The component invokes it once per ordinary click. Popup-blocked fallback is a normal same-tab anchor, not a second popup.

The defective assumption is that `chatWindow.closed === true` means the employee physically closed WhatsApp. Chrome also returns true for a handle severed by Cross-Origin-Opener-Policy while the external tab remains open. The helper then calls `window.open` again. The old isolated context cannot be found/controlled by the CRM, so another WhatsApp tab is created.

This was reproduced with the **actual existing navigation function**, extracted without changing its behavior, in a fresh isolated Chrome context. No personal browser profile, production account, customer record or WhatsApp session was accessed. Test numbers were fictional North American 202-555-01xx numbers, and no messages were sent.

## Actual Chrome evidence

| Destination | Customer A total tabs | Customer B | Customer C | Handle after navigation |
|---|---:|---:|---:|---|
| Real HTTP local page serving COOP isolation | 2 | 3 | 4 | `closed: true`; destination tabs remain open |
| Live public WhatsApp landing journey | 2 | 3 | 4 | `closed: true`; destination tabs remain open |

Each context starts with one CRM test page. Thus the three selections create one, two and three external tabs respectively.

The successful live network probe observed:

- `https://wa.me`: HTTP 302, `Cross-Origin-Opener-Policy: unsafe-none`.
- Redirected `https://api.whatsapp.com`: HTTP 200, `Cross-Origin-Opener-Policy: same-origin-allow-popups` (some responses also include a reporting directive).
- Chrome severs the retained handle after that redirect, even with the fixed named target and without `noopener`.

An initial sandboxed live attempt failed to load the destination and collected no response headers; it is **not** counted as proof of live reuse. The successful subsequent public-network probe supplies the evidence above. These are anonymous landing-page tests, not authenticated WhatsApp Web conversation tests or physical-app handoff tests.

The earlier intercepted-destination tests did not serve WhatsApp's COOP policy. They proved reuse only while a usable handle survives and therefore missed this real failure. Their success must not be presented as proof of live WhatsApp tab reuse.

## Browser constraint and approved choice

Once the browser moves WhatsApp into a different browsing-context group, standard page JavaScript cannot recover its handle or reliably distinguish it from a physically closed tab. A named target does not override this policy. The application therefore cannot guarantee both “always reuse the isolated external tab” and “automatically open a replacement only after physical closure.” [MDN COOP documentation](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cross-Origin-Opener-Policy), [MDN window.open documentation](https://developer.mozilla.org/en-US/docs/Web/API/Window/open).

A same-tab HTTPS fallback avoids additional tabs but cannot recover control of the already-isolated tab. The user explicitly approved: **“Prevent new tabs; use the current-tab HTTPS fallback when control is lost.”** This supersedes the original automatic replacement requirement after physical closure: closure and isolation cannot reliably be distinguished. The fallback replaces the CRM page with WhatsApp; the earlier isolated tab can remain open. This is a guarantee against additional CRM-created tabs within that CRM tab session, not a claim that only one page displays WhatsApp.

The shared helper records its first managed opening attempt in sessionStorage before window.open. An accessible handle is reused normally; a lost/closed/inaccessible handle returns false so the existing anchor navigates the current tab. The marker survives CRM refresh. Blocked popups and denied storage also use the current-tab anchor. Only one managed opening attempt is allowed per CRM tab session; manually creating a new CRM tab is a separate session. No changes to phone normalization, URL validation, appearance, APIs, records or permissions were made.

## Validation and scope

Focused utility/component/ten-section tests: **46 passed in three files**. Coverage includes retained-handle reuse, closed/severed handles, module refresh with persisted guard, denied sessionStorage, popup denial/exception, invalid destinations, formatting and all ten section integrations. jsdom emits its expected unsupported full-navigation diagnostic for the real anchor fallback; actual navigation is checked separately in Chrome.

TypeScript passed. ESLint: zero errors, eight existing warnings. Production frontend build passed (17.03 seconds), with bundle-size advisory warnings. No backend changes; backend tests are not applicable.

Production-build Chrome UI regression: **20 section/viewport scenarios passed** (all ten sections at 1440px and 390px). Controlled destinations verify reusable handles, row destinations, disabled invalid contacts, viewport containment, preservation of a manually opened tab, and popup fallback. Search, empty states, pagination, refresh and route switching also passed. Section scenarios start with explicitly reset test guards; actual COOP and persistent-guard behavior are validated by the separate live/isolation probe.

Final actual Chrome/public WhatsApp and real HTTP COOP probes both observed **2 → 2 → 2 → 2 total tabs** for A, B, C and repeated C. A opens the managed tab; B/C/repeated C navigate the original test tab through the approved HTTPS fallback. Returning to/reloading the CRM fixture retains the guard. Public WhatsApp returned HTTP 200 and its actual COOP headers. No WhatsApp account was signed in; native application handoff and authenticated conversations remain untested. Destination pages can attempt a native protocol and return auxiliary 404 responses; those are not CRM errors or evidence of message delivery.

Exact changed files and reasons:

- `scripts/whatsapp-tab-isolation-check.mjs`: fresh Chrome live-public and real HTTP COOP investigation using the existing navigation function.
- `docs/AFS_WHATSAPP_TAB_REUSE_INVESTIGATION.md`: this report.
- `frontend/src/shared/whatsapp.ts`: persist opening-attempt guard and use the existing current-tab fallback after control loss.
- `frontend/src/shared/whatsapp.test.ts`: regressions for the approved fallback and storage/refresh safety.
- `scripts/whatsapp-browser-check.mjs`: explicitly isolate section test scenarios and reset only test storage between them; exercise popup denial independently of the persisted guard. Controlled destinations do not establish live COOP reuse.

Initial working tree was clean. Diagnostic logs/results and the original source snapshot are in the ignored `frontend/node_modules/.cache/whatsapp-tab-fix/` directory. Final live results are in `final-isolation-results.json`; original baseline is retained in `live-probe.log`. No commit, push, deployment, production database access or service restart was performed.
