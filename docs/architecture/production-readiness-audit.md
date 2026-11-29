# AetherLab Production Readiness and Architecture Gap Audit

**Audit baseline:** `67ccd3bfc957f318ac355b94350bb0ae03d0f03a`
**Baseline verification:** the advertised integration SHA matches this commit; PR #17 is merged and merge commit is `67ccd3b`.
**Audit branch:** `audit/production-readiness-2026-11-29`
**Audit status:** investigation only. No application code, migrations, secrets, infrastructure, or hosted deployment was changed.

## 1. Executive summary

AetherLab has substantial product and engineering scaffolding, but it is not yet suitable for multi-organization production environmental operations. The repository has real authentication, owner-scoped project resources, canonical environmental observations, idempotent database inserts, provider adapters, Celery scheduling, an evidence-grounded AI path, CI, and PostgreSQL/Redis integration.

The largest blockers are:

1. **No organization or tenant model.** Projects are owned by individual users, and environmental observations and evidence queries have no organization/tenant boundary. Public environmental read routes expose the shared data set.
2. **Canonical observations are not associated with the monitored location at write time.** `location_id` exists in the schema but ingestion does not populate it.
3. **Provider failures, retries, worker interruption, and database failures are not fully controlled.** Provider HTTP calls lack retry/rate-limit policy outside the LLM path, and Celery tasks report provider errors as task summaries instead of consistently failing/retrying.
4. **Health, migration, Redis, backup, and deployment gates are incompletely enforced.** `/health` always returns HTTP status `"ok"` even when PostgreSQL is unavailable, migrations are not an application startup step, and staging/runtime/rollback evidence is external to this repository.
5. **Scientific trust is partial.** Provenance and uncertainty fields exist, but units are not normalized centrally, quality/confidence values are partly static, freshness is not attached to evidence, and the geospatial implementation is still bounding-box approximation rather than PostGIS.
6. **Satellite/live ingestion is partly conceptual.** NASA is correctly identified as reanalysis; Sentinel-2 retrieval requires local band arrays and Sentinel-5P live openEO extraction is explicitly unsupported. Object-store configuration is present but the main path is not a complete production pipeline.

**Overall production-readiness posture:** **Red / not production-ready**. Staging can be useful for backend and provider-contract rehearsals, but it should remain gated until tenant isolation, deployment health/migration control, retry semantics, and scientific provenance/association are repaired.

### Security review summary

| # | Severity | File | Lines | Vulnerability | Confidence |
|---|----------|------|-------|---------------|------------|
| 1 | 🔴 CRITICAL | docker/docker-compose.yml | 20-43 | Published PostgreSQL/Redis ports with weak or absent authentication | 9/10 |
| 2 | 🟠 HIGH | backend/app/core/config.py; backend/app/core/cookies.py | 42; 28-48 | Secure authentication cookies are disabled by default | 9/10 |
| 3 | 🟠 HIGH | backend/app/services/email_provider.py | 63-72, 107-115 | Console email fallback logs raw verification tokens | 8/10 |

## 2. Exact baseline and merge verification

The remote advertised `aetherlab-integration` as `67ccd3bfc957f318ac355b94350bb0ae03d0f03a`. That object is available locally and has a merge commit-style subject:

- SHA: `67ccd3bfc957f318ac355b94350bb0ae03d0f03a`
- Subject: `fix: restore PostgreSQL psycopg 3 URL normalization (#17)`
- Parent: `1faa6879976bde3d88095d8b78cd9ef7fb2b5c15`

GitHub PR #17 reports merge commit `67ccd3bfc957...` and three successful CI checks.

The expected merged sequence is present: PR #16 is the first parent and PR #17 is the latest commit. PR #17 only changes `backend/app/db/session.py` and adds PostgreSQL URL normalization.

Local baseline validation:

- 441 tests collected.
- SQLite selection: 427 passed, 2 skipped, 12 deselected.
- Two skipped local tests are Playwright and pyngrok dependent.
- GitHub CI for merge commit is reported green across SQLite, PostgreSQL/Redis, and frontend jobs.
- PR #17 CI rollup: https://github.com/721189/AetherLab/actions/runs/46236118525

This proves automated CI on that SHA; it does not prove live staging, provider-backed ingestion, Render runtime health, migrations, backup/restore, or rollback.

## 3. Verified architecture and system map

### 3.1 Backend

- Framework: FastAPI, Pydantic v2, SQLAlchemy 2, Alembic.
- Server: Uvicorn.
- Database: PostgreSQL 17 intended; SQLite supported for tests and local use.
- Cache/broker/result backend: Redis.
- Workers: Celery, Beat, Flower.
- Auth: JWT access plus rotating refresh tokens and HttpOnly cookies.
- Observability: structured JSON logging, request-ID context, Prometheus metrics, optional Sentry.
- API prefix: `/api/v1`.

Key entry points:

- `backend/app/main.py:16-47` — app construction, limiter middleware, exception handlers, routers.
- `backend/app/api/v1/router.py:1-18` — route groups.
- `backend/app/db/session.py:13-50` — SQLAlchemy engines and sessions.
- `backend/app/alembic_config.py:19-45` — migration helper for tests/bootstrap.
- `backend/app/tasks/celery_app.py:39-58` — Redis broker/backend, late acks, Beat schedule.

### 3.2 Route groups

- `/api/v1/auth`
- `/api/v1/projects`
- `/api/v1/projects/{project_id}/agents`
- `/api/v1/projects/{project_id}/conversations`
- `/api/v1/environmental`
- `/api/v1/satellite`
- `/api/v1/health`

Project/agent/conversation/message operations join ownership through `users -> projects -> nested resources`. Environmental and health routes do not follow that ownership model.

### 3.3 Models and persistence

Main models include users, refresh tokens, projects, agents, conversations/messages, monitored locations, flattened legacy environmental readings, and canonical environmental observations.

Canonical observations include:

- source, dataset, product, processing level
- variable, value, unit
- latitude/longitude, location name and optional location ID
- observed/acquisition/retrieved timestamps
- averaging period
- quality, quality score, completeness, uncertainty, confidence
- provenance and quality flags
- SHA-256 observation hash

There is no organization model, organization membership, organization owner ID, role assignment, or tenant discriminator in the data model.

### 3.4 Ingestion

Environmental providers:

- OpenWeather current weather.
- OpenAQ v3 nearest-location/latest readings.
- NASA POWER reanalysis (described as one scene per day).
- Copernicus CDSE Sentinel-5P catalogue/offline NetCDF extraction.
- Sentinel-2 catalogue/discovery and in-memory NDVI processing; live band retrieval is explicitly unsupported.

Canonical ingestion uses dialect-specific PostgreSQL/SQLite `ON CONFLICT DO NOTHING` and unique `observation_hash`.

### 3.5 Frontend

Next.js 15 App Router with:

- auth pages
- dashboard routes
- projects
- agents
- environmental page
- API client
- auth middleware

Frontend auth middleware calls `/api/v1/auth/me`, but route protection must remain an advisory UX guard because API authorization is the enforcement boundary.

### 3.6 Deployment

Docker Compose declares PostgreSQL, Redis, API, worker, Beat, and Flower. It publishes infrastructure ports and uses a weak default database password.

The backend image:

- runs as `appuser`
- includes Alembic
- performs a container healthcheck against `/api/v1/health/health`
- starts Uvicorn directly

No Alembic upgrade step runs before Uvicorn startup. No deployment manifest for Render is present in the repository. Runtime state and deployed URL could not be verified in this audit.

## 4. Production readiness scorecard

| Area | Score | Evidence-based conclusion |
|---|---|---|
| CI and test collection | Amber | Three CI jobs reported green on PR #17. Live smoke tests remain opt-in and staging runtime is unverified. |
| Database migrations | Red | Alembic exists and integration tests apply migrations, but API startup does not run migrations. |
| Database resilience | Amber | Pre-ping and session close exist; no pool limits/timeouts/statement timeouts are configured. |
| Health/readiness | Red | Health is liveness-like and can return HTTP 200 with database unavailable. |
| Redis/queue | Amber | Redis is broker/backend and fail-closed for the limiter in staging/production. Provider cache falls back memory when Redis drops. |
| Ingestion/idempotency | Amber | Unique hash and conflict handling are strong. Location/tenant association and provider retry semantics are weak. |
| Worker/Beat recovery | Red | Late ack and prefetch=1 exist, but no task retries, timeouts, result failure policy, or replay controls are verified. |
| Authentication | Amber | JWT/cookies/refresh rotation exist. Cookie transport security and email fallback need hardening. |
| Multi-tenancy | Red | No organizations or tenants; environmental and AI evidence are cross-user shared. |
| Canonical data | Amber | Strong provenance shape exists, but unit conversion, CRS, location ID, freshness, and lineage are incomplete. |
| Geospatial | Red | No PostGIS geometry or spatial index usage; bounding-box approximation only. |
| Satellite | Red | Catalogue and offline processing exist, but live raster extraction is not complete. |
| AI/evidence | Amber | Evidence grounding is fail-closed for some environmental questions, but evidence has no tenant scope and derived confidence is heuristic. |
| Object storage | Red | S3/local service exists, but no integrated production pipeline/table/permissions and no upload API. |
| Security operations | Red | Critical Compose exposure, cookie and email-token risks, and no complete audit log/retention implementation. |

## 5. Critical and high-risk findings

### F1 — Critical: Cross-tenant and cross-organization environmental/evidence access

**Evidence**

- No organization/tenant model or membership migration exists.
- `backend/app/models/project.py:13-40` and `backend/app/models/user.py:29-54` only support per-user project ownership.
- `backend/app/api/v1/endpoints/environmental.py:22-93` has public/environmental list/get/geofence routes with no `get_current_user`.
- `backend/app/services/intelligence/evidence.py:196-248` queries all canonical observations by location/time and has no owner or tenant filter.
- `backend/app/services/conversation_service.py:87-126` uses evidence for owned conversations, but evidence itself is not tenant-scoped.

**Risk**

Any authenticated or unauthenticated caller can query legacy readings by location/name/ID/geofence. Evidence for an owned conversation can include observations ingested under another user's/organization's monitored location. This is an enterprise blocker and can disclose environmental data across clients.

**Recommended fix**

Add organization, membership, and role tables. Add `organization_id` and location/observation ownership to every owned resource. Thread organization context through repositories, background tasks, exports, cache keys, object keys, and evidence queries. Deny cross-tenant access at repository and SQL predicate levels.

**Tests**

- Negative read/write/delete/export tests with guessed and indirect IDs.
- Cross-tenant evidence, project, agent, conversation, satellite, and worker tests.
- SQL query predicates and indirect joins.

**Blocks:** Staging acceptance, production, all enterprise roadmap phases.

### F2 — Critical: Compose publishes PostgreSQL and Redis without network/authentication controls

**Evidence**

- `docker/docker-compose.yml:20-28` maps `5432:5432` and defaults PostgreSQL password to `changeme`.
- `docker/docker-compose.yml:38-43` maps `6379:6379` and Redis starts unauthenticated.

**Risk**

On an internet-reachable host, attackers can read/modify PostgreSQL, poison Redis cache/rate-limit state, inspect Celery results, and enqueue JSON Celery tasks.

**Recommended fix**

Publish no database or Redis host ports. Require generated passwords/TLS, bind infrastructure to loopback or private network only, isolate Flower behind authenticated private access, and prohibit weak defaults with startup validation.

**Tests**

- Compose config scan for host ports.
- Network policy test or deployment lint.
- Redis/PostgreSQL unauthenticated connection negative tests.

**Blocks:** Production; local development only when isolated.

### F3 — High: Console email provider leaks verification tokens in logs

**Evidence**

- `backend/app/services/email_provider.py:63-72,107-115`.
- `backend/app/core/config.py:35-37`.
- Console provider is selected when `RESEND_API_KEY` is empty.

**Risk**

Raw verification URLs and valid tokens are written to application/log-aggregation systems. Log readers can verify accounts or trigger account takeover chains.

**Recommended fix**

Fail closed in staging/production if no real email provider is configured. Never log raw tokens or complete verification URLs; log opaque event IDs and generic delivery status.

**Tests**

- Production mode rejects missing provider.
- Log-content assertions ensure tokens/URLs absent.
- Verify email delivery and invalid/expired token tests.

**Blocks:** Production and staging account workflows.

### F4 — High: Secure authentication cookies are not environment-enforced

**Evidence**

- `backend/app/core/config.py:42`.
- `backend/app/core/cookies.py:28-48`.
- `COOKIE_SECURE=False` default.

**Risk**

Active access/refresh cookies can be sent over plain HTTP if HTTPS is downgraded or misconfigured.

**Recommended fix**

Require `COOKIE_SECURE=true` in staging/production. Set HttpOnly, Secure, and SameSite deliberately. Consider `__Host-` cookie names and CSRF/CORS matrix tests.

**Tests**

- Settings startup validation.
- Cookie transport and CSRF negative tests.
- Proxy/forwarded-origin tests.

**Blocks:** Production; staging realism.

### F5 — High: Health endpoint falsely reports the service as up

**Evidence**

- `backend/app/api/v1/endpoints/health.py:23-36` returns `{"status":"ok"}` even when `db_status="unavailable"`.
- Docker healthcheck calls this route at `docker/Dockerfile:39-40`.

**Risk**

Orchestrator and Render can retain traffic on an API that cannot access PostgreSQL or may not have migrations applied.

**Recommended fix**

Separate liveness and readiness. Return 503 from readiness when migrations/database/Redis dependencies are unavailable. Keep liveness independent of DB. Include worker/queue and migration status only in explicit readiness or diagnostics.

**Tests**

- DB unavailable 503.
- Redis unavailable behavior.
- Migration mismatch detection.
- Healthcheck does not pass on degraded dependencies.

**Blocks:** Deployment acceptance and production.

### F6 — High: Migrations are not applied or checked during startup

**Evidence**

- `backend/app/alembic_config.py:41-45` exposes an explicit migration helper.
- `backend/app/main.py:16-47` does not run migrations.
- Docker default command is Uvicorn directly at `docker/Dockerfile:42-43`.

**Risk**

A new image can boot before schema changes exist, partially mix old/new replicas, or pass health while incompatible. Rollback may fail.

**Recommended fix**

Run migrations in a pre-deploy job or a single migration-capable release step with lock/timeout. Fail startup in staging/production if schema revision mismatch. Document forward-compatible and rollback sequences.

**Tests**

- Fresh install migration chain.
- Upgrade and downgrade/restore rehearsal.
- Mixed replica compatibility test.

**Blocks:** Production deploy/rollback.

### F7 — High: Canonical observations are not associated with monitored location or tenant

**Evidence**

- `backend/app/models/environmental_observation.py:47-49` defines optional `location_id`.
- `backend/app/models/monitored_location.py:55-58` puts `location_id` in task arguments.
- `backend/app/services/environmental/ingestion.py:165-195` inserts canonical records but omits `location_id`.
- Celery discover/fan-out passes location ID, but `collect_for_location_async` signatures ignore it.

**Risk**

Observation correctness is name/coordinate based rather than durable location ownership; location renames or duplicate names can misassociate data, and tenant isolation cannot be enforced.

**Recommended fix**

Add required location ID and organization ID to ingestion inputs and observation rows. Preserve the provider coordinates and name, but make location ID an integrity constraint. Backfill safely and migrate observation hash semantics.

**Tests**

- Rename/recreate location replay.
- Duplicate location names.
- Cross-user location IDs.
- Worker association and rollback tests.

**Blocks:** Tenant isolation, reliable ingestion, future reports.

### F8 — High: Worker and provider failures can appear successful

**Evidence**

- `backend/app/tasks/environmental.py:73-137` converts provider exceptions to error dictionaries and commits sessions.
- `backend/app/tasks/environmental.py:151-156` does not configure retries.
- `backend/app/tasks/celery_app.py:50-58` has late acks and Beat, but no task timeout/retry policy.
- `backend/app/services/providers/base.py:42-62` has fixed HTTP timeout but no retries/rate-limit handling.

**Risk**

Transient provider outages are not retried, stale data can be mistaken for current success, and partial source failures may be logged only in the task return. Database commit failures are also not returned consistently.

**Recommended fix**

Use typed task outcomes, bounded retries with exponential backoff and jitter, retry only transient classes, dead-letter/last-error records, provider circuit breakers, and result metrics. Distinguish success, partial success, provider failure, and persistence failure.

**Tests**

- Transient 429/5xx/timeout retry.
- Permanent 4xx no retry.
- Worker interruption/replay.
- Commit failure isolation.
- Duplicate delivery.

**Blocks:** Operational staging/live ingestion acceptance.

### F9 — High: Redis cache fallback is independent from fail-closed limiter policy

**Evidence**

- `backend/app/core/rate_limiter.py:31-67` fails closed in staging/production.
- `backend/app/core/provider_cache.py:36-64,78-118,127-142` allows Redis failures and memory fallback in every environment.

**Risk**

Replica-local cache state can stale-provider payloads or make paid API calls inconsistent, and Redis loss may be operationally silent. The limiter remains correct because it fails startup, but cache correctness is not visible.

**Recommended fix**

Record Redis state and cache hit/miss/fallback metrics. In staging/production, fail the cache read or degrade explicitly rather than silently cache in process. Add stale-if-error policy with freshness timestamps.

**Tests**

- Redis outage cache behavior.
- Stale entry expiry.
- Replica consistency.
- Cache key collision/namespace tests.

**Blocks:** Reliable provider cost controls and stale-data confidence.

### F10 — High: Public sat/legacy environmental API has weak scientific and tenant semantics

**Evidence**

- Environmental read routes lack authentication and organization scope.
- Legacy geofence uses a flat bounding-box approximation: `backend/app/repositories/environmental_repository.py:60-80`.
- Canonical records store floats and location name; no geometry/CRS field or spatial index is used.

**Risk**

Users can enumerate environmental data and get scientifically misleading near-polygon results, especially at high latitude or across the antimeridian. The service cannot express coverage, uncertainty, or spatial relevance reliably.

**Recommended fix**

Require authentication and tenant context. Introduce geography/geometry columns, EPSG:4326 validation, PostGIS, spatial indexes, true distance queries, time coverage, and quality/uncertainty metadata.

**Tests**

- Antimeridian and polar edge cases.
- Bounding vs. circular results.
- Spatial index query plans.
- Cross-tenant hidden data tests.

**Blocks:** Enterprise geospatial and future reports.

## 6. Additional medium/high findings

| Priority | Finding | Evidence | Risk / sequencing |
|---|---|---|---|
| High | LLM/evidence evidence set has no tenant scope or snapshot ID | `evidence.py:196-248,370-383`; `conversation_service.py:87-126` | Cross-tenant AI answers and reproducibility gaps; implement after tenant foundation. |
| High | Unit conversion and scientific semantics are inconsistent | provider units vs. `_unit_for`, AQI code; `evidence.py:173-180,265-320` | Units can be conflated or averaged; implement canonical units and conversions first. |
| High | Static confidence/quality values are presented as trusted | OpenWeather/OpenAQ set confidence 0.9/0.85 and quality 90/85; evidence confidence is computed heuristically | False precision. Replace with source-calculated quality and explicit unknown. |
| Medium | Role/permission dependencies exist but user model has no role or permission fields | `dependencies/authorization.py:8-33`; `models/user.py` | These dependencies cannot enforce organization RBAC and are unused by routes. |
| Medium | Satellite live extraction is incomplete | Sentinel-2 `retrieve()` raises; Copernicus live openEO extraction raises; only local/offline NO2 extraction works | No dependable end-to-end satellite operational acceptance. |
| Medium | Object storage is not wired as an authoritative pipeline | `services/storage.py` and config fields; no satellite product table or upload API | Cost, lifecycle, checksum, retention, and tenant isolation remain unresolved. |
| Medium | Database pool and timeout settings are not explicit | `app/db/session.py:13-50` | Unknown pool exhaustion and slow/dead DB behavior. |
| Medium | Sentry PII and log redaction are not proven production-safe | `core/logging.py`, `core/sentry.py` | Sensitive query/provider payloads may leak. |
| Medium | Frontend route protection is advisory and protected matcher may be incomplete | `frontend/middleware.ts:1-61` and App Router `(dashboard)` routes | UI route protection must not substitute API authorization. |
| Medium | No audit event model or event-outcome trail | no audit model/repository found | Enterprise governance/deletion and investigation impossible. |
| Medium | Provider cache keys and Redis namespaces lack organization safety | `core/provider_cache.py:50-76` | Public provider data is generally not tenant-secret, but cache poisoning can affect shared values if keys are crafted. |
| Medium | CI secrets use fixed test values and live smoke opt-in | `.github/workflows/ci.yml`, `provider-smoke.yml` | Test-only secrets are safe but cannot prove live provider operations. |

## 7. Reliability and operational gaps

### Startup/shutdown

- No lifespan shutdown hook for HTTP clients, Redis, engine, or Celery resources.
- No migration startup gate or schema readiness check.
- Redis limiter startup does fail closed in staging/production.
- Provider cache is not fail closed.

### Database

- SQLAlchemy pre-ping exists for PostgreSQL.
- Session close exists per request and worker.
- No explicit pool size, overflow, recycle, or statement timeout.
- No backup/restore execution record was found for the Render staging deployment.

### Workers

- Beat runs every 15 minutes.
- `task_acks_late=True` and prefetch=1 reduce in-flight loss.
- No `reject_on_worker_lost`, per-task time limits, retry policy, queue-specific routing, or dead-letter/outcome table.
- Task messages include only location name/lat/lon, not organization/location ID in all current fan-out paths.

### Provider ingestion

- Fixed 15-20 second HTTP calls.
- No shared retry policy for environmental providers.
- OpenAQ performs three sequential calls with 15-second timeouts per call.
- Cache fallback can hide stale provider outages.
- Partial satellite retrieval errors are only collected and can raise if all fail; partial success is silently returned if at least one scene succeeds.

### Health and observability

- Request IDs, metrics, structured logs, and Sentry exist.
- `/health` does not represent readiness.
- No queue depth, provider success/failure, stale observation, duplicate insert, or ingestion lag metrics.
- No migration revision or dependency status.

## 8. Security and tenant-isolation findings

### Existing controls

- Bearer/cookie authentication.
- Refresh-token rotation.
- Owner joins for projects, agents, conversations, and messages.
- CSRF origin check for cookie mutations.
- Password hashing and JWT secret validation.
- SlowAPI endpoint limits.
- Rate-limit startup fail closed in staging/production.
- Local object-key traversal checks.
- Dockerfile runs as non-root.

### Missing controls

- Organization/membership/roles.
- Tenant-scoped environmental observations and evidence.
- Audit event model.
- Production Secure-cookie validation.
- Production email-provider fail closed.
- Private infrastructure network.
- Trusted proxy/client-IP configuration review.
- Upload/multipart validation for any future object ingestion.
- Tenant-scoped object storage and cache namespaces.
- Retention/deletion/audit exports.

## 9. Data quality and scientific-trust findings

### Implemented

- Source, dataset, product, processing level, timestamps, units, quality, uncertainty, and provenance fields.
- UTC timestamp normalization.
- Observation hash deduplication.
- Evidence fail closed for unmonitored locations and missing evidence.
- EPA AQI method status with non-standard averaging labels.
- Sentinel-5P quality filter and pixel counts.
- Sentinel-2 NDVI invalid-pixel masking.

### Not implemented/insufficient

- Canonical units registry and conversion service.
- CRS/geometry fields and coordinate system validation across observations.
- Location ID on persisted observations.
- Freshness SLA and stale-data status in evidence.
- Organization/tenant provenance.
- Transformation lineage beyond a provider JSON provenance dictionary.
- Independent source comparison or contradictory-source handling.
- Reproducible evidence snapshot ID/version and stored analysis output.
- Sentinel-2 cloud mask processing at retrieve time.
- Data lineage for the flattened legacy snapshot.

**Risk:** a value can look authoritative because it has a numeric value, source, and provenance object while freshness, aggregation window, coverage, CRS, and tenant ownership remain ambiguous.

## 10. Geospatial and satellite readiness

### Implemented

- EPSG:4326 Sentinel-2 catalogue polygon query.
- Cloud-cover query hint and client-side cloud filtering.
- Haversine AOI aggregation for TROPOMI NO2.
- NDVI and anomaly scientific utilities.
- Latitude/longitude float storage and bounding-box legacy query.

### Missing

- PostGIS/GeoAlchemy.
- Geometry/geography columns and spatial indexes.
- CRS validation for every imported dataset.
- True circular geospatial queries.
- Coverage mask and scene/asset download pipeline.
- Sentinel-2 live band download and cloud-mask processing.
- Sentinel-5P live openEO extraction.
- Satellite cost controls, object lifecycle, and retention.
- Spatial reproducibility snapshots.

**Classification:** NASA is reanalysis, not direct satellite imagery. Sentinel-2/Sentinel-5P catalogue implementations are real, but live value extraction is not production complete.

## 11. AI and product trustworthiness

The evidence layer is better than generic chat:

- deterministic query planning
- canonical observation retrieval
- source references
- uncertainty and completeness
- explicit fail-closed prompts

Remaining blockers:

- evidence can span all locations/tenants
- no stored evidence snapshot ID or immutable analysis version
- confidence is mostly heuristic
- freshness is not a first-class evidence field
- retrieval only uses `observed_at`, not ingestion freshness or source latency
- contradictory observations and stale sources are not reconciled
- citations are not stable identifiers to persisted source records

No AI answer/recommendation should be presented as a regulatory or scientific determination until source snapshots, tenant scope, freshness, uncertainty, and reproducibility are implemented.

## 12. Prioritized roadmap

### Phase 0 — Immediate stabilization

1. **Fix health/readiness and migration gate.**
   - Dependencies: deployment owner and Render access.
   - Acceptance: liveness 200 only for process liveness; readiness 503 on DB/schema/Redis; migration pre-deploy job.
   - Blocks: staging/prod deployment.
2. **Remove infrastructure/public-secret exposure.**
   - Bind DB/Redis/Flower privately, remove weak defaults, enforce secure cookie and email-provider startup.
   - Blocks: production.
3. **Harden ingestion task outcomes and retries.**
   - Add typed partial/failure outcomes, transient provider retries, task timeouts, dead-letter/outcome metrics.
   - Blocks: live provider acceptance.
4. **Associate observations with location and owner/organization.**
   - Add location/tenant/ownership migrations and populate them in all ingestion paths.
   - Blocks: tenant isolation and AI evidence.
5. **Establish staging and live provider evidence.**
   - Requires staging URL, credentials, log access, Render authorization.

### Phase 1 — Tenant and access-control foundations

- organization and membership models
- owner/organization IDs on projects, locations, observations, jobs, conversations, exports, object keys
- role/permission matrix
- repository-level and indirect-relationship negative tests
- audit events

**Dependencies:** Phase 0 location/observation ownership and identity semantics.

### Phase 2 — Canonical data and provenance

- units registry/conversions
- canonical observed/acquisition/retrieved timestamps
- CRS and coverage metadata
- source/quality/uncertainty schema
- transformation lineage
- measured/modelled/derived/inferred enum
- evidence snapshots

**Dependencies:** tenant foundation and migration plan.

### Phase 3 — Spatial-temporal evidence intelligence

- PostGIS and geography/geometry
- spatial indexes
- true distance and coverage queries
- temporal freshness and spatial relevance
- query plans and performance baselines
- contradictory/stale/low-quality evidence evaluations

**Dependencies:** canonical data and tenant ownership.

### Phase 4 — Satellite pipeline reliability

- live Sentinel-2 download/cloud-mask pipeline
- live Sentinel-5P/openEO or approved local processing
- object storage lifecycle and cost budgets
- scene dedupe and replay
- acquisition/sensor metadata and processing reproducibility

**Dependencies:** storage, spatial, and canonical lineage foundations.

### Phase 5 — AI, reports, and alerts

- immutable evidence snapshots
- source citations tied to canonical records
- report generation and reproducibility
- alert freshness/quality policies
- LLM output evaluations
- missing/contradictory/stale evidence test matrix

**Dependencies:** tenant, canonical, and spatial evidence layers.

### Phase 6 — Enterprise operations and governance

- backup/restore and migration rehearsal automation
- rollback and release promotion
- audit retention/deletion
- secret rotation
- SLOs and queue/db/provider metrics
- dependency vulnerability policy
- data export/deletion/consent controls

**Dependencies:** working production baseline and operational ownership.

## 13. Recommended next five engineering tasks

1. **Create a migration-backed tenant/location model and repository scopes.** This is the first feature block: organization, membership, location owner/tenant, and observation owner/tenant.
2. **Fix readiness and migration startup/deploy gates.** Split liveness/readiness and fail staging/prod on schema/dependency mismatch.
3. **Repair provider/worker outcome semantics.** Add retries, task failure types, timeout policies, and observable provider/ingestion metrics.
4. **Attach `location_id` and organization context to every persisted observation.** Backfill safely and add replay/rename tests.
5. **Add canonical unit/quality/freshness/lineage fields and evidence snapshot IDs.** Prevent stale or unit-mismatched values from appearing authoritative.

## 14. CI and verification status

Verified facts:

- PR #17 merged at `67ccd3bfc957f318ac355b94350bb0ae03d0f03a`.
- PR #17's merge commit had successful SQLite, PostgreSQL/Redis, and frontend checks.
- Local 67ccd3b SQLite run: 427 passed, 2 skipped, 12 deselected.
- Local collection: 441 tests.
- PostgreSQL/Redis live integration and live provider smoke checks were not run in this audit.
- Render staging deployment and runtime URL were not supplied or verified.
- No staging health, logs, provider data, or rollback rehearsal can be claimed passed.

## 15. Assumptions and items not verified

- Render staging exists and was deployed from 67ccd3b, based on context, but this was not independently verified.
- Deployment health, database migration state, Redis reachability, worker/Beat status, and live provider credentials are unknown.
- Hosted PostgreSQL backup/restore capability and Render rollback configuration are unknown.
- The actual Render reverse proxy trust and forwarded client-IP policy are unknown.
- Sentry and log retention destinations and PII controls are unknown.
- Object-store credentials and bucket usage are unknown and no production object pipeline was found.
- Enterprise organization membership semantics are unknown.
- Provider quotas, SLA, and current API terms could not be verified.
- Frontend route behavior is source-only; no deployed browser run was performed.

## 16. Explicit no-regression constraints

No application code or infrastructure was changed during this audit. Any future patch should:

- preserve owner scoping and test negative authorization
- add migrations without destructive rewrites
- add explicit retry outcome semantics rather than weaken failures
- keep provider keys and credentials out of source/logs
- document rollback and mixed-version compatibility
- keep AI environmental answers fail closed until evidence is tenant-scoped and reproducible

## 17. Post-audit security remediation state

The following baseline findings were remediated on the audit branch after the
initial review; the baseline findings above remain the evidence-based audit
record for SHA `67ccd3bfc957...`.

- Docker Compose no longer exposes PostgreSQL or Redis to all host interfaces.
  DB and Redis ports are loopback-bound, Redis requires a password, the database
  password is required rather than defaulting to `changeme`, and Flower is
  loopback-bound. API, worker, Beat, and Flower all use the same authenticated
  Redis URL; a regression test checks this service contract without requiring
  Docker Compose to be installed.
- Compose passwords are restricted to URL-safe characters (`A-Z`, `a-z`,
  `0-9`, `-`, `_`) and startup rejects reserved URL characters before any
  PostgreSQL or Redis URL is assembled.
- `COOKIE_SECURE=true` is now required for `APP_ENV=staging` and
  `APP_ENV=production`.
- Console email delivery is fail-closed outside development/testing and no
  longer writes verification URLs/tokens to application logs. It retains the
  dev-only in-memory OUTBOX for test and local workflows.
