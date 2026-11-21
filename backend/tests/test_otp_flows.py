import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

TEST_DB = BACKEND_DIR / "test_otp.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "super-secret-cryptographic-key-for-test-suite-32chars"
os.environ["MOCK_SMTP"] = "true"

from app.main import app
from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.services.email_service import clear_mock_sent_emails, get_mock_sent_emails
from app.services.auth_service import store_verification_otp


@pytest.fixture(scope="module")
def client():
    if TEST_DB.exists():
        TEST_DB.unlink()
    with TestClient(app) as c:
        yield c
    if TEST_DB.exists():
        TEST_DB.unlink()


@pytest.fixture(autouse=True)
def reset_rate_limits():
    settings = get_settings()
    old_req = settings.REQUIRE_EMAIL_VERIFICATION
    settings.REQUIRE_EMAIL_VERIFICATION = True
    limiter.reset()
    clear_mock_sent_emails()
    yield
    settings.REQUIRE_EMAIL_VERIFICATION = old_req


def test_registration_is_immediate_and_does_not_send_registration_otp(client: TestClient):
    email = "verified_signup@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Verified Student",
        },
    )

    assert response.status_code == 201
    assert response.json()["user"]["is_verified"] is True
    assert "access_token" in response.json()
    assert all(sent["to"] != email for sent in get_mock_sent_emails())


def test_duplicate_registration_is_rejected(client: TestClient):
    email = "duplicate_verified@example.com"
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": "Duplicate Student",
        },
    )
    assert registration.status_code == 201

    duplicate = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "AnotherPassword456!",
            "display_name": "Duplicate Student",
        },
    )
    assert duplicate.status_code == 409
    assert "already registered" in duplicate.json()["detail"].lower()


def test_password_reset_still_requires_forgot_password_flow(client: TestClient):
    email = "forgot_password@example.com"
    registration = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "InitialPassword123!",
            "display_name": "Forgot Password User",
        },
    )
    assert registration.status_code == 201

    response = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert response.status_code == 200
    assert "secure recovery instructions" in response.json()["message"].lower()
