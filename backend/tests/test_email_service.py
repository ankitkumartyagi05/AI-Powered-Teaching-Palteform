import asyncio
from email.message import EmailMessage
from types import SimpleNamespace

from app.core.config import Settings
from app.services.email_service import _dispatch_smtp_sync, send_email


class FakeSMTP:
    def __init__(self, host, port, timeout):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.started_tls = False
        self.logged_in = None
        self.sent_message = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def starttls(self):
        self.started_tls = True

    def login(self, user, password):
        self.logged_in = (user, password)

    def send_message(self, message):
        self.sent_message = message


def test_custom_smtp_relay_can_send_without_authentication(monkeypatch):
    smtp = FakeSMTP("mail.example.test", 587, 15.0)
    monkeypatch.setattr("app.services.email_service.smtplib.SMTP", lambda *args, **kwargs: smtp)

    delivered = _dispatch_smtp_sync(
        host="mail.example.test",
        port=587,
        user=None,
        password=None,
        from_name="PathZeo",
        from_email="verified@example.test",
        to_email="learner@example.test",
        subject="Verification",
        html_content="<p>Code</p>",
        plain_text="Code",
        use_tls=True,
        use_ssl=False,
    )

    assert delivered is True
    assert smtp.started_tls is True
    assert smtp.logged_in is None
    assert isinstance(smtp.sent_message, EmailMessage)
    assert smtp.sent_message["To"] == "learner@example.test"


def test_custom_smtp_preserves_password_spaces(monkeypatch):
    smtp = FakeSMTP("smtp.example.test", 587, 15.0)
    monkeypatch.setattr("app.services.email_service.smtplib.SMTP", lambda *args, **kwargs: smtp)

    _dispatch_smtp_sync(
        host="smtp.example.test",
        port=587,
        user="smtp-user",
        password="  custom pass phrase  ",
        from_name="PathZeo",
        from_email="verified@example.test",
        to_email="learner@example.test",
        subject="Verification",
        html_content="<p>Code</p>",
        plain_text="Code",
        use_tls=True,
        use_ssl=False,
    )

    assert smtp.logged_in == ("smtp-user", "custom pass phrase")


def test_resend_provider_sends_through_https_api(monkeypatch):
    settings = SimpleNamespace(
        EMAIL_PROVIDER="resend",
        RESEND_API_KEY="test-api-key",
        SMTP_FROM_NAME="PathZeo",
        SMTP_FROM_EMAIL="verified@example.test",
    )
    request = {}

    class FakeResponse:
        def raise_for_status(self):
            pass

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
    monkeypatch.setattr("app.services.email_service.is_mock_smtp_enabled", lambda: False)
    monkeypatch.setattr("app.services.email_service.httpx.AsyncClient", FakeAsyncClient)

    delivered = asyncio.run(
        send_email("learner@example.test", "Verification", "<p>Code</p>", "Code")
    )

    assert delivered is True
    assert request["url"] == "https://api.resend.com/emails"
    assert request["headers"]["Authorization"] == "Bearer test-api-key"
    assert request["json"] == {
        "from": "PathZeo <verified@example.test>",
        "to": ["learner@example.test"],
        "subject": "Verification",
        "html": "<p>Code</p>",
        "text": "Code",
    }


def test_production_resend_configuration_does_not_require_smtp():
    settings = Settings(
        APP_ENV="production",
        SECRET_KEY="secure-production-key-with-more-than-32-characters",
        EMAIL_PROVIDER="resend",
        RESEND_API_KEY="test-api-key",
        SMTP_FROM_EMAIL="verified@example.test",
        SMTP_HOST="",
    )

    assert settings.EMAIL_PROVIDER == "resend"
