# Confirmed architecture and reliability risks

## Scope and evidence rules

Findings below are against the revalidated `aetherlab-integration` baseline
`8147037`, not the separate unmerged Sprint 0 PR #5 (head `20f05ed` at audit
time). Severity is an engineering priority, not a claim that every issue is an
exploited security incident. Tenant-related entries distinguish current
unauthenticated/public data behavior from future organization isolation gaps.

| Rank | Severity | Confirmed risk and impact | Evidence |
|---:|---|---|---|
| 1 | Critical | **Celery task module does not compile.** The stale fragment after `air_db.close()` makes worker task discovery/import fail. Scheduled ingestion cannot run from this integration baseline. | `backend/app/tasks/environmental.py:117`; reproduced by `python -m compileall -q backend/app` (`SyntaxError`). |
| 2 | Critical | **Canonical batch upsert uses the generic SQLAlchemy `insert`.** `.on_conflict_do_nothing()` belongs to dialect-specific insert constructs; the generic statement does not provide it. Canonical batch persistence will fail at runtime. | `backend/app/services/environmental/ingestion.py:197-205`. |
| 3 | High | **Container healthcheck points at a route that is not registered.** Router prefix plus health route make the backend path `/api/v1/health`; Docker probes `/api/v1/health/health`, so the API container can be reported unhealthy despite a live process. | `backend/app/api/v1/router.py:10-22`; `backend/app/api/v1/endpoints/health.py:13-32`; `docker/Dockerfile` healthcheck. |
| 4 | High | **Monitored-location identity is dropped before persistence.** Discovery returns `location_id`, but task fan-out sends only lat/lon/name; the Celery signature and observation schema do not accept it, and `_to_record` does not set the model's optional FK. This risks wrong attribution and prevents future tenant-scoped ingestion. | `backend/app/tasks/environmental.py:232-239,274-284`; `backend/app/models/monitored_location.py:52-59`; `backend/app/schemas/environmental.py:61-76`; `backend/app/services/environmental/ingestion.py:95-124`; `backend/app/models/environmental_observation.py:47-49`. |
| 5 | High | **No explicit transient retry policy exists on collection tasks.** Late acknowledgement helps redeliver after worker loss, but provider exceptions are converted to result dictionaries and task decorators define no retry/backoff/max-retry policy. Rate limits and transient timeouts are not distinguished. | `backend/app/tasks/celery_app.py:48-58`; `backend/app/tasks/environmental.py:73-77,148-153,156-193`; `backend/app/services/providers/base.py:45-62`. |
| 6 | High | **Provider failure result shape conflicts with downstream code.** `_safe` returns a mapping on exception; `derive_reading_payload` iterates the returned value as if it were observations. One provider failure can therefore escape the isolation boundary and fail legacy snapshot derivation after the other provider succeeds. | `backend/app/tasks/environmental.py:73-77,101-113`; `backend/app/services/environmental/ingestion.py` (`derive_reading_payload`). |
| 7 | High | **Single-observation insert is check-then-insert.** `create_from()` checks the unique hash before inserting without conflict handling; concurrent duplicate deliveries can race and raise an integrity error. The batch path is separately affected by rank 2. | `backend/app/services/environmental/ingestion.py:126-146`. |
| 8 | High | **OpenAQ's instantaneous samples flow into a standard-period AQI calculator.** The adapter labels values `instantaneous`, while EPA period validation rejects a mismatched declared period; `to_reading_payload` passes those periods to `calculate_overall_aqi`. This can abort snapshot derivation rather than return an explicitly indicative AQI. OpenAQ timestamps are sourced once from the site object (or replaced with retrieval time), not from each sensor reading. | `backend/app/services/providers/openaq_provider.py:72-97,120-132,185-199`; `backend/app/core/aqi.py:130-154,244-320`. |
| 9 | High | **No organization or membership model exists.** User/project ownership is single-owner; `User` has no organization or role, and `require_role`/`require_permission` look for attributes absent from that model. Organization-level collaboration and role enforcement cannot be represented yet. | `backend/app/models/user.py:13-60`; `backend/app/models/project.py:29-35`; `backend/app/dependencies/authorization.py:8-33`. |
| 10 | Medium | **Environmental reads are unauthenticated and unscoped.** Latest/history/by-ID/geofence endpoints do not depend on `get_current_user`; reading-by-ID directly queries the shared table. A security review confirmed the exposure path (confidence 8/10), with the prerequisite that private readings actually exist in these tables. Current schema does not establish that they do; decide whether this is public data before changing access. | `backend/app/api/v1/endpoints/environmental.py:15-93`; `backend/app/repositories/environmental_repository.py:25-80`; `backend/tests/test_isolation.py:38-120`. |
| 11 | High | **Background collection treats user and global locations as one platform-wide set.** `get_enabled()` returns all enabled rows, including nullable/global and every user's locations; fan-out has no owner/organization context. The integration task module is currently malformed, so this is a confirmed static boundary flaw, not evidence that scheduled cross-user writes currently succeed. | `backend/app/models/monitored_location.py:13-27`; `backend/app/repositories/monitored_location_repository.py:16-23`; `backend/app/tasks/environmental.py:214-239,254-284`. |
| 12 | Medium | **Evidence retrieval is global, not tenant-scoped.** Known locations and the 500-row evidence query are read across the full canonical table, with optional filtering only by a user-provided location-name heuristic. No private-data exposure is proven without private rows; once observations become user/organization-owned, this must be constrained before enabling AI retrieval. | `backend/app/services/intelligence/evidence.py:196-247`; `backend/app/services/conversation_service.py` evidence-building path. |
| 13 | Medium | **Evidence aggregation can average values with different units and derives pseudo-confidence from sample count.** Series are keyed by variable alone; the first encountered unit is used for the mean. Confidence is computed as `0.6 + 0.1 * count` without consuming stored quality/confidence/uncertainty. Results can be scientifically misleading. | `backend/app/services/intelligence/evidence.py:250-311,359-362`; canonical values retain provider units in `backend/app/schemas/environmental.py:69-76`. |
| 14 | Medium | **The legacy geofence is a rectangular degree approximation.** It applies the same latitude-degree expansion to longitude, without latitude correction, antimeridian/pole handling, or distance ordering. It is not a radius query despite the API naming. | `backend/app/repositories/environmental_repository.py:60-80`. |
| 15 | Medium | **Operational metrics cover HTTP requests, not ingestion/queue outcomes.** Metrics define request counts and latency only; tasks return transient result summaries but do not record durable run state, per-provider inserted/skipped counts, or queue/retry/failure metrics. Diagnosing an incomplete provider cycle requires inspecting task results/logs rather than a durable operational record. | `backend/app/core/metrics.py:1-35`; `backend/app/tasks/environmental.py:54-116,254-289`; `backend/app/tasks/celery_app.py:32-58`. |

## Tenant boundary: what is and is not confirmed

Existing owner checks are present for many project/agent/conversation/message
repository operations, and `backend/tests/test_isolation.py` contains negative
cross-user cases. This audit did **not** establish a confirmed cross-user read
of another user's private project or chat through those tested repository
paths. It did establish that:

- the data model has no organizations or memberships;
- global environmental reads and evidence retrieval are not owner-scoped;
- background ingestion combines global and user-owned locations;
- some nested child routes do not bind the child lookup to the parent ID in the
  URL, even though owner checks still apply.

The environmental routes may currently be treated as public shared data.
Product/security owners must decide whether readings and evidence are public,
user-owned, project-owned, or organization-owned before changing those
endpoints. A bounded security review rated the unauthenticated environmental
read/evidence exposure path Medium (confidence 8/10), because private rows
were not established in this checkout. Do not label the existing owner model
as organization tenant isolation.

## Sprint 0 dependency

Risks 1, 2, 4, 5, 6, 7, and 8 overlap the unmerged Sprint 0 ingestion work.
Do not fork duplicate fixes from this audit branch. Reconcile this baseline
against PR #5 after its current review/operational acceptance decision; port
only findings not already fixed and verified there. Rank 3 and the WP2 data
model/authorization design are separate workstreams, but should be retested
after Sprint 0 is integrated.

## Evidence limits

This is a static repository audit plus the recorded local Python compilation
check and migration-head query. It is not a live-provider test, penetration
test, PostGIS benchmark, staging deployment, or a review of production logs or
customer data.
