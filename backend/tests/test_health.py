def test_health_returns_ok(client) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_protected_route_needs_login(client) -> None:
    r = client.get("/api/v1/documents")
    assert r.status_code == 401
    assert r.json()["code"] == "auth_failed"
