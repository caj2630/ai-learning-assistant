"""Email sending. Console sender for development, Resend for production."""

import logging
from abc import ABC, abstractmethod

import httpx

from .config import Settings, get_settings

logger = logging.getLogger("app.email")


class EmailSender(ABC):
    @abstractmethod
    def send(self, to: str, subject: str, text: str) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class ConsoleEmailSender(EmailSender):
    """Prints emails to the log. Used in development and tests."""

    def send(self, to: str, subject: str, text: str) -> None:
        logger.info("[email] to=%s subject=%s\n%s", to, subject, text)


class ResendEmailSender(EmailSender):
    def __init__(self, api_key: str, sender: str) -> None:
        self._api_key = api_key
        self._sender = sender

    def send(self, to: str, subject: str, text: str) -> None:
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={"from": self._sender, "to": [to], "subject": subject, "text": text},
            timeout=15.0,
        )
        response.raise_for_status()


def build_email_sender(settings: Settings) -> EmailSender:
    if settings.email_provider == "resend" and settings.resend_api_key:
        return ResendEmailSender(settings.resend_api_key, settings.email_from)
    return ConsoleEmailSender()


def get_email_sender() -> EmailSender:
    return build_email_sender(get_settings())
