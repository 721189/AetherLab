# 🌍 AetherLab

**Environmental Intelligence & Autonomous Agent Platform**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Latest-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Next.js](https://img.shields.io/badge/Next.js-15-white?logo=vercel&logoColor=white)](https://nextjs.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.x-D71F00?logo=sqlalchemy)](https://www.sqlalchemy.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.x-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![CI](https://github.com/721189/AetherLab/actions/workflows/ci.yml/badge.svg?branch=aetherlab-integration)](https://github.com/721189/AetherLab/actions/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/Tests-295%20passing-2ea44f)]()
[![License](https://img.shields.io/badge/License-View%20LICENSE-blue)](/LICENSE)

AetherLab is an **environmental intelligence platform** that combines **geospatial data, live weather, air quality, satellite/reanalysis environmental data, and evidence-grounded AI agents** into one secure, production-grade product. Users monitor the world around them, manage projects and agents, and query an AI assistant whose answers are anchored to retrieved observations with explicit provenance and uncertainty — all served by a **FastAPI** backend and a **Next.js** frontend.

> This project is engineered to enterprise standards: layered architecture, versioned APIs, token rotation, rate limiting, structured logging, Prometheus metrics, a 295-test suite, containerized frontend deployment, and GitHub Actions CI/CD.

---

## 🚀 Key Capabilities

| Domain | Capabilities |
|--------|--------------|
| **🔐 Identity** | Register → **verification email** (token never exposed via API) → login → **HttpOnly cookie sessions** + **rotating refresh tokens** with reuse detection. bcrypt hashing, strict password policy, per-user ownership & access control |
| **📁 Projects** | Create / list / update / soft-archive projects with strict data isolation between users |
| **🤖 Agents** | Configure autonomous AI agents per project (model, temperature, system prompt, JSON config, lifecycle status) |
| **💬 Conversations** | Persistent per-project chat history with an LLM-powered reply flow |
| **🌍 Environmental** | Provider-adapter ingestion via a **ProviderRegistry**: OpenWeather, OpenAQ v3, **NASA POWER meteorology (MERRA-2 reanalysis)** and **Copernicus CDSE / Sentinel-5P NO₂** — all normalised into a canonical `EnvironmentalObservation` model with full **provenance** persisted to an `environmental_observations` table (timestamps stored timezone-aware in **UTC**; **batch-atomic** commits — no partial batches; **idempotent** via a SHA-256 `observation_hash` UNIQUE key so retries never duplicate); **real EPA-breakpoint AQI with explicit methodology status**; Redis-cached provider calls; user-owned `monitored_locations`; Celery fan-out ingestion every 15 min. See `docs/science/provenance.md` for the full provenance model. |
| **🛡️ Abuse protection** | **Redis-backed distributed rate limiting** (shared across replicas) + provider response cache so repeat requests never re-hit paid APIs |
| **🧠 Environmental Intelligence** | Evidence layer between stored observations and the LLM: deterministic query planner → retrieval → aggregation → `EvidenceSet` (observations, derived metrics, source references, uncertainty) → grounded answer with citations |
| **🧩 AI Providers** | Pluggable `LLMProvider` abstraction behind a factory. **Free Nemotron model via OpenRouter by default**; the assistant is evidence-grounded via the intelligence layer above |
| **📈 Observability** | **Prometheus metrics** (`/metrics` scrape endpoint) with per-request counts & latency histograms, Sentry error/performance monitoring, JSON structured logging with request-ID correlation |
| **🛡️ Hardening** | Rate limiting (slowapi), health-check liveness probes, CORS policy, JWT secret validation, sensitive-data log redaction |
| **🖥️ Frontend** | Next.js 15 app for auth, dashboard, projects, agents, chat & environmental maps/gauges, with server-side auth middleware & error boundaries |
| **⚙️ Ops** | Docker-ready (**Compose: db, redis, api, worker, beat, flower**), environment-aware config (dev/test/prod), Alembic migrations, GitHub Actions CI |

---

## 🏗️ Architecture

The system uses a **defense-in-depth, layered backend** with a separate frontend, joined by a versioned, JWT-secured REST API.

```
                        ┌────────────────────────────┐
   Browser  ───────────►│   Next.js Frontend         │
   (Next.js App)        │   • Auth middleware        │
                        │   • React Query + Zustand  │
                        └────────────┬───────────────┘
                                     │ HTTPS / REST (JWT Bearer)
                                     ▼
              ┌──────────────────────────────────────┐
              │            FastAPI Backend           │
              │   /api/v1  (versioned, rate-limited) │
              │   api → services → repositories → models
              └───────┬──────────────────┬───────────┘
                      │                  │
               PostgreSQL          External providers
               (SQLAlchemy + Alembic)  (OpenWeather, OpenAQ, OpenRouter/OpenAI)
```

**Key principles**

| Principle | Implementation |
|-----------|----------------|
| Layering | `api → services → repositories → models`; schemas separate network contracts from ORM models |
| Versioning | All routes under `/api/v1` — non-breaking evolution |
| Tenancy | Every resource is scoped to the authenticated **owner**; cross-user access returns `404` |
| Security | JWT access + rotating refresh tokens, bcrypt, verified-email gate, rate limits |
| Testability | In-memory SQLite + mocked LLM for fast, deterministic, external-service-free tests |

---
## 🧰 Technology Stack

### Backend

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Web framework | [FastAPI](https://fastapi.tiangolo.com/) | Async-native, OpenAPI-generated REST API |
| Validation | [Pydantic v2](https://docs.pydantic.dev/) + `pydantic-settings` | Request/response contracts & env config |
| ORM | [SQLAlchemy 2.x](https://www.sqlalchemy.org/) | Typed, declarative model layer |
| Migrations | [Alembic](https://alembic.sqlalchemy.org/) | Versioned schema evolution |
| Database | [PostgreSQL 17](https://www.postgresql.org/) | Primary store |
| Object storage | S3-compatible (configurable) | Satellite rasters / GeoTIFF / NetCDF (see `docs/storage.md`) |
| Auth | [python-jose](https://python-jose.readthedocs.io/) + [passlib/bcrypt](https://passlib.readthedocs.io/) | JWT + password hashing |
| Rate limiting | [slowapi](https://github.com/laurentS/slowapi) | Per-endpoint, per-client-IP limits; Redis-backed in staging/production |
| Task queue | [Celery](https://docs.celeryq.dev/) | Optional scheduled environmental ingestion |
| AI SDK | [OpenAI SDK](https://github.com/openai/openai-python) | Behind a provider abstraction |
| Server | [uvicorn](https://www.uvicorn.org/) | ASGI server |
| Testing | [pytest](https://docs.pytest.org/) + FastAPI `TestClient` | 261-test suite |

### Frontend

| Layer | Technology | Purpose |
|-------|-----------|---------|
| Framework | [Next.js 15](https://nextjs.org/) (App Router) | Full-stack React app + SSR |
| Language | [TypeScript 5](https://www.typescriptlang.org/) | Statically-typed frontend |
| UI toolkit | [Tailwind CSS](https://tailwindcss.com/) + Radix primitives | Responsive, accessible UI |
| State | [Zustand](https://zustand-docs.vercel.app/) | Persistent client auth store |
| Data | [TanStack React Query](https://tanstack.com/query) | Server-state caching |
| Charts/Map | [Recharts](https://recharts.org/) + [React Map GL](https://visgl.github.io/react-map-gl/) | Trends, gauges & geospatial views |

---

## 📁 Repository Structure

```
AetherLab/
├── .github/
│   └── workflows/ci.yml        # GitHub Actions CI (backend + frontend)
├── backend/
│   ├── alembic/                 # Schema migrations
│   │   └── versions/           # 7 revisions (users → … → refresh tokens)
│   ├── app/
│   │   ├── api/                 # Route handlers (v1)
│   │   ├── core/                # config, security, logging, rate limiter
│   │   ├── db/                  # SQLAlchemy engine/session/Base
│   │   ├── dependencies/        # get_db, get_current_user
│   │   ├── exceptions/          # typed app errors + handlers
│   │   ├── models/              # SQLAlchemy models
│   │   ├── repositories/        # data access layer
│   │   ├── schemas/             # Pydantic contracts
│   │   ├── services/            # business logic (use-cases)
│   │   ├── tasks/               # optional Celery ingestion
│   │   └── ai/                  # LLM provider abstraction + factory
│   └── tests/                   # pytest suite (conftest auto-verifies users)
├── frontend/
│   ├── app/                     # Next.js routes (public + authenticated groups)
│   ├── components/              # UI + feature components
│   ├── hooks/                   # React Query hooks
│   ├── lib/                     # API client, auth store, providers
│   ├── types/                   # TypeScript mirrors of Pydantic schemas
│   ├── Dockerfile               # Multi-stage, npm-based container
│   └── middleware.ts            # Edge auth-route protection
├── .env.example                 # Env template (safe to commit)
├── requirements.txt             # Python dependencies
└── README.md
---

## ⚡ Getting Started

### 1. Prerequisites

| Tool | Version / Notes |
|------|-----------------|
| Python | 3.11+ (3.12 recommended for CI) |
| PostgreSQL | 17 (or SQLite for local experimentation) |
| Node.js | 20 (matches CI and the frontend Docker image) |
| Docker | Required for the containerized frontend |

### 2. Clone the repository

```bash
git clone https://github.com/721189/AetherLab.git
cd AetherLab
```

### 3. Configure the backend

```bash
cd backend
python -m venv .venv
# Windows:  .venv\Scripts\activate        macOS/Linux:  source .venv/bin/activate
pip install -r ../requirements.txt
```

Create your environment file from the template (never commit real secrets):

```bash
cp ../.env.example .env      # then edit values
```

At minimum set `DATABASE_URL` and a strong `SECRET_KEY` (≥ 32 chars).

### 4. Initialize the database schema

```bash
alembic upgrade head          # applies all migrations
```

To experiment without PostgreSQL, point `DATABASE_URL` at SQLite:
`sqlite:///./aetherlab.db`.

### 5. Run the backend

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive docs: <http://localhost:8000/docs>  ·  ReDoc: <http://localhost:8000/redoc>

### 6. Run the frontend

```bash
cd ../frontend
cp .env.local.example .env.local   # set NEXT_PUBLIC_API_URL
npm install
npm run dev                        # http://localhost:3000
```

---

## ⚙️ Configuration

### Backend environment variables

| Variable | Description | Default |
|----------|-------------|---------|
| `APP_NAME` | Application name shown in docs | `AetherLab API` |
| `APP_ENV` | `development`, `testing`, or `production` | `development` |
| `DEBUG` | Enable debug-level logging | `False` |
| `DATABASE_URL` | SQLAlchemy connection string (**required**) | — |
| `SECRET_KEY` | JWT signing key, ≥ 32 chars (**required**, never default) | — |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access-token lifetime | `30` |
| `REFRESH_TOKEN_EXPIRE_MINUTES` | Refresh-token lifetime | `10080` (7 days) |
| `REDIS_URL` | Redis connection string | `redis://localhost:6379/0` |
| `OPENROUTER_API_KEY` | **Preferred** free LLM key (Nemotron via OpenRouter) | — |
| `OPENROUTER_SITE_URL` | App URL sent to OpenRouter | `https://aetherlab.app` |
| `LLM_MODEL` | Default agent model | `nvidia/nemotron-4-340b-base` |
| `OPENAI_API_KEY` | *Paid fallback* LLM provider (omit when using OpenRouter) | — |
| `OPENWEATHER_API_KEY` | Weather ingestion | — |
| `OPENAQ_API_KEY` | Air-quality ingestion | — |
| `CORS_ORIGINS` | Allowed browser origins | `[]` |

> 💡 **Keep AI free:** set `OPENROUTER_API_KEY` and leave `OPENAI_API_KEY` empty. The factory **prefers OpenRouter** whenever its key is present, so agent replies use free Nemotron models and never bill you.

### Frontend environment variables

| Variable | Description |
|----------|-------------|
| `NEXT_PUBLIC_API_URL` | Base URL of the backend API, e.g. `http://localhost:8000` |

> **Security:** never commit real `.env*` values. The repo ignores `.env*` and only tracks the `.env.example` template.
---

## 🔐 Authentication & Security

AetherLab uses a **short-lived access token + rotating refresh token** model with mandatory **email verification** before first login.

### Identity lifecycle

```mermaid
sequenceDiagram
    participant C as Client
    participant A as Auth API
    participant E as EmailProvider
    participant D as Database
    C->>A: POST /auth/register
    A->>D: create user (is_verified=false)
    A->>D: store SHA-256(token) + sent-at
    A->>E: send verification link (raw token ONLY here)
    A-->>C: 201 { user, message }  ← no token in response
    C->>A: GET /auth/verify/{token}
    A->>D: hash lookup + expiry check → is_verified=true
    A-->>C: 200
    C->>A: POST /auth/login
    A-->>C: JSON body + Set-Cookie: HttpOnly access_token & refresh_token
    C->>A: POST /auth/refresh
    A->>D: revoke old, issue new (same family)
    A-->>C: rotated pair (+ rotated cookies)
```

### Token delivery — HttpOnly cookies

Browser sessions never expose the secret to JavaScript:

| Cookie | Attributes |
|--------|------------|
| `access_token` | `HttpOnly`, `Secure` (prod), `SameSite=Lax`, `Path=/` |
| `refresh_token` | `HttpOnly`, `Secure` (prod), `SameSite=Lax`, `Path=/api/v1/auth` (auth endpoints only) |

The Next.js middleware validates `/dashboard/*` by forwarding cookies to the backend's `GET /auth/me` — presence of a cookie alone is never treated as authentication. Non-browser API consumers can still use `Authorization: Bearer <access_token>`.

### Security controls

| Control | Details |
|---------|---------|
| **Password hashing** | bcrypt via passlib; constant-time verification |
| **Password policy** | ≥ 12 chars, upper + lower + digit + special |
| **Email normalization** | Trim + lowercase before storage/lookup |
| **Email verification** | Account cannot log in until verified (`login` returns `401 Email not verified`). Raw token exists only inside the emailed link; only its SHA-256 hash is stored |
| **Email provider** | Pluggable `EmailProvider` interface — console/dev outbox by default, Resend when `RESEND_API_KEY` is set |
| **Access token** | Signed JWT (`HS256`), 30-min default lifetime |
| **Refresh token** | Signed JWT with `type=refresh`, `family`, `jti` claims; **stored SHA-256 hashed**, never plaintext |
| **Rotation + reuse detection** | Using a refresh token revokes it and issues a new one in the same family. **Replaying an already-rotated token revokes the entire family** (theft signal) |
| **Rate limiting** | SlowAPI endpoint limits keyed by client IP; Redis is required in staging/production, with memory fallback only for development/testing |
| **Tenancy** | Every project/agent/conversation is owner-scoped; cross-user access → `404` |
| **Request IDs** | Every response carries `X-Request-ID` for tracing |
| **Log redaction** | Secrets (`access_token`, `refresh_token`, `authorization`, keys) scrubbed from logs |

> **Refresh-token model:** tokens are only ever stored **hashed**; the raw value is returned once at issuance. This mirrors the email-verification hardening and limits exposure if the database is compromised.

### Endpoint map (authentication)

| Method | Path | Auth | Purpose |
|--------|------|------|---------|
| `POST` | `/api/v1/auth/register` | ❌ | Create account → verification email sent (no token in response) |
| `GET` | `/api/v1/auth/verify/{token}` | ❌ | Confirm email from the emailed link, unlock login |
| `POST` | `/api/v1/auth/resend-verification` | ❌ | Re-send the verification email |
| `POST` | `/api/v1/auth/login` | ❌ | Issue token pair + set HttpOnly cookies (API clients) |
| `POST` | `/api/v1/auth/login/browser` | ❌ | Browser login: HttpOnly cookies ONLY — no tokens in the response |
| `POST` | `/api/v1/auth/refresh` | ✅ | Rotate the refresh token (body or cookie) |
| `POST` | `/api/v1/auth/logout` | ❌ | Clear auth cookies + revoke session server-side |
| `GET` | `/api/v1/auth/me` | ✅ | Current user profile |

---
## 📡 API Reference

All routes are versioned under `/api/v1`. `docs/` serves an interactive OpenAPI/Swagger UI; `redoc/` serves ReDoc. Authenticated routes accept a `Authorization: Bearer <access_token>` header.

### Health

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/health` | ❌ | Liveness probe: `{"status":"ok","database":"connected"\|"unavailable"}` |

### Projects

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/api/v1/projects/` | ✅ | Create a project |
| `GET` | `/api/v1/projects/` | ✅ | List own projects (`?skip=&limit=`) |
| `GET` | `/api/v1/projects/{id}` | ✅ | Get a project (owner only) |
| `PATCH` | `/api/v1/projects/{id}` | ✅ | Update a project (owner only) |
| `DELETE` | `/api/v1/projects/{id}` | ✅ | Soft-delete (archive) a project |

### Agents

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/api/v1/projects/{pid}/agents/` | ✅ | Create an agent in a project |
| `GET` | `/api/v1/projects/{pid}/agents/` | ✅ | List agents (`?skip=&limit=`) |
| `GET` | `/api/v1/projects/{pid}/agents/{id}` | ✅ | Get an agent |
| `PATCH` | `/api/v1/projects/{pid}/agents/{id}` | ✅ | Update an agent |
| `DELETE` | `/api/v1/projects/{pid}/agents/{id}` | ✅ | Archive an agent |

### Conversations & Messages

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `POST` | `/api/v1/projects/{pid}/conversations/` | ✅ | Start a conversation |
| `GET` | `/api/v1/projects/{pid}/conversations/` | ✅ | List conversations |
| `GET` | `/api/v1/projects/{pid}/conversations/{cid}` | ✅ | Get a conversation |
| `PATCH` | `/api/v1/projects/{pid}/conversations/{cid}` | ✅ | Update a conversation |
| `DELETE` | `/api/v1/projects/{pid}/conversations/{cid}` | ✅ | Delete a conversation |
| `POST` | `/api/v1/projects/{pid}/conversations/{cid}/messages` | ✅ | Send a message → LLM reply |

### Environmental Intelligence

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/environmental/latest?location_name=` | ❌ | Most recent readings for a location |
| `GET` | `/api/v1/environmental/historical?location_name=&hours=` | ❌ | Readings within `N` hours |
| `GET` | `/api/v1/environmental/readings/{id}` | ❌ | Full reading by ID |
| `GET` | `/api/v1/environmental/?lat=&lon=&radius_km=` | ❌ | Simplified geofence query |

### Satellite

Provider-independent surface over the `SatelliteProvider` abstraction (nasa, copernicus, ...):

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/satellite/scenes?lat=&lon=&source=` | ✅ | Catalogue search with provenance |
| `GET` | `/api/v1/satellite/scenes/{scene_id}?source=` | ✅ | Full scene metadata |
| `POST` | `/api/v1/satellite/observations` | ✅ | Retrieve + persist observations via the canonical path |

---

## 🚦 Rate Limiting

Limits are enforced with **SlowAPI**, keyed by client IP and request path:

| Endpoint | Limit |
|----------|-------|
| Register / resend verification | 3/minute |
| Login / browser login | 5/minute |
| Email verification / logout | 10/minute |
| Refresh | 5/minute |
| Health | 60/minute |
| Satellite scene search / metadata | 30/minute |
| Satellite observation retrieval | 10/minute |
| Default (all others) | 1000/hour |

Responses include `X-RateLimit-Limit`, `X-RateLimit-Remaining`,
`X-RateLimit-Reset`, and `Retry-After` headers. A `429` response includes the
structured body `{ "detail": "Rate limit exceeded", "code": "rate_limit_exceeded", "retry_after": "<seconds>" }`.

Redis is the shared rate-limit store when reachable. Staging and production
refuse to start if Redis is unavailable; development and tests fall back to
process-local memory, which does not share limits between replicas. If Redis
becomes unavailable after startup, requests fail rather than silently
switching to process-local quotas.

These are request-abuse limits, not provider quotas. They are not keyed by
user, organization, or provider, and they do not meter provider calls made by
scheduled ingestion tasks. See
[`docs/operations/rate-limiting.md`](docs/operations/rate-limiting.md) for
current coverage and unresolved quota decisions.

> Most tests run with the limiter **disabled** (conftest autouse fixture) to
> avoid shared per-IP caps; focused rate-limit contract tests explicitly
> re-enable it.
>
### Evidence-grounded AI

The assistant is not a generic chatbot with data access. Questions are routed
through an evidence pipeline:

```
question -> plan_query() -> retrieve stored observations
        -> aggregate/derive (means +/- spread, AQI nowcast w/ methodology status)
        -> EvidenceSet (observations + metrics + source references + uncertainty)
        -> grounded system prompt -> answer with citations
```

The planner is deterministic and auditable; the LLM only sees structured
evidence from AetherLab's own database and is instructed to cite sources and
admit gaps. Data completeness and overall confidence are reported alongside
every answer.

### Scientific-integrity guarantees

Institutional/research consumers can rely on these invariants (all enforced by tests):

- **AQI methodology is explicit and never faked.** Every AQI carries
  standard=EPA, the pollutant, its averaging period, source-observation
  count and a methodology_status: standard,
  
on_standard_averaging (e.g. computed from instantaneous sensor readings
  — labelled indicative only), or out_of_standard_range.
- **No extrapolation.** Concentrations beyond the published EPA breakpoint
  tables return *no* value rather than an invented one.
- **EPA truncation rules are encoded** (preprocess_concentration) before
  breakpoint lookup, never rounded up.
- **Averaging windows are validated** per pollutant (PM2.5/PM10 24-h, O3/CO
  8-h, NO2/SO2 1-h); contradictory windows are rejected outright.
- **Provider terminology is accurate.** NASA POWER is labelled atmospheric
  reanalysis (MERRA-2), not satellite imagery; Sentinel-5P provenance names
  dataset, product, processing level and footprint resolution.
- **Satellite value extraction never fabricates data.** Copernicus retrieval
  without CDSE processing credentials raises a precise error instead of
  returning invented numbers.

> **Test tiers** (markers in `pytest.ini`):
>
> | Tier | Marker | Runs | Purpose |
> |------|--------|------|---------|
> | Unit / API | *(default)* | every push | Hermetic SQLite + mocked providers |
> | Integration | `-m integration` | needs `TEST_DATABASE_URL` | Real PostgreSQL: migrations, constraints, cascades, token rotation |
> | Provider smoke | `-m smoke` | opt-in `RUN_PROVIDER_SMOKE=1` | Live OpenWeather/OpenAQ/NASA/CDSE/Sentinel-2/LLM contract checks (consumes quota) |
>
> A **nightly provider-smoke workflow** (`.github/workflows/provider-smoke.yml`)
> runs the smoke tier against the real providers every night so that
> provider-side schema drift is caught even when no code changed.


---

## 🧪 Quick API Walkthrough (curl)

```bash
BASE=http://localhost:8000/api/v1

# 1. Register → a verification link is emailed to the address
#    (in dev the console provider prints it; in prod set RESEND_API_KEY)
curl -X POST $BASE/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"you@example.com","password":"StrongPass123!"}'

# 2. Verify email using the token from the emailed link
curl "$BASE/auth/verify/<token_from_email>"

# 3. Login → access + refresh tokens AND HttpOnly cookies
curl -c cookies.txt -X POST $BASE/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"you@example.com","password":"StrongPass123!"}'
# → {"access_token":"...","refresh_token":"...","token_type":"bearer"}

TOKEN="<access_token>"

# 4. Rotate the refresh token (revokes old, issues new pair)
curl -X POST $BASE/auth/refresh \
  -H "Content-Type: application/json" \
  -d '{"refresh_token":"<refresh_token>"}'

# 5. Create a project
curl -X POST $BASE/projects/ \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"My Garden","description":"Backyard climate monitoring"}'

# 6. Query environmental intelligence
curl "$BASE/environmental/latest?location_name=Delhi"
curl "$BASE/environmental/historical?location_name=Delhi&hours=24"
```

---
---

## 🗄️ Database Schema & Migrations

Migrations are managed with **Alembic**. Run from `backend/`:

```bash
alembic upgrade head          # apply all pending
alembic downgrade -1          # roll back one revision
alembic history               # inspect history
alembic revision --autogenerate -m "describe change"   # after model edits
```

### Schema lineage (head → newest direction)

| Revision | Change |
|----------|--------|
| `a86209563be9` | Create `users` |
| `b3f7a9c1d2e4` | Create `projects` |
| `c4d8e0f2a6b1` | Create `agents` |
| `e5f9a1c3d7b2` | Create `conversations` + `messages` |
| `f7a3b2c5d9e1` | Create `environmental_readings` |
| `b3c4d5e6f708` | Add email-verification columns to `users` |
| `a1e2f3b4c5d6` | Create `refresh_tokens` (**head**) |

### Relationship overview

```
users ──► refresh_tokens         (own refresh families)
  │
  └─► projects ──► agents
         │
         └─► conversations ──► messages
environmental_readings   (independent weather + air-quality snapshots)
```

`refresh_tokens` stores only **SHA-256 hashes** and links each token to a `family_id` lineage; `replaced_by_id` records rotation chaining.

---

## 🧪 Testing

A **261-test suite** (`pytest`) covers the full vertical slice — register → verify → login → project → agent → conversation → AI reply — plus exhaustive negative cases (wrong password, unverified accounts, cross-user access, invalid/duplicate payloads, expired & replayed tokens).

```bash
cd backend
python -m pytest                  # full suite (129 passed)
python -m pytest tests/test_auth.py -v
python -m pytest tests/test_projects.py tests/test_agents.py -v
```

Tests use an **in-memory SQLite** database and a **mocked LLM provider** — fast, deterministic, and require **no external services**. The `conftest.py` fixture overrides `get_db`, disables slowapi, and provides `register_and_verify()` to auto-verify test users (the exact flow the API uses).

---

## ⚙️ CI/CD (GitHub Actions)

Every push to `main`, `development`, `release/*`, and every pull request triggers **three independent jobs** (`.github/workflows/ci.yml`):

| Job | Runner | Steps |
|-----|--------|-------|
| **Backend · pytest** | ubuntu + Python 3.12 | `pip install -r requirements.txt` → `pytest` |
| **Frontend · typecheck + build** | ubuntu + Node 20 | `npm ci` → `tsc --noEmit` → `eslint .` → `npm run build` |

`requirements.txt` is canonicalized UTF-8.

---

## 📈 Observability

AetherLab ships three complementary observability layers: **Prometheus metrics**, **Sentry** error/performance monitoring, and **JSON structured logging** with request-ID correlation.

### Prometheus metrics

`app/core/metrics.py` instruments every HTTP request and exposes a scrape endpoint at **`GET /metrics`**:

| Metric | Type | Labels | Description |
|--------|------|--------|-------------|
| `http_requests_total` | counter | `method`, `endpoint`, `status` | Total HTTP requests served |
| `http_request_duration_seconds` | histogram | `method`, `endpoint` | Request latency distribution (bucketed) |

Design highlights:

- **Bounded cardinality** — labels use the *templated* route path (e.g. `/projects/{project_id}`) rather than raw URLs, so requesting 10 000 different project IDs produces one time series, not 10 000. Unrouted requests (404s) fall back to the raw path.
- **No self-counting feedback loop** — `/metrics` is deliberately excluded from instrumentation, so scraping never inflates its own counters.
- **Outermost middleware** — `register_metrics(app)` runs last in `main.py`, so Prometheus observes the full request lifecycle, including rate-limited `429` responses.
- **Streaming-safe** — implemented as native ASGI middleware rather than `BaseHTTPMiddleware`, so the SSE reply stream passes through untouched and latency is measured without an extra thread-pool hop.
- **Rate-limit exempt** — `/metrics` bypasses slowapi so frequent scrapes never trip a `429`.

Scrape it locally:

```bash
curl http://localhost:8000/metrics
```

Example output:

```text
# HELP http_requests_total Total HTTP requests, partitioned by method, endpoint and response status.
# TYPE http_requests_total counter
http_requests_total{endpoint="/",method="GET",status="200"} 1.0
http_requests_total{endpoint="/projects/{project_id}",method="GET",status="401"} 1.0
```

Minimal `prometheus.yml` scrape job:

```yaml
scrape_configs:
  - job_name: aetherlab-backend
    metrics_path: /metrics
    scrape_interval: 15s
    static_configs:
      - targets: ["localhost:8000"]
```

> ⚠️ **Production note:** `/metrics` is intentionally unauthenticated for simplicity. In hardened deployments bind it to an internal interface or protect it with a reverse proxy / network policy — it can leak endpoint topology and traffic volumes.

### Sentry

Activated only when `SENTRY_DSN` is configured (`init_sentry()` is otherwise a no-op), capturing exceptions, FastAPI/SQLAlchemy traces and log-level errors, with sensitive keys scrubbed and every event tagged with the request-scoped `request_id`.

### Structured logging

`app/core/logging.py` emits JSON logs with an `X-Request-ID` propagated through middleware and attached to Sentry events, so a single request's logs and errors are trivially correlated.

---

## ⏱️ Background Tasks (Celery + Redis)

Periodic environmental ingestion runs on **Celery** with **Redis** as both broker and result backend (`settings.REDIS_URL`). The Celery app lives in `app/tasks/celery_app.py`; tasks live in `app/tasks/environmental.py`.

### Tasks

| Task name | Purpose |
|-----------|---------|
| `app.tasks.environmental.collect_all_locations` | Collects weather + air quality for every monitored location. **Driven by Beat every 15 min** |
| `app.tasks.environmental.collect_location` | Collects readings for a single location |
| `app.tasks.environmental.ping` | Worker liveness probe |

Tasks return JSON-serialisable summary dicts, so Flower shows exactly which locations succeeded and why any failed. Provider/network errors are caught per-source, so one failing API never loses the other source's readings.

Reliability settings: `task_acks_late=True` + `worker_prefetch_multiplier=1`, so a worker crash re-queues in-flight work instead of dropping it.

### Running locally (Docker Compose)

```bash
docker compose -f docker/docker-compose.yml up --build
```

This starts six services:

| Service | Image / build | Port | Notes |
|---------|---------------|------|-------|
| `db` | `postgres:17-alpine` | 5432 | Persistent volume `pgdata`, healthchecked with `pg_isready` |
| `redis` | `redis:7-alpine` | 6379 | AOF persistence, volume `redisdata`, healthchecked with `redis-cli ping` |
| `api` | built from `docker/Dockerfile` | 8000 | uvicorn + liveness healthcheck |
| `worker` | same image | — | `celery -A app.tasks.celery_app worker --loglevel=info --concurrency=2` |
| `beat` | same image | — | `celery -A app.tasks.celery_app beat --loglevel=info` |
| `flower` | same image | 5555 | Celery monitor UI at http://localhost:5555 |

Verify the workers are up and processing:

```bash
# Worker responds to a ping
docker compose -f docker/docker-compose.yml exec worker \
  celery -A app.tasks.celery_app inspect ping

# Trigger the collection task immediately (don't wait for Beat)
docker compose -f docker/docker-compose.yml exec worker \
  celery -A app.tasks.celery_app call app.tasks.environmental.collect_all_locations

# Watch the queue drain, then inspect results in Flower
open http://localhost:5555
```

### Running without Docker

With a local Redis listening on `:6379`:

```bash
cd backend
celery -A app.tasks.celery_app worker --loglevel=info   # terminal 1
celery -A app.tasks.celery_app beat   --loglevel=info   # terminal 2
```

> ℹ️ The HTTP API never imports Celery, so the web tier stays light and keeps booting even if Redis is down.

---

## 🛳️ Containerization (Frontend)

The frontend ships a **multi-stage, npm-based Dockerfile** (`frontend/Dockerfile`):

1. **base / deps** — install production deps from the lockfile
2. **builder** — full install + `npm run build` with `NEXT_PUBLIC_*` overridable as build args
3. **runner** — minimal non-root image with compiled app + `public` + config

```bash
cd frontend
docker build -f Dockerfile -t aetherlab-frontend \
  --build-arg NEXT_PUBLIC_API_URL=http://host.docker.internal:8000 .
docker run -p 3000:3000 aetherlab-frontend
```

`.dockerignore` excludes `node_modules`, `.next`, `.env*`, and build noise so the container is clean and secret-free.

---
## 🚀 Deployment

AetherLab uses a **staged deployment** pipeline: `aetherlab-integration` → `release/*` → `main` (production). Every promotion requires CI green on the **exact commit SHA**, migrations rehearsed, and backup/restore tested.

| Document | Purpose |
|----------|---------|
| [`docs/deployment/staged-deployment.md`](docs/deployment/staged-deployment.md) | Full promotion chain, gates, and rollback procedure |
| [`docs/deployment/ci-verification.md`](docs/deployment/ci-verification.md) | How to run CI against an exact SHA for promotion gating |
| [`docs/operations/backup-restore.md`](docs/operations/backup-restore.md) | Backup/restore testing cadence and tooling |

**Key invariants:**
- `aetherlab-integration` is the active development branch — all PRs target it.
- `main` is production-only — receives merges from `release/*`, never direct pushes.
- Staging behaves like production for safety checks (no demo-city fallback, no memory rate-limiter fallback, Flower always behind basic-auth).
- See [`docs/architecture.md`](docs/architecture.md) for the full branch strategy.

---

## 🖥️ Frontend Application

The **Next.js 15** frontend (TypeScript, App Router, Tailwind + Radix UI) delivers the full product experience.

### Route groups

| Group | Public URL | Description |
|-------|-----------|-------------|
| `(auth)` | `/login`, `/register` | Email-based auth with verification-aware UX; authenticated users are redirected to `/dashboard` |
| `(dashboard)` | `/dashboard`, `/dashboard/projects`, `/dashboard/projects/[id]`, `/dashboard/agents`, `/dashboard/environmental` | Authenticated workspace |

### Resilience & UX

- **Auth middleware** (`middleware.ts`) — an **Edge** layer that protects `/dashboard/*` via the `auth-token` cookie and bounces authenticated users away from `/login` & `/register`. The cookie is kept in sync with the Zustand store (`setAuth`/`logout`) and guarded for SSR/static generation.
- **Error boundaries** (`components/ui/error-boundary.tsx`) — `ErrorBoundary` + `RetryOnError` clear the React Query cache and reload, so transient failures self-heal.
- **React Query + Zustand** — robust server-state caching and a persistent, auth-aware client store.
- **Rich dashboards** — AQI gauges, trend charts (Recharts), and geospatial views (React Map GL) for environmental data.

### Frontend structure

```
frontend/
├── app/            # (auth) & (dashboard) route groups
├── components/     # feature + ui primitives (dialogs, cards, charts, chat, maps)
├── hooks/          # useAuth, useProjects, useAgents, useConversations, useEnvironmental
├── lib/            # API client, auth/store, providers
└── types/          # TS mirrors of Pydantic schemas (Token, User, Project, Agent, …)
```

---

## 🛣️ Roadmap

- Stream responses end-to-end (provider layer already exposes `stream_response`)
- Agent ↔ conversation association and per-agent system prompts
- Tool use / function calling for agents
- Additional LLM providers (Anthropic, local OSS) via the factory
- Pagination metadata envelopes for list endpoints
- Backend containerization + Docker Compose for a one-command stack
- Refresh-token revocation endpoint & family audit UI

---

## 🤝 Contributing

1. Fork the repository and create a feature branch.
2. Follow the layered conventions: **schemas → models → repositories → services → api**.
3. Add tests alongside changes; the suite must stay green (`python -m pytest`).
4. Update this README when you change behavior or configuration.
5. Open a pull request — CI (backend pytest + frontend typecheck/build) must pass.

**Conventions:** versioned routes under `/api/v1`; typed Pydantic contracts; owner-scoped queries; secrets in env, never in code; migrations for every schema change.

---

## 📄 License

This project is licensed under the terms found in the [LICENSE](/LICENSE) file.

---

*AetherLab — monitor the environment. Automate the response.*
```