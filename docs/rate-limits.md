# Rate-limit test and compatibility audit

## Test-removal audit

The repair branch replaced 639 lines in `backend/tests/test_rate_limits.py`.
The removed content was a mixture of duplicate definitions and unsupported
contracts:

- **Malformed/duplicate:** the retained module had repeated class and method
  definitions, including `TestPerUserRateLimiter.test_exceeds_max` and
  `test_allowance_reset_on_period` repeated more than once. Those definitions
  could shadow earlier code and make collection results ambiguous.
- **Unsupported fake API:** `PerUserRateLimiter`, `RateLimitExceededError`,
  `check_provider_quota`, `get_limiter_key`, `get_rate_limit_headers`,
  `ProviderQuota`, and `ProviderQuotaStatus` were imported as though production
  implementations existed. No such implementations exist in `backend/app`;
  restoring them as test-only fakes would create misleading coverage.
- **Obsolete application contract:** historical tests imported `create_app`,
  `/auth/login` at a stale route, and an old health URL. The application
  exports `app`, mounts routes under `/api/v1`, and uses `/health/live` only
  as a health route family.

Valid behavior assertions were preserved or replaced by:

- IP-based keying with `slowapi.util.get_remote_address`.
- Shared limiter default and header configuration.
- A real login 200/429 cycle and per-IP isolation.
- `X-RateLimit-Limit`, `Remaining`, `Reset`, `Retry-After`, and JSON
  `retry_after` behavior.
- Redis startup fallback/fail-closed behavior.
- Provider and tenant quotas remain a product decision, not fake test behavior.

The repair branch replaced 132 lines in `backend/tests/test_storage.py`.
The removed lines were the duplicated first copy of key, local-store, and
service tests. The retained copy preserves key construction, put/get/delete,
existence, listing/prefixes, checksums, presigned URLs, disabled behavior,
immutability, satellite helpers, and full round-trip behavior. New tests add
mixed logical namespaces and filesystem-key rejection.

## Supported compatibility constraint

The repository pins FastAPI 0.141.1, SlowAPI 0.1.10, and Starlette 1.4.1.
For synchronous endpoint decorators under that pinned set, a decorated
function must accept an explicit `response: fastapi.Response` parameter.
SlowAPI's wrapper can then pass a real Starlette `Response` for header
injection. The application does not monkeypatch `Limiter._inject_headers`.

The 429 exception handler reconstructs limit/remaining/reset/retry headers
from the active SlowAPI limit state and uses `RateLimitExceeded.headers` for
additional exception-provided fields. A focused endpoint test verifies the
success and 429 header contract.
