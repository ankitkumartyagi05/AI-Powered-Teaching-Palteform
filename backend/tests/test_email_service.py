from email.message import EmailMessage

from app.services.email_service import _dispatch_smtp_sync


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
