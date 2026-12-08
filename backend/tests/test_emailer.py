"""Email provider selection and request payloads."""

import pytest

from app.config import Settings
from app.emailer import (
    BrevoEmailSender,
    ConsoleEmailSender,
    ResendEmailSender,
    build_email_sender,
)


def make_settings(**overrides) -> Settings:
    return Settings(
        _env_file=None,
        database_url="sqlite://",
        secret_key="test-secret-key-0123456789",
        **overrides,
    )


def test_console_is_default():
    assert isinstance(build_email_sender(make_settings()), ConsoleEmailSender)


def test_resend_selected_with_key():
    settings = make_settings(email_provider="resend", resend_api_key="rk")
    assert isinstance(build_email_sender(settings), ResendEmailSender)


def test_brevo_selected_with_key():
    settings = make_settings(email_provider="brevo", brevo_api_key="bk")
    assert isinstance(build_email_sender(settings), BrevoEmailSender)


@pytest.mark.parametrize("provider", ["resend", "brevo"])
def test_missing_key_falls_back_to_console(provider):
    settings = make_settings(email_provider=provider)
    assert isinstance(build_email_sender(settings), ConsoleEmailSender)


class _FakeResponse:
    def raise_for_status(self) -> None:
        return None


def test_resend_payload(monkeypatch):
    calls = {}

    def fake_post(url, **kwargs):
        calls.update(url=url, **kwargs)
        return _FakeResponse()

    monkeypatch.setattr("app.emailer.httpx.post", fake_post)
    ResendEmailSender("rk", "no-reply@example.com").send("user@example.com", "主题", "正文")

    assert calls["url"] == "https://api.resend.com/emails"
    assert calls["headers"]["Authorization"] == "Bearer rk"
    assert calls["json"] == {
        "from": "no-reply@example.com",
        "to": ["user@example.com"],
        "subject": "主题",
        "text": "正文",
    }


def test_brevo_payload(monkeypatch):
    calls = {}

    def fake_post(url, **kwargs):
        calls.update(url=url, **kwargs)
        return _FakeResponse()

    monkeypatch.setattr("app.emailer.httpx.post", fake_post)
    BrevoEmailSender("bk", "no-reply@example.com").send("user@example.com", "主题", "正文")

    assert calls["url"] == "https://api.brevo.com/v3/smtp/email"
    assert calls["headers"]["api-key"] == "bk"
    assert calls["json"] == {
        "sender": {"email": "no-reply@example.com"},
        "to": [{"email": "user@example.com"}],
        "subject": "主题",
        "textContent": "正文",
    }
