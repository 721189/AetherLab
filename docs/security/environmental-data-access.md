# Environmental data access boundaries

Environmental reading APIs require an authenticated user. Reads are limited to
platform-global monitored locations and locations owned by the caller. A
reading ID is subject to the same scope as list and geographic queries; a
missing or out-of-scope ID returns 404.

The legacy `environmental_readings` table has no monitored-location foreign
key. Until that schema is migrated, a row is visible only when its exact
location name and coordinates match a global or caller-owned
`MonitoredLocation`. Rows with no matching location, or with a matching
location owned by another user, are excluded. This is a compatibility guard,
not a durable substitute for a foreign key; future ingestion changes should
persist the trusted location ID and migrate existing snapshots with an
explicit ownership policy.

AI evidence retrieval uses the canonical observation `location_id` foreign
key and includes only global or caller-owned locations. Observations without a
linked monitored location are intentionally excluded. The integration
baseline's collector currently cannot import and does not preserve location
identity, so restoring evidence coverage for new ingestion depends on
integrating and verifying the separate Sprint 0 location-identity work.

This enforces the current single-user ownership model only. The repository has
no organization or membership model, so this is not organization-level RBAC.
Global locations are readable by any authenticated user; deciding whether
global environmental data should be public without login remains a product
policy decision.
