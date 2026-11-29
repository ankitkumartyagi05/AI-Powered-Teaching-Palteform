import asyncio
import math
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional
from urllib.parse import parse_qs, urlparse

import httpx


class YouTubeVideoUnavailable(RuntimeError):
    pass


class YouTubeTranscriptBlocked(RuntimeError):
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


def _fetch_youtube_video_info(source_url: str) -> Dict:
    try:
        from yt_dlp import YoutubeDL
    except ImportError as exc:
        raise RuntimeError("YouTube import dependency is not installed.") from exc

    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
    }
    try:
        with YoutubeDL(options) as youtube_dl:
            info = youtube_dl.extract_info(source_url, download=False)
    except Exception as exc:
        raise RuntimeError(f"Could not read YouTube video details: {exc}") from exc

    return {
        "title": str(info.get("title") or "").strip(),
        "duration_seconds": math.ceil(float(info["duration"])) if info.get("duration") else None,
    }


async def fetch_youtube_video_info(source_url: str) -> Dict:
    return await asyncio.to_thread(_fetch_youtube_video_info, source_url)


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
        from youtube_transcript_api._errors import RequestBlocked, VideoUnavailable
    except ImportError as exc:
        raise RuntimeError("YouTube transcription dependency is not installed.") from exc

    try:
        api = YouTubeTranscriptApi()
        try:
            entries = api.fetch(video_id, languages=["en", "hi"])
        except (AttributeError, TypeError):
            entries = YouTubeTranscriptApi().get_transcript(video_id, languages=["en", "hi"])
    except VideoUnavailable as exc:
        raise YouTubeVideoUnavailable("YouTube video is unavailable.") from exc
    except Exception as exc:
        if isinstance(exc, RequestBlocked):
            raise YouTubeTranscriptBlocked(
                "YouTube blocked transcript access from this server; upload the video instead."
            ) from exc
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


async def transcribe_youtube(source_url: str) -> List[Dict]:
    video_id = youtube_video_id(source_url)
    if not video_id:
        raise RuntimeError("Invalid YouTube lecture URL.")
    return await asyncio.to_thread(_fetch_youtube_segments, video_id)


async def transcribe_uploaded_video(video_path: Path, api_key: str) -> List[Dict]:
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required for uploaded-video transcription.")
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
