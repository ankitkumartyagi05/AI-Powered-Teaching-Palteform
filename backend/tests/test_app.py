import os
import json
import io
import asyncio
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
from auth_helpers import register_verified


def test_youtube_short_link_with_share_query_parses_video_id():
    from app.services.transcription_service import youtube_video_id

    assert youtube_video_id(
        "https://youtu.be/qQEigNVHlX8?si=MF7Su35V8cm49C1T"
    ) == "qQEigNVHlX8"


def test_ai_topic_outline_parser_rejects_bad_timestamps():
    from app.services.ai_service import AIProviderError, parse_topic_outline

    valid = json.dumps({
        "topics": [{
            "title": "Core idea",
            "summary": "The transcript introduces the core idea.",
            "start_seconds": 0,
            "end_seconds": 30,
        }]
    })
    assert parse_topic_outline(valid, 0, 60)[0]["title"] == "Core idea"

    invalid = json.dumps({
        "topics": [{
            "title": "Out of range",
            "summary": "This timestamp is outside the current study session.",
            "start_seconds": 30,
            "end_seconds": 90,
        }]
    })
    with pytest.raises(AIProviderError, match="out-of-order topic"):
        parse_topic_outline(invalid, 0, 60)
    invalid_number = json.dumps({
        "topics": [{
            "title": "Invalid time",
            "summary": "The timestamp is not finite.",
            "start_seconds": float("nan"),
            "end_seconds": 30,
        }]
    })
    with pytest.raises(AIProviderError, match="out-of-order topic"):
        parse_topic_outline(invalid_number, 0, 60)


def test_gemini_audio_transcription_returns_timestamped_segments_and_cleans_up(
    monkeypatch, tmp_path
):
    from types import SimpleNamespace

    from google import genai

    from app.services.transcription_service import _transcribe_audio_with_gemini

    deleted_files = []
    uploaded_file = SimpleNamespace(name="files/test-audio")

    class FakeFiles:
        def upload(self, *, file):
            assert file.endswith("lecture.mp3")
            return uploaded_file

        def delete(self, *, name):
            deleted_files.append(name)

    class FakeModels:
        def generate_content(self, *, model, contents):
            assert model == "gemini-2.5-flash"
            assert contents[0] is uploaded_file
            return SimpleNamespace(text=json.dumps({
                "segments": [{
                    "start_seconds": 0,
                    "end_seconds": 12,
                    "text": "The lecture starts here.",
                }]
            }))

    class FakeClient:
        def __init__(self, *, api_key):
            assert api_key == "test-key"
            self.files = FakeFiles()
            self.models = FakeModels()

    monkeypatch.setattr(genai, "Client", FakeClient)
    audio_path = tmp_path / "lecture.mp3"
    audio_path.write_bytes(b"audio")

    segments = _transcribe_audio_with_gemini(
        audio_path,
        "test-key",
        "gemini-2.5-flash",
        60,
    )

    assert segments == [{
        "sequence_no": 0,
        "start_seconds": 0.0,
        "end_seconds": 12.0,
        "text": "The lecture starts here.",
        "confidence": 0.95,
    }]
    assert deleted_files == ["files/test-audio"]


@pytest.mark.asyncio
async def test_uploaded_video_uses_gemini_when_openai_key_is_unset(monkeypatch, tmp_path):
    import subprocess
    from types import SimpleNamespace

    from app.services import transcription_service

    video_path = tmp_path / "lecture.mp4"
    video_path.write_bytes(b"video")
    expected_segments = [{
        "sequence_no": 0,
        "start_seconds": 0,
        "end_seconds": 10,
        "text": "Lecture content.",
        "confidence": 0.95,
    }]

    async def fake_to_thread(function, *args, **kwargs):
        if function is subprocess.run:
            Path(args[0][-1]).write_bytes(b"audio")
            return SimpleNamespace(returncode=0)
        assert function is transcription_service._transcribe_audio_with_gemini
        assert args[1:4] == ("gemini-key", "gemini-2.5-flash", 10)
        return expected_segments

    monkeypatch.setattr(transcription_service.asyncio, "to_thread", fake_to_thread)
    segments = await transcription_service.transcribe_uploaded_video(
        video_path,
        api_key="",
        gemini_api_key="gemini-key",
        gemini_model="gemini-2.5-flash",
        duration_seconds=10,
        provider="youtube_api",
    )

    assert segments == expected_segments


@pytest.mark.asyncio
async def test_topic_generation_falls_back_without_gemini(monkeypatch):
    from app.api.v1.videos import _generate_topic_outlines
    from app.models.entities import Video
    from app.services.ai_service import AIConfigurationError

    def unavailable_ai(*_args):
        raise AIConfigurationError("AI is not configured.")

    monkeypatch.setattr("app.api.v1.videos.generate_learning_content", unavailable_ai)
    video = Video(
        id="video-id",
        user_id="user-id",
        source_type="youtube",
        title="Fallback lecture",
        processing_status="processing",
    )
    segments = [{
        "sequence_no": 0,
        "start_seconds": 0,
        "end_seconds": 300,
        "text": "A usable transcript.",
        "confidence": 0.95,
    }]

    outlines = await _generate_topic_outlines(video, segments, 300)

    assert len(outlines) == 1
    assert outlines[0]["title"] == "Fallback lecture - Study Session 1"
    assert outlines[0]["summary"] == "A usable transcript."


@pytest.mark.asyncio
async def test_youtube_transcript_uses_preferred_language_and_webshare_proxy(monkeypatch):
    from types import SimpleNamespace

    from youtube_transcript_api import YouTubeTranscriptApi

    from app.core import config
    from app.services.transcription_service import transcribe_youtube

    selected = SimpleNamespace(
        fetch=lambda: [
            SimpleNamespace(text="  Hindi caption.  ", start=0, duration=2),
        ],
    )

    class FakeTranscriptList:
        def find_transcript(self, languages):
            assert languages == ["hi", "en"]
            return selected

    class FakeTranscriptApi:
        def __init__(self, *, proxy_config):
            assert proxy_config.proxy_username == "proxy-user"
            assert proxy_config.proxy_password == "proxy-pass"

        def list(self, _video_id):
            return FakeTranscriptList()

    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(
        WEBSHARE_USER="proxy-user",
        WEBSHARE_PASS="proxy-pass",
    ))
    monkeypatch.setattr(YouTubeTranscriptApi, "__init__", FakeTranscriptApi.__init__)
    monkeypatch.setattr(YouTubeTranscriptApi, "list", FakeTranscriptApi.list)

    segments = await transcribe_youtube("https://www.youtube.com/shorts/qQEigNVHlX8")

    assert segments == [{
        "sequence_no": 0,
        "start_seconds": 0.0,
        "end_seconds": 2.0,
        "text": "Hindi caption.",
        "confidence": 0.95,
    }]


@pytest.mark.asyncio
async def test_youtube_transcript_uses_any_auto_generated_language(monkeypatch):
    from types import SimpleNamespace

    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api._errors import NoTranscriptFound

    from app.core import config
    from app.services.transcription_service import transcribe_youtube

    auto_transcript = SimpleNamespace(
        is_generated=True,
        fetch=lambda: [
            SimpleNamespace(text="  Auto-generated caption. ", start=3, duration=4),
        ],
    )

    class FakeTranscriptList:
        def find_transcript(self, languages):
            raise NoTranscriptFound("qQEigNVHlX8", languages, self)

        def __iter__(self):
            return iter([auto_transcript])

    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(
        WEBSHARE_USER="",
        WEBSHARE_PASS="",
    ))
    monkeypatch.setattr(YouTubeTranscriptApi, "list", lambda *_args: FakeTranscriptList())

    segments = await transcribe_youtube("https://youtu.be/qQEigNVHlX8")

    assert segments[0]["text"] == "Auto-generated caption."
    assert segments[0]["start_seconds"] == 3


@pytest.mark.asyncio
async def test_youtube_transcript_falls_back_to_gemini_video_uri(monkeypatch):
    from types import SimpleNamespace

    from google.genai import types
    from youtube_transcript_api import YouTubeTranscriptApi

    from app.core import config
    from app.services import transcription_service

    requested_uri = {}

    def fake_from_uri(*, file_uri, mime_type):
        requested_uri.update(file_uri=file_uri, mime_type=mime_type)
        return "youtube-video-part"

    class FakeModels:
        def generate_content(self, *, model, contents):
            assert model == "gemini-2.5-flash"
            assert contents[0] == "youtube-video-part"
            return SimpleNamespace(text=json.dumps({
                "segments": [{
                    "start_seconds": 0,
                    "end_seconds": 5,
                    "text": "Gemini fallback transcript.",
                }]
            }))

    class FakeClient:
        def __init__(self, *, api_key):
            assert api_key == "gemini-test-key"
            self.models = FakeModels()

    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(
        WEBSHARE_USER="",
        WEBSHARE_PASS="",
        GEMINI_API_KEY="gemini-test-key",
        GEMINI_MODEL="gemini-2.5-flash",
    ))
    monkeypatch.setattr(YouTubeTranscriptApi, "list", lambda *_args: (_ for _ in ()).throw(
        RuntimeError("captions unavailable")
    ))
    monkeypatch.setattr(types.Part, "from_uri", fake_from_uri)
    monkeypatch.setattr("google.genai.Client", FakeClient)

    youtube_url = "https://youtu.be/qQEigNVHlX8?feature=shared"
    segments = await transcription_service.transcribe_youtube(youtube_url)

    assert requested_uri == {"file_uri": youtube_url, "mime_type": "video/*"}
    assert segments[0]["text"] == "Gemini fallback transcript."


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


def test_admin_feedback_review_and_message_replies_email_users(client: TestClient, monkeypatch):
    email = "community_reply@example.com"
    register_verified(
        client,
        email,
        password="StrongPassword123!",
        display_name="Community Learner",
    )
    from app.core.database import AsyncSessionLocal
    from app.models import User
    from sqlalchemy import select

    async def promote_user():
        async with AsyncSessionLocal() as db:
            user = (await db.execute(select(User).where(User.email == email))).scalar_one()
            user.role = "admin"
            await db.commit()

    asyncio.run(promote_user())
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    review_response = client.post(
        "/api/v1/reviews",
        headers=headers,
        json={
            "rating": 4,
            "title": "Helpful workspace",
            "comment": "The lecture tools helped me study.",
        },
    )
    assert review_response.status_code == 201
    review_id = review_response.json()["id"]

    feedback_response = client.post(
        "/api/v1/feedback",
        json={
            "sender_name": "Feedback Sender",
            "sender_email": email,
            "subject": "Feature feedback",
            "message": "Please keep improving the study features.",
        },
    )
    assert feedback_response.status_code == 201
    feedback_id = feedback_response.json()["id"]

    message_response = client.post(
        "/api/v1/messages",
        headers=headers,
        json={"subject": "Help request", "body": "I need help with the player."},
    )
    assert message_response.status_code == 201
    message_id = message_response.json()["id"]

    initial_email_count = len(get_mock_sent_emails())
    review_reply = client.patch(
        f"/api/v1/admin/reviews/{review_id}",
        headers=headers,
        json={"admin_reply": "Thanks for sharing your rating."},
    )
    assert review_reply.status_code == 200
    feedback_reply = client.patch(
        f"/api/v1/admin/feedback/{feedback_id}",
        headers=headers,
        json={"response": "Thank you. We have recorded your feedback."},
    )
    assert feedback_reply.status_code == 200
    message_reply = client.post(
        f"/api/v1/admin/messages/{message_id}/reply",
        headers=headers,
        json={"body": "Try refreshing the player page."},
    )
    assert message_reply.status_code == 200

    sent = get_mock_sent_emails()[initial_email_count:]
    assert len(sent) == 3
    assert all(item["to"] == email for item in sent)
    assert any("rating" in item["text"].lower() or "review" in item["text"].lower() for item in sent)
    assert any("feedback" in item["text"].lower() for item in sent)
    assert any("support message" in item["text"].lower() for item in sent)

    from app.services.email_service import EmailDeliveryError

    async def email_failure(*_args, **_kwargs):
        raise EmailDeliveryError("email unavailable")

    monkeypatch.setattr("app.api.v1.admin.send_community_response_email", email_failure)
    failed_delivery = client.patch(
        f"/api/v1/admin/feedback/{feedback_id}",
        headers=headers,
        json={"response": "This response is saved but mail delivery failed."},
    )
    assert failed_delivery.status_code == 503
    feedback_items = client.get("/api/v1/admin/feedback", headers=headers).json()
    assert next(item for item in feedback_items if item["id"] == feedback_id)["admin_notes"] == (
        "This response is saved but mail delivery failed."
    )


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
        if "30-minute lecture window" in instruction:
            timestamps = re.findall(r"\[([\d.]+)-([\d.]+)\]", source_text)
            assert timestamps
            start_seconds = float(timestamps[0][0])
            end_seconds = float(timestamps[-1][1])
            return json.dumps({
                "topics": [{
                    "title": f"AI topic {int(start_seconds // 1800) + 1}",
                    "summary": source_text,
                    "start_seconds": start_seconds,
                    "end_seconds": end_seconds,
                }]
            })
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

    monkeypatch.setattr("app.api.v1.videos.generate_learning_content", fake_ai)

    from app.services.youtube_analysis_service import YouTubeAnalysisUnavailable

    async def metadata_test_video(source_url):
        if "unavailable" in source_url:
            raise YouTubeAnalysisUnavailable("This YouTube video is private, removed, or unavailable.")
        duration = 90 if "shortclipid" in source_url else 5400
        chapters = []
        if "chapters123" in source_url:
            duration = 900
            chapters = [
                {"title": "Core chapter", "summary": "Core chapter", "start_seconds": 0, "end_seconds": 900}
            ]
        return {
            "title": "Test YouTube Lecture",
            "description": "A test lecture description.",
            "channel_name": "Test Channel",
            "thumbnail_url": "https://i.ytimg.com/vi/test/hqdefault.jpg",
            "duration_seconds": duration,
            "chapters": chapters,
            "captions_info": {"available": True, "manual_languages": ["en"], "automatic_languages": []},
        }

    async def captions_test_video(source_url):
        if "blockedvid1" in source_url or "chapters123" in source_url:
            return []
        return await transcribe_test_video(source_url)

    async def extract_test_topics(metadata, caption_segments):
        if not caption_segments:
            if not metadata["chapters"]:
                raise YouTubeAnalysisUnavailable("No accessible chapters or captions.")
            return {
                "source": "chapters",
                "topics": [
                    {
                        **chapter,
                        "key_concepts": [],
                        "details": {},
                        "subtopics": [],
                    }
                    for chapter in metadata["chapters"]
                ],
            }
        grouped = {}
        for segment in caption_segments:
            window = int(float(segment["start_seconds"]) // 1800)
            grouped.setdefault(window, []).append(segment)
        return {
            "source": "captions",
            "topics": [
                {
                    "title": f"AI topic {index + 1}",
                    "summary": " ".join(segment["text"] for segment in window_segments),
                    "start_seconds": float(window_segments[0]["start_seconds"]),
                    "end_seconds": float(window_segments[-1]["end_seconds"]),
                    "key_concepts": ["Test concept"],
                    "details": {},
                    "subtopics": [],
                }
                for index, window_segments in sorted(grouped.items())
            ],
        }

    monkeypatch.setattr("app.api.v1.videos.fetch_youtube_metadata", metadata_test_video)
    monkeypatch.setattr("app.api.v1.videos.fetch_optional_youtube_captions", captions_test_video)
    monkeypatch.setattr("app.api.v1.videos.extract_youtube_topics", extract_test_topics)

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
    empty_sessions = client.get(
        f"/api/v1/videos/{upload_session['video_id']}/segments",
        headers=headers,
    )
    assert empty_sessions.status_code == 200
    assert empty_sessions.json()["segments"] == []
    assert empty_sessions.json()["locked_hour"] is None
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
    playback_ticket = client.get(
        f"/api/v1/videos/{upload_session['video_id']}/playback",
        headers=headers,
    )
    assert playback_ticket.status_code == 200
    stream_token = playback_ticket.json()["stream_token"]
    ranged_stream = client.get(
        f"/api/v1/videos/{upload_session['video_id']}/stream?token={stream_token}",
        headers={"Range": "bytes=0-4"},
    )
    assert ranged_stream.status_code == 206
    assert ranged_stream.content == b"video"

    yt = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://youtu.be/UtYNgg3h-2M?si=8O-eI44O5FWrXWVE"},
    )
    assert yt.status_code == 201
    assert yt.json()["video"]["processing_status"] == "processing"
    assert "saved" in yt.json()["message"].lower()
    video_id = yt.json()["video"]["id"]

    duplicate_yt = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://www.youtube.com/watch?v=UtYNgg3h-2M"},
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

    chapter_video = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://youtu.be/chapters123"},
    )
    assert chapter_video.status_code == 201
    chapter_video_id = chapter_video.json()["video"]["id"]
    chapter_video_data = client.get(
        f"/api/v1/videos/{chapter_video_id}", headers=headers
    ).json()
    assert chapter_video_data["processing_status"] == "ready"
    assert chapter_video_data["analysis_source"] == "chapters"
    assert chapter_video_data["channel_name"] == "Test Channel"
    assert client.get(
        f"/api/v1/videos/{chapter_video_id}/transcript", headers=headers
    ).json()["segments"] == []
    chapter_topics = client.get(
        f"/api/v1/videos/{chapter_video_id}/topics", headers=headers
    ).json()
    assert len(chapter_topics) == 1
    chapter_notes = client.post(
        f"/api/v1/topics/{chapter_topics[0]['id']}/notes",
        headers=headers,
        json={"format_type": "structured"},
    )
    assert chapter_notes.status_code == 200
    assert "Core chapter" in chapter_notes.json()["content"]
    chapter_quiz = client.post(
        f"/api/v1/videos/{chapter_video_id}/exams",
        headers=headers,
        json={"question_count": 1, "topic_ids": [chapter_topics[0]["id"]]},
    )
    assert chapter_quiz.status_code == 200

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
    assert all(topic["title"].startswith("AI topic ") for topic in topics)
    selected_ids = [topic["id"] for topic in topics[:2]]
    selection = client.put(
        f"/api/v1/videos/{video_id}/topic-selection",
        headers=headers,
        json={"topic_ids": selected_ids},
    )
    assert selection.status_code == 200
    assert client.get(
        f"/api/v1/videos/{video_id}/topic-selection", headers=headers
    ).json()["topic_ids"] == selected_ids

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
    multi_notes = client.post(
        f"/api/v1/topics/{topics[0]['id']}/notes",
        headers=headers,
        json={"format_type": "structured", "topic_ids": selected_ids},
    )
    assert multi_notes.status_code == 200
    assert "first half" in multi_notes.json()["content"]
    assert "second half" in multi_notes.json()["content"]
    assert "first half" in first_notes and "second half" not in first_notes
    assert "second half" in second_notes and "first half" not in second_notes
    saved_assets = client.get(
        f"/api/v1/topics/{topics[0]['id']}/assets",
        headers=headers,
    ).json()
    assert any(asset["asset_type"] == "notes" and asset["content"] == first_notes for asset in saved_assets)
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

    # A client-reported 100% without playback or explicit completion is not enough.
    forged_completion = client.put(
        f"/api/v1/topics/{topics[0]['id']}/progress",
        headers=headers,
        json={
            "watched_seconds": 0,
            "completion_percent": 100,
            "completed_manually": False,
            "last_position_seconds": int(topics[0]["start_seconds"]),
        },
    )
    assert forged_completion.status_code == 200
    assert forged_completion.json()["completion_percent"] == 0

    # A session cannot be completed by playback duration or by skipping its topics.
    incomplete = client.post(f"/api/v1/videos/{video_id}/segments/1/complete", headers=headers)
    assert incomplete.status_code == 409
    future_topic = client.put(
        f"/api/v1/topics/{topics[1]['id']}/progress",
        headers=headers,
        json={
            "watched_seconds": 0,
            "completion_percent": 100,
            "completed_manually": True,
            "last_position_seconds": int(topics[1]["end_seconds"]),
        },
    )
    assert future_topic.status_code == 409

    # Completing each topic unlocks the next session; repeating completion is safe.
    first_topic_done = client.put(
        f"/api/v1/topics/{topics[0]['id']}/progress",
        headers=headers,
        json={
            "watched_seconds": 0,
            "completion_percent": 100,
            "completed_manually": True,
            "last_position_seconds": int(topics[0]["end_seconds"]),
        },
    )
    assert first_topic_done.status_code == 200
    complete_res = client.post(f"/api/v1/videos/{video_id}/segments/1/complete", headers=headers)
    assert complete_res.status_code == 200
    comp_data = complete_res.json()
    assert comp_data["segments"][0]["is_completed"] is True
    assert comp_data["segments"][0]["completion_percent"] == 100.0
    assert comp_data["locked_hour"] == 2
    duplicate_complete = client.post(
        f"/api/v1/videos/{video_id}/segments/1/complete",
        headers=headers,
    )
    assert duplicate_complete.status_code == 200
    assert duplicate_complete.json()["locked_hour"] == 2
    skip_ahead = client.post(
        f"/api/v1/videos/{video_id}/segments/lock",
        headers=headers,
        json={"hour": 3},
    )
    assert skip_ahead.status_code == 409
    second_topic_done = client.put(
        f"/api/v1/topics/{topics[1]['id']}/progress",
        headers=headers,
        json={
            "watched_seconds": 0,
            "completion_percent": 100,
            "completed_manually": True,
            "last_position_seconds": int(topics[1]["end_seconds"]),
        },
    )
    assert second_topic_done.status_code == 200
    second_complete = client.post(
        f"/api/v1/videos/{video_id}/segments/2/complete",
        headers=headers,
    )
    assert second_complete.status_code == 200
    assert second_complete.json()["locked_hour"] == 3
    final_topic_done = client.put(
        f"/api/v1/topics/{topics[2]['id']}/progress",
        headers=headers,
        json={
            "watched_seconds": 0,
            "completion_percent": 100,
            "completed_manually": True,
            "last_position_seconds": int(topics[2]["end_seconds"]),
        },
    )
    assert final_topic_done.status_code == 200
    final_complete = client.post(
        f"/api/v1/videos/{video_id}/segments/3/complete",
        headers=headers,
    )
    assert final_complete.status_code == 200
    assert final_complete.json()["locked_hour"] is None
    assert final_complete.json()["lecture_completion_percent"] == 100.0

    async def unavailable_video(_source_url):
        if "blockedvid1" in _source_url:
            raise YouTubeAnalysisUnavailable("No accessible chapters or captions.")
        raise YouTubeAnalysisUnavailable("This YouTube video is private, removed, or unavailable.")

    monkeypatch.setattr("app.api.v1.videos.fetch_youtube_metadata", unavailable_video)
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
    assert "private, removed, or unavailable" in unavailable_record.json()["processing_error"]
    unavailable_job = client.get(f"/api/v1/jobs/{unavailable_job_id}", headers=headers)
    assert unavailable_job.status_code == 200
    assert unavailable_job.json()["status"] == "failed"

    blocked = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://youtu.be/blockedvid1"},
    )
    assert blocked.status_code == 201
    blocked_video = client.get(
        f"/api/v1/videos/{blocked.json()['video']['id']}",
        headers=headers,
    )
    assert "chapters or captions" in blocked_video.json()["processing_error"]

    monkeypatch.setattr("app.api.v1.videos.fetch_youtube_metadata", metadata_test_video)
    monkeypatch.setattr("app.api.v1.videos.fetch_optional_youtube_captions", captions_test_video)
    monkeypatch.setattr("app.api.v1.videos.extract_youtube_topics", extract_test_topics)
    retried = client.post(
        "/api/v1/videos/youtube",
        headers=headers,
        json={"url": "https://youtu.be/removedvid1"},
    )
    assert retried.status_code == 201
    assert retried.json()["duplicate"] is True
    assert retried.json()["video"]["id"] == unavailable_video_id
    assert client.get(
        f"/api/v1/videos/{unavailable_video_id}", headers=headers
    ).json()["processing_status"] == "ready"
