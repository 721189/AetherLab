# AetherLab Production-Readiness Audit — Initial Evidence

**Audit date:** 2026-11-29  
**Scope:** GitHub source review and Render metadata. This is a source-level audit snapshot; no live endpoint or provider ingestion was run.

## Current baseline verified

- Sprint 0 PR #5 is open, ready for review, and unmerged.
- PR head: `20f05ed4fedc68b2a20c51bca70357bbf8a0716d`.
- PR base: `aetherlab-integration`; recorded base SHA: `814703724dfb2e5c5220264141bb775605f1929e`.
- PR description reports three CI jobs passed on exact head. This audit did not rerun them.
- Render staging service `srv-dc5dnk95efls73f4vgng` deploys the Sprint 0 branch automatically.
- Render's latest deployment for the exact PR head is marked `live`; build and deploy events succeeded.
- Render service configuration reports an empty `healthCheckPath`. Deployment success does not prove HTTP liveness/readiness or provider ingestion.
- PR description records live health, provider ingestion, retry/idempotency, and rollback/recovery as remaining gates.
- A separate audit branch was created from the integration branch: `agent/production-readiness-audit-2026-11-29`. Audit PR #11 is draft and intentionally documentation-only.

## Source findings and recommended priorities

### P0 — Finish Sprint 0 operational acceptance
**Evidence:** PR #5 description and Render service metadata show that health path configuration/probes and real provider-backed ingestion/recovery evidence are not yet recorded.  
**Risk:** Code/deploy green can be mistaken for system readiness.  
**Action:** Complete the PR's listed staging rehearsals and preserve logs/results. Do not merge on deployment status alone.

### P1 — README's rate-limit claims are inconsistent
**Evidence:** README calls the limiter both Redis-backed distributed and in-memory. On the Sprint 0 source, `backend/app/core/rate_limiter.py` probes Redis and uses its URL when reachable; memory fallback is permitted only outside staging/production, where Redis failure raises during startup.  
**Risk:** Operators and customers may misunderstand production guarantees.  
**Action:** Update the documentation to describe the environment-dependent behavior accurately, and state the test/staging expectation. Add a test proving production fails closed when Redis is unavailable if one does not already exist.

### P1 — User ownership is implemented; organization RBAC is not yet a defined product contract
**Evidence:** `backend/app/models/project.py` stores `owner_id` referencing users; `backend/app/repositories/project_repository.py` filters project reads by `owner_id`. Authentication resolves a user from token subject in `backend/app/dependencies/auth.py`.  
**Risk:** Moving to organizations affects ownership, invitations, role semantics, and access paths. Adding roles before agreement could encode the wrong product rules.  
**Action:** Inventory every resource and endpoint; design organization membership/roles and cross-tenant negative tests. **Approval required:** organization/role permission semantics before schema/API implementation.

### P1 — The integration baseline's location fan-out lost monitored-location identity; Sprint 0 PR addresses it
**Evidence:** At integration base SHA `8147037...`, `backend/app/tasks/environmental.py` discovers each location with `location_id` but its Celery fan-out signature passed only latitude, longitude, and name. The Sprint 0 PR #5 patch adds `location_id` to the task signature and forwards it into both provider ingestion methods. Its tests assert that the ID survives task dispatch and persistence.  
**Risk:** Observations can be persisted without the monitored-location foreign key, weakening site-level traceability.  
**Status:** Fix is present in the proposed Sprint 0 diff; keep the regression test and verify it remains on the merged integration baseline.

### P1 — Task retry policy needs an explicit, tested contract
**Evidence:** `collect_location` is a bound Celery task but the inspected definition does not declare task-level `autoretry_for`, retry limits, backoff, or jitter. The ingestion repository's database uniqueness key makes observation insertion idempotent, but that alone does not define task retry behavior.  
**Risk:** Transient provider/database failures may be reported as task failure without automated retry, or future retry configuration may be unsafe if side effects are not covered.  
**Action:** Define retryable vs permanent failures; use bounded backoff/jitter and test retry exhaustion, duplicate delivery, and worker interruption. Confirm broker redelivery settings and task acknowledgement behavior in the complete Celery configuration.

### P2 — Satellite provider contract should be enforced at the ingestion boundary
**Evidence:** In `backend/app/services/environmental/ingestion.py`, `ProviderRegistry` defines `get_satellite()` to reject non-satellite sources, but `ingest_satellite()` currently calls the general `ProviderRegistry.get(source)`.  
**Risk:** A point-observation provider name can pass registry lookup and fail later because it does not implement catalogue `search/retrieve` methods; invalid source selection produces a less actionable failure.  
**Action:** Use the satellite-specific registry accessor and add tests for valid satellite sources and rejected point providers.

### P2 — README test counts and maturity claims are stale
**Evidence:** README badge advertises 295 tests while the backend test section says 261; Sprint 0 PR reports a newer suite. README also uses production-grade claims while operational gates remain open.  
**Risk:** Contributors/customers get incorrect verification and maturity signals.  
**Action:** Replace hard-coded test counts with a reproducible CI badge or generated report; qualify capabilities by what is implemented and verified.

### P2 — Canonical observation provenance needs end-to-end verification
**Evidence:** The observation model includes source, dataset/product, variable/unit, timestamps, location, quality, uncertainty, provenance, and a unique observation hash. The ingestion repository normalizes timestamps and uses PostgreSQL/SQLite conflict-do-nothing insertion.  
**Risk:** A well-shaped schema does not prove providers populate scientifically valid units, timestamps, uncertainty, CRS, and lineage consistently.  
**Action:** Add provider contract fixtures and end-to-end assertions from provider payload through stored record and evidence response. Verify unknown uncertainty remains null, not zero; document source-specific caveats.

## Confirmed documentation consistency risks

1. Test counts conflict (295 badge vs 261 narrative vs newer PR test result). Never replace with an unverified number.
2. Rate-limit storage description conflicts; implementation is Redis-backed when reachable and fail-closed in staging/production, memory fallback only in dev/test.
3. Enterprise/production maturity claims exceed the currently recorded operational acceptance evidence.
4. Provider, deployment, and roadmap claims should be checked against source and exact CI/runtime evidence.

## Next work packages

1. Close Sprint 0 operational gates (user/operator action for provider credentials; engineering can prepare and inspect tests/log evidence).
2. Finish source audit of task lifecycle, DB transactions, provider normalization, route ownership, frontend failure states, and migration/backup/rollback safety.
3. Present organization/RBAC permission matrix for user approval before implementing the organization model.
4. Open small PRs for independently confirmed fixes; avoid changing shared domain models before the Sprint 0 baseline is accepted.

## Execution guardrails

- All hardening work must occur on isolated feature branches and focused PRs.
- Sprint 0 PR #5 remains untouched by this audit branch.
- No merge, shared-history rewrite, production deployment, secret change, or irreversible data operation is authorized by this document.
- Every finding must include file/route evidence, impact, reproducibility, and a testable acceptance criterion.
- Do not mark an item complete based on README prose alone.
