import asyncio
import json
import logging
import math
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import parse_qs, urlparse

import httpx


logger = logging.getLogger(__name__)


class YouTubeVideoUnavailable(RuntimeError):
    pass


class YouTubeTranscriptBlocked(RuntimeError):
    pass


class YouTubeContentUnavailable(RuntimeError):
    pass


YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}


def _is_youtube_host(host: Optional[str]) -> bool:
    return bool(host and host.lower().rstrip(".") in YOUTUBE_HOSTS)


def youtube_video_id(source_url: str) -> Optional[str]:
    parsed = urlparse(source_url)
    if not _is_youtube_host(parsed.hostname):
        return None
    if parsed.hostname and parsed.hostname.lower().rstrip(".") == "youtu.be":
        video_id = parsed.path.strip("/").split("/")[0] if parsed.path.strip("/") else ""
    else:
        video_id = parse_qs(parsed.query).get("v", [None])[0]
        if not video_id:
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 2 and parts[0] in {"embed", "shorts", "live"}:
                video_id = parts[1]
    if video_id and re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        return video_id
    return None


def _fetch_youtube_playlist(source_url: str, max_videos: int) -> Dict:
    try:
        from yt_dlp import YoutubeDL
    except ImportError as exc:
        raise RuntimeError("YouTube import dependency is not installed.") from exc

    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
        "ignoreerrors": True,
        "playlistend": max_videos,
    }
    try:
        with YoutubeDL(options) as youtube_dl:
            info = youtube_dl.extract_info(source_url, download=False)
    except Exception as exc:
        raise RuntimeError(f"Could not read YouTube playlist: {exc}") from exc

    videos = []
    for entry in info.get("entries") or []:
        if not entry or not entry.get("id"):
            continue
        availability = str(entry.get("availability") or "").lower()
        if availability in {"private", "deleted", "subscriber_only", "needs_auth"}:
            continue
        title = str(entry.get("title") or "").strip()
        if title.lower() in {"[private video]", "[deleted video]", "private video", "deleted video"}:
            continue
        videos.append({
            "id": str(entry["id"]),
            "title": str(entry.get("title") or f"YouTube Lecture ({entry['id']})"),
            "duration_seconds": math.ceil(float(entry["duration"])) if entry.get("duration") else None,
        })
    if not videos:
        raise RuntimeError("The playlist contains no available videos.")
    return {"title": str(info.get("title") or "YouTube Playlist"), "videos": videos}


async def fetch_youtube_playlist(source_url: str, max_videos: int) -> Dict:
    return await asyncio.to_thread(_fetch_youtube_playlist, source_url, max_videos)


def probe_video_duration(video_path: Path) -> Optional[int]:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError("Could not read uploaded video duration.")
    try:
        duration = float(result.stdout.strip())
    except ValueError as exc:
        raise RuntimeError("Could not read uploaded video duration.") from exc
    return math.ceil(duration) if math.isfinite(duration) and duration > 0 else None


def _fetch_youtube_segments(video_id: str) -> List[Dict]:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        from youtube_transcript_api._errors import NoTranscriptFound
        from youtube_transcript_api.proxies import WebshareProxyConfig
    except ImportError as exc:
        raise RuntimeError("YouTube transcription dependency is not installed.") from exc

    from app.core.config import get_settings

    settings = get_settings()
    proxy_config = None
    proxy_username = settings.WEBSHARE_USER.strip()
    proxy_password = settings.WEBSHARE_PASS.strip()
    if proxy_username and proxy_password:
        proxy_config = WebshareProxyConfig(
            proxy_username=proxy_username,
            proxy_password=proxy_password,
        )

    try:
        api = YouTubeTranscriptApi(proxy_config=proxy_config)
        transcripts = api.list(video_id)
        try:
            transcript = transcripts.find_transcript(["hi", "en"])
        except NoTranscriptFound:
            transcript = next(
                (item for item in transcripts if item.is_generated),
                None,
            )
        if transcript is None:
            raise RuntimeError("No Hindi, English, or auto-generated YouTube transcript is available.")
        entries = transcript.fetch()
    except Exception as exc:
        from youtube_transcript_api._errors import VideoUnavailable

        if isinstance(exc, VideoUnavailable):
            raise YouTubeVideoUnavailable("YouTube video is unavailable.") from exc
        raise RuntimeError(f"YouTube transcript unavailable: {exc}") from exc

    segments = []
    for index, entry in enumerate(entries):
        if hasattr(entry, "text"):
            text = entry.text
            start = float(entry.start)
            duration = float(entry.duration)
        else:
            text = entry["text"]
            start = float(entry["start"])
            duration = float(entry.get("duration", 0))
        segments.append({
            "sequence_no": index,
            "start_seconds": start,
            "end_seconds": start + max(duration, 0.1),
            "text": str(text).strip(),
            "confidence": 0.95,
        })
    return [segment for segment in segments if segment["text"]]


def _transcribe_youtube_with_gemini(source_url: str) -> List[Dict]:
    from app.core.config import get_settings

    settings = get_settings()
    if not settings.GEMINI_API_KEY.strip():
        raise YouTubeContentUnavailable(
            "YouTube captions were unavailable and Gemini is not configured. Set GEMINI_API_KEY."
        )

    prompt = (
        "Transcribe the spoken content of this YouTube lecture. Return only a JSON object with a "
        "'segments' array containing 'start_seconds', 'end_seconds', and 'text' for each segment. "
        "Use chronological, non-overlapping timestamps in seconds. Do not summarize, invent speech, "
        "or include markdown fences."
    )
    try:
        from google import genai
        from google.genai import types

        response = genai.Client(api_key=settings.GEMINI_API_KEY).models.generate_content(
            model=settings.GEMINI_MODEL,
            contents=[
                types.Part.from_uri(file_uri=source_url, mime_type="video/*"),
                prompt,
            ],
        )
        text = str(response.text or "").strip()
        if not text:
            raise RuntimeError("Gemini returned an empty transcript.")
        return _parse_gemini_transcript(text, None)
    except Exception as exc:
        raise YouTubeContentUnavailable(
            "YouTube captions were unavailable and Gemini could not process the video. Please try again later."
        ) from exc


async def transcribe_youtube(source_url: str) -> List[Dict]:
    video_id = youtube_video_id(source_url)
    if not video_id:
        raise RuntimeError("Invalid YouTube lecture URL.")
    try:
        return await asyncio.to_thread(_fetch_youtube_segments, video_id)
    except Exception as exc:
        logger.warning("YouTube caption extraction failed for video %s; trying Gemini fallback.", video_id)
        return await asyncio.to_thread(_transcribe_youtube_with_gemini, source_url)


def _parse_gemini_transcript(response_text: str, duration: Optional[int]) -> List[Dict]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", response_text.strip(), flags=re.IGNORECASE)
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise RuntimeError("Gemini returned an invalid transcript response.") from exc

    raw_segments = payload.get("segments") if isinstance(payload, dict) else None
    if not isinstance(raw_segments, list):
        raise RuntimeError("Gemini returned no timestamped transcript.")

    segments = []
    previous_end = 0.0
    for entry in raw_segments:
        if not isinstance(entry, dict):
            raise RuntimeError("Gemini returned an invalid transcript segment.")
        try:
            start = float(entry["start_seconds"])
            end = float(entry["end_seconds"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError("Gemini returned invalid transcript timestamps.") from exc
        text = str(entry.get("text") or "").strip()
        if (
            not text
            or not math.isfinite(start)
            or not math.isfinite(end)
            or start < previous_end
            or start < 0
            or end <= start
            or (duration is not None and end > duration + 2)
        ):
            raise RuntimeError("Gemini returned invalid or out-of-order transcript segments.")
        segments.append({
            "sequence_no": len(segments),
            "start_seconds": start,
            "end_seconds": end,
            "text": text,
            "confidence": 0.95,
        })
        previous_end = end
    if not segments:
        raise RuntimeError("Gemini returned no lecture transcript.")
    return segments


def _transcribe_audio_with_gemini(
    audio_path: Path,
    api_key: str,
    model: str,
    duration: Optional[int],
) -> List[Dict]:
    from google import genai

    client = genai.Client(api_key=api_key)
    uploaded_file = client.files.upload(file=str(audio_path))
    try:
        response = client.models.generate_content(
            model=model,
            contents=[
                uploaded_file,
                (
                    "Transcribe this lecture audio verbatim. Return only a JSON object with a "
                    "'segments' array. Each item must have 'start_seconds', 'end_seconds', and "
                    "'text'. Use timestamps in seconds from the beginning of the audio, in "
                    "chronological order, with no overlapping segments. Do not summarize or "
                    "invent speech, and do not include markdown fences."
                ),
            ],
        )
        text = str(response.text or "").strip()
        if not text:
            raise RuntimeError("Gemini returned an empty transcript.")
        return _parse_gemini_transcript(text, duration)
    finally:
        try:
            client.files.delete(name=uploaded_file.name)
        except Exception:
            logger.warning("Could not remove temporary Gemini audio file %s.", uploaded_file.name)


async def transcribe_uploaded_video(
    video_path: Path,
    api_key: str,
    gemini_api_key: str = "",
    gemini_model: str = "gemini-2.5-flash",
    duration_seconds: Optional[int] = None,
    provider: str = "auto",
) -> List[Dict]:
    selected_provider = provider.strip().lower()
    if selected_provider in {"auto", "youtube_api"}:
        selected_provider = "openai" if api_key else "gemini"
    elif selected_provider == "openai_whisper":
        selected_provider = "openai"
    if selected_provider not in {"openai", "gemini"}:
        raise RuntimeError("TRANSCRIPTION_PROVIDER must be auto, openai, or gemini.")
    if selected_provider == "openai" and not api_key:
        raise RuntimeError("OPENAI_API_KEY is required for uploaded-video transcription.")
    if selected_provider == "gemini" and not gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required for uploaded-video transcription.")
    if not video_path.exists():
        raise RuntimeError("Uploaded video file is missing.")

    import subprocess

    with tempfile.TemporaryDirectory(prefix="pathzeo-transcribe-") as temp_dir:
        audio_path = Path(temp_dir) / "lecture.mp3"
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-b:a",
            "64k",
            str(audio_path),
        ]
        result = await asyncio.to_thread(
            subprocess.run,
            command,
            capture_output=True,
            text=True,
            timeout=600,
        )
        if result.returncode != 0:
            raise RuntimeError("Could not extract lecture audio with ffmpeg.")

        if selected_provider == "gemini":
            return await asyncio.to_thread(
                _transcribe_audio_with_gemini,
                audio_path,
                gemini_api_key,
                gemini_model,
                duration_seconds,
            )

        async with httpx.AsyncClient(timeout=600.0) as client:
            with audio_path.open("rb") as audio_file:
                response = await client.post(
                    "https://api.openai.com/v1/audio/transcriptions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    data={"model": "whisper-1", "response_format": "verbose_json", "timestamp_granularities[]": "segment"},
                    files={"file": (audio_path.name, audio_file, "audio/mpeg")},
                )
        if response.status_code >= 400:
            raise RuntimeError(f"Whisper transcription failed with HTTP {response.status_code}.")

        payload = response.json()
        segments = []
        raw_segments = payload.get("segments") or []
        if raw_segments:
            for index, segment in enumerate(raw_segments):
                text = str(segment.get("text") or "").strip()
                if text:
                    segments.append({
                        "sequence_no": index,
                        "start_seconds": float(segment.get("start") or 0),
                        "end_seconds": float(segment.get("end") or 0),
                        "text": text,
                        "confidence": 0.95,
                    })
        elif str(payload.get("text") or "").strip():
            segments.append({
                "sequence_no": 0,
                "start_seconds": 0,
                "end_seconds": float(payload.get("duration") or 0),
                "text": payload["text"].strip(),
                "confidence": 0.95,
            })
        if not segments:
            raise RuntimeError("The transcription provider returned no lecture text.")
        return segments
