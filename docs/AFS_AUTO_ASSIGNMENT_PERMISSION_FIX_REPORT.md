# AFS CRM - final permission and assignment validation

Validation date: 30 November 2026 (IST).

**Local validation: COMPLETE.** Final whole-backend run: **1,855 passed, 140 opt-in skipped**; final integrated browser/MongoDB/worker run: **72 passed, no skips**; frontend: **548 passed across 106 files**. All three commands exited **0**. Backend cleanup and temporary execution-state restoration also completed successfully. Build, lint, strict typing and dependency advisory checks passed within the scopes recorded below.

**Production decision: NOT READY for live release approval.** The local fixes and evidence below are prepared for owner review and manual environment validation. Docker builds/runtime verification remain incomplete and no authorized staging environment exists. At the owner's latest request, Docker work has stopped to reduce laptop load. No production service was accessed, restarted or deployed. The final readiness addendum below supersedes earlier follow-up statements and distinguishes completed checks from outstanding release gates.

## Permission correction review

The correction was already present at the start of this validation. Git diff review and an AST comparison against HEAD established that:

- `reject_lead`, `get_lead_scoped`, `_scope_query` and `_get_lead_less_application_scoped` retain their original bodies.
- `set_stage` adds the Leads View/Edit check before the original ownership and stage validation logic. Its original body is otherwise preserved.
- The direct Application move adds the same check before its original ownership and document-completion logic. Its original body is otherwise preserved.
- The existing permission engine still enforces View as a prerequisite for mutation grants. Owner remains the implemented unrestricted role; `super_admin` is marked as a future role in the repository and has no existing Owner-equivalent bypass.

Evidence: `scripts/dev/.local-run/afs-authorization-diff.json` (all preservation comparisons true, exit 0). Six added backend regressions cover both grants, either missing grant, ownership, Owner override and the unchanged rejection service/route boundary. Existing Lead lifecycle and rejection tests are included in the combined backend run.

A remaining frontend mismatch was corrected in `frontend/src/features/daily_operations/MoveToDailyFollowUp.tsx`: the movement button now requires Leads View and Edit, together with the existing Daily Follow-up Create permission. The browser matrix deliberately removes Customer Edit, demonstrating that the corrected Leads permission controls this action. Daily Update record authorization itself was not changed.

## Employee browser and API matrix

Real production-build pages authenticated disposable employees through the local FastAPI login endpoint. Permission grants and record ownership were stored in disposable real MongoDB databases. Browser API routes forwarded requests to real local FastAPI endpoints; permission and assignment responses were not mocked. The existing API test fixture retains its auth Redis and external transport/storage doubles. The separate worker process uses actual loopback Redis and MongoDB.

| Scenario | Visible behavior | Lead read/update | Application workspace/move | Legacy direct Application move |
| --- | --- | --- | --- | --- |
| Assigned employee, Leads View + Edit | View and Update; linked Lead and direct Application dialogs open; movement button works without Customer Edit | 200 / 200 | 200 / 200 | 200 |
| Assigned employee, Leads View only | View visible; Update absent | 200 / 403 | 200 / 403 | 403 |
| Employee with Edit grant but no Leads View | Access denied; Update absent | 403 / 403 | 403 / 403 | 403 |
| View + Edit employee, another employee's records | Other record absent from collection; Update absent | Update 403 | Move 403 | 403 |
| Owner, another employee's records | View and Update available | Update 200 | Move 200 | 200 |
| Edit revoked after login | Same authenticated token immediately denied; page reload retains View and removes Update | Update 403 | Move 403 | Covered by the missing-grant regression |

The refresh behavior remains the established one: backend authorization reads current grants immediately; visible actions refresh on protected-screen remount/reload. The tested session remains signed in with View access after Edit is revoked.

Machine evidence: [browser-results.json](screenshots/afs-final-permission/browser-results.json), with screenshots in [afs-final-permission](screenshots/afs-final-permission/). The test asserts actual UI actions and API status codes for the linked Lead, current direct Application and legacy direct Application paths.

## Auto Assignment through settings UI and configured worker

The Owner enabled assignment and selected the employee rotation through `/settings/auto-assignment`, then submitted the actual settings form. Before starting any worker, the test observed `distribution_pending=true` in the persisted settings document and verified that the old unassigned records were still unassigned. Both the Lead and Application backlog lacked pending markers.

An independent ARQ process loaded the repository's actual `WorkerSettings`, startup hook and complete cron configuration. Only the database, queue name, health key, health interval and Windows signal handling were isolated for the test. It used actual loopback Redis. No recovery service was invoked by the test to simulate the worker, and no worker result was mocked.

The scheduled `check_daily_operations_notifications` job processed the durable request. Assertions waited for both collections, assignment-event delivery and the stored scan-completion flag, rather than treating the flag alone as proof of successful assignment.

| Population | Assigned | Skipped / preserved | Failed |
| --- | --- | --- | --- |
| Existing backlog: three Leads and one Application, all without pending markers | 4 | 0 | 0 |
| Existing manual assignments: three Leads and nine Applications | 0 | 12 | 0 |
| New incoming Lead created through the real API after the settings save | 1 | 0 | 0 |

Five persisted automatic-assignment audit events confirm rotation A -> B -> A -> B -> A across the collection boundary and new intake. All 12 manual assignees remain unchanged. The scan finishes with `distribution_pending=false`, and the ARQ health snapshot reports zero failed jobs and an empty queue after completion. The skipped count above is derived from the preserved seeded records excluded by the worker's assignment filter; it is not an invented worker response counter. ARQ completed-job counts are separate from assigned-record counts.

Latest recorded local ARQ snapshot: `Nov-30 16:32:01 j_complete=24 j_failed=0 j_retried=0 j_ongoing=0 queued=0`. This is local historical evidence, not deployed runtime health. The worker log contains the scheduled assignment job.

Evidence: [worker-results.json](screenshots/afs-final-permission/worker-results.json), `docs/screenshots/afs-final-permission/worker.log` and the settings screenshot in the same directory. Local test databases are dropped by fixture teardown and the worker/API/MongoDB processes owned by the harness are stopped.

## Daily handover regression

The real browser journey passes at **390, 768 and 1366 pixels**. It covers movement with document verification preserved, top/bottom movement controls, Owner transfer, sender denial with history retained, receiver updates, disbursement persistence, top-up scheduling, original financial/follow-up context and absence of document-level horizontal overflow. Assignment-based Daily Update authorization is preserved.

Evidence: [Daily handover results](screenshots/daily-handover-2026-11-26/results.json) and screenshots in that directory.

The Document Collection browser suite also exercises its linked Daily Follow-up modal at all three widths. A repeated run exposed two simultaneous success messages while nested dialogs closed. The test now waits for both specific dialogs to detach before finding the success message. Its dialog-count, saved-state, URL and failure-retains-input assertions remain intact. Failure evidence is retained in `scripts/dev/.local-run/afs-browser-locator-failure.log`; no assertions or tests were removed.

## Earlier permission-correction command evidence

All log and exit files below are under `scripts/dev/.local-run/`.

`afs-final-summary.json` records all seven final command exit codes as 0 and confirms that every harness-owned API and MongoDB port is closed after teardown. `afs-final-diff-check.exit` is 0.

| Check | Exact final result | Exit | Evidence stem |
| --- | --- | --- | --- |
| Expanded combined backend suite | 227 passed, 28 opt-in skips, 116 dependency warnings; 351.85 seconds | 0 | `afs-final-combined-backend` |
| Final combined browser and real-MongoDB suite | 37 passed, zero failed, zero skipped; 812.74 seconds | 0 | `afs-final-confirmed` |
| Separate real-MongoDB Document Collection checks | 3 passed; 71.12 seconds | 0 | `afs-real-document-backend` |
| Full frontend Vitest suite | 548 passed across 106 files; 199.35 seconds | 0 | `afs-final-frontend` |
| Production build, including TypeScript | Passed; Vite 25.27 seconds; large-chunk warning | 0 | `afs-final-build` |
| Frontend lint | Zero errors, eight existing warnings | 0 | `afs-final-lint` |
| Ruff for changed backend modules and new Python validation files | All checks passed | 0 | `afs-final-ruff` |
| Both new/updated browser scripts, Node syntax checks | Both passed | 0 / 0 | `afs-browser-syntax.json` |

The 28 opt-in skips in the first backend command are the 25 real-MongoDB Daily handover checks and three real-MongoDB Document Collection checks. All 28 items were executed successfully in the final integrated command, which additionally includes five assignment MongoDB race checks and all four browser journeys. Its 37 passing items comprise four browser journeys and 33 real-MongoDB backend checks.

Backend command, using the repository virtual environment with `DEBUG=false` and `PYTHONPATH=backend`:

```text
python -m pytest -c backend/pyproject.toml tests/api/test_final_permission_regression.py tests/api/test_assignment_enhancement.py tests/api/test_document_collection_lifecycle.py tests/api/test_document_collection_correction.py tests/api/test_unified_operations.py tests/api/test_daily_operations.py tests/api/test_leads.py tests/api/test_access_control.py tests/api/test_assignment_consistency.py tests/api/test_daily_handover_enhancement.py -q --tb=short
```

Final integrated command (the harness creates its own loopback replica set and enables browser/MongoDB opt-ins):

```text
python scripts/dev/afs-final-validation.py tests/api/test_assignment_enhancement_browser.py tests/api/test_document_collection_correction_browser.py tests/api/test_daily_handover_browser.py tests/api/test_final_permission_browser.py tests/api/test_assignment_enhancement_mongo.py tests/api/test_daily_handover_enhancement.py tests/api/test_document_collection_correction.py -x
```

The harness invokes pytest with `-c backend/pyproject.toml -q --tb=short -s`, captures the process return code and writes matching `.log` and `.exit` files. This run uses `AFS_FINAL_RUN_LABEL=afs-final-confirmed` and `AFS_FINAL_MONGO_PORT=27945`. The final command exited 0. Earlier failed attempts remain historical evidence and are superseded by this completed rerun. The prior combined invocation had 33 passed and one failed (exit 1, 948.58 seconds); its only failure was the duplicate success-message locator corrected above.

Frontend commands were `vitest run --pool=threads --maxWorkers=2 --reporter=dot`, `npm run build` and `npm run lint`, using the repository's cached Node 22 runtime. Initial Python setup errors were resolved by selecting the repository virtual environment and overriding the inherited invalid DEBUG value; no application dependency or production environment was changed.

## Worker configuration and external blocker

`deployment/docker-compose.yml` configures `arq app.worker.worker_settings.WorkerSettings`, restart policy `unless-stopped` and an `arq --check` health check. `backend/app/worker/worker_settings.py` schedules Daily Operations recovery every minute and at startup. Configuration was inspected, and actual local startup, health publication, queue processing and durable-request completion were exercised separately as described above.

**External blocker:** deployed worker startup, current health, queue processing and durable-request completion remain inaccessible without an authorized deployed test/staging runtime. The Compose manifest and successful local run do not establish those deployed facts. Production services were not accessed, restarted or deployed. The production decision remains **NOT READY** until that runtime evidence is available through the authorized release environment.

### Follow-up readiness check — 30 November 2026

The request to finish remaining work prompted a fresh inspection of the deployment manifest, CI workflows, staging settings and available runtime connections. Both staging MongoDB and Redis settings point to `localhost`; the CI workflows provide test jobs, and no deployed staging host, connection or service inventory is configured in the repository. No usable CRM runtime connector is available. Sanitized findings and the retained successful command exit codes are recorded in `scripts/dev/.local-run/afs-runtime-access-recheck.json`. Completed suites were not repeated because no implementation change was needed for this follow-up.

The owner subsequently confirmed that no staging server exists and requested local readiness work only. The following addendum records that work; no server credentials are requested.

## Final local production-readiness addendum

### Release boundary

The owner stopped Docker validation because the laptop was lagging and will perform manual live testing. No further Docker starts or builds are authorized in this execution. Task-owned build/start clients were cancelled; the attempted cleanup of the isolated `afs-crm-validation-mongo` container found the Docker engine pipe absent. No Docker volume was deleted, and no command targeted the automotive project for stopping or modification. The existing local AFS containers were an older release, so their previous running state is not evidence for these changes.

**Locally verified:** the permission/browser evidence above, actual local ARQ assignment processing and recovery, database backup/restore rehearsal, source configuration checks, and the test runs distinguished below. **Requires authorized environment verification:** reproducible final images, Linux API/worker startup and shutdown, TLS proxy behavior, persistent queues after restart, and the same synthetic browser/worker journey in the release environment. **Requires owner configuration/approval:** production secrets, database and Redis services, HTTPS edge proxy, storage/provider credentials, backup retention and the release itself.

### Fixes made during readiness review

- Concurrent real-MongoDB intake reproduced transient assignment transaction conflicts. Assignment now uses Motor's `with_transaction` retry protocol while retaining the reserved rotation slot and publishing its event after commit. The real concurrency regression subsequently assigned the 18 concurrent records in rotation and preserved duplicate-delivery behavior. The unit transaction adapter executes the callback once; it is not evidence for transaction concurrency.
- The expanded integrated run exposed a second race when eight callers opened one Daily workspace before the canonical creator committed. Ordinary workspace opening now uses the driver's transaction retry protocol and rebuilds status/history from a fresh document on each attempt. Explicit movement retains its existing conflict behavior; source ownership guards and the single-workspace/history assertions remain unchanged.
- API startup now closes both dependency clients even when index installation fails. Worker startup checks MongoDB and Redis, cleans up on failure, and closes both clients at shutdown. ARQ health publication is every 15 seconds and job drain allowance is 30 seconds, within Compose's 60-second stop grace period.
- Dependency readiness probes are bounded, run concurrently, return HTTP 503 on failure and avoid returning connection errors containing secrets. UTF-8 file logging is idempotent per process; ARQ logs use separate worker files/volumes.
- The backend image installs its actual source package, applies security constraints, runs as UID 10001 and has writable log/recording directories. The unused compiler installation was removed. Docker context exclusions cover local environments, credentials, caches, test evidence and build output. Frontend builds use `npm ci`; the production Nginx base is pinned by digest.
- A separate `deployment/docker-compose.production.yml` supplies explicit release/environment/network configuration, readiness checks, shared API/worker image, persistent recording/log volumes and a loopback-only HTTP entry point. `docker/nginx/production.conf.template` restricts forwarded-header trust to the approved edge. The development Compose file remains a local convenience, with the worker reusing the API image.
- Production rejects development OTP mode. `scripts/production_preflight.py` validates an explicit environment file without making network connections or printing secrets; it rejects placeholder secrets, unsafe origins/proxy trust, unauthenticated/non-TLS MongoDB or Redis, and disabled certificate verification.
- Inspection of the installed Redis clients found that encrypted connections did not enable hostname verification by default, and ARQ's DSN parser ignores TLS query options. API and worker now explicitly require certificate and hostname verification for `rediss`, reject attempts to disable them, and have regression coverage for both clients. Private certificate authorities must be installed in the release's approved trust store; do not bypass verification.
- A strengthened regression also reproduced ARQ leaving percent-escaped Redis credentials undecoded (`synthetic%40user` instead of `synthetic@user`). Worker configuration now decodes username/password exactly once, matching redis-py's URL handling; TLS requirements remain enforced. The reproduction failed before the fix, and the complete readiness/archive/preflight suite passed afterward.
- Backup/restore scripts now require explicit database selection, keep the URI out of process arguments, scope archives to the selected database, generate/check SHA-256 receipts and default restore to a no-write dry run. Destructive restore additionally requires the exact target confirmation. Real MongoDB Tools 100.20.1 were downloaded from the official manifest and checksum-verified before the rehearsal.
- Security updates include Zod 4.6.7, compatible form resolvers, Vitest 5.1.2 and patched Python packages/constraints. Form input/output generics preserve the existing country defaults. The top-up test fixture now backdates both original and latest disbursement timestamps, matching the existing service's latest-tranche rule; business assertions remain intact.
- A full-suite rerun exposed a test crossing the existing fixed-minute document-password rate-limit boundary. That test now pins only the limiter module's clock for the 21-request assertion, retains exactly 20 successful responses followed by HTTP 429, and additionally verifies that the next minute permits a request. Production rate limiting, password-reveal permissions and JWT expiry were not changed. The complete 46-test document-security module passes with the original security assertions intact.
- CI backend installs apply the same security constraints as the image; the frontend lint workflow now uses `npm ci` and the committed lockfile. These workflow commands were checked locally; no remote CI run or deployment is claimed.

### Exact evidence and limits

Logs below are under `scripts/dev/.local-run/` unless an explicit path is given. A historical passing run is labelled when a later change or failed rerun prevents treating it as final release evidence.

| Check | Result | Exit / evidence |
| --- | --- | --- |
| Final complete repository backend suite after every correction | 1,855 passed, 140 opt-in skipped; 1,204.60 seconds | pytest 0 and wrapper 0; `afs-local-backend-serial.log/.pytest.exit/.exit/.power.json` |
| Final complete integrated suite after every implementation correction | 72 passed, no skips; 776.34 seconds | pytest 0 and overall harness 0; `afs-local-integrated-release.log/.pytest.exit/.exit` |
| Complete integrated suite run on its own after workspace/typing corrections, before escaped-credential correction | 72 passed, no skips; 745.94 seconds | pytest 0 and overall harness 0; `afs-local-integrated-serial.log/.pytest.exit/.exit` |
| Escaped Redis credential regression, before fix | One reproduced assertion failure; 2.46 seconds | 1; `afs-local-redis-credentials-repro.log/.exit` |
| Complete readiness/archive/preflight suite after escaped-credential correction | 29 passed; 0.76 seconds | 0; `afs-local-redis-config-confirmed.log/.exit` |
| Focused permission/assignment/top-up/readiness/archive/preflight suite after transaction fix, before the Redis TLS correction | 60 passed; 101.37 seconds | 0; `afs-local-release-final.log/.exit` |
| Final Ruff check of changed Python modules and validation files | All checks passed | 0; `afs-local-ruff-final.log/.exit` |
| Full repository backend suite after dependency/fixture fixes, before final transaction retry change and nine new preflight tests | 1,843 passed, 140 opt-in skipped; 1,897.86 seconds | 0; `afs-production-full-backend-final.log/.exit` |
| Post-retry affected assignment suite, including real MongoDB concurrency | 37 passed; 838.95 seconds | pytest 0; wrapper 1 because owned native MongoDB shutdown exceeded its timeout; `afs-assignment-concurrency-fix.log` |
| Final real MongoDB concurrency/assignment/backup suite with bounded-cache harness | 9 passed; 79.69 seconds | pytest 0 and overall harness 0; `afs-local-mongo-confirmed.log/.pytest.exit/.exit`; owned MongoDB cleanup succeeded |
| Complete affected workspace/typing remediation suite (real MongoDB + unified operations + invoices/revisions + Owner accounts + integrations) | 122 passed; 190.07 seconds | pytest 0 and overall harness 0; `afs-local-workspace-retry-confirmed.log/.pytest.exit/.exit` |
| Expanded 72-item integrated attempt before workspace retry correction | 71 passed, one concurrent-workspace failure; 733.33 seconds | 1; `afs-local-integrated-complete.log/.exit`; led to the workspace retry correction |
| Expanded 72-item attempt after correction, overlapping the full backend run | 71 passed, one permission-browser worker-health failure; 1,326.32 seconds | 1; `afs-local-integrated-final.log/.exit`; child produced no startup output and no health key |
| Full backend attempt overlapping integrated browser/worker validation | 1,854 passed, 140 skipped, one reminder CRUD request returned 401; 2,918.21 seconds | 1; `afs-local-backend-final.log/.exit` |
| Complete reminder suite rerun with unchanged token/authentication rules | 23 passed; 36.88 seconds | 0; `afs-local-reminders-confirmed.log/.exit` |
| Full backend with sleep prevention, before rate-window test correction | 1,854 passed, 140 skipped; one test crossed its fixed-minute rate-limit bucket; 1,222.81 seconds | 1; `afs-local-backend-rate-window-failure.log/.exit/.power.json`; awake request accepted and execution state restored |
| Complete document-security module after deterministic window correction | 46 passed; 91.08 seconds | 0; `afs-local-document-security-confirmed.log/.exit`; 20 allowed, 21st denied and next-window reset asserted |
| Readiness, archive-safety and preflight tests | 26 passed; 0.81 seconds | 0; `afs-production-config-final.log/.exit` |
| Actual API lifecycle and ARQ failure/recovery/replay | 2 passed; 176.72 seconds | pytest 0; harness exit file 1, so overall run not accepted as clean; `afs-runtime-readiness.log/.exit`, `docs/screenshots/afs-final-permission/runtime-recovery-results.json` |
| Actual archive backup/restore | 1 passed; 6.34 seconds | pytest 0; harness exit file 1, so overall run not accepted as clean; `afs-backup-runtime.log/.exit`, `docs/screenshots/afs-final-permission/backup-restore-results.json` |
| Earlier final integrated browser/MongoDB suite | 37 passed, no skips; 812.74 seconds | 0; `afs-final-confirmed.log/.exit`; precedes readiness changes |
| Later expanded integrated attempt | 37 passed, then concurrent-intake regression failed | 1; `afs-production-integrated-final.log/.exit`; led to transaction retry fix |
| Full frontend after Zod/form changes, before final test-tool update | 548 passed / 106 files; 184.43 seconds | 0; `afs-production-frontend.log/.exit` |
| First full frontend after final test-tool update | 424 passed, 1 timeout; 6 worker-start errors | 1; `afs-production-frontend-final.log/.exit`; not a passing suite |
| Subsequent single-fork frontend run | 521 passed / 105 files; invoice worker failed to start, leaving its 27 tests unexecuted | 1; `afs-local-frontend-final.log/.exit`; 466.04 seconds |
| Final complete frontend, one thread, unchanged assertions/timeouts | 548 passed / 106 files; 265.04 seconds | 0; `afs-local-frontend-confirmed.log/.exit` |
| Complete backend Ruff (CI command) | All checks passed | 0; `afs-local-backend-ruff-complete.log/.exit` |
| Complete backend mypy (CI command), final source | No issues in 465 source files | 0; `afs-local-mypy-final.log/.exit` |
| Untouched HEAD mypy before typing remediation | 111 errors / seven files; 465 source files checked | 1; `afs-local-mypy-head.log/.exit`; retained as baseline evidence |
| Production frontend build after tool update | TypeScript and Vite build passed; large-chunk warning remains | 0; `afs-production-build.log/.exit` |
| Frontend lint | Zero errors, eight existing warnings | 0; `afs-production-lint.log/.exit` |
| Python dependency consistency | Passed | 0; `afs-production-pip-check.log/.exit` |
| Final Python advisory audit after typing dependencies | 78 public installed packages queried, zero affected; editable application excluded | 0; `afs-local-python-audit.json/.exit` |
| Final npm audit including development dependencies | Zero vulnerabilities | 0; `afs-local-npm-audit.json/.exit`; the older `afs-production-npm-full-audit` failure predates remediation |
| Production Compose interpolation/validation | Parsed with placeholder local validation values, no deployment | 0; `afs-production-compose.json/.exit` |
| Docker backend build/runtime | BuildKit deadline exceeded; subsequent work stopped at owner request | Build exit 1; `afs-crm-backend-build-confirmed.log/.exit`; no final image/runtime pass claimed |

The ARQ recovery evidence uses real MongoDB and Redis: failed attempt 1 stayed pending, permission repair plus worker restart completed attempt 2, and replay retained one audit event. Its shutdown test invoked ARQ's drain handler in Windows; native Linux/POSIX signal delivery was **not** verified. Health strings are snapshots, not proof of an empty queue at every sampling instant. The earlier browser assignment journey separately asserts durable completion and an empty final queue.

The first mypy run found four additional typing defects in the new Redis option dictionary and assignment transaction/distribution variables. They were corrected with a typed options structure, an explicit transaction result type and a distinct distribution-query variable. The remaining 111 findings matched untouched HEAD and were then resolved with proper ReportLab/QR stubs, a minimal font-data module stub, invoice annotations, nullable-result typing, the documented Owner ID alias and a typed ARQ callback boundary. Strict mypy remains enabled and passes all 465 source files. Newly annotated invoice routes explicitly retain their original `response_model=None`; invoice calculations, authorization and rendering layout were preserved. The already-required Pillow QR image factory is explicit. The complete backend suite was restarted after these corrections so the final run exercises the final source.

The native validation harness now records pytest and overall exit codes separately, bounds owned-process cleanup and can reuse an explicitly supplied loopback test MongoDB URI. A passing pytest result with failed cleanup is retained as an overall failure. The final 72-item integrated run completed with both exit codes 0 and no skips; historical failures and unrelated opt-in skips are not counted as passes. Counts are per invocation and overlap, so they must not be summed. Package advisory scans do not constitute a Linux image/OS vulnerability scan.

The final integrated invocation comprises four real-page browser journeys, 39 real-MongoDB-backed checks and 29 readiness/archive/configuration checks. The whole-repository 140 opt-in skips include other browser/provider suites; they are not represented as passing tests. No tests were removed or assertions relaxed. The document rate-limit test gained a next-window reset assertion.

Final backend command: `scripts/dev/afs-backend-validation.ps1 -Workers 2 -AfterIntegratedRun afs-local-document-security-confirmed`. It runs `python -m pytest -c backend/pyproject.toml tests -n 2 -v --tb=short` after the complete document-security module succeeds. The final integrated invocation below uses the owned loopback MongoDB harness and native Redis. Its run label was `afs-local-integrated-release`, MongoDB port `27957`, `DEBUG=false`, `PYTHONPATH=backend`, and MongoDB Tools 100.20.1 was on PATH. Its pytest and overall cleanup exits are both 0.

```powershell
& backend/.venv/Scripts/python.exe scripts/dev/afs-final-validation.py `
  tests/api/test_assignment_enhancement_browser.py `
  tests/api/test_document_collection_correction_browser.py `
  tests/api/test_daily_handover_browser.py `
  tests/api/test_final_permission_browser.py `
  tests/api/test_assignment_enhancement_mongo.py `
  tests/api/test_daily_handover_enhancement.py `
  tests/api/test_document_collection_correction.py `
  tests/api/test_unified_mongo.py `
  tests/api/test_worker_runtime_readiness.py `
  tests/api/test_backup_restore_runtime.py `
  tests/api/test_production_readiness.py `
  tests/unit/test_database_archive_safety.py `
  tests/unit/test_production_preflight.py
```

Durable evidence: [final results, command exits, log hashes and working-tree source hashes](screenshots/afs-final-permission/local-readiness-results.json), [temporary power request and restoration](screenshots/afs-final-permission/validation-power-request.json), [installed runtime/package versions](screenshots/afs-final-permission/local-runtime-versions.json), [Python advisory audit](screenshots/afs-final-permission/local-python-advisory-final.json), [npm advisory audit](screenshots/afs-final-permission/local-npm-advisory-final.json), and [Windows power events](screenshots/afs-final-permission/host-power-events.json). Raw command logs remain under `scripts/dev/.local-run/`; historical failures are retained under their separate labels above. The source changes remain in the working tree for review; no commit, push or deployment was performed.

Windows System events record sleep at **14:59:24 IST** and resume at **15:18:52 IST** (19 minutes 28 seconds), exceeding the unchanged 15-minute access-token lifetime. This is consistent with the isolated expired-token failure during the long backend run; the complete reminder suite then passed without any authentication change. Evidence: `afs-host-power-events.json`. The final long backend rerun uses `scripts/dev/afs-backend-validation.ps1`, which requests automatic-sleep prevention only for its validation thread, restores its previous execution state in `finally`, and records acceptance/restoration alongside pytest's actual exit code. It does not change the power plan or keep the display on. The permission browser worker now logs unbuffered startup milestones; its real health and assignment assertions remain unchanged. The earlier empty-log worker failure is retained rather than labelled a successful startup.

**Existing migration behavior requiring owner review:** startup is not wholly additive. Existing index routines replace legacy indexes in `users`, `role_permissions`, `employee_roles` and `application_form_definitions`. `backend/app/features/customer/indexes.py::_retire_pre_redesign_secure_links` permanently deletes legacy secure-link documents missing `secure_code` and removes the old `token_jti` index. This behavior predates the readiness changes and was preserved. Before starting a release against existing data, inventory those legacy links, archive them in the approved backup, check duplicate keys under the intended partial/unique indexes, and approve the legacy-link retirement. The empty synthetic-database lifecycle test does not prove that an existing production database is migration-safe. Rehearse startup on an isolated restored copy first.

### Owner-run deployment and acceptance procedure (not executed)

1. Select the approved release environment and immutable image tag. Keep an owner-controlled copy of the previous image digests and environment configuration, including the existing encryption key. Use the standalone **production** Compose profile, not the development manifest. Prepare authenticated TLS MongoDB replica-set and persistent Redis services with a recovery/backup policy; never point tests at customer databases.
2. Copy `deployment/production.env.example` into a secured file outside Git. Replace every placeholder and configure actual HTTPS origins, storage and required notification/OTP providers. Set `AFS_ENV_FILE` to its absolute path, `AFS_IMAGE_TAG` to the release tag, and owner-selected unused `AFS_PRIVATE_SUBNET`, `AFS_PROXY_IP`, `AFS_EDGE_PROXY_IP` values. The edge IP is the network gateway used by the approved host proxy; verify this source IP in the actual environment. The proxy must overwrite forwarded headers and terminate HTTPS. Do not use wildcard proxy trust or disable certificate checks.
3. Run `PYTHONPATH=backend python scripts/production_preflight.py "$AFS_ENV_FILE"`, then `docker compose -f deployment/docker-compose.production.yml config --quiet`. Both must exit 0. The preflight checks configuration only; independently verify service connectivity, authentication, certificate chains and least-privilege credentials.
4. Before startup/index changes, quiesce API and worker writers during an approved maintenance window. With MongoDB Tools available and `MONGO_URI` securely injected, run `python scripts/backup.py backups --database <source_db>`. Secure the archive and adjacent SHA-256 JSON receipt off-host, together with the retained encryption key and any separate object/recording storage backup. A database-scoped dump is not a live point-in-time snapshot; do not assume consistency without quiescence.
5. Rehearse restore into a separate empty database: `python scripts/restore.py <archive> --target-database <rehearsal_db>` validates without writes; append `--apply` only for the approved rehearsal target. Compare counts, indexes and representative linked records. `--drop` additionally requires `--confirm-target <exact_target>` and separate explicit owner authorization for any destructive operation. The checksum detects corruption, not an untrusted archive plus rewritten receipt.
6. Build the backend and Nginx release images with `docker compose -f deployment/docker-compose.production.yml build backend nginx`; retain and scan their exact digests. The worker uses the same backend image. Confirm clean installs, architecture compatibility, non-root writable volume ownership and Nginx template parsing. No successful final Docker build or image scan was obtained locally.
7. After owner approval, start with `docker compose -f deployment/docker-compose.production.yml up -d --no-build --wait`. Verify all service health checks and actual release identities. API readiness must return 200 only with both dependencies healthy. Inspect API and worker logs for startup/index/authentication errors. Observe fresh ARQ health, actual scheduled work and durable record completion; a green container alone is insufficient.
8. In isolated synthetic records, repeat the permission matrix above, same-session revocation, all three Daily widths and the settings UI assignment journey. Check old records without pending markers, incoming intake, rotation, exact assigned/skipped/failed counts and manual assignment preservation. Verify interrupted-job recovery, Redis persistence/restart and graceful Linux SIGTERM drain without duplicate audit events. Complete the final full backend/frontend/integrated suites against the release before approving live use.
9. Roll back application images/environment to the recorded prior release if acceptance fails. Stop/drain writers first; preserve logs and pending requests for investigation. Repeat startup was tested on synthetic data; review the legacy index replacement and secure-link deletion described above before touching existing data. An image rollback cannot reverse deleted legacy links or restore former indexes. Do not remove additive fields/indexes or automatically restore/drop production data. A database rollback needs a separately approved restore plan and reconciliation of writes since backup. Retain encryption keys so restored data remains readable.

### Final release gates

| Area | Final status |
| --- | --- |
| Local implementation and automated validation | Complete; release candidate prepared for owner review/manual environment testing |
| Docker images, Linux startup/shutdown, TLS edge and deployed queue completion | Requires authorized release-environment verification; Docker work was deferred at the owner's request |
| Authorized staging | Unavailable; no staging host/connection was supplied |
| Production secrets/providers, existing-data migration/backup acceptance and deployment approval | Requires production-owner configuration and approval |

**Production decision: NOT READY for live release approval.** All scoped local checks are complete. The remaining gates are final image builds/scans, Linux startup/shutdown, actual release-environment worker health and durable queue completion, backup/migration acceptance and owner approval. **Deployed worker runtime verification remains an external blocker.** No staging target exists, and local native-worker results do not establish deployed health. The owner may perform the planned manual acceptance test; no production access or deployment was performed here.
