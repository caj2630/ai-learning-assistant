"""CSRF 防护：状态变更请求的 Origin 必须来自受信任来源。

背景：生产配置使用 COOKIE_SAMESITE=none（Vercel 与后端跨站），浏览器会带上会话
Cookie。带 JSON body 的端点因 Content-Type 不是简单请求而触发 CORS 预检，已被
CORSMiddleware 挡住；但无 body 的 POST 属于简单请求，不触发预检，可被第三方站点
用 <form> 直接触发。
"""

from app.config import get_settings
from tests.utils import create_exam, create_task, login, register


def test_cross_site_logout_is_rejected(client):
    register(client)

    response = client.post("/api/auth/logout", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    # 会话必须仍然有效。
    assert client.get("/api/auth/me").status_code == 200


def test_cross_site_logout_all_is_rejected(client):
    register(client)

    response = client.post("/api/auth/logout-all", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert client.get("/api/auth/me").status_code == 200


def test_cross_site_reschedule_is_rejected(client):
    """真正会改数据的那个：确认重排不得被跨站触发。"""
    register(client)
    exam = create_exam(client)
    task = create_task(client, exam["id"])

    response = client.post(
        f"/api/exams/{exam['id']}/plan/reschedule?confirm=true",
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403

    plan = client.get(f"/api/exams/{exam['id']}/plan").json()
    assert [t["id"] for t in plan["tasks"]] == [task["id"]]
    assert plan["tasks"][0]["scheduled_date"] == task["scheduled_date"]


def test_cross_site_plan_generate_is_rejected(client, fake_llm):
    register(client)
    exam = create_exam(client)

    response = client.post(
        f"/api/exams/{exam['id']}/plan/generate",
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    assert fake_llm["client"].chat_calls == []


def test_allowed_origin_passes(client):
    register(client)
    settings = get_settings()
    origin = settings.cors_origin_list[0]

    response = client.post("/api/auth/logout", headers={"Origin": origin})
    assert response.status_code == 200


def test_regex_origin_passes(client, monkeypatch):
    register(client)
    settings = get_settings()
    monkeypatch.setattr(
        settings, "cors_origin_regex", r"https://ai-learning-assistant[a-z0-9-]*\.vercel\.app"
    )

    allowed = client.post(
        "/api/auth/logout",
        headers={"Origin": "https://ai-learning-assistant-abc123.vercel.app"},
    )
    assert allowed.status_code == 200

    assert login(client).status_code == 200
    blocked = client.post(
        "/api/auth/logout",
        headers={"Origin": "https://evil-project.vercel.app"},
    )
    assert blocked.status_code == 403


def test_same_origin_passes(client):
    """同源托管（SERVE_FRONTEND_DIR）时，自身 Origin 必须放行。"""
    register(client)

    response = client.post("/api/auth/logout", headers={"Origin": "http://testserver"})
    assert response.status_code == 200


def test_missing_origin_passes(client):
    """非浏览器客户端（curl / 移动端 / 测试）不带 Origin，不得被拦。"""
    register(client)

    response = client.post("/api/auth/logout")
    assert response.status_code == 200


def test_safe_methods_are_not_blocked(client):
    """GET 不得被 Origin 校验拦截，否则读接口全废。"""
    register(client)

    response = client.get("/api/auth/me", headers={"Origin": "https://evil.example"})
    assert response.status_code == 200


def test_cors_preflight_is_not_blocked(client):
    """OPTIONS 预检不得被拦，否则跨域 JSON 请求全部失效。"""
    register(client)

    response = client.options(
        "/api/exams",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_cross_site_conversation_create_is_rejected(client):
    """Bodyless POST: a plain <form> can trigger it, so Origin must be checked."""
    register(client)

    response = client.post(
        "/api/chat/conversations", headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 403
    assert client.get("/api/chat/conversations").json() == []


def test_cross_site_conversation_delete_is_rejected(client):
    register(client)
    conversation = client.post("/api/chat/conversations").json()

    response = client.delete(
        f"/api/chat/conversations/{conversation['id']}",
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403
    listed = client.get("/api/chat/conversations").json()
    assert [item["id"] for item in listed] == [conversation["id"]]
