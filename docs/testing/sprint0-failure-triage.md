# Sprint 0 backend failure triage

The previously reported backend run had 24 failures. All 24 were reproduced
locally and classified below. None was caused by the Sprint 0 ingestion
changes. The 24 failures comprised seven stale API/test contracts, two
incorrect storage test expectations, and 15 pre-existing storage defects.

| Failing test | Classification and reason | Owner | Resolution |
|---|---|---|---|
| `test_health_live_returns_ok_or_degraded` | Broken test contract: imports a nonexistent app factory and treats dependency failure as a liveness failure. | Backend API/testing maintainers | Use the registered app and assert liveness is 200 independent of dependencies. |
| `test_health_ready_dependencies` | Broken test contract: imports a nonexistent app factory and expects a legacy response shape. | Backend API/testing maintainers | Use the registered app and assert the current readiness/dependency response contract. |
| `test_current_conditions_route_exists` | Broken test contract: calls a removed route and nonexistent app factory. | Backend API/testing maintainers | Verify the existing `/api/v1/environmental/` route using its required-query validation response. |
| `test_conversation_create_roundtrip` | Broken test contract: calls a removed top-level route and nonexistent app factory. | Backend API/testing maintainers | Call the project-scoped conversation route and assert its unauthenticated contract. |
| `test_scene_discovery_endpoint_structure` | Broken test contract: calls a removed POST discovery route and nonexistent app factory. | Backend API/testing maintainers | Call the current GET `/api/v1/satellite/scenes` route. |
| `test_api_client_ts_exists` | Broken test contract: looks under the removed `frontend/src` layout. | Frontend/API maintainers | Resolve the existing `frontend/lib/api/client.ts` path from the test file. |
| `test_app_starts_for_load_testing` | Broken test contract: imports a nonexistent app factory. | Backend API/testing maintainers | Exercise the registered app and assert dependency-independent liveness. |
| `test_sanitised_source` | Incorrect test expectation: source whitespace is stripped, not converted into an underscore. | Backend storage maintainers | Correct the expected canonical key. |
| `test_list` | Existing storage defect: local listings returned filesystem paths rather than public object keys. | Backend storage maintainers | Return canonical `satellite_products/...` keys. |
| `test_list_with_prefix` | Existing storage defect: local prefix handling treated a public key prefix as a filesystem directory. | Backend storage maintainers | Filter canonical keys using the supplied prefix. |
| `test_checksum` | Incorrect test expectation: expected digest did not match the three input bytes. | Backend storage maintainers | Compare with SHA-256 computed from the actual test payload. |
| `test_disabled_raises_on_put` | Existing storage defect: backend construction and object retrieval both used `get`, masking the disabled-backend error. | Backend storage maintainers | Rename backend construction to `get_backend`; preserve `get(key)` for retrieval. |
| `test_disabled_raises_on_get` | Existing storage defect: same `get` method collision. | Backend storage maintainers | Resolve through the dedicated backend factory and retain the public retrieval method. |
| `test_disabled_raises_on_exists` | Existing storage defect: same `get` method collision in backend resolution. | Backend storage maintainers | Resolve through `get_backend` so the expected disabled-backend error is raised. |
| `test_disabled_raises_on_delete` | Existing storage defect: same `get` method collision in backend resolution. | Backend storage maintainers | Resolve through `get_backend` so the expected disabled-backend error is raised. |
| `test_disabled_raises_on_list` | Existing storage defect: same `get` method collision in backend resolution. | Backend storage maintainers | Resolve through `get_backend` so the expected disabled-backend error is raised. |
| `test_disabled_raises_on_checksum` | Existing storage defect: same `get` method collision in backend resolution. | Backend storage maintainers | Resolve through `get_backend` so the expected disabled-backend error is raised. |
| `test_disabled_presigned_returns_none_via_error` | Existing storage defect: same `get` method collision in backend resolution. | Backend storage maintainers | Resolve through `get_backend` so the expected disabled-backend error is raised. |
| `test_duplicate_content_returns_existing_key` | Existing storage defect: same `get` method collision prevented backend lookup. | Backend storage maintainers | Use the dedicated backend factory; idempotent upload behavior now runs. |
| `test_different_content_raises_on_existing_key` | Existing storage defect: same `get` method collision prevented backend lookup. | Backend storage maintainers | Use the dedicated backend factory; conflicting immutable content now raises `ObjectStoreError`. |
| `test_put_satellite_band` | Existing storage defect: same `get` method collision prevented backend lookup and retrieval. | Backend storage maintainers | Use the dedicated backend factory and the public `get(key)` retrieval method. |
| `test_put_satellite_product` | Existing storage defect: same `get` method collision prevented backend lookup and retrieval. | Backend storage maintainers | Use the dedicated backend factory and the public `get(key)` retrieval method. |
| `test_full_roundtrip` | Existing storage defects: method collision blocked retrieval; local prefix matching also failed for a partial scene key. | Backend storage maintainers | Separate backend construction from retrieval and match local listings against canonical key prefixes. |
| `test_get_satellite_band` | Existing storage defect: same `get` method collision prevented backend lookup and retrieval. | Backend storage maintainers | Use the dedicated backend factory and the public `get(key)` retrieval method. |

The repaired backend unit/API command now reports **402 passed, 2 skipped, and
12 deselected**. The skips and deselections remain governed by the existing
test suite markers; this report does not count them as passing test cases.
