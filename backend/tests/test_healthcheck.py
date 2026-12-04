import re
from pathlib import Path


def test_docker_healthcheck_targets_a_registered_api_route(client):
    root = Path(__file__).resolve().parents[2]
    dockerfile = (root / "docker" / "Dockerfile").read_text()
    match = re.search(
        r"(?m)^\s*HEALTHCHECK[^\n]*\\\s*CMD curl -fsS "
        r"http://localhost:8000(?P<path>/[^\s]+)\s*\|\| exit 1\s*$",
        dockerfile,
    )

    assert match, "Dockerfile must define an HTTP liveness healthcheck"
    response = client.get(match.group("path"))

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
