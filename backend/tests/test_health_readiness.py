from app.dependencies.database import get_db
from app.main import app


def test_health_live_does_not_depend_on_database(client):
    response = client.get("/api/v1/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_health_ready_reports_connected_database(client):
    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


def test_legacy_health_route_remains_a_readiness_alias(client):
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


def test_health_ready_returns_503_when_database_is_unavailable(client):
    class UnavailableDatabase:
        def execute(self, statement):
            raise RuntimeError("database unavailable")

    def unavailable_db():
        yield UnavailableDatabase()

    app.dependency_overrides[get_db] = unavailable_db
    try:
        response = client.get("/api/v1/health/ready")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unavailable"}
