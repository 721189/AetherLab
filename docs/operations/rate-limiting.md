# Rate-limiting contract

## Current implementation

The API uses one shared SlowAPI `Limiter` instance from
`backend/app/core/rate_limiter.py`. Its key function is SlowAPI's
`get_remote_address`; with the URL key style, a bucket is scoped to the
client IP and request path. It is not keyed by authenticated user, organization,
or provider. A route-specific limit replaces the default limit for that route.
Routes without a specific limit receive the default `1000/hour`.

| Route group | Limit |
|---|---:|
| Register and resend verification | 3/minute |
| Login and browser login | 5/minute |
| Refresh | 5/minute |
| Email verification and logout | 10/minute |
| Health | 60/minute |
| Satellite scene search and metadata | 30/minute |
| Satellite observation retrieval | 10/minute |
| Other routes | 1000/hour |
| `/metrics` | Exempt |

Successful limited responses and `429` responses expose
`X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`, and
`Retry-After`. A `429` response body is:

```json
{
  "detail": "Rate limit exceeded",
  "code": "rate_limit_exceeded",
  "retry_after": "59"
}
```

`retry_after` and `Retry-After` carry the same delta-seconds value.

## Storage and failure behavior

At application import/startup, the limiter probes `REDIS_URL` with bounded
connect and socket timeouts. If reachable, Redis is the shared storage for
multiple API replicas. In `staging` and `production`, an unsuccessful probe
prevents startup rather than silently multiplying quotas by replica count.
In `development` and `testing`, an unsuccessful probe selects process-local
memory storage and emits a warning.

The development/testing memory fallback is not distributed. If Redis becomes
unavailable after the application has started, SlowAPI is not configured for
runtime in-memory fallback, so limited requests fail instead of silently
switching to independent per-process counters. The Redis-backed behavior is
covered by a test marked `integration`; it requires a reachable Redis service
and is exercised by the PostgreSQL+Redis CI job.

## Provider and tenant quotas

Provider-level quotas are **not implemented**. Provider adapters and Celery
ingestion tasks do not call a quota service. `backend/app/schemas/rate_limit.py`
contains no quota schemas; prior tests importing `ProviderQuota`,
`PerUserRateLimiter`, and related helpers described APIs that did not exist.
Satellite endpoint limits restrict incoming requests by IP, but they are not
provider-account quotas and do not aggregate traffic across users. Scheduled
provider ingestion does not pass through those HTTP endpoint limits.

Organization-level quotas are not a prerequisite for implementing correct
endpoint abuse limits or for introducing an organization model. They are
needed before promising organization-specific usage budgets, fairness, billing,
or provider-cost allocation. They must not be used as a substitute for
authorization or tenant isolation.

## Decisions required before adding quotas

- Whether provider budgets are global credentials/account limits, user-level
  limits, organization-level allocations, or some combination.
- How scheduled jobs consume a tenant's budget and whether platform-wide
  locations use a separate system budget.
- Whether usage counts requests, provider operations, records, tokens, or cost,
  and how failed/retried calls are counted.
- How budget exhaustion is surfaced to users and operators, including reset
  periods, alert thresholds, and overrides.
- How client IP is resolved behind each trusted reverse proxy. Until proxy
  trust is configured and verified for the deployed platform, IP limits may
  group clients at a proxy or use an untrusted forwarded-address setup.

Do not add user/organization quota storage or a new billing model until these
decisions and the organization ownership model are approved.
