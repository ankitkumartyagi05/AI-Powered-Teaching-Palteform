import asyncio
import logging
import math
import re
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import parse_qs, urlparse

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_optional_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import create_video_stream_token, decode_video_stream_token
from app.services.ai_service import (
    AIConfigurationError,
    AIProviderError,
    generate_learning_content,
    parse_topic_outline,
)
from app.models import (
    ExamAttempt,
    ProcessingJob,
    Topic,
    TopicProgress,
    TopicSelection,
    Transcript,
    TranscriptSegment,
    User,
    Video,
)
from app.schemas.video import (
    PositionUpdateRequest,
    ScratchpadUpdateRequest,
    SegmentLockRequest,
    UploadCompleteRequest,
    UploadInitiateRequest,
    YoutubePlaylistRequest,
    TopicSelectionUpdateRequest,
    YoutubeVideoRequest,
)
import time
from app.services.segment_service import build_segments_payload
from app.services.transcription_service import (
    YouTubeContentUnavailable,
    YouTubeTranscriptBlocked,
    YouTubeVideoUnavailable,
    fetch_youtube_playlist,
    probe_video_duration,
    transcribe_uploaded_video,
    transcribe_youtube,
    youtube_video_id,
)
from app.services.youtube_analysis_service import (
    YouTubeAnalysisUnavailable,
    extract_youtube_topics,
    fetch_optional_youtube_captions,
    fetch_youtube_metadata,
)

router = APIRouter(tags=["videos"])
logger = logging.getLogger(__name__)

_DASHBOARD_CACHE: dict = {}
_DASHBOARD_CACHE_TTL = 15.0  # seconds
_TOPIC_SESSION_SECONDS = 1800


def _processing_error_message(error_code: Optional[str]) -> Optional[str]:
    messages = {
        "youtube_video_unavailable": "This YouTube video is private, removed, or unavailable.",
        "youtube_transcript_blocked": (
            "YouTube is blocking transcript requests from this server. Try again later, "
            "or upload the video file from Add Lecture."
        ),
        "youtube_transcript_unavailable": (
            "No accessible transcript was returned by YouTube. Try again later, "
            "or upload the video file from Add Lecture."
        ),
        "youtube_content_unavailable": (
            "YouTube captions could not be retrieved and Gemini could not process this video. "
            "Check GEMINI_API_KEY and try again."
        ),
        "youtube_analysis_unavailable": (
            "YouTube content analysis could not find accessible chapters or captions. "
            "Check the video permissions and retry."
        ),
        "transcription_not_configured": (
            "Uploaded-video transcription is not configured. Set GEMINI_API_KEY or OPENAI_API_KEY on the server."
        ),
        "processing_failed": "Lecture processing failed. Please retry.",
    }
    return messages.get(error_code)


def invalidate_dashboard_cache(user_id: Optional[str] = None) -> None:
    if user_id:
        _DASHBOARD_CACHE.pop(str(user_id), None)
    else:
        _DASHBOARD_CACHE.clear()


def _video_dict(v: Video) -> dict:
    return {
        "id": v.id,
        "source_type": v.source_type,
        "source_url": v.source_url,
        "title": v.title,
        "duration_seconds": v.duration_seconds,
        "description": v.description,
        "channel_name": v.channel_name,
        "thumbnail_url": v.thumbnail_url,
        "chapters": v.chapters or [],
        "captions_info": v.captions_info or {},
        "analysis_source": v.analysis_source,
        "processing_status": v.processing_status,
        "last_position_seconds": v.last_position_seconds,
        "locked_hour": v.locked_hour,
        "created_at": v.created_at,
    }


async def _replace_with_transcript_artifacts(
    db: AsyncSession,
    video: Video,
    segments: list[dict],
) -> None:
    transcript_segments = [segment for segment in segments if str(segment.get("text") or "").strip()]
    if not transcript_segments:
        raise AIProviderError("A transcript is required to generate study topics.")

    transcript_duration = max((float(segment["end_seconds"]) for segment in transcript_segments), default=0)
    duration = max(1, math.ceil(video.duration_seconds or transcript_duration))
    existing = (
        await db.execute(select(Transcript).where(Transcript.video_id == video.id))
    ).scalar_one_or_none()
    existing_topics = (
        await db.execute(select(Topic.id).where(Topic.video_id == video.id).limit(1))
    ).first()
    if existing_topics:
        video.duration_seconds = duration
        video.processing_status = "ready"
        await db.flush()
        return

    topic_outlines = await _generate_topic_outlines(video, transcript_segments, duration)
    if existing:
        transcript_id = existing.id
        db_segments = (
            await db.execute(
                select(TranscriptSegment)
                .where(TranscriptSegment.transcript_id == transcript_id)
                .order_by(TranscriptSegment.sequence_no)
            )
        ).scalars().all()
    else:
        transcript_id = str(uuid.uuid4())
        db.add(Transcript(
            id=transcript_id,
            video_id=video.id,
            language_code="auto",
            source="provider",
            provider_model=get_settings().TRANSCRIPTION_PROVIDER,
        ))
        db_segments = []

    video.duration_seconds = duration
    video.processing_status = "ready"
    video.locked_hour = 1

    if not db_segments:
        for segment in transcript_segments:
            db_segments.append(TranscriptSegment(
                id=str(uuid.uuid4()),
                transcript_id=transcript_id,
                sequence_no=int(segment["sequence_no"]),
                start_seconds=float(segment["start_seconds"]),
                end_seconds=float(segment["end_seconds"]),
                text=str(segment["text"]).strip(),
                confidence=float(segment.get("confidence") or 0.95),
            ))
        db.add_all(db_segments)

    topics = []
    for sort_order, outline in enumerate(topic_outlines):
        evidence_ids = [
            db_segment.id
            for db_segment in db_segments
            if db_segment.end_seconds > outline["start_seconds"]
            and db_segment.start_seconds < outline["end_seconds"]
        ]
        if not evidence_ids:
            continue
        topics.append(Topic(
            id=str(uuid.uuid4()),
            video_id=video.id,
            title=outline["title"],
            summary=outline["summary"],
            start_seconds=outline["start_seconds"],
            end_seconds=outline["end_seconds"],
            sort_order=sort_order,
            evidence_segment_ids=evidence_ids,
        ))
    if not topics:
        raise AIProviderError("The AI topic outline did not match any transcript segments.")
    db.add_all(topics)
    await db.flush()


async def _generate_topic_outlines(video: Video, segments: list[dict], duration: int) -> list[dict]:
    outlines = []
    for window_start in range(0, duration, _TOPIC_SESSION_SECONDS):
        window_end = min(window_start + _TOPIC_SESSION_SECONDS, duration)
        source_segments = [
            segment for segment in segments
            if float(segment["end_seconds"]) > window_start
            and float(segment["start_seconds"]) < window_end
        ]
        if not source_segments:
            continue
        source_text = "\n".join(
            f"[{float(segment['start_seconds']):.3f}-{float(segment['end_seconds']):.3f}] "
            f"{str(segment['text']).strip()}"
            for segment in source_segments
        )
        try:
            instruction = (
                "Create 1 to 8 concise, transcript-grounded study topics for this 30-minute lecture window. "
                "Use only the lecture transcript. Return only a JSON object with a 'topics' array. "
                "Each item must contain 'title', 'summary', 'start_seconds', and 'end_seconds'. "
                f"Timestamps must be chronological, non-overlapping, and within {window_start} to {window_end} "
                "seconds; use timestamps supported by the transcript. Do not include markdown fences."
            )
            response = await asyncio.to_thread(
                generate_learning_content,
                instruction,
                video.title,
                source_text,
            )
            outlines.extend(parse_topic_outline(response, window_start, window_end))
        except (AIConfigurationError, AIProviderError):
            first = source_segments[0]
            last = source_segments[-1]
            outlines.append({
                "title": f"{video.title} - Study Session {len(outlines) + 1}",
                "summary": " ".join(
                    str(segment.get("text") or "").strip()
                    for segment in source_segments[:8]
                ).strip()[:500],
                "start_seconds": max(window_start, float(first["start_seconds"])),
                "end_seconds": min(window_end, float(last["end_seconds"])),
            })
    if not outlines:
        raise AIProviderError("The transcript did not contain enough information to generate study topics.")
    return outlines


async def _save_youtube_analysis(
    db: AsyncSession,
    video: Video,
    metadata: dict,
    caption_segments: list[dict],
    extracted: dict,
) -> None:
    video.title = metadata["title"]
    video.description = metadata.get("description") or None
    video.channel_name = metadata.get("channel_name") or None
    video.thumbnail_url = metadata.get("thumbnail_url")
    video.duration_seconds = metadata.get("duration_seconds") or video.duration_seconds
    video.chapters = metadata.get("chapters") or []
    video.captions_info = {
        **(metadata.get("captions_info") or {}),
        "retrieved": bool(caption_segments),
        "segment_count": len(caption_segments),
    }
    video.analysis_source = extracted["source"]

    transcript = (
        await db.execute(select(Transcript).where(Transcript.video_id == video.id))
    ).scalar_one_or_none()
    db_segments: list[TranscriptSegment] = []
    if transcript and caption_segments:
        db_segments = (
            await db.execute(
                select(TranscriptSegment)
                .where(TranscriptSegment.transcript_id == transcript.id)
                .order_by(TranscriptSegment.sequence_no)
            )
        ).scalars().all()
    elif caption_segments:
        transcript = Transcript(
            id=str(uuid.uuid4()),
            video_id=video.id,
            language_code="auto",
            source="youtube_captions",
            provider_model="youtube-transcript-api",
        )
        db.add(transcript)
        db_segments = [
            TranscriptSegment(
                id=str(uuid.uuid4()),
                transcript_id=transcript.id,
                sequence_no=int(segment["sequence_no"]),
                start_seconds=float(segment["start_seconds"]),
                end_seconds=float(segment["end_seconds"]),
                text=str(segment["text"]).strip(),
                confidence=float(segment.get("confidence") or 0.9),
            )
            for segment in caption_segments
            if str(segment.get("text") or "").strip()
        ]
        db.add_all(db_segments)
        await db.flush()

    existing_topics = (
        await db.execute(
            select(Topic).where(Topic.video_id == video.id).order_by(Topic.sort_order)
        )
    ).scalars().all()
    by_parent: dict[Optional[str], list[Topic]] = {}
    for existing in existing_topics:
        by_parent.setdefault(existing.parent_topic_id, []).append(existing)

    claimed_ids: set[str] = set()

    def find_existing(parent_id: Optional[str], title: str, start: float) -> Optional[Topic]:
        candidates = [
            item for item in by_parent.get(parent_id, [])
            if item.id not in claimed_ids and item.title.casefold() == title.casefold()
        ]
        return min(
            candidates,
            key=lambda item: abs(float(item.start_seconds) - start),
            default=None,
        )

    def persist_topic(
        outline: dict,
        parent_id: Optional[str],
        sort_order: int,
    ) -> Topic:
        start = float(outline["start_seconds"])
        end = float(outline["end_seconds"])
        title = str(outline["title"]).strip()[:240]
        topic = find_existing(parent_id, title, start)
        if topic is None:
            topic = Topic(
                id=str(uuid.uuid4()),
                video_id=video.id,
                parent_topic_id=parent_id,
                title=title,
                sort_order=sort_order,
                start_seconds=start,
                end_seconds=end,
            )
            db.add(topic)
            by_parent.setdefault(parent_id, []).append(topic)
        else:
            claimed_ids.add(topic.id)
            topic.summary = outline.get("summary")
            topic.start_seconds = start
            topic.end_seconds = end
            topic.sort_order = sort_order
        topic.summary = str(outline.get("summary") or "").strip()[:4000] or None
        topic.extraction_source = extracted["source"]
        topic.confidence = 0.9 if extracted["source"] == "captions" else 0.8
        topic.key_concepts = outline.get("key_concepts") or []
        topic.details = outline.get("details") or {}
        if db_segments:
            topic.evidence_segment_ids = [
                segment.id for segment in db_segments
                if float(segment.end_seconds) > start and float(segment.start_seconds) < end
            ]
        return topic

    seen_titles: set[tuple[str, int]] = set()
    for index, outline in enumerate(extracted["topics"]):
        key = (str(outline["title"]).strip().casefold(), round(float(outline["start_seconds"]) / 20))
        if key in seen_titles:
            continue
        seen_titles.add(key)
        parent = persist_topic(outline, None, index * 100)
        for sub_index, subtopic in enumerate(outline.get("subtopics") or []):
            persist_topic(subtopic, parent.id, index * 100 + sub_index + 1)

    video.processing_status = "ready"
    if video.duration_seconds:
        video.locked_hour = 1
    await db.flush()


async def _process_youtube_video(
    db: AsyncSession,
    video: Video,
    job: Optional[ProcessingJob],
) -> None:
    if job:
        job.stage = "validating_url"
        job.progress_percent = 5
        await db.commit()
    video_id = youtube_video_id(video.source_url or "")
    if not video_id:
        raise YouTubeAnalysisUnavailable("Please enter a valid YouTube video URL.")

    if job:
        job.stage = "fetching_metadata"
        job.progress_percent = 20
        await db.commit()
    metadata = await fetch_youtube_metadata(video.source_url or "")
    video.title = metadata["title"]
    video.description = metadata.get("description") or None
    video.channel_name = metadata.get("channel_name") or None
    video.thumbnail_url = metadata.get("thumbnail_url")
    video.duration_seconds = metadata.get("duration_seconds") or video.duration_seconds
    video.chapters = metadata.get("chapters") or []
    video.captions_info = metadata.get("captions_info") or {}
    await db.commit()

    if job:
        job.stage = "analyzing_content"
        job.progress_percent = 40
        await db.commit()
    caption_segments = await fetch_optional_youtube_captions(video_id)

    if job:
        job.stage = "extracting_topics"
        job.progress_percent = 65
        await db.commit()
    extracted = await extract_youtube_topics(metadata, caption_segments)

    if job:
        job.stage = "saving_topics"
        job.progress_percent = 85
        await db.commit()
    await _save_youtube_analysis(db, video, metadata, caption_segments, extracted)
    if job:
        job.status = "succeeded"
        job.stage = "ready"
        job.progress_percent = 100
        job.attempt_count += 1
    await db.commit()


async def _process_video(
    db: AsyncSession,
    video_id: str,
    user_id: str,
) -> None:
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user_id))
    ).scalar_one_or_none()
    if not video:
        return
    job = (
        await db.execute(
            select(ProcessingJob)
            .where(ProcessingJob.video_id == video.id, ProcessingJob.user_id == user_id)
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    video.processing_status = "processing"
    if job:
        job.status = "running"
        job.stage = "validating_url" if video.source_type == "youtube" else "transcribing"
        job.progress_percent = 5 if video.source_type == "youtube" else 20
    await db.commit()

    try:
        if video.source_type == "youtube":
            await _process_youtube_video(db, video, job)
            invalidate_dashboard_cache(user_id)
            return
        else:
            if not video.object_key:
                raise RuntimeError("Uploaded video file is missing.")
            video_path = get_settings().storage_root_path / video.object_key
            video.duration_seconds = await asyncio.to_thread(probe_video_duration, video_path)
            settings = get_settings()
            segments = await transcribe_uploaded_video(
                video_path,
                settings.OPENAI_API_KEY,
                settings.GEMINI_API_KEY,
                settings.GEMINI_MODEL,
                video.duration_seconds,
                settings.TRANSCRIPTION_PROVIDER,
            )
        if job:
            job.stage = "generating_topics"
            job.progress_percent = 65
            await db.commit()
        await _replace_with_transcript_artifacts(db, video, segments)
        if job:
            job.status = "succeeded"
            job.stage = "ready"
            job.progress_percent = 100
            job.attempt_count += 1
        await db.commit()
    except YouTubeTranscriptBlocked:
        video.processing_status = "failed"
        if job:
            job.status = "failed"
            job.stage = "failed"
            job.progress_percent = 0
            job.error_code = "youtube_transcript_blocked"
            job.attempt_count += 1
        await db.commit()
        logger.warning("YouTube blocked transcript processing for video %s.", video.id)
    except YouTubeVideoUnavailable:
        video.processing_status = "failed"
        if job:
            job.status = "failed"
            job.stage = "failed"
            job.progress_percent = 0
            job.error_code = "youtube_video_unavailable"
            job.attempt_count += 1
        await db.commit()
        invalidate_dashboard_cache(user_id)
        return
    except Exception as exc:
        video.processing_status = "failed"
        if job:
            job.status = "failed"
            job.stage = "failed"
            job.progress_percent = 0
            if video.source_type == "youtube":
                if isinstance(exc, YouTubeAnalysisUnavailable) and any(
                    marker in str(exc).lower()
                    for marker in ("private", "restricted", "removed")
                ):
                    job.error_code = "youtube_video_unavailable"
                elif isinstance(exc, YouTubeContentUnavailable):
                    job.error_code = "youtube_content_unavailable"
                else:
                    job.error_code = "youtube_analysis_unavailable"
            elif "API_KEY is required for uploaded-video transcription" in str(exc):
                job.error_code = "transcription_not_configured"
            else:
                job.error_code = "processing_failed"
            job.attempt_count += 1
        await db.commit()
        logger.exception("Lecture processing failed for video %s.", video.id)
    invalidate_dashboard_cache(user_id)


@router.get("/dashboard")
async def get_dashboard(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    user_id = str(user.id)
    now = time.monotonic()
    cached = _DASHBOARD_CACHE.get(user_id)
    if cached and (now - cached[1] < _DASHBOARD_CACHE_TTL):
        return cached[0]

    videos = (
        await db.execute(
            select(Video)
            .where(Video.user_id == user.id, Video.deleted_at.is_(None))
            .order_by(Video.updated_at.desc())
        )
    ).scalars().all()

    attempts = (
        await db.execute(
            select(ExamAttempt)
            .where(ExamAttempt.user_id == user.id, ExamAttempt.status == "submitted")
            .order_by(ExamAttempt.submitted_at.desc())
        )
    ).scalars().all()

    studied_count = (
        await db.execute(
            select(func.count()).select_from(TopicProgress).where(TopicProgress.user_id == user.id)
        )
    ).scalar_one()

    avg_score = (
        round(sum(float(a.score_percent or 0) for a in attempts) / len(attempts), 1) if attempts else None
    )

    video_mastery = []
    v_prog_stats = {}
    v_subset = videos[:8]
    if v_subset:
        v_ids = [v.id for v in v_subset]
        all_topics = (
            await db.execute(select(Topic).where(Topic.video_id.in_(v_ids)))
        ).scalars().all()

        t_ids = [t.id for t in all_topics]
        if t_ids:
            all_progs = (
                await db.execute(
                    select(TopicProgress).where(
                        TopicProgress.user_id == user.id,
                        TopicProgress.topic_id.in_(t_ids),
                    )
                )
            ).scalars().all()
            pmap = {p.topic_id: float(p.completion_percent) for p in all_progs}
        else:
            pmap = {}

        topics_by_vid = {}
        for t in all_topics:
            topics_by_vid.setdefault(t.video_id, []).append(t)

        for v in v_subset:
            v_topics = topics_by_vid.get(v.id, [])
            if v_topics:
                completed_count = sum(1 for t in v_topics if pmap.get(t.id, 0.0) >= 99.9)
                pct = round((completed_count / len(v_topics)) * 100, 1)
            else:
                completed_count = 0
                pct = 0.0
            v_prog_stats[v.id] = {
                "completed_topics": completed_count,
                "total_topics": len(v_topics),
                "progress_percent": pct,
            }
            video_mastery.append({
                "video_id": v.id,
                "title": v.title,
                "completed_topics": completed_count,
                "total_topics": len(v_topics),
                "mastery_percent": pct,
            })

    def _enrich_video(v):
        d = _video_dict(v)
        p = v_prog_stats.get(v.id, {"completed_topics": 0, "total_topics": 0, "progress_percent": 0.0})
        d.update(p)
        return d

    payload = {
        "stats": {
            "total_videos": len(videos),
            "processing_videos": sum(1 for v in videos if v.processing_status in ("queued", "processing")),
            "completed_sessions": len(attempts),
            "total_topics_studied": studied_count,
            "overall_quiz_average": avg_score,
        },
        "continue_learning": [_enrich_video(v) for v in videos[:5]],
        "recent_videos": [_enrich_video(v) for v in videos[:8]],
        "weak_topics": [],
        "recent_activity": [
            {"title": f"Studied {v.title}", "timestamp": v.updated_at} for v in videos[:5]
        ],
        "score_trend": [
            {"label": f"Quiz #{i + 1}", "score_percent": float(a.score_percent or 0), "submitted_at": a.submitted_at}
            for i, a in enumerate(reversed(attempts[:10]))
        ],
        "video_mastery": video_mastery,
        "weekly_activity": [],
    }
    _DASHBOARD_CACHE[user_id] = (payload, now)
    return payload


@router.get("/videos")
async def list_videos(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(Video)
            .where(Video.user_id == user.id, Video.deleted_at.is_(None))
            .order_by(Video.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    total = (
        await db.execute(
            select(func.count()).select_from(Video).where(Video.user_id == user.id, Video.deleted_at.is_(None))
        )
    ).scalar_one()

    row_ids = [v.id for v in rows]
    row_stats = {}
    if row_ids:
        all_topics = (
            await db.execute(select(Topic).where(Topic.video_id.in_(row_ids)))
        ).scalars().all()
        t_ids = [t.id for t in all_topics]
        pmap = {}
        if t_ids:
            all_progs = (
                await db.execute(
                    select(TopicProgress).where(
                        TopicProgress.user_id == user.id,
                        TopicProgress.topic_id.in_(t_ids),
                    )
                )
            ).scalars().all()
            pmap = {p.topic_id: float(p.completion_percent) for p in all_progs}

        topics_by_vid = {}
        for t in all_topics:
            topics_by_vid.setdefault(t.video_id, []).append(t)

        for v in rows:
            v_topics = topics_by_vid.get(v.id, [])
            if v_topics:
                completed = sum(1 for t in v_topics if pmap.get(t.id, 0.0) >= 99.9)
                pct = round((completed / len(v_topics)) * 100, 1)
            else:
                completed = 0
                pct = 0.0
            row_stats[v.id] = {
                "completed_topics": completed,
                "total_topics": len(v_topics),
                "progress_percent": pct,
            }

    items = []
    for v in rows:
        vd = _video_dict(v)
        vd.update(row_stats.get(v.id, {"completed_topics": 0, "total_topics": 0, "progress_percent": 0.0}))
        items.append(vd)

    return {"items": items, "total": total}


@router.post("/videos/youtube", status_code=status.HTTP_201_CREATED)
async def add_youtube_video(
    payload: YoutubeVideoRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    parsed = urlparse(payload.url)
    vid_id = youtube_video_id(payload.url)
    if parsed.scheme not in {"http", "https"} or not vid_id or not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid_id):
        raise HTTPException(status_code=422, detail="Please enter a valid YouTube URL.")

    source_url = f"https://www.youtube.com/watch?v={vid_id}"
    existing = (
        await db.execute(
            select(Video).where(
                Video.user_id == user.id,
                Video.source_url == source_url,
                Video.deleted_at.is_(None),
            ).order_by(Video.created_at.desc()).limit(1)
        )
    ).scalar_one_or_none()
    if existing:
        existing_job = (
            await db.execute(
                select(ProcessingJob)
                .where(ProcessingJob.video_id == existing.id, ProcessingJob.user_id == user.id)
                .order_by(ProcessingJob.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing.processing_status == "failed":
            existing.processing_status = "processing"
            if existing_job:
                existing_job.status = "queued"
                existing_job.stage = "queued"
                existing_job.progress_percent = 0
                existing_job.error_code = None
            else:
                existing_job = ProcessingJob(
                    video_id=existing.id,
                    user_id=user.id,
                    job_type="youtube_ingest",
                    status="queued",
                    stage="queued",
                    progress_percent=0,
                    idempotency_key=f"yt-retry-{existing.id}-{uuid.uuid4().hex[:8]}",
                )
                db.add(existing_job)
            await db.commit()
            background_tasks.add_task(_process_video, db, existing.id, user.id)
            invalidate_dashboard_cache(user.id)
            return {
                "video": _video_dict(existing),
                "job_id": existing_job.id,
                "message": "Retrying processing for this saved lecture.",
                "duplicate": True,
            }
        return {
            "video": _video_dict(existing),
            "job_id": existing_job.id if existing_job else None,
            "message": "This YouTube lecture is already in My Lectures.",
            "duplicate": True,
        }

    title = f"YouTube Lecture ({vid_id})"
    video = Video(
        user_id=user.id,
        source_type="youtube",
        source_url=source_url,
        title=title,
        processing_status="processing",
    )
    db.add(video)
    await db.flush()
    job = ProcessingJob(
        video_id=video.id,
        user_id=user.id,
        job_type="youtube_ingest",
        status="queued",
        stage="queued",
        progress_percent=0,
        idempotency_key=f"yt-{video.id}-{uuid.uuid4().hex[:8]}",
    )
    db.add(job)
    await db.commit()
    await db.refresh(video)
    background_tasks.add_task(_process_video, db, video.id, user.id)
    invalidate_dashboard_cache(user.id)
    return {
        "video": _video_dict(video),
        "job_id": job.id,
        "message": "Lecture saved. Opening the player while YouTube topics are analyzed.",
    }


@router.post("/videos/youtube/playlist", status_code=status.HTTP_201_CREATED)
async def add_youtube_playlist(
    payload: YoutubePlaylistRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    parsed = urlparse(payload.url)
    host = (parsed.hostname or "").lower().rstrip(".")
    playlist_id = parse_qs(parsed.query).get("list", [None])[0]
    allowed_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
    if (
        parsed.scheme not in {"http", "https"}
        or host not in allowed_hosts
        or not playlist_id
        or not re.fullmatch(r"[A-Za-z0-9_-]+", playlist_id)
    ):
        raise HTTPException(status_code=422, detail="Please enter a valid YouTube playlist URL.")

    max_videos = payload.max_videos or 10
    try:
        playlist = await fetch_youtube_playlist(
            f"https://www.youtube.com/playlist?list={playlist_id}",
            max_videos,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    items = []
    new_items = []
    prefix = (payload.course_prefix or "").strip()
    seen_video_ids = set()
    for entry in playlist["videos"]:
        entry_id = str(entry.get("id") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", entry_id) or entry_id in seen_video_ids:
            continue
        seen_video_ids.add(entry_id)
        title = str(entry["title"])
        if prefix:
            title = f"{prefix} - {title}"
        source_url = f"https://www.youtube.com/watch?v={entry_id}"
        existing = (
            await db.execute(
                select(Video).where(
                    Video.user_id == user.id,
                    Video.source_url == source_url,
                    Video.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if existing:
            items.append(_video_dict(existing))
            continue
        video = Video(
            user_id=user.id,
            source_type="youtube",
            source_url=source_url,
            title=title[:500],
            duration_seconds=entry.get("duration_seconds"),
            processing_status="processing",
        )
        db.add(video)
        await db.flush()
        job = ProcessingJob(
            video_id=video.id,
            user_id=user.id,
            job_type="youtube_ingest",
            status="queued",
            stage="queued",
            progress_percent=0,
            idempotency_key=f"yt-{video.id}-{uuid.uuid4().hex[:8]}",
        )
        db.add(job)
        item = _video_dict(video)
        items.append(item)
        new_items.append(item)

    await db.commit()
    for item in new_items:
        background_tasks.add_task(_process_video, db, item["id"], user.id)
    invalidate_dashboard_cache(user.id)
    return {
        "playlist_title": playlist["title"],
        "imported_count": len(new_items),
        "items": items,
        "message": f"Saved {len(new_items)} new videos; {len(items) - len(new_items)} were already in My Lectures.",
    }


@router.post("/videos/uploads/initiate")
async def initiate_upload(
    payload: UploadInitiateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not payload.temporary_storage_consent:
        raise HTTPException(status_code=422, detail="Temporary storage consent is required.")
    settings = get_settings()
    if payload.size_bytes > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=422, detail="File exceeds maximum allowed upload size.")
    allowed_mime_types = {
        value.strip().lower()
        for value in settings.ALLOWED_VIDEO_MIME_TYPES.split(",")
        if value.strip()
    }
    allowed_mime_types.update({
        "video/mov",
        "video/x-matroska",
        "application/x-matroska",
        "application/octet-stream",
    })
    if payload.content_type.lower() not in allowed_mime_types:
        raise HTTPException(status_code=422, detail="Unsupported video MIME type.")
    clean_name = payload.filename.strip().replace("\\", "/").rsplit("/", 1)[-1]
    if not re.search(r"\.(mp4|webm|mov|mkv)$", clean_name.lower()):
        raise HTTPException(status_code=422, detail="Invalid video format. Supported: MP4, WebM, MOV, MKV.")
    video = Video(
        user_id=user.id,
        source_type="upload",
        title=clean_name,
        processing_status="uploading",
    )
    db.add(video)
    await db.flush()
    object_key = f"uploads/{user.id}/{video.id}/{clean_name}"
    video.object_key = object_key
    await db.commit()
    invalidate_dashboard_cache(user.id)
    return {
        "video_id": video.id,
        "object_key": object_key,
        "upload_url": f"/api/v1/videos/uploads/direct?object_key={object_key}",
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
    }


@router.post("/videos/uploads/direct")
async def upload_direct(
    object_key: str,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not object_key.startswith(f"uploads/{user.id}/") or ".." in object_key:
        raise HTTPException(status_code=403, detail="Invalid upload key or unauthorized storage path.")

    video = (
        await db.execute(
            select(Video).where(
                Video.user_id == user.id,
                Video.object_key == object_key,
                Video.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Upload session not found.")

    clean_filename = (file.filename or "").lower()
    allowed_exts = {".mp4", ".webm", ".mov", ".mkv"}
    if not any(clean_filename.endswith(ext) for ext in allowed_exts):
        raise HTTPException(status_code=400, detail="Invalid video format. Supported: MP4, WebM, MOV, MKV.")
    settings = get_settings()
    allowed_mime_types = {
        value.strip().lower()
        for value in settings.ALLOWED_VIDEO_MIME_TYPES.split(",")
        if value.strip()
    }
    content_type = (file.content_type or "").lower()
    allowed_mime_types.update({
        "video/mov",
        "video/x-matroska",
        "application/x-matroska",
        "application/octet-stream",
    })
    if content_type not in allowed_mime_types:
        raise HTTPException(status_code=422, detail="Unsupported video MIME type.")

    dest = settings.storage_root_path / object_key
    dest.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    try:
        with dest.open("wb") as output:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > settings.MAX_UPLOAD_BYTES:
                    output.close()
                    dest.unlink(missing_ok=True)
                    raise HTTPException(status_code=413, detail="File exceeds maximum allowed upload size.")
                output.write(chunk)
    finally:
        await file.close()
    if written <= 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    return {"object_key": object_key, "status": "uploaded", "size_bytes": written}


@router.post("/videos/{video_id}/uploads/complete")
async def complete_upload(
    video_id: str,
    payload: UploadCompleteRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    if video.object_key != payload.object_key:
        raise HTTPException(status_code=400, detail="Upload object key does not match the video.")
    uploaded_path = get_settings().storage_root_path / payload.object_key
    if not uploaded_path.is_file():
        raise HTTPException(status_code=404, detail="Uploaded file was not found.")
    if uploaded_path.stat().st_size <= 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if uploaded_path.stat().st_size > get_settings().MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File exceeds maximum allowed upload size.")
    video.processing_status = "processing"
    job = ProcessingJob(
        video_id=video.id,
        user_id=user.id,
        job_type="upload_ingest",
        status="queued",
        stage="queued",
        progress_percent=0,
        idempotency_key=f"up-{video.id}-{uuid.uuid4().hex[:8]}",
    )
    db.add(job)
    await db.commit()
    background_tasks.add_task(_process_video, db, video.id, user.id)
    invalidate_dashboard_cache(user.id)
    return {
        "id": job.id,
        "video_id": job.video_id,
        "job_type": job.job_type,
        "status": job.status,
        "stage": job.stage,
        "progress_percent": job.progress_percent,
    }


@router.get("/videos/{video_id}")
async def get_video(video_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id, Video.deleted_at.is_(None)))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    job = (
        await db.execute(
            select(ProcessingJob)
            .where(ProcessingJob.video_id == video.id, ProcessingJob.user_id == user.id)
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    result = _video_dict(video)
    result["processing_error"] = (
        _processing_error_message(job.error_code)
        if video.processing_status == "failed" and job
        else None
    )
    result["processing_stage"] = job.stage if job else None
    result["processing_progress_percent"] = job.progress_percent if job else None
    return result


@router.post("/videos/{video_id}/process")
async def process_video(
    video_id: str,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    if video.processing_status == "ready":
        return {"video_id": video.id, "status": "ready", "message": "Lecture is ready."}
    if video.processing_status == "processing":
        return {"video_id": video.id, "status": "processing", "message": "Lecture content analysis is in progress."}
    video.processing_status = "processing"
    await db.commit()
    background_tasks.add_task(_process_video, db, video.id, user.id)
    return {"video_id": video.id, "status": "processing", "message": "Lecture content analysis started."}


@router.get("/videos/{video_id}/playback")
async def create_video_playback_ticket(
    video_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(
            select(Video).where(
                Video.id == video_id,
                Video.user_id == user.id,
                Video.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    if video.source_type != "upload" or not video.object_key:
        raise HTTPException(status_code=409, detail="This video does not have an internal playback file.")
    path = get_settings().storage_root_path / video.object_key
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Uploaded video file is missing.")
    return {"stream_token": create_video_stream_token(user.id, video.id)}


@router.get("/videos/{video_id}/stream")
async def stream_video(
    video_id: str,
    token: Optional[str] = Query(default=None),
    user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    if token:
        token_payload = decode_video_stream_token(token)
        if (
            not token_payload
            or str(token_payload.get("video_id")) != video_id
            or not token_payload.get("sub")
        ):
            raise HTTPException(status_code=401, detail="Invalid or expired video playback link.")
        user_id = str(token_payload["sub"])
        stream_user = (
            await db.execute(select(User).where(User.id == user_id))
        ).scalar_one_or_none()
        if (
            not stream_user
            or not stream_user.is_active
            or (
                (get_settings().is_production or get_settings().REQUIRE_EMAIL_VERIFICATION)
                and not stream_user.is_verified
            )
        ):
            raise HTTPException(status_code=401, detail="Video playback access is no longer available.")
    elif user:
        user_id = user.id
    else:
        raise HTTPException(status_code=401, detail="Not authenticated. Access token required.")

    video = (
        await db.execute(
            select(Video).where(
                Video.id == video_id,
                Video.user_id == user_id,
                Video.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not video or not video.object_key:
        raise HTTPException(status_code=404, detail="Uploaded video file not found.")
    path = get_settings().storage_root_path / video.object_key
    if not path.exists():
        raise HTTPException(status_code=404, detail="File missing on storage.")
    return FileResponse(path)


@router.delete("/videos/{video_id}")
async def delete_video(video_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    await db.delete(video)
    await db.commit()
    invalidate_dashboard_cache(user.id)
    return {"message": "Video deleted."}


@router.put("/videos/{video_id}/position")
async def update_position(
    video_id: str,
    payload: PositionUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    duration = video.duration_seconds
    video.last_position_seconds = min(payload.position_seconds, duration) if duration else payload.position_seconds
    await db.commit()
    invalidate_dashboard_cache(user.id)
    return {"last_position_seconds": video.last_position_seconds}


@router.get("/videos/{video_id}/transcript")
async def get_transcript(video_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    tr = (await db.execute(select(Transcript).where(Transcript.video_id == video.id))).scalar_one_or_none()
    if not tr:
        return {"video_id": video.id, "segments": []}
    segs = (
        await db.execute(
            select(TranscriptSegment).where(TranscriptSegment.transcript_id == tr.id).order_by(TranscriptSegment.sequence_no)
        )
    ).scalars().all()
    return {
        "id": tr.id,
        "video_id": video.id,
        "language_code": tr.language_code,
        "segments": [
            {
                "id": s.id,
                "sequence_no": s.sequence_no,
                "start_seconds": float(s.start_seconds),
                "end_seconds": float(s.end_seconds),
                "text": s.text,
            }
            for s in segs
        ],
    }


@router.get("/videos/{video_id}/topics")
async def get_topics(video_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    topics = (await db.execute(select(Topic).where(Topic.video_id == video.id).order_by(Topic.sort_order))).scalars().all()
    progs = (
        await db.execute(
            select(TopicProgress).where(
                TopicProgress.user_id == user.id,
                TopicProgress.topic_id.in_([t.id for t in topics]) if topics else False,
            )
        )
    ).scalars().all()
    pmap = {p.topic_id: p for p in progs}
    return [
        {
            "id": t.id,
            "video_id": t.video_id,
            "parent_topic_id": t.parent_topic_id,
            "title": t.title,
            "summary": t.summary,
            "key_concepts": t.key_concepts or [],
            "details": t.details or {},
            "extraction_source": t.extraction_source,
            "confidence": float(t.confidence) if t.confidence is not None else None,
            "start_seconds": float(t.start_seconds),
            "end_seconds": float(t.end_seconds),
            "sort_order": t.sort_order,
            "completion_percent": float(pmap[t.id].completion_percent) if t.id in pmap else 0.0,
            "completed_manually": bool(pmap[t.id].completed_manually) if t.id in pmap else False,
            "watched_seconds": int(pmap[t.id].watched_seconds) if t.id in pmap else 0,
            "last_position_seconds": int(pmap[t.id].last_position_seconds) if t.id in pmap else 0,
        }
        for t in topics
    ]


@router.get("/videos/{video_id}/topic-selection")
async def get_topic_selection(
    video_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(
            select(Video).where(Video.id == video_id, Video.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    selection = (
        await db.execute(
            select(TopicSelection).where(
                TopicSelection.user_id == user.id,
                TopicSelection.video_id == video.id,
            )
        )
    ).scalar_one_or_none()
    return {"video_id": video.id, "topic_ids": list(selection.topic_ids or []) if selection else []}


@router.put("/videos/{video_id}/topic-selection")
async def save_topic_selection(
    video_id: str,
    payload: TopicSelectionUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(
            select(Video).where(Video.id == video_id, Video.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    topic_ids = list(dict.fromkeys(payload.topic_ids))
    if topic_ids:
        found_ids = set(
            (
                await db.execute(
                    select(Topic.id).where(Topic.video_id == video.id, Topic.id.in_(topic_ids))
                )
            ).scalars().all()
        )
        if found_ids != set(topic_ids):
            raise HTTPException(status_code=422, detail="Selection contains topics from another video.")
    selection = (
        await db.execute(
            select(TopicSelection).where(
                TopicSelection.user_id == user.id,
                TopicSelection.video_id == video.id,
            )
        )
    ).scalar_one_or_none()
    if selection is None:
        selection = TopicSelection(user_id=user.id, video_id=video.id, topic_ids=topic_ids)
        db.add(selection)
    else:
        selection.topic_ids = topic_ids
    await db.commit()
    return {"video_id": video.id, "topic_ids": topic_ids}


@router.get("/videos/{video_id}/segments")
async def get_segments(video_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    return await build_segments_payload(db, video, user.id)


@router.post("/videos/{video_id}/segments/lock")
async def lock_segment(
    video_id: str,
    payload: SegmentLockRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    state = await build_segments_payload(db, video, user.id)
    segments = state.get("segments", [])
    target_segment = next((segment for segment in segments if segment["hour"] == payload.hour), None)
    if not target_segment:
        raise HTTPException(status_code=404, detail="Study session not found.")
    if state.get("locked_hour") and state["locked_hour"] != payload.hour:
        raise HTTPException(status_code=409, detail="Complete the currently locked session before switching.")
    if any(not segment["is_completed"] for segment in segments if segment["hour"] < payload.hour):
        raise HTTPException(status_code=409, detail="Complete earlier sessions before unlocking this session.")
    video.locked_hour = payload.hour
    await db.commit()
    return await build_segments_payload(db, video, user.id)


@router.post("/videos/{video_id}/segments/{hour}/complete")
async def complete_segment(
    video_id: str,
    hour: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    state = await build_segments_payload(db, video, user.id)
    segment = next(
        (item for item in state.get("segments", []) if item["hour"] == hour),
        None,
    )
    if not segment:
        raise HTTPException(status_code=404, detail="Study session not found.")
    if segment["is_completed"]:
        return state
    if state.get("locked_hour") != hour:
        raise HTTPException(status_code=409, detail="Only the currently locked session can be completed.")
    raise HTTPException(
        status_code=409,
        detail="Complete every topic in this study session before completing the session.",
    )


@router.get("/videos/{video_id}/scratchpad")
async def get_scratchpad(video_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    return {"video_id": video.id, "content": video.personal_notes or "", "updated_at": video.updated_at}


@router.put("/videos/{video_id}/scratchpad")
async def save_scratchpad(
    video_id: str,
    payload: ScratchpadUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    video.personal_notes = payload.content
    await db.commit()
    await db.refresh(video)
    return {"video_id": video.id, "content": video.personal_notes, "updated_at": video.updated_at}


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    job = (
        await db.execute(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.user_id == user.id))
    ).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return {
        "id": job.id,
        "video_id": job.video_id,
        "job_type": job.job_type,
        "status": job.status,
        "stage": job.stage,
        "progress_percent": job.progress_percent or 0,
        "error_code": job.error_code,
    }


@router.post("/jobs/{job_id}/retry")
async def retry_job(
    job_id: str,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    job = (
        await db.execute(select(ProcessingJob).where(ProcessingJob.id == job_id, ProcessingJob.user_id == user.id))
    ).scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    video = (
        await db.execute(select(Video).where(Video.id == job.video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    job.status = "queued"
    job.stage = "queued"
    job.progress_percent = 0
    job.error_code = None
    job.attempt_count += 1
    video.processing_status = "processing"
    await db.commit()
    background_tasks.add_task(_process_video, db, video.id, user.id)
    invalidate_dashboard_cache(user.id)
    return {"id": job.id, "status": job.status, "stage": job.stage}

