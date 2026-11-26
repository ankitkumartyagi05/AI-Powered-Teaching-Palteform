import asyncio
import tempfile
from pathlib import Path
from typing import Dict, List, Optional

import httpx


class YouTubeVideoUnavailable(RuntimeError):
    pass


def youtube_video_id(source_url: str) -> Optional[str]:
    from urllib.parse import parse_qs, urlparse

    parsed = urlparse(source_url)
    if "youtu.be" in parsed.netloc:
        return parsed.path.strip("/").split("/")[0] or None
    if "youtube" in parsed.netloc:
        return parse_qs(parsed.query).get("v", [None])[0]
    return None


def _fetch_youtube_segments(video_id: str) -> List[Dict]:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        from youtube_transcript_api._errors import VideoUnavailable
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
