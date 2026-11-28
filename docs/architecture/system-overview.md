# AetherLab system overview

## Audit snapshot and scope

This is a repository-backed snapshot of `aetherlab-integration` at
`814703724dfb2e5c5220264141bb775605f1929e` (short SHA `8147037`), revalidated
on 2026-11-28. The audit was performed on the separate
`docs/wp0-architecture-risk-audit` branch. Sprint 0 PR #5 is a separate open PR
whose head was `20f05ed4fedc68b2a20c51bca70357bbf8a0716d` at inspection time;
it has not been merged into the integration baseline. Findings below describe
the integration commit unless explicitly stated otherwise.

The distinction matters: `python -m compileall -q backend/app` fails on the
integration baseline at `backend/app/tasks/environmental.py:117` with a
`SyntaxError`. Therefore the Celery design below describes the intended
component flow, not a currently importable worker. Sprint 0 acceptance also
has outstanding live provider, retry, and rollback evidence per the supplied
project context.

## Component map

| Component | Location | Responsibility and evidence |
|---|---|---|
| Browser application | `frontend/app/`, `frontend/components/`, `frontend/hooks/`, `frontend/lib/` | Next.js App Router: public landing/auth screens; dashboard, projects, agents, environmental monitor, project detail. React Query hooks call typed API wrappers through `frontend/lib/api/client.ts`. |
| HTTP API | `backend/app/main.py`, `backend/app/api/` | FastAPI app registers the v1 router, exception handlers, CORS, rate limiter, CSRF-origin and request-ID middleware, Prometheus metrics, and Sentry initialization. Route families are auth, projects, project-scoped agents/conversations, environmental readings, satellite search/observations, and health. |
| Business services | `backend/app/services/` | Auth, project, agent, conversation, environmental reading, canonical environmental ingestion, evidence/intelligence, and object storage workflows. |
| Repositories | `backend/app/repositories/`, `backend/app/services/environmental/ingestion.py` | SQLAlchemy persistence/query layer. Canonical observation persistence is currently colocated in the environmental ingestion service module. |
| Relational storage | `backend/app/models/`, `backend/app/db/`, `backend/alembic/` | SQLAlchemy models and Alembic migrations; PostgreSQL is the intended production database, with SQLite used for fast tests/local work. |
| Provider adapters | `backend/app/services/providers/` | OpenWeather and OpenAQ point readings; NASA POWER and Copernicus/Sentinel satellite/reanalysis adapters; Sentinel-2 catalogue/retrieval adapter. HTTP adapters normalize into Pydantic environmental observations. |
| Background processing | `backend/app/tasks/` | Celery app uses Redis as broker and result backend; Celery Beat schedules a 900-second collection task, which discovers monitored locations and fans out per-location work. Import is currently blocked by the syntax error noted above. |
| Cache and throttling | `backend/app/core/provider_cache.py`, `backend/app/core/rate_limiter.py` | Redis-backed provider response cache and distributed API rate-limit storage, with in-process development/test fallback. |
| AI and evidence | `backend/app/ai/`, `backend/app/services/intelligence/evidence.py`, `backend/app/services/conversation_service.py` | LLM provider abstraction; environmental questions retrieve stored observations, derive metrics, format evidence context, then invoke the LLM. |
| Raster/object storage | `backend/app/services/storage.py`, `docs/storage.md` | Local/S3-compatible storage helper and object-key scheme. The repository documentation says the satellite product persistence integration is not yet complete. |
| Local infrastructure | `docker/docker-compose.yml`, `docker/Dockerfile`, `frontend/Dockerfile` | Compose defines PostgreSQL, Redis, API, worker, Beat, and Flower; separate frontend container. These manifests are local-development infrastructure, not a checked-in hosted staging deployment definition. |
| CI and provider smoke | `.github/workflows/ci.yml`, `.github/workflows/provider-smoke.yml` | CI runs SQLite backend tests, PostgreSQL+Redis backend tests, and frontend typecheck/lint/build. Provider smoke workflow is optional and depends on real credentials. |

## API surface

`backend/app/api/v1/router.py` mounts these route groups under `/api/v1`:

| Route family | Main operations |
|---|---|
| `/auth` | Registration, browser/token login, refresh, logout, email verification, current-user lookup |
| `/projects` | Create/list/get/update/archive a user's projects |
| `/projects/{project_id}/agents` | Create/list/get/update/archive project agents |
| `/projects/{project_id}/conversations` | Create/list/get/update/archive conversations; send/stream messages; list/archive messages |
| `/environmental` | Latest/historical readings, reading-by-ID, coarse coordinate/radius lookup |
| `/satellite` | Authenticated scene search/metadata and satellite observation retrieval |
| `/health` | A database-aware health response; the current route composes to `/api/v1/health` |
| `/metrics` | Unauthenticated Prometheus HTTP request metrics |

The current environmental read routes do not declare an authentication
dependency, unlike project and satellite routes. Treat that as a product
boundary decision before using these routes for organization-private data.

## Data model and migration map

The current persistence model contains:

- `User` and refresh tokens.
- `Project`, owned by one user, with child agents and conversations.
- `Agent`, `Conversation`, and `Message`, with child foreign keys and archive
  flags.
- `MonitoredLocation`, owned by an optional user ID; `NULL` is documented as
  a platform/global location.
- `EnvironmentalReading`, a legacy flattened weather/air-quality snapshot.
- `EnvironmentalObservationRecord`, a canonical one-variable observation with
  source, unit, coordinates, optional monitored-location FK, several time
  fields, quality/provenance JSON, and a unique observation hash.

There is no Organization or membership model in this baseline. User ownership
is represented by `Project.owner_id`; monitored locations are not attached to
projects or organizations; observations have an optional location FK whose
delete behavior is `SET NULL`.

The migration graph reports one head, `b2c3d4e5f6a7`. It evolves user,
project, agent, conversation/message, monitored-location, canonical
observation, uncertainty/provenance, and observation-hash schema. No spatial
geometry/PostGIS migration is present in the inspected graph.

## Authentication and authorization

- The API accepts bearer credentials and an HttpOnly access-token cookie via
  `get_current_user`.
- Existing project, agent, conversation, and message repositories generally
  enforce owner identity through `Project.owner_id` joins/filters.
- `backend/tests/test_isolation.py` includes negative cross-user tests for
  project reads/updates/deletes and selected agent/conversation operations.
- Authorization helpers for `role` and `permission` exist, but the `User`
  model has neither field nor a membership relationship. They do not implement
  organization RBAC.
- Child endpoints sometimes accept a parent ID in the URL but resolve only the
  child ID plus owner. This is an inconsistent nested-resource contract that
  should be closed and tested before tenant-aware path semantics are added.

## Configuration and runtime dependencies

`backend/app/core/config.py` requires `DATABASE_URL` and a `SECRET_KEY` of at
least 32 characters. It also reads Redis, OpenWeather/OpenAQ, Copernicus,
Resend/email, OpenRouter/LLM, CORS, cookie, Sentry, and optional object-store
settings. `APP_ENV` selects `.env`, `.env.testing`, `.env.staging`, or
`.env.production` when present; otherwise the loader falls back to `.env`.
`frontend/.env.local.example` documents the public API URL and frontend/server
Sentry variables.

Compose uses PostgreSQL 17 and Redis 7, with API, Celery worker, Beat and
Flower processes sharing the backend image. Its defaults include local
development credentials and publish service ports; do not treat the defaults
as a production template. Flower has a required password in the Compose
command. CI pins backend package versions in `requirements.txt` and uses the
frontend lockfile.

## Verification snapshot

- Baseline branch/commit: `aetherlab-integration` / `8147037`.
- Sprint 0 PR #5: separate, open, not merged at inspection time; head
  `20f05ed`.
- Local syntax check: failed at the Celery task module line 117.
- Alembic graph: one head, `b2c3d4e5f6a7`.
- Hosted staging status: the supplied project context says Render staging was
  deployed, but this repository snapshot contains no hosting deployment
  manifest and the deployment URL/logs were not independently inspected in
  this WP0 pass.

See [data flow](data-flow.md), [known risks](known-risks.md), and the
[prioritized backlog](prioritized-backlog.md) for executable paths, evidence,
and sequencing.
