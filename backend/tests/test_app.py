import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

# Use isolated test SQLite DB so production vidyora.db is never modified during pytest
TEST_DB = BACKEND_DIR / "test_pathzeo.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "super-secret-cryptographic-key-for-test-suite-32chars"

from app.main import app  # noqa: E402
from app.core.rate_limit import limiter
from app.core.database import AsyncSessionLocal
from app.models import PasswordResetToken, User
from app.services.auth_service import hash_token
import asyncio


@pytest.fixture(scope="module")
def client():
    if TEST_DB.exists():
        TEST_DB.unlink()
    with TestClient(app) as c:
        yield c
    if TEST_DB.exists():
        try:
            TEST_DB.unlink()
        except OSError:
            pass


@pytest.fixture
def health_client():
    return TestClient(app)


@pytest.fixture(autouse=True)
def reset_limits():
    limiter.reset()


def test_health_and_frontend_pages(client: TestClient):
    # The existing versioned endpoint remains available for compatibility.
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    for path in (
        "/",
        "/pages/login.html",
        "/pages/register.html",
        "/pages/forgot-password.html",
        "/pages/workspace.html",
    ):
        r = client.get(path)
        assert r.status_code == 200, f"Failed serving {path}"

    ov = client.get("/api/v1/public/overview?reviews_limit=3")
    assert ov.status_code == 200
    assert "stats" in ov.json()


def test_health_does_not_require_authentication(health_client: TestClient):
    response = health_client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy", "service": "PathZeo Learning"}


def test_readiness_checks_database_connection(health_client: TestClient):
    response = health_client.get("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "available"}


def test_readiness_returns_503_when_database_is_unavailable(
    health_client: TestClient, monkeypatch
):
    class UnavailableEngine:
        def connect(self):
            return self

        async def __aenter__(self):
            raise SQLAlchemyError("database unavailable")

        async def __aexit__(self, exc_type, exc_value, traceback):
            return False

    monkeypatch.setattr("app.main.engine", UnavailableEngine())

    response = health_client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
    assert health_client.get("/health").json() == {
        "status": "healthy",
        "service": "PathZeo Learning",
    }


def test_head_root_returns_headers_without_body(health_client: TestClient):
    get_response = health_client.get("/")
    head_response = health_client.head("/")

    assert head_response.status_code == 200
    assert head_response.content == b""
    assert head_response.headers["content-type"] == get_response.headers["content-type"]
    assert head_response.headers["content-length"] == get_response.headers["content-length"]


def test_auth_dob_minor_validation_and_reset(client: TestClient):
    # Minor without guardian details must fail 422
    bad_minor = client.post(
        "/api/v1/auth/register",
        json={
            "email": "minor@example.com",
            "password": "StrongPassword123",
            "display_name": "Young Learner",
            "date_of_birth": "2015-05-10",
        },
    )
    assert bad_minor.status_code == 422

    # Valid adult learner (1962-present range)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "learner@example.com",
            "password": "StrongPassword123",
            "display_name": "Aarav Learner",
            "date_of_birth": "1998-08-15",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    assert reg.json()["user"]["is_verified"] is True
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "learner@example.com"

    # Forgot & Reset password flow: Req 2 & 3: Never leak OTP in response to prevent enumeration
    forgot = client.post("/api/v1/auth/forgot-password", json={"email": "learner@example.com"})
    assert forgot.status_code == 200
    assert "secure recovery instructions have been sent" in forgot.json()["message"]
    assert "recovery_token" not in forgot.json()

    # Simulate single-use reset token generated by backend
    raw_token = "single-use-secure-token-abc"
    async def _add_reset_token():
        async with AsyncSessionLocal() as session:
            u = (await session.execute(select(User).where(User.email == "learner@example.com"))).scalar_one()
            session.add(
                PasswordResetToken(
                    user_id=u.id,
                    token_hash=hash_token(raw_token),
                    expires_at=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(minutes=15),
                )
            )
            await session.commit()

    asyncio.run(_add_reset_token())

    reset = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "NewStrongPassword456"},
    )
    assert reset.status_code == 200

    login_new = client.post(
        "/api/v1/auth/login",
        json={"email": "learner@example.com", "password": "NewStrongPassword456"},
    )
    assert login_new.status_code == 200


def test_lecture_segments_study_and_quiz_flow(client: TestClient):
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "learner@example.com", "password": "NewStrongPassword456"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    yt = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert yt.status_code == 201
    video_id = yt.json()["video"]["id"]

    segs = client.get(f"/api/v1/videos/{video_id}/segments", headers=headers)
    assert segs.status_code == 200
    assert segs.json()["locked_hour"] == 1
    assert segs.json()["segments"][0]["start_seconds"] == 0

    topics = client.get(f"/api/v1/videos/{video_id}/topics", headers=headers).json()
    assert len(topics) >= 2

    # Generate notes & diagram
    notes = client.post(f"/api/v1/videos/{video_id}/notes", headers=headers, json={"format_type": "structured"})
    assert notes.status_code == 200
    diag = client.post(
        f"/api/v1/topics/{topics[0]['id']}/diagram", headers=headers, json={"diagram_type": "flowchart"}
    )
    assert diag.status_code == 200

    # Generate & submit quiz
    exam = client.post(f"/api/v1/videos/{video_id}/exams", headers=headers, json={"question_count": 3})
    assert exam.status_code == 200
    attempt_id = exam.json()["id"]
    attempt = client.get(f"/api/v1/attempts/{attempt_id}", headers=headers).json()
    answers = [
        {"question_id": q["id"], "selected_option_id": q["options"][0]["id"]}
        for q in attempt["questions"]
    ]
    sub = client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=headers, json={"answers": answers})
    assert sub.status_code == 200
    assert sub.json()["status"] == "submitted"

    # Test automatic 30-minute segment completion and auto-unlock
    complete_res = client.post(f"/api/v1/videos/{video_id}/segments/1/complete", headers=headers)
    assert complete_res.status_code == 200
    comp_data = complete_res.json()
    assert comp_data["segments"][0]["is_completed"] is True
    assert comp_data["segments"][0]["completion_percent"] == 100.0
    assert comp_data["locked_hour"] is None  # Hour 1 unlocked automatically!
