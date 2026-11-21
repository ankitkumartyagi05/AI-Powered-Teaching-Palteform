import asyncio
import logging
from types import SimpleNamespace

import httpx
import pytest

from app.core.config import Settings
from app.services.email_service import (
    EmailDeliveryError,
    clear_mock_sent_emails,
    get_mock_sent_emails,
    send_email,
    send_registration_otp_email,
)


def test_brevo_api_sends_transactional_email_over_https(monkeypatch):
    settings = SimpleNamespace(
        BREVO_API_KEY="test-api-key",
        BREVO_SENDER_EMAIL="verified@example.test",
        BREVO_SENDER_NAME="AI Teaching Platform",
        BREVO_API_URL="https://api.brevo.com/v3/smtp/email",
    )
    request = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

    class FakeAsyncClient:
        def __init__(self, timeout):
            assert timeout == 15.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url, *, headers, json):
            request.update(url=url, headers=headers, json=json)
            return FakeResponse()

    monkeypatch.setattr("app.services.email_service.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.email_service.is_mock_email_enabled", lambda: False)
    monkeypatch.setattr("app.services.email_service.httpx.AsyncClient", FakeAsyncClient)

    asyncio.run(send_email("Learner@Example.test ", "Verification", "<p>Code</p>", "Code"))

    assert request["url"] == settings.BREVO_API_URL
    assert request["headers"]["api-key"] == "test-api-key"
    assert request["headers"]["Content-Type"] == "application/json"
    assert request["json"] == {
        "sender": {"name": "AI Teaching Platform", "email": "verified@example.test"},
        "to": [{"email": "learner@example.test"}],
        "subject": "Verification",
        "htmlContent": "<p>Code</p>",
        "textContent": "Code",
    }


def test_brevo_failures_are_reported_without_logging_the_api_key(monkeypatch, caplog):
    api_key = "private-test-api-key"
    settings = SimpleNamespace(
        BREVO_API_KEY=api_key,
        BREVO_SENDER_EMAIL="verified@example.test",
        BREVO_SENDER_NAME="AI Teaching Platform",
        BREVO_API_URL="https://api.brevo.com/v3/smtp/email",
    )

    class FakeAsyncClient:
        def __init__(self, timeout):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, *_args, **_kwargs):
            request = httpx.Request("POST", "https://api.brevo.com/v3/smtp/email")
            response = httpx.Response(503, request=request)
            raise httpx.HTTPStatusError("provider failure", request=request, response=response)

    monkeypatch.setattr("app.services.email_service.get_settings", lambda: settings)
    monkeypatch.setattr("app.services.email_service.is_mock_email_enabled", lambda: False)
    monkeypatch.setattr("app.services.email_service.httpx.AsyncClient", FakeAsyncClient)

    with caplog.at_level(logging.ERROR), pytest.raises(EmailDeliveryError):
        asyncio.run(send_email("learner@example.test", "Verification", "<p>Code</p>", "Code"))

    assert api_key not in caplog.text


def test_mocked_otp_email_captures_message_without_logging_code(caplog):
    clear_mock_sent_emails()
    otp = "123456"

    with caplog.at_level(logging.INFO):
        asyncio.run(send_registration_otp_email("learner@example.test", otp, "Learner"))

    assert len(get_mock_sent_emails()) == 1
    assert otp in get_mock_sent_emails()[0]["text"]
    assert otp not in caplog.text


def test_production_settings_require_distinct_brevo_and_otp_secrets():
    settings = Settings(
        APP_ENV="production",
        SECRET_KEY="secure-production-key-with-more-than-32-characters",
        BREVO_API_KEY="test-api-key",
        BREVO_SENDER_EMAIL="verified@example.test",
        OTP_HASH_SECRET="different-random-otp-secret-with-at-least-32-chars",
    )

    assert settings.BREVO_API_URL == "https://api.brevo.com/v3/smtp/email"
    assert settings.OTP_HASH_SECRET != settings.SECRET_KEY
