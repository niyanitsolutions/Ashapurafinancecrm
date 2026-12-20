# AFS domain migration: code-level audit and implementation

## A. Migration summary and status

- Previous hostname: `afs.niyanitsolutions.com` (historical audit label only).
- Canonical production origin: `https://portal.ashapurafinancialservices.com`.
- Login: `https://portal.ashapurafinancialservices.com/login`.
- Canonical production API: `https://portal.ashapurafinancialservices.com/api/v1`.
- Branch: `main`; initial HEAD: `8208bffafb94748614db2eb704e99f917698a680`.
- The original domain-only task started with a clean working tree. The expanded
  assignment resumed with the three domain-edited files and this untracked report
  from that task. Those changes were preserved and completed, not reset.

| Required final category | Status |
| --- | --- |
| Completed in code | Active runbook references replaced; production templates and examples aligned; JSON-array CORS compatibility implemented; regression and build checks completed |
| Completed in production infrastructure | User reports DNS, Nginx/HTTPS, old-host rejection, certificate/renewal, environment variables, service restarts and healthy API completed manually. Not repeated, undone or independently verified here |
| Pending external configuration | Meta/provider dashboard registrations, existing provider public origins and S3/browser-origin settings require verification where configured |
| Pending production verification | Deploy the reviewed code through the existing release process, then verify actual browser login, JSON-format CORS, links, OAuth, uploads/downloads and configured integrations on the new origin |

No production connection, deployment, DNS/TLS/Nginx/systemd edit, database change,
role/permission change, financial change, dependency addition, staging, commit or
push was performed. Production environment files and credentials remain untouched.

## B. Areas inspected and implementation decisions

| Area | Finding / action |
| --- | --- |
| Frontend fetch/API clients | Shared client reads existing `VITE_API_BASE_URL`, with `/api/v1` fallback. No component API-host rewrite required |
| Login/logout, PIN/OTP, reset, activation/invitation | Existing API/relative navigation paths; no hardcoded old hostname. Preserve auth/session behavior |
| Browser navigation and Partner sharing | Relative routes and `location.origin + link.path`; serving at the new origin produces new-host links without rewriting customer records or tokens |
| Frontend examples and build | Keep localhost development default; document production URL. Production deployment example uses the canonical absolute API URL. Verified compiled bundle contains it |
| OAuth/frontend error redirects | Meta callback uses `request.url_for`; final redirects use `FRONTEND_BASE_URL` plus existing integration route and encoded query parameters |
| Secure application links | `CustomerService.build_secure_link_url` reads `FRONTEND_BASE_URL`, retaining `/apply/{code}` |
| CORS/settings | Concrete compatibility defect: documented production JSON-array string was previously split as CSV, leaving brackets/quotes in an invalid literal origin. Parse a JSON string array when provided; preserve existing CSV and localhost behavior |
| File/document uploads, downloads and exports | Existing shared API/blob helpers, relative routes and S3 presigned URLs. Do not rewrite storage/provider hosts or object keys |
| Workers/notifications/templates | No old-host literal in code. Existing configured public/link origins remain authoritative; no delivery or job behavior changed |
| Voice callbacks/WebSockets | Existing Smartflo/Airtel URLs derive from stored `public_origin`; media uses corresponding `wss://` origin. Stored settings were not queried or modified |
| Cookies/trusted hosts | No old-host cookie domain/TrustedHost constant found; no cookie/auth/middleware policy changed |
| Nginx/Docker/Compose | Repository Nginx uses wildcard server name and internal backend proxy. Preserve internal service addresses. Isolated staging Dockerfile deliberately retains same-origin `/api/v1` rather than pointing staging at production |
| CI, deployment, monitoring, backup scripts | No remaining old-host active instruction. CI uses existing build configuration. No backup/restore/migration/index script was executed |
| PWA, service worker, manifest, sitemap, robots | No domain-specific implementation/reference found requiring a change; no feature added |
| Razorpay / Google OAuth | No implemented callback flow found requiring a repository domain substitution. No provider or route was invented or enabled |

### CORS compatibility details

`Settings.cors_origin_list` now accepts both:

```dotenv
CORS_ORIGINS=["https://portal.ashapurafinancialservices.com"]
```

and the existing comma-separated form. Malformed JSON/non-string array entries
fail with a configuration error without echoing the supplied value. Empty lists
stay empty. No origins are automatically granted or broadened. The same property
continues to feed FastAPI CORS and existing storage/preflight tooling.

Actual preflight tests verify the configured new origin and localhost are allowed,
while an unapproved origin is rejected. This is input-format compatibility for the
existing origin list, not a change to roles, authorization or tenant isolation.

## C. Exact files changed

| File | Change and reason |
| --- | --- |
| `backend/app/config/settings.py` | Add JSON-array parsing to the existing CORS-origin accessor; retain CSV support |
| `tests/unit/test_domain_configuration.py` | 13 unit/in-process tests for JSON/CSV CORS, malformed input, real preflight allow/deny, localhost and URL generation |
| `backend/.env.example` | Add public production CORS/frontend examples; retain localhost defaults and all other variables |
| `frontend/.env.example` | Document canonical production API value; retain localhost default |
| `deployment/partner-release/backend.env.example` | Replace two origin placeholders with the canonical public origin |
| `deployment/partner-release/frontend.env.example` | Set canonical absolute production API value; document isolated staging/local override |
| `README.md` | Add production login/API links and link to this report |
| `docs/VOICE_CALLBACK_OPERATIONS.md` | Replace one hostname in current operational instructions |
| `docs/VOICE_INTEGRATION_OPERATIONS_2026_10_17.md` | Replace two hostnames, including health check; retain command paths and all other instructions |
| `docs/AFS_DOMAIN_MIGRATION_REPORT.md` | Consolidate original and expanded assignment findings, code change, tests and later rollout instructions |

Runbook edits were byte substitutions preserving original encoding and line endings.
No files were removed, moved or renamed. No tests/assertions were weakened. The
TypeScript generated build-info artifact was restored to its committed bytes.

## D. Old-domain audit and current configuration

The original complete file-by-file audit covered 2,100 repository/source/config/build
files and found three old-host references in the two active runbooks above. All
three were corrected. The final scan includes tracked/non-ignored files, root
frontend/backend environment profiles and generated frontend assets, checking
UTF-8 and UTF-16 forms so binary-marked files are not silently skipped.

Git history, dependency installations, cache databases and unrelated runtime logs
are not rewritten. No production database or stored integration records were read.

| Classification | Remaining old-host references |
| --- | --- |
| A. Active runtime code | 0 |
| B. Active versioned configuration/deployment instructions | 0 |
| C. Current-production tests/fixtures | 0 |
| D. Historical documentation | 1: the previous-hostname label at the start of this report |
| E. External provider settings | Unknown; not inspected. Verification actions below |

Final byte audit: 2,102 repository/source/config/build files inspected. The only target-hostname match is the historical label in this report; zero active-code/configuration/test matches remain. `git diff --check` passes.

Production values using existing variable names:

```dotenv
FRONTEND_BASE_URL=https://portal.ashapurafinancialservices.com
CORS_ORIGINS=["https://portal.ashapurafinancialservices.com"]
VITE_API_BASE_URL=https://portal.ashapurafinancialservices.com/api/v1
```

The backend deployment example also supports its equivalent single-origin CSV
value. `/api/v1` remains an intentional same-origin option for generic/staging
Docker builds and the shared client fallback; on the production host it resolves
to the canonical production API. Localhost examples and staging hosts are not
production-domain replacements.

Ignored local production environment profiles are not evidence of deployed server
configuration and were not overwritten. The local `frontend/.env.production` profile
still contains the stale value `http://api.afs-crm.com/api/v1` (not used by the validated build); developers must use the documented explicit
production build environment or align their own local profile through the existing
configuration process. The production server environment is reported updated by
the user. No new configuration variable was invented.

## E. Integration matrix and pending external verification

| Integration | Existing source / destination path | Expected production destination | Code / external action |
| --- | --- | --- | --- |
| Meta/Facebook OAuth | Request-derived `/api/v1/integration-configs/oauth/callback` | Canonical origin + same callback path | No route/provider API change; verify App Domains and exact allowed redirect URI externally |
| Meta lead webhook | `/api/v1/lead-capture/webhooks/meta` | Canonical origin + same path | Preserve tokens/subscriptions; verify callback registration in Meta dashboard |
| Meta post-OAuth frontend redirect | `FRONTEND_BASE_URL` + `/integrations/{config_id}` and query | Canonical origin + existing route/query | Existing config mechanism unchanged; existing regression tests passed |
| Smartflo voice | Stored `public_origin` + `/api/v1/voice-assistant/smartflo` | New origin plus `/webhooks/incoming`, `/webhooks/answered`, `/webhooks/hangup`, `/stream/resolve`; `wss` media | Verify stored origin and configured provider URLs manually; no live calls/settings change |
| Airtel voice | Stored `public_origin` + `/api/v1/voice-assistant/airtel` | New origin + `/webhooks/events`, `/webhooks/cdr`; corresponding `wss` media | Existing adapter marks URLs unverified/do-not-register pending its authentication/correlation contract; do not bypass those gates |
| Email / SMS / WhatsApp | Existing delivery adapter and generated application/Partner links | New-origin link content where generated by CRM | Provider API hosts unchanged; review externally stored templates/allowed origins only if they contain a CRM URL |
| S3/private documents | Presigned storage URLs and existing bucket CORS tooling | Existing bucket URLs unchanged; new browser origin allowed where needed | Verify bucket CORS through approved process. No AWS or storage command executed |
| Razorpay / Google OAuth | No implemented domain callback found | Not applicable to code audited | No speculative route/provider modification |

These voice URL shapes are existing configuration outputs, not permission to enable
live calls or register blocked/unverified adapters. Existing verification gates are
unchanged. No external dashboard, persisted provider origin, bucket policy or callback
registration is claimed updated. The user reports DNS, ingress, certificate,
old-host rejection and service availability completed. Those tasks are not pending
implementation here and must not be repeated just because this report contains
verification/deployment instructions.

## F. Testing results

- Full frontend regression: **142 files / 821 tests passed**, 557.25 seconds. The
  PowerShell wrapper returns exit 1 for expected test stderr; the saved Vitest
  summary explicitly reports all files/tests passing. No assertion was suppressed.
- Expanded backend unit/integration/API selection: **76 passed, 58 deselected**,
  66.37 seconds. Includes the 13 new domain tests, existing field/dashboard checks,
  secure links, invitations/resets, integration configuration and OAuth behavior.
- Earlier URL/configuration API-only selection: **31 passed**, 58 deselected,
  107.08 seconds. Not added to 76 as if they were disjoint tests.
- TypeScript: passed.
- ESLint: zero errors; eight existing fast-refresh warnings.
- Production frontend build: passed with explicit canonical absolute API value,
  589 modules, 12.70 seconds. Bundle inspection confirms the canonical API string
  is present and old hostname/stale local API origin are absent. Existing Zod
  annotations and large-chunk warnings remain.
- Changed Python settings/test Ruff lint: passed. Compile/import checks passed.
- New domain test formatting: passed. Settings formatting check reports one
  pre-existing long DEBUG-error line; reproduced from original HEAD. It was left
  unchanged to avoid an unrelated formatting edit.
- Full backend Ruff retains the pre-existing I001 import ordering in
  `backend/app/worker/worker_settings.py`, reproduced at original HEAD. That file
  was not edited; lint failures were not suppressed.
- No dependency installation or version change was required.
- Tests use dummy configuration and existing isolated/in-memory fixtures; no real
  production customer records, credentials or live provider operations.

Artifacts: `frontend/node_modules/.cache/domain-migration-validation/` contains
ignored local test/lint logs. No secret values or connection strings are included
in this report. No production verification is inferred from local tests.

## G. Later code deployment commands: documentation only

The paths below follow the existing user-supplied runbooks. First verify the actual
service working directories and approved release location. These commands are for
a later approved deployment of the reviewed code, after that release has been
placed in the repository through the existing release process. They were NOT run.
There is no assistant-created commit to deploy. Do not repeat DNS, Nginx, SSL,
certificate deletion, renewal or infrastructure migration steps.

```bash
cd ~/Ashapurafinancecrm
git status --short
git rev-parse HEAD
git diff --check
source ~/afscrm-venv/bin/activate
python -m pip check
cd backend
python -c 'from app.config.settings import get_settings; s=get_settings(); o="https://portal.ashapurafinancialservices.com"; assert s.frontend_base_url.rstrip("/")==o; assert o in s.cors_origin_list; print("Public origin configuration OK")'
cd ../frontend
npm ci
npm run typecheck
npm run lint
VITE_API_BASE_URL=https://portal.ashapurafinancialservices.com/api/v1 npm run build
sudo systemctl restart afs-crm-backend
sudo systemctl restart afs-crm-arq-worker
systemctl is-active afs-crm-backend afs-crm-arq-worker
curl --fail --silent --show-error https://portal.ashapurafinancialservices.com/api/v1/health
```

Stop if service paths, worktree state or the reviewed release do not match. Do not
print environment files, secret keys, connection strings or tokens. Preserve the
existing secret configuration. No database migration, reconciliation, index action
or data cleanup is required by this change.

After an approved code release, verify actual new-domain browser login, CORS
preflight using the configured JSON format, secure/Partner link sharing, OAuth,
file upload/download and any configured provider callbacks with disposable test
identities. The user's existing healthy `/health` result does not independently
prove those browser/provider workflows. No live production check was performed here.
