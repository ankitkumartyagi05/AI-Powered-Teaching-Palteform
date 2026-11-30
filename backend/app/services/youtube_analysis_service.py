import asyncio
import json
import logging
import math
import re
from typing import Any, Dict, List, Optional

from app.services.ai_service import (
    AIConfigurationError,
    AIProviderError,
    generate_learning_content,
)
from app.services.transcription_service import _fetch_youtube_segments, youtube_video_id

logger = logging.getLogger(__name__)
_ANALYSIS_WINDOW_SECONDS = 1800


class YouTubeAnalysisUnavailable(RuntimeError):
    pass


def _chapter_rows(info: Dict[str, Any], duration: Optional[int]) -> List[Dict[str, Any]]:
    raw_chapters = info.get("chapters") or []
    chapters = []
    for raw in raw_chapters:
        if not isinstance(raw, dict):
            continue
        try:
            start = float(raw["start_time"])
            end = float(raw.get("end_time") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        title = str(raw.get("title") or "").strip()
        if not title or not math.isfinite(start) or start < 0:
            continue
        if duration:
            end = min(end or duration, duration)
        if end <= start:
            continue
        chapters.append({"title": title[:240], "summary": title, "start_seconds": start, "end_seconds": end})
    chapters.sort(key=lambda item: item["start_seconds"])
    for index, chapter in enumerate(chapters):
        if index + 1 < len(chapters):
            chapter["end_seconds"] = min(chapter["end_seconds"], chapters[index + 1]["start_seconds"])
    return [chapter for chapter in chapters if chapter["end_seconds"] > chapter["start_seconds"]]


def _caption_languages(info: Dict[str, Any]) -> Dict[str, Any]:
    manual = info.get("subtitles") or {}
    automatic = info.get("automatic_captions") or {}
    return {
        "available": bool(manual or automatic),
        "manual_languages": sorted(str(language) for language in manual),
        "automatic_languages": sorted(str(language) for language in automatic),
    }


def _fetch_metadata(source_url: str) -> Dict[str, Any]:
    try:
        from yt_dlp import YoutubeDL
    except ImportError as exc:
        raise YouTubeAnalysisUnavailable("YouTube import dependency is not installed.") from exc

    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 20,
        "extractor_retries": 1,
    }
    try:
        with YoutubeDL(options) as youtube_dl:
            info = youtube_dl.extract_info(source_url, download=False)
    except Exception as exc:
        message = str(exc).lower()
        if any(value in message for value in ("private video", "video unavailable", "removed by the uploader")):
            raise YouTubeAnalysisUnavailable(
                "This YouTube video is private, restricted, removed, or unavailable."
            ) from exc
        raise YouTubeAnalysisUnavailable(
            "YouTube metadata could not be fetched. Check the URL and retry later."
        ) from exc
    if not isinstance(info, dict) or not info.get("id"):
        raise YouTubeAnalysisUnavailable("YouTube did not return usable video metadata.")

    raw_duration = info.get("duration")
    try:
        duration = math.ceil(float(raw_duration)) if raw_duration is not None else None
    except (TypeError, ValueError):
        duration = None
    if duration is not None and (not math.isfinite(duration) or duration <= 0):
        duration = None
    return {
        "title": str(info.get("title") or f"YouTube Lecture ({info['id']})")[:500],
        "description": str(info.get("description") or "")[:50000],
        "channel_name": str(info.get("channel") or info.get("uploader") or "")[:240],
        "thumbnail_url": str(info.get("thumbnail") or "")[:2048] or None,
        "duration_seconds": duration,
        "chapters": _chapter_rows(info, duration),
        "captions_info": _caption_languages(info),
    }


async def fetch_youtube_metadata(source_url: str) -> Dict[str, Any]:
    if not youtube_video_id(source_url):
        raise YouTubeAnalysisUnavailable("Please enter a valid YouTube video URL.")
    return await asyncio.to_thread(_fetch_metadata, source_url)


async def fetch_optional_youtube_captions(video_id: str) -> List[Dict[str, Any]]:
    try:
        return await asyncio.to_thread(_fetch_youtube_segments, video_id)
    except Exception as exc:
        logger.info("Optional YouTube captions unavailable for %s: %s", video_id, exc)
        return []


def _parse_topic_result(text: str, window_start: int, window_end: int) -> List[Dict[str, Any]]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise AIProviderError("The AI provider returned invalid topic data.") from exc
    raw_topics = payload.get("topics") if isinstance(payload, dict) else None
    if not isinstance(raw_topics, list):
        raise AIProviderError("The AI provider returned no topics.")

    topics = []
    for raw in raw_topics:
        if not isinstance(raw, dict):
            raise AIProviderError("The AI provider returned an invalid topic.")
        title, summary = raw.get("title"), raw.get("summary")
        try:
            start = float(raw["start_seconds"])
            end = float(raw["end_seconds"])
        except (KeyError, TypeError, ValueError) as exc:
            raise AIProviderError("The AI provider returned invalid topic timestamps.") from exc
        if (
            not isinstance(title, str)
            or not title.strip()
            or not isinstance(summary, str)
            or not summary.strip()
            or not math.isfinite(start)
            or not math.isfinite(end)
            or start < window_start
            or end > window_end
            or end <= start
        ):
            raise AIProviderError("The AI provider returned invalid topic data or timestamps.")
        subtopics = []
        raw_subtopics = raw.get("subtopics") or []
        if not isinstance(raw_subtopics, list):
            raise AIProviderError("The AI provider returned invalid subtopics.")
        for subtopic in raw_subtopics:
            if not isinstance(subtopic, dict):
                continue
            sub_title, sub_summary = subtopic.get("title"), subtopic.get("summary")
            try:
                sub_start = float(subtopic["start_seconds"])
                sub_end = float(subtopic["end_seconds"])
            except (KeyError, TypeError, ValueError):
                continue
            if (
                isinstance(sub_title, str)
                and sub_title.strip()
                and isinstance(sub_summary, str)
                and sub_summary.strip()
                and math.isfinite(sub_start)
                and math.isfinite(sub_end)
                and start <= sub_start < sub_end <= end
            ):
                subtopics.append({
                    "title": sub_title.strip()[:240],
                    "summary": sub_summary.strip()[:4000],
                    "start_seconds": sub_start,
                    "end_seconds": sub_end,
                    "key_concepts": [],
                    "details": {},
                    "subtopics": [],
                })
        concepts = raw.get("key_concepts") or []
        topics.append({
            "title": title.strip()[:240],
            "summary": summary.strip()[:4000],
            "start_seconds": start,
            "end_seconds": end,
            "key_concepts": [str(item).strip()[:240] for item in concepts if str(item).strip()][:30]
            if isinstance(concepts, list) else [],
            "details": {
                name: [str(item).strip()[:800] for item in (raw.get(name) or []) if str(item).strip()][:20]
                for name in (
                    "important_examples",
                    "formulas",
                    "technical_terms",
                    "practical_demonstrations",
                    "important_explanations",
                )
                if isinstance(raw.get(name) or [], list)
            },
            "subtopics": subtopics,
        })
    topics.sort(key=lambda item: item["start_seconds"])
    return topics


async def extract_youtube_topics(
    metadata: Dict[str, Any],
    caption_segments: List[Dict[str, Any]],
) -> Dict[str, Any]:
    chapters = metadata.get("chapters") or []
    duration = int(metadata.get("duration_seconds") or 0)
    if caption_segments:
        try:
            all_topics: List[Dict[str, Any]] = []
            total_duration = max(duration, math.ceil(max(item["end_seconds"] for item in caption_segments)))
            for window_start in range(0, max(1, total_duration), _ANALYSIS_WINDOW_SECONDS):
                window_end = min(window_start + _ANALYSIS_WINDOW_SECONDS, total_duration)
                source_segments = [
                    item for item in caption_segments
                    if float(item["end_seconds"]) > window_start and float(item["start_seconds"]) < window_end
                ]
                if not source_segments:
                    continue
                source = "\n".join(
                    f"[{float(item['start_seconds']):.1f}-{float(item['end_seconds']):.1f}s] {item['text']}"
                    for item in source_segments
                )
                chapter_hints = [
                    f"{chapter['start_seconds']:.1f}s {chapter['title']}"
                    for chapter in chapters
                    if chapter["start_seconds"] < window_end and chapter["end_seconds"] > window_start
                ]
                instruction = (
                    "Extract the lecture topics faithfully from the provided caption excerpts. "
                    "Keep the original Hindi or English language for titles when appropriate. "
                    "Use the chapter hints to anchor timestamps, not as evidence for details absent from captions. "
                    "Return JSON only with a topics array. Each topic needs title, meaningful summary, "
                    "start_seconds, end_seconds, subtopics (same fields), and key_concepts (string array). "
                    "Also include important_examples, formulas, technical_terms, practical_demonstrations, "
                    "and important_explanations as string arrays when supported by the captions. "
                    "Include only supported ideas; do not infer missing content. Use timestamp values supported "
                    "by the captions, chronological order, and bounds within this window. "
                    f"Window: {window_start}-{window_end} seconds. Chapter hints: {chapter_hints}"
                )
                response = ""
                for attempt in range(3):
                    try:
                        response = await asyncio.to_thread(
                            generate_learning_content, instruction, metadata["title"], source
                        )
                        break
                    except AIConfigurationError:
                        raise
                    except AIProviderError:
                        if attempt == 2:
                            raise
                        await asyncio.sleep(2 ** attempt)
                all_topics.extend(_parse_topic_result(response, window_start, window_end))
            if all_topics:
                all_topics.sort(key=lambda item: item["start_seconds"])
                return {"topics": all_topics, "source": "captions"}
        except (AIConfigurationError, AIProviderError) as exc:
            if not chapters:
                raise YouTubeAnalysisUnavailable(
                    f"Captions were available but AI topic extraction failed: {exc}"
                ) from exc
            logger.warning("Caption topic extraction failed; using available YouTube chapters: %s", exc)

    if chapters:
        return {
            "topics": [
                {**chapter, "key_concepts": [], "details": {}, "subtopics": []}
                for chapter in chapters
            ],
            "source": "chapters",
        }

    raise YouTubeAnalysisUnavailable(
        "No accessible chapters or captions were found. Topic extraction needs source content; no topics were generated."
    )


async def analyze_youtube_video(source_url: str) -> Dict[str, Any]:
    metadata = await fetch_youtube_metadata(source_url)
    video_id = youtube_video_id(source_url)
    caption_segments: List[Dict[str, Any]] = []
    try:
        caption_segments = await asyncio.to_thread(_fetch_youtube_segments, video_id)
    except Exception as exc:
        logger.info("Optional YouTube captions unavailable for %s: %s", video_id, exc)
    result = await extract_youtube_topics(metadata, caption_segments)
    return {
        **metadata,
        "topics": result["topics"],
        "analysis_source": result["source"],
        "caption_segments": caption_segments,
    }
