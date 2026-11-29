import os
import json
import io
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

# Use isolated test SQLite DB so production vidyora.db is never modified during pytest
TEST_DB = BACKEND_DIR / "test_pathzeo.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["SECRET_KEY"] = "super-secret-cryptographic-key-for-test-suite-32chars"
os.environ["OTP_HASH_SECRET"] = "separate-otp-hmac-secret-for-test-suite-32chars"

from app.main import app  # noqa: E402
from app.core.rate_limit import limiter
from app.services.email_service import get_mock_sent_emails


def test_youtube_short_link_with_share_query_parses_video_id():
    from app.services.transcription_service import youtube_video_id

    assert youtube_video_id(
        "https://youtu.be/qQEigNVHlX8?si=MF7Su35V8cm49C1T"
    ) == "qQEigNVHlX8"


@pytest.mark.asyncio
async def test_youtube_transcript_block_is_reported_as_actionable_error(monkeypatch):
    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api._errors import RequestBlocked

    from app.services.transcription_service import (
        YouTubeTranscriptBlocked,
        transcribe_youtube,
    )

    def blocked_transcript(_api, _video_id, languages=None):
        raise RequestBlocked("qQEigNVHlX8")

    monkeypatch.setattr(
        YouTubeTranscriptApi,
        "fetch",
        blocked_transcript,
    )

    with pytest.raises(YouTubeTranscriptBlocked, match="upload the video instead"):
        await transcribe_youtube(
            "https://youtu.be/qQEigNVHlX8?si=MF7Su35V8cm49C1T"
        )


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


def test_public_feedback_accepts_optional_rating(client: TestClient):
    rated = client.post(
        "/api/v1/feedback",
        json={
            "sender_name": "Feedback Learner",
            "sender_email": "feedback@example.com",
            "category": "bug",
            "subject": "Playback issue",
            "message": "The player should retain the selected position.",
            "rating": 4,
        },
    )
    assert rated.status_code == 201

    invalid = client.post(
        "/api/v1/feedback",
        json={
            "sender_name": "Feedback Learner",
            "sender_email": "feedback@example.com",
            "category": "bug",
            "subject": "Playback issue",
            "message": "The player should retain the selected position.",
            "rating": 8,
        },
    )
    assert invalid.status_code == 422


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
    assert reg.json()["verification_required"] is True
    registration_email = get_mock_sent_emails()[-1]["text"]
    registration_code = re.search(r"code is: (\d{6})", registration_email).group(1)
    verified = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": "learner@example.com", "otp": registration_code},
    )
    assert verified.status_code == 200
    token = verified.json()["access_token"]
    assert verified.json()["user"]["is_verified"] is True
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "learner@example.com"

    # Forgot & Reset password flow: Req 2 & 3: Never leak OTP in response to prevent enumeration
    forgot = client.post("/api/v1/auth/forgot-password", json={"email": "learner@example.com"})
    assert forgot.status_code == 200
    assert "secure recovery instructions have been sent" in forgot.json()["message"]
    assert "recovery_token" not in forgot.json()

    reset_email = get_mock_sent_emails()[-1]["text"]
    reset_code = re.search(r"code is: (\d{6})", reset_email).group(1)
    verified_reset = client.post(
        "/api/v1/auth/forgot-password/verify-otp",
        json={"email": "learner@example.com", "otp": reset_code},
    )
    assert verified_reset.status_code == 200

    reset = client.post(
        "/api/v1/auth/reset-password",
        json={
            "token": verified_reset.json()["reset_token"],
            "new_password": "NewStrongPassword456",
        },
    )
    assert reset.status_code == 200, reset.text

    login_new = client.post(
        "/api/v1/auth/login",
        json={"email": "learner@example.com", "password": "NewStrongPassword456"},
    )
    assert login_new.status_code == 200


def test_lecture_segments_study_and_quiz_flow(client: TestClient, monkeypatch):
    async def transcribe_test_video(_source_url):
        if "unavailable" in _source_url:
            from app.services.transcription_service import YouTubeVideoUnavailable

            raise YouTubeVideoUnavailable("YouTube video is unavailable.")
        if "shortclipid" in _source_url:
            return [{
                "sequence_no": 0,
                "start_seconds": 0,
                "end_seconds": 90,
                "text": "A short lecture segment.",
                "confidence": 1,
            }]
        return [
            {
                "sequence_no": 0,
                "start_seconds": 0,
                "end_seconds": 1800,
                "text": "Test lecture source for the first half.",
                "confidence": 1,
            },
            {
                "sequence_no": 1,
                "start_seconds": 1800,
                "end_seconds": 3600,
                "text": "Test lecture source for the second half.",
                "confidence": 1,
            },
            {
                "sequence_no": 2,
                "start_seconds": 3600,
                "end_seconds": 5400,
                "text": "Test lecture source for the third half.",
                "confidence": 1,
            },
        ]

    def fake_ai(instruction, title, source_text):
        assert source_text
        if "multiple-choice questions" in instruction:
            count = int(re.search(r"exactly (\d+)", instruction).group(1))
            return json.dumps(
                {
                    "questions": [
                        {
                            "question_text": f"Question {index + 1} about {title}?",
                            "explanation": f"Explanation from {source_text}",
                            "options": [
                                {"text": "Supported by the topic", "is_correct": True},
                                {"text": "Unrelated choice A", "is_correct": False},
                                {"text": "Unrelated choice B", "is_correct": False},
                                {"text": "Unrelated choice C", "is_correct": False},
                            ],
                        }
                        for index in range(count)
                    ]
                }
            )
        if "Mermaid" in instruction:
            return 'flowchart TD\n  A["Topic source"] --> B["Evidence"]'
        return f"# {title}\n\n{source_text}"

    monkeypatch.setattr("app.api.v1.videos.transcribe_youtube", transcribe_test_video)

    async def unavailable_youtube_metadata(_source_url):
        raise RuntimeError("YouTube metadata is temporarily unavailable.")

    monkeypatch.setattr("app.api.v1.videos.fetch_youtube_video_info", unavailable_youtube_metadata)

    async def fake_playlist(_source_url, _max_videos):
        return {
            "title": "Test Playlist",
            "videos": [
                {"id": "abcdefghijk", "title": "Playlist Lecture 1", "duration_seconds": 5400},
                {"id": "lmnopqrstuv", "title": "Playlist Lecture 2", "duration_seconds": 3600},
            ],
        }

    monkeypatch.setattr("app.api.v1.videos.fetch_youtube_playlist", fake_playlist)
    monkeypatch.setattr("app.api.v1.study.generate_learning_content", fake_ai)
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "learner@example.com", "password": "NewStrongPassword456"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    upload_init = client.post(
        "/api/v1/videos/uploads/initiate",
        headers=headers,
        json={
            "filename": "lecture.mp4",
            "content_type": "video/mp4",
            "size_bytes": 11,
            "temporary_storage_consent": True,
        },
    )
    assert upload_init.status_code == 200
    upload_session = upload_init.json()
    upload_direct = client.post(
        f"/api/v1/videos/uploads/direct?object_key={upload_session['object_key']}",
        headers=headers,
        files={"file": ("lecture.mp4", io.BytesIO(b"video bytes"), "video/mp4")},
    )
    assert upload_direct.status_code == 200
    upload_complete = client.post(
        f"/api/v1/videos/{upload_session['video_id']}/uploads/complete",
        headers=headers,
        json={"object_key": upload_session["object_key"]},
    )
    assert upload_complete.status_code == 200
    upload_stream = client.get(
        f"/api/v1/videos/{upload_session['video_id']}/stream",
        headers=headers,
    )
    assert upload_stream.status_code == 200

    yt = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
    )
    assert yt.status_code == 201
    assert yt.json()["video"]["processing_status"] == "processing"
    assert "saved" in yt.json()["message"].lower()
    video_id = yt.json()["video"]["id"]

    duplicate_yt = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://youtu.be/dQw4w9WgXcQ"},
    )
    assert duplicate_yt.status_code == 201
    assert duplicate_yt.json()["duplicate"] is True
    assert duplicate_yt.json()["video"]["id"] == video_id

    invalid_host = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://youtube.com.evil/watch?v=dQw4w9WgXcQ"},
    )
    assert invalid_host.status_code == 422

    playlist = client.post(
        "/api/v1/videos/youtube/playlist",
        headers=headers,
        json={
            "url": "https://www.youtube.com/playlist?list=PLabcdefghijk",
            "max_videos": 2,
            "course_prefix": "CS101",
        },
    )
    assert playlist.status_code == 201
    assert playlist.json()["playlist_title"] == "Test Playlist"
    assert playlist.json()["imported_count"] == 2
    imported = playlist.json()["items"]
    assert imported[0]["title"] == "CS101 - Playlist Lecture 1"
    assert imported[0]["duration_seconds"] == 5400
    assert all(
        client.get(f"/api/v1/videos/{item['id']}", headers=headers).json()["processing_status"] == "ready"
        for item in imported
    )

    duplicate_playlist = client.post(
        "/api/v1/videos/youtube/playlist",
        headers=headers,
        json={
            "url": "https://www.youtube.com/playlist?list=PLabcdefghijk",
            "max_videos": 2,
            "course_prefix": "CS101",
        },
    )
    assert duplicate_playlist.status_code == 201
    assert duplicate_playlist.json()["imported_count"] == 0
    assert [item["id"] for item in duplicate_playlist.json()["items"]] == [
        item["id"] for item in imported
    ]

    short_video = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://youtu.be/shortclipid"},
    )
    assert short_video.status_code == 201
    short_video_id = short_video.json()["video"]["id"]
    short_video_data = client.get(f"/api/v1/videos/{short_video_id}", headers=headers).json()
    assert short_video_data["duration_seconds"] == 90
    short_segments = client.get(
        f"/api/v1/videos/{short_video_id}/segments", headers=headers
    ).json()["segments"]
    assert len(short_segments) == 1
    assert short_segments[0]["end_seconds"] == 90

    unavailable_video = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://youtu.be/unavailable"},
    )
    assert unavailable_video.status_code == 201
    unavailable_video_id = unavailable_video.json()["video"]["id"]
    unavailable_video_data = client.get(
        f"/api/v1/videos/{unavailable_video_id}", headers=headers
    )
    assert unavailable_video_data.status_code == 200
    assert unavailable_video_data.json()["processing_status"] == "failed"
    saved_position = client.put(
        f"/api/v1/videos/{short_video_id}/position",
        headers=headers,
        json={"position_seconds": 120},
    )
    assert saved_position.json()["last_position_seconds"] == 90

    segs = client.get(f"/api/v1/videos/{video_id}/segments", headers=headers)
    assert segs.status_code == 200
    assert segs.json()["locked_hour"] == 1
    assert segs.json()["segments"][0]["start_seconds"] == 0

    topics = client.get(f"/api/v1/videos/{video_id}/topics", headers=headers).json()
    assert len(topics) >= 2

    first_scratch = client.put(
        f"/api/v1/topics/{topics[0]['id']}/scratchpad",
        headers=headers,
        json={"content": "Notes for the first topic"},
    )
    second_scratch = client.put(
        f"/api/v1/topics/{topics[1]['id']}/scratchpad",
        headers=headers,
        json={"content": "Notes for the second topic"},
    )
    assert first_scratch.status_code == second_scratch.status_code == 200
    client.cookies.clear()
    assert client.get(
        f"/api/v1/topics/{topics[0]['id']}/scratchpad", headers=headers
    ).json()["content"] == "Notes for the first topic"
    assert client.get(
        f"/api/v1/topics/{topics[1]['id']}/scratchpad", headers=headers
    ).json()["content"] == "Notes for the second topic"
    exported = client.get("/api/v1/privacy/export-data", headers=headers).json()
    assert {
        row["topic_id"]: row["content"] for row in exported["topic_scratchpads"]
    }[topics[0]["id"]] == "Notes for the first topic"
    first_notes = client.post(
        f"/api/v1/topics/{topics[0]['id']}/notes",
        headers=headers,
        json={"format_type": "structured"},
    ).json()["content"]
    second_notes = client.post(
        f"/api/v1/topics/{topics[1]['id']}/notes",
        headers=headers,
        json={"format_type": "structured"},
    ).json()["content"]
    assert "first half" in first_notes and "second half" not in first_notes
    assert "second half" in second_notes and "first half" not in second_notes
    assert client.get(
        f"/api/v1/topics/{topics[0]['id']}/scratchpad"
    ).status_code == 401

    # Generate notes & diagram
    notes = client.post(f"/api/v1/videos/{video_id}/notes", headers=headers, json={"format_type": "structured"})
    assert notes.status_code == 200
    diag = client.post(
        f"/api/v1/topics/{topics[0]['id']}/diagram", headers=headers, json={"diagram_type": "flowchart"}
    )
    assert diag.status_code == 200
    assert client.get(
        f"/api/v1/topics/{topics[0]['id']}/assets", headers=headers
    ).json()[0]["content"].startswith("flowchart")

    # Generate & submit quiz
    exam = client.post(
        f"/api/v1/videos/{video_id}/exams",
        headers=headers,
        json={"question_count": 3, "topic_id": topics[0]["id"]},
    )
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

    from types import SimpleNamespace
    from app.services import ai_service

    monkeypatch.setattr(
        ai_service,
        "get_settings",
        lambda: SimpleNamespace(AI_PROVIDER="gemini", GEMINI_API_KEY="replace-me"),
    )
    monkeypatch.setattr("app.api.v1.study.generate_learning_content", ai_service.generate_learning_content)
    missing_ai_config = client.post(
        f"/api/v1/topics/{topics[0]['id']}/notes",
        headers=headers,
        json={"format_type": "structured"},
    )
    assert missing_ai_config.status_code == 503
    assert "GEMINI_API_KEY" in missing_ai_config.json()["detail"]

    # Test automatic 30-minute segment completion and auto-unlock
    complete_res = client.post(f"/api/v1/videos/{video_id}/segments/1/complete", headers=headers)
    assert complete_res.status_code == 200
    comp_data = complete_res.json()
    assert comp_data["segments"][0]["is_completed"] is True
    assert comp_data["segments"][0]["completion_percent"] == 100.0
    assert comp_data["locked_hour"] is None  # Hour 1 unlocked automatically!
    skip_ahead = client.post(
        f"/api/v1/videos/{video_id}/segments/lock",
        headers=headers,
        json={"hour": 3},
    )
    assert skip_ahead.status_code == 409

    from app.services.transcription_service import YouTubeVideoUnavailable

    async def unavailable_video(_source_url):
        raise YouTubeVideoUnavailable("YouTube video is unavailable.")

    monkeypatch.setattr("app.api.v1.videos.transcribe_youtube", unavailable_video)
    unavailable = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://www.youtube.com/watch?v=removedvid1"},
    )
    assert unavailable.status_code == 201
    unavailable_video_id = unavailable.json()["video"]["id"]
    unavailable_job_id = unavailable.json()["job_id"]

    unavailable_record = client.get(f"/api/v1/videos/{unavailable_video_id}", headers=headers)
    assert unavailable_record.status_code == 200
    assert unavailable_record.json()["processing_status"] == "failed"
    unavailable_job = client.get(f"/api/v1/jobs/{unavailable_job_id}", headers=headers)
    assert unavailable_job.status_code == 200
    assert unavailable_job.json()["status"] == "failed"
