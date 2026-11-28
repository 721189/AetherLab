def test_liveness_does_not_depend_on_database_or_redis(client, monkeypatch):
    import app.api.v1.endpoints.health as health

    def fail_if_checked(db):
        raise AssertionError("liveness must not check dependencies")

    monkeypatch.setattr(health, "_check_dependencies", fail_if_checked)

    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_reports_unavailable_required_dependencies(client, monkeypatch):
    import app.api.v1.endpoints.health as health

    monkeypatch.setattr(
        health,
        "_check_dependencies",
        lambda db: {"database": "connected", "redis": "unavailable"},
    )

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "dependencies": {"database": "connected", "redis": "unavailable"},
    }


def test_readiness_succeeds_when_required_dependencies_are_available(
    client, monkeypatch
):
    import app.api.v1.endpoints.health as health

    monkeypatch.setattr(
        health,
        "_check_dependencies",
        lambda db: {"database": "connected", "redis": "connected"},
    )

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "dependencies": {"database": "connected", "redis": "connected"},
    }



def test_http_middleware_stack_returns_callable_response_and_request_id(client):
    response = client.get("/health/live", headers={"x-request-id": "middleware-smoke-123"})

    assert response.status_code == 200, response.text
    assert response.json() == {"status": "ok"}
    assert response.headers["x-request-id"] == "middleware-smoke-123"
