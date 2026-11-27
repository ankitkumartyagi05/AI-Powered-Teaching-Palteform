import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = BACKEND_DIR / "test_otp.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "super-secret-cryptographic-key-for-test-suite-32chars"
os.environ["OTP_HASH_SECRET"] = "separate-otp-hmac-secret-for-test-suite-32chars"

from app.main import app
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.rate_limit import limiter
from app.models import EmailOTP, User
from app.services.email_service import (
    EmailDeliveryError,
    clear_mock_sent_emails,
    get_mock_sent_emails,
)


@pytest.fixture(scope="module")
def client():
    if TEST_DB.exists():
        TEST_DB.unlink()
    with TestClient(app) as test_client:
        yield test_client
    if TEST_DB.exists():
        TEST_DB.unlink()


@pytest.fixture(autouse=True)
def reset_rate_limits():
    settings = get_settings()
    old_required = settings.REQUIRE_EMAIL_VERIFICATION
    settings.REQUIRE_EMAIL_VERIFICATION = True
    limiter.reset()
    clear_mock_sent_emails()
    yield
    settings.REQUIRE_EMAIL_VERIFICATION = old_required


def _latest_code(email: str, purpose: str) -> str:
    messages = [message for message in get_mock_sent_emails() if message["to"] == email.lower()]
    matching = [message for message in messages if purpose in message["text"].lower()]
    assert matching, f"No mocked {purpose} email for {email}"
    found = re.search(r"code is: (\d{6})", matching[-1]["text"])
    assert found
    return found.group(1)


def _register(client: TestClient, email: str):
    return client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "OTP Test Learner",
        },
    )


async def _get_otp(email: str, purpose: str) -> EmailOTP:
    async with AsyncSessionLocal() as db:
        return (
            await db.execute(
                select(EmailOTP).where(EmailOTP.email == email, EmailOTP.purpose == purpose)
            )
        ).scalar_one()


async def _change_otp(email: str, purpose: str, **values):
    async with AsyncSessionLocal() as db:
        record = (
            await db.execute(
                select(EmailOTP).where(EmailOTP.email == email, EmailOTP.purpose == purpose)
            )
        ).scalar_one()
        for key, value in values.items():
            setattr(record, key, value)
        await db.commit()


def test_registration_persists_hmac_otp_and_activates_only_after_verification(client):
    email = "verified_signup@example.com"
    response = _register(client, email)

    assert response.status_code == 201
    assert response.json()["verification_required"] is True
    assert "access_token" not in response.json()

    code = _latest_code(email, "registration")
    record = __import__("asyncio").run(_get_otp(email, "registration"))
    assert re.fullmatch(r"[0-9]{6}", code)
    assert record.otp_hash != code
    assert len(record.otp_hash) == 64
    assert record.attempts == 0

    async def get_user():
        async with AsyncSessionLocal() as db:
            return (await db.execute(select(User).where(User.email == email))).scalar_one()

    assert __import__("asyncio").run(get_user()).is_verified is False
    verified = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email.upper(), "otp": code},
    )
    assert verified.status_code == 200
    assert verified.json()["user"]["is_verified"] is True

    replay = client.post("/api/v1/auth/register/verify-otp", json={"email": email, "otp": code})
    assert replay.status_code == 400
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {verified.json()['access_token']}"},
    ).status_code == 200


def test_registration_cannot_replace_password_for_unverified_account(client):
    email = "pending_account@example.com"
    assert _register(client, email).status_code == 201

    replacement = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "AttackerControlledPassword456!",
            "display_name": "Attacker",
        },
    )
    assert replacement.status_code == 409

    verified = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": _latest_code(email, "registration")},
    )
    assert verified.status_code == 200
    original_password = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
    )
    attacker_password = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "AttackerControlledPassword456!"},
    )
    assert original_password.status_code == 200
    assert attacker_password.status_code == 401


def test_incorrect_otp_attempts_are_persisted_and_limited_to_five(client):
    email = "otp_attempts@example.com"
    assert _register(client, email).status_code == 201
    code = _latest_code(email, "registration")

    for attempt in range(5):
        response = client.post(
            "/api/v1/auth/register/verify-otp",
            json={"email": email, "otp": "000000" if code != "000000" else "000001"},
        )
        assert response.status_code == 400
    assert "maximum verification attempts" in response.json()["detail"].lower()

    record = __import__("asyncio").run(_get_otp(email, "registration"))
    assert record.attempts == 5
    blocked = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": code},
    )
    assert blocked.status_code == 400
    assert "maximum verification attempts" in blocked.json()["detail"].lower()


def test_expired_otp_is_rejected(client):
    email = "expired_otp@example.com"
    assert _register(client, email).status_code == 201
    code = _latest_code(email, "registration")
    __import__("asyncio").run(
        _change_otp(
            email,
            "registration",
            expires_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1),
        )
    )

    response = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": code},
    )
    assert response.status_code == 400
    assert "expired" in response.json()["detail"].lower()


def test_resend_cooldown_and_new_code_invalidates_previous_code(client):
    email = "resend_otp@example.com"
    assert _register(client, email).status_code == 201
    first_code = _latest_code(email, "registration")

    cooldown = client.post("/api/v1/auth/register/resend-otp", json={"email": email})
    assert cooldown.status_code == 200
    assert len([message for message in get_mock_sent_emails() if message["to"] == email]) == 1

    __import__("asyncio").run(
        _change_otp(
            email,
            "registration",
            last_sent_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=61),
        )
    )
    resent = client.post("/api/v1/auth/register/resend-otp", json={"email": email})
    assert resent.status_code == 200
    second_code = _latest_code(email, "registration")
    assert second_code != first_code

    stale_code = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": first_code},
    )
    assert stale_code.status_code == 400
    verified = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": second_code},
    )
    assert verified.status_code == 200


def test_login_requires_registration_otp_for_unverified_user(client):
    email = "login_verify@example.com"
    assert _register(client, email).status_code == 201

    login_pending = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert login_pending.status_code == 403
    assert "email verification required" in login_pending.json()["detail"].lower()

    code = _latest_code(email, "registration")
    login_verified = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!", "otp": code},
    )
    assert login_verified.status_code == 200
    assert login_verified.json()["user"]["is_verified"] is True


def test_password_reset_uses_separate_purpose_and_verified_grant(client):
    email = "forgot_password@example.com"
    registration = _register(client, email)
    assert registration.status_code == 201
    registration_code = _latest_code(email, "registration")
    verified = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": email, "otp": registration_code},
    )
    assert verified.status_code == 200

    forgot = client.post("/api/v1/auth/forgot-password", json={"email": email.upper()})
    assert forgot.status_code == 200
    assert "recovery instructions have been sent" in forgot.json()["message"].lower()
    assert "otp" not in forgot.json()
    reset_code = _latest_code(email, "password reset")

    wrong_purpose = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": email, "otp": registration_code},
    )
    assert wrong_purpose.status_code == 400, wrong_purpose.text

    verified_reset = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": email, "otp": reset_code},
    )
    assert verified_reset.status_code == 200
    assert "reset_token" in verified_reset.json()

    reset = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": verified_reset.json()["reset_token"],
            "new_password": "NewStrongPassword456!",
        },
    )
    assert reset.status_code == 200
    replay = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": verified_reset.json()["reset_token"],
            "new_password": "AnotherPassword789!",
        },
    )
    assert replay.status_code == 400
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "NewStrongPassword456!"},
    )
    assert login.status_code == 200


def test_brevo_failure_is_reported_and_leaves_account_unverified(client, monkeypatch):
    from app.services import auth_service

    async def fail_delivery(*_args, **_kwargs):
        raise EmailDeliveryError("provider unavailable")

    monkeypatch.setattr(auth_service, "send_registration_otp_email", fail_delivery)
    email = "mail_failure@example.com"

    response = _register(client, email)
    assert response.status_code == 503

    async def get_state():
        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User).where(User.email == email))).scalar_one()
            otp = (
                await db.execute(
                    select(EmailOTP).where(EmailOTP.email == email, EmailOTP.purpose == "registration")
                )
            ).scalar_one_or_none()
            return user.is_verified, otp

    verified, otp = __import__("asyncio").run(get_state())
    assert verified is False
    assert otp is None
