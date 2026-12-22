# Product schema synchronization and Partner KYC publish baseline

Recorded before implementation on 22 December 2026.

- Working tree contains the prior common-QR/Google Reviews implementation: 13 modified tracked files plus its new modules, report, scripts and tests. These changes are not part of this assignment and will be preserved. Exact starting status, SHA-256 file checksums and tracked diff are captured in the ignored `frontend/node_modules/.cache/schema-kyc-baseline/` directory.
- No repository AGENTS.md was found. No production connection or production-record access is authorized or needed. All database validation will use disposable local services.
- Product schemas already provide `hidden`, `required`, conditional visibility and validation. Existing frontend/backend validators skip hidden fields. Settings UI and schema definitions must remain unchanged.
- Employee Add Customer renders the shared schema but also has separate identity/DOB controls. Partner Add Customer fetches a schema but currently renders only fixed identity fields. Partner links defer the application form to the existing shared ApplicationPage. Customer applications have an application-specific schema endpoint; custom workflow adapters need examination for pinned-version consistency.
- Partner KYC publishing currently runs a transaction containing receipt lookup, base-version check, counter reconciliation/allocation, immutable-version insertion, receipt, notification job and audit. It retries four times and maps every DuplicateKeyError to the same recoverable 409. No persistent publishing lock/lease appears in this path. Production conflict details/index state are not available, so a stuck lock is not established.
- Next: reproduce publishing against real isolated MongoDB and inspect error metadata; compare all four form consumers and their backend validation paths. Preserve saved answers, immutable versions and existing authentication/assignment/source behaviour.

No Product Schema or KYC configuration record was edited to establish this baseline.
