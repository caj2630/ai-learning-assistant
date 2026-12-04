import re

from tests.utils import create_exam, login, register


def test_register_login_logout(client):
    response = register(client)
    assert response.status_code == 201
    assert response.json()["email"] == "a@example.com"
    assert client.get("/api/auth/me").status_code == 200

    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401

    assert login(client).status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_duplicate_email(client):
    assert register(client).status_code == 201
    assert register(client).status_code == 409


def test_login_wrong_password(client):
    register(client)
    assert login(client, password="Wrongpass1").status_code == 401


def test_weak_password_rejected(client):
    response = client.post(
        "/api/auth/register", json={"email": "b@example.com", "password": "short"}
    )
    assert response.status_code == 422


def test_password_reset_flow(client, email_recorder):
    register(client)

    forgot = client.post("/api/auth/password/forgot", json={"email": "a@example.com"})
    assert forgot.status_code == 200
    assert len(email_recorder.sent) == 1

    match = re.search(r"token=([\w\-]+)", email_recorder.sent[0]["text"])
    assert match is not None
    token = match.group(1)

    reset = client.post(
        "/api/auth/password/reset",
        json={"token": token, "new_password": "Newpass123"},
    )
    assert reset.status_code == 200
    assert client.get("/api/auth/me").status_code == 401  # sessions revoked

    assert login(client, password="Password123").status_code == 401
    assert login(client, password="Newpass123").status_code == 200

    reuse = client.post(
        "/api/auth/password/reset",
        json={"token": token, "new_password": "Another123"},
    )
    assert reuse.status_code == 400


def test_data_isolation(client):
    register(client, "a@example.com")
    exam = create_exam(client)
    client.post("/api/auth/logout")

    register(client, "b@example.com")
    assert client.get(f"/api/exams/{exam['id']}").status_code == 403
    assert client.get("/api/exams").json() == []


def test_rate_limit_returns_429(client):
    codes = [
        client.post(
            "/api/auth/login", json={"email": "x@example.com", "password": "x"}
        ).status_code
        for _ in range(6)
    ]
    assert 401 in codes
    assert codes[-1] == 429
