"""Health probe reports database readiness."""

def test_health_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok"}


def test_health_degraded_when_database_unavailable(client, monkeypatch):
    monkeypatch.setattr("app.main._db_ok", lambda: False)
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "db": "error"}
