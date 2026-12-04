# AetherLab data flow

This document records the repository's implemented/intended data paths at
`aetherlab-integration` commit `8147037`. The integration baseline currently
cannot import `backend/app/tasks/environmental.py` because of a syntax error at
line 117, so scheduled worker paths below are not currently executable until
that dependency is resolved.

## Environmental collection

```mermaid
flowchart TD
    Beat["Celery Beat<br/>every 900 seconds"] --> Sweep["collect_all_locations"]
    Sweep --> Discover["discover enabled monitored_locations"]
    Discover --> Group["Celery group of collect_location tasks"]
    Group --> Task["collect_for_location_async"]
    Task --> Weather["OpenWeather adapter"]
    Task --> Air["OpenAQ adapter"]
    Task --> Service["EnvironmentalIngestionService"]
    Weather --> Service
    Air --> Service
    Service --> Normalize["EnvironmentalObservation schema"]
    Normalize --> Repo["EnvironmentalObservationRepository"]
    Repo --> Canonical[("environmental_observations")]
    Service --> Legacy["derive_reading_payload"]
    Legacy --> Snapshot[("environmental_readings")]
```

Evidence and qualifications:

- Celery config uses Redis for both broker and result backend, includes the
  environmental task module, enables late acknowledgements, and configures a
  900-second Beat schedule (`backend/app/tasks/celery_app.py:29-58`).
- Location discovery reads enabled rows, returning coordinates, name, and ID
  (`backend/app/tasks/environmental.py:196-251`).
- The fan-out currently passes only coordinates/name; it drops the discovered
  `location_id` (`backend/app/tasks/environmental.py:274-284`). The location
  model's `as_task_args()` includes the ID, but the dispatcher does not use it
  (`backend/app/models/monitored_location.py:52-59`).
- Per-location code intends to fetch weather and air quality concurrently, use
  separate DB sessions, and summarize failures independently
  (`backend/app/tasks/environmental.py:54-116`). Static inspection also shows
  `_safe()` returns an error mapping, while the subsequent legacy derivation
  expects lists; verify/fix this contract as part of the task failure tests.
- `EnvironmentalIngestionService` selects provider adapters and persists
  normalized observations; `EnvironmentalObservationRepository` hashes and
  inserts canonical rows (`backend/app/services/environmental/ingestion.py`).
- A separate legacy service persists flattened snapshots in
  `environmental_readings`; existing `/environmental` endpoints read that
  table (`backend/app/services/environmental_service.py`,
  `backend/app/repositories/environmental_repository.py`).
- Confirmed compile check fails before worker imports can complete:
  `backend/app/tasks/environmental.py:117` contains a malformed stale fragment.

### Provider adapters

| Provider | Adapter | Data flow |
|---|---|---|
| OpenWeather | `backend/app/services/providers/openweather_provider.py` | Current weather JSON to point observations with units, current timestamp, and provenance. |
| OpenAQ v3 | `backend/app/services/providers/openaq_provider.py` | Nearest location → sensor metadata → latest readings → pollutant observations and indicative AQI payload. |
| NASA POWER | `backend/app/services/providers/satellite.py` | Search/metadata and retrieval of gridded/reanalysis point values. |
| Copernicus CDSE | `backend/app/services/providers/copernicus_provider.py` | Catalogue search plus authenticated product retrieval/extraction. |
| Sentinel-2 | `backend/app/services/providers/sentinel2_provider.py` | Catalogue discovery and scene/product retrieval. |

Shared HTTP behavior is implemented in
`backend/app/services/providers/base.py`; adapters use `httpx.AsyncClient`.
The shared helper has a timeout and wraps HTTP/network failures as
`ProviderError`, but it does not preserve structured transient/permanent
failure classes or Retry-After policy.

## User-requested satellite observation

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI /satellite/observations
    participant Provider as Satellite provider
    participant Repo as Canonical observation repository
    participant DB as PostgreSQL
    Browser->>API: authenticated POST with lat/lon/source
    API->>Provider: search when scene_id omitted
    Provider-->>API: scenes / selected scene
    API->>Provider: retrieve values for scene
    Provider-->>API: normalized observations
    API->>Repo: create_many(observations)
    Repo->>DB: conflict-aware insert (intended)
    DB-->>API: stored count and response
```

The route is authenticated and performs provider search/retrieval before
calling canonical persistence (`backend/app/api/v1/endpoints/satellite.py:90-133`).
However, the baseline calls `.on_conflict_do_nothing()` on a generic SQLAlchemy
`insert()` construct in `backend/app/services/environmental/ingestion.py:197-205`;
this is not the PostgreSQL/SQLite dialect-specific API and is a persistence
blocker.

## Environmental read APIs and frontend

The environmental dashboard in `frontend/app/(dashboard)/environmental/page.tsx`
selects from a fixed city-name/coordinate list and queries the latest and
historical legacy readings through `frontend/lib/api/environmental.ts` and
`frontend/hooks/useEnvironmental.ts`. API requests use the shared
`frontend/lib/api/client.ts`; environmental read calls explicitly opt out of
auth (`auth=false`), while project and conversation calls use the default
authenticated mode.

The backend read API returns latest/historical snapshots by `location_name`,
fetches a snapshot by numeric reading ID, and offers a simple bounding-box
coordinate query (`backend/app/api/v1/endpoints/environmental.py`). These
responses are not canonical per-variable observations and do not provide an
organization scope.

## Evidence-grounded conversation

```mermaid
flowchart LR
    Message["Conversation message"] --> Mode["classify environmental vs general"]
    Mode -->|environmental| Planner["rule-based query planner"]
    Planner --> Evidence["EvidenceBuilder"]
    Evidence --> Aggregate["means, spread, AQI nowcast"]
    Aggregate --> Context["formatted evidence context"]
    Context --> LLM["LLM provider"]
    LLM --> Reply["persist assistant reply"]
    Mode -->|general| LLM
```

`ConversationService` resolves an owned conversation, builds a prompt, calls
the configured LLM provider, and stores the reply. Environmental questions
build evidence from canonical observations and fail closed to an insufficient
evidence prompt when evidence retrieval raises
(`backend/app/services/conversation_service.py`). `EvidenceBuilder` currently
uses location names as heuristic filters and retrieves across the global
observation table; it has no owner/organization input
(`backend/app/services/intelligence/evidence.py:196-247`).

## Persistence and migration path

SQLAlchemy models are registered in `backend/app/models/`; Alembic migrations
are in `backend/alembic/versions/`. The inspected baseline migration graph has
one head, `b2c3d4e5f6a7`. PostgreSQL is used by the CI integration job and is
the target production dialect; SQLite backs the fast unit/API test job. Redis
is shared by Celery and rate limiting/cache.

## Operational visibility

- HTTP request counts and latency are exposed at `/metrics`
  (`backend/app/core/metrics.py`); task lifecycle metrics are not defined
  there.
- Request IDs and secret redaction are implemented in
  `backend/app/core/logging.py`.
- Celery task summaries are returned to the Redis result backend and described
  as inspectable in Flower, but there is no durable ingestion-run/audit model
  or structured per-provider metrics in the task path.
- Local Compose supplies PostgreSQL, Redis, API, worker, Beat, and Flower.
  The Docker API healthcheck currently targets `/api/v1/health/health`, while
  the route composes to `/api/v1/health`.
