# Prioritized engineering backlog

Backlog is based on the `aetherlab-integration` snapshot `8147037`. “Done”
requires its stated tests/evidence; a code change or green SQLite test alone
does not close production acceptance.

| ID | Priority | Work | Evidence / dependency | Acceptance criteria |
|---|---|---|---|---|
| B0-01 | P0 / Blocker | Resolve Sprint 0 review and operational gates before duplicating its ingestion fixes. | Sprint 0 PR #5 is separate from the current integration baseline; the project context says staging exists but provider-backed ingestion/retry/rollback evidence remains outstanding. | Review exact PR head; record live health, provider ingestion, duplicate/retry, and rollback evidence; normal review/merge into `aetherlab-integration`; verify resulting integration SHA. |
| B0-02 | P0 / Blocker | Make the Celery environmental task module importable and prove task discovery. | Baseline compile fails at `backend/app/tasks/environmental.py:117`; overlaps Sprint 0. | Python compilation/import check passes; Celery worker discovers all expected tasks; worker ping and a deterministic task test pass. |
| B0-03 | P0 / Blocker | Use dialect-specific conflict-aware canonical inserts and close all race paths. | Generic insert in `backend/app/services/environmental/ingestion.py:197-205`; `create_from` check-then-insert at lines 126-146; overlaps Sprint 0. | SQLite and real PostgreSQL tests cover duplicate replays, simultaneous duplicate writes, rollback on DB failure, and distinct monitored-location identities. |
| B0-04 | P0 / Blocker | Preserve monitored-location identity end-to-end before tenant-specific ingestion. | Fan-out drops `location_id`; canonical observation does not carry it through conversion; overlaps Sprint 0. | Task dispatch → provider normalization → row persistence preserves the correct location ID; tests prove two locations remain distinct and retries are idempotent. |
| B1-01 | P1 / High | Correct API container healthcheck and distinguish liveness/readiness/dependencies. | Docker probes `/api/v1/health/health`; current health route is `/api/v1/health`; PR #5 may alter health routes and must be reconciled first. | Docker healthcheck hits an actual endpoint; tests establish liveness independent of dependencies and readiness failure when required dependencies are unavailable; container smoke test passes. |
| B1-02 | P1 / High | Replace generic provider exceptions with typed transient/permanent failures and bounded task retry/backoff. | Provider base collapses network/HTTP statuses into `ProviderError`; tasks have no retry policy. Depends on B0-01/B0-02. | Tests cover timeout, rate limit/Retry-After, malformed payload, auth/config failure, database failure, retry exhaustion, and no retry for permanent errors. |
| B1-03 | P1 / High | Make per-provider partial failures safe and observable. | Task error mappings conflict with snapshot derivation; task result summaries do not record durable run state. Depends on B0 ingestion integration. | A weather failure does not block AQ; invalid results never persist; each attempt records task/correlation ID, provider/location, outcome, duration, received/inserted/skipped counts, and sanitized category. |
| B1-04 | P1 / High | Decide the first-class ownership model: organization, membership, invitation, and roles. | No organization model exists; `require_role` checks attributes not in `User`. Needs product authorization decisions. | A permission matrix and migration plan are approved; roles are scoped to an organization; owner/admin/member/read-only semantics have tests before protected resources are migrated. |
| B1-05 | P1 / High | Audit every API and nested resource relationship against the approved tenant model. | Existing per-user checks cover only owner IDs; child route IDs are not consistently constrained to URL parent IDs; environmental routes are unauthenticated. Depends on B1-04. | Negative read/write/delete tests for cross-organization projects, agents, conversations, messages, locations, observations, reports, exports, and guessed/mismatched parent-child IDs all return a non-leaking denial. |
| B1-06 | P1 / High | Migrate locations, observations, evidence queries, and Celery jobs to explicit ownership scope. | Locations may be global or user-owned; observations carry only optional location FK; evidence and scheduled tasks query global data. Depends on B0-04 and B1-04. | Every ingestion/read/evidence job has an organization scope; backfill rules for global and user rows are reviewed; deletion/retention and retry paths cannot cross organizations. |
| B1-07 | P1 / High | Normalize provider units and timestamps at adapter boundaries. | OpenAQ forwards sensor metadata units and uses site-level timestamp/retrieval fallback for readings; provider failures do not expose enough category detail. | Contract fixtures for each provider verify canonical unit, source timestamp, timezone, parameter identity, and malformed/incomplete responses; no retrieval timestamp is represented as measurement time. |
| B1-08 | P1 / High | Define canonical identity, quality, and provenance semantics. | Schema has source/unit/time/provenance fields but generic variable/unit strings; existing hashes omit monitored-location IDs on this baseline. | Domain vocabulary and source/derived/inferred distinction documented; quality and uncertainty semantics validated; identity hash tests cover location/source/variable/time/product. |
| B1-09 | P1 / High | Enforce evidence quality and citation contracts before persisting AI answers. | Evidence query is global, aggregation does not group by unit/quality, and generated text is not post-validated against references. Depends on B1-04/B1-06/B1-08. | Evaluation cases for no evidence, stale/low-quality data, mixed units, contradictory sources, and unsupported citations pass; evidence snapshot and prompt inputs are inspectable. |
| B2-01 | P2 / Medium | Establish geospatial query correctness and performance baseline; then decide PostGIS migration. | Current geofence is a coarse bounding box; no PostGIS geometry/index migration is present. | Tests include high latitudes, antimeridian, radius boundaries, CRS and invalid geometry; benchmark plans/latency are recorded before migration. |
| B2-02 | P2 / Medium | Add task/queue/database observability and operational dashboards. | Current metrics are HTTP-only; no durable ingestion run record or queue metrics. Depends on B1-03. | Alertable metrics cover task queue age/depth, retries, provider outcomes, DB pool/errors, ingestion lag; runbooks identify safe replay and duplicate controls. |
| B2-03 | P2 / Medium | Integrate object storage into a supported satellite product lifecycle. | Storage helper exists, but `docs/storage.md` says provider upload and metadata table are future work. | Product metadata, immutable object writes, cleanup/retention, authorization, integrity verification, and failure recovery are designed and tested. |
| B2-04 | P2 / Medium | Build saved analyses, reproducible reports, alerts, and team workflow primitives. | No organization workflow/report/alert model or corresponding API family is present in the inspected route/model map. Depends on B1-04, B1-06, and B1-09. | Each report records inputs, source snapshot, algorithm/model version, units, quality, and limitations; alert evaluation and delivery are idempotent and tenant scoped. |
| B2-05 | P2 / Medium | Reconcile docs, frontend states, and environment reference with actual behavior. | README counts/claims and environment docs need consistency review; dashboard uses a fixed city list and labels readings “Live”. | Empty/loading/error/stale states are explicit; no placeholder location/reading is presented as live; docs enumerate actual variables, test commands, and verified operations only. |
| B2-06 | P2 / Medium | Add retention, deletion, audit, backup/restore, and migration rollback exercises for tenant data. | User/project records have mixed hard/soft delete semantics; operational docs require evidence of rehearsal. Depends on B1-04/B1-06. | Retention and deletion semantics are approved; backup restore and forward/backward compatibility are exercised on a staging-shaped database with recovery evidence. |

## Suggested PR sequence

1. Complete/reconcile Sprint 0 PR #5 and its operational acceptance evidence;
   do not duplicate its ingestion changes in another branch.
2. **First independent small test-backed PR after that baseline lands: fix the
   API Docker healthcheck path and add a route-level assertion that the
   container probe path exists.** This is isolated, has an observable failure,
   and does not commit to an organization schema.
3. Add a test-only nested-resource authorization matrix for mismatched
   `project_id`/child IDs, then fix the path-to-parent query constraints in a
   focused PR.
4. Approve an organization/membership/role model and migration plan before
   adding schema or changing authorization.
5. Migrate resource ownership and background jobs in small PRs, each with
   negative cross-organization tests.
6. Normalize provider semantics and evidence quality, then add reproducibility,
   spatial, workflow, and operations features.

The top risks and source evidence are in
[known-risks.md](known-risks.md). Component and route maps are in
[system-overview.md](system-overview.md); executable data paths are in
[data-flow.md](data-flow.md).

## Parallelizable work and gates

### Safe to proceed in parallel

- Complete the WP0 documentation review and reconcile public README claims
  against the checked-in implementation.
- Implement/test the Docker healthcheck route correction as a standalone
  operational-contract PR, after checking it against the accepted health-route
  contract from PR #5.
- Write the organization permission matrix and compare candidate tenancy
  models without changing schemas or access behavior.
- Inventory all route/resource parent-child relationships and add a test plan
  for project-path/child-ID mismatches.
- Specify canonical variable, unit, quality, and timestamp semantics with
  provider contract examples; defer provider behavior changes to isolated PRs.
- Establish frontend routes/API call map and identify which screens consume
  shared/public data versus authenticated project data.

These are independent discovery/design tasks. Do not merge them as a broad
code change.

### Blocked on Sprint 0 acceptance or integration

- End-to-end Celery worker/provider acceptance, duplicate and retry rehearsal,
  and migration rehearsal depend on the accepted Sprint 0 ingestion path.
- Do not duplicate the task syntax, dialect-specific insert, or location-ID
  fixes from PR #5 while it is under review.
- Organization-scoped ingestion, evidence retrieval, and private environmental
  reads depend on an approved ownership model and the Sprint 0 location
  identity contract.
- Staging live-provider verification, rollback, and operational acceptance
  require the staging owner, provider credentials in managed secrets, and
  access to logs/previous deployment as described in the project brief.
- Do not migrate existing global/user-owned rows or change public API auth
  behavior until product owners decide the visibility and backfill policy.
