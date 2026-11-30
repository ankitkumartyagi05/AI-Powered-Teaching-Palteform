from typing import Any, Dict, Iterable, List, Tuple

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Topic, Transcript, TranscriptSegment, Video


async def build_topic_context(
    db: AsyncSession,
    video: Video,
    user_id: str,
    topic_ids: Iterable[str],
) -> Tuple[List[Topic], str, List[str]]:
    requested_ids = list(dict.fromkeys(str(topic_id) for topic_id in topic_ids if topic_id))
    if not requested_ids:
        raise HTTPException(status_code=422, detail="Select at least one topic.")

    topics = (
        await db.execute(
            select(Topic)
            .join(Video, Topic.video_id == Video.id)
            .where(
                Topic.id.in_(requested_ids),
                Topic.video_id == video.id,
                Video.user_id == user_id,
            )
            .order_by(Topic.sort_order, Topic.start_seconds)
        )
    ).scalars().all()
    topic_map = {topic.id: topic for topic in topics}
    if len(topic_map) != len(requested_ids):
        raise HTTPException(status_code=404, detail="One or more selected topics were not found.")
    if video.processing_status != "ready":
        raise HTTPException(status_code=409, detail="Lecture processing must finish before using topic AI.")

    transcript = (
        await db.execute(select(Transcript).where(Transcript.video_id == video.id))
    ).scalar_one_or_none()
    segments: List[TranscriptSegment] = []
    if transcript:
        for topic in topics:
            rows = (
                await db.execute(
                    select(TranscriptSegment)
                    .where(
                        TranscriptSegment.transcript_id == transcript.id,
                        TranscriptSegment.end_seconds > topic.start_seconds,
                        TranscriptSegment.start_seconds < topic.end_seconds,
                    )
                    .order_by(TranscriptSegment.sequence_no)
                )
            ).scalars().all()
            segments.extend(rows)
    segments_by_id = {segment.id: segment for segment in segments}
    source_lines = [
        f"[{float(segment.start_seconds):.1f}s] {segment.text.strip()}"
        for segment in sorted(segments_by_id.values(), key=lambda item: (item.start_seconds, item.sequence_no))
        if segment.text.strip()
    ]

    if video.description:
        source_lines.append(f"Video description: {video.description[:12000]}")
    for topic in topics:
        parent = topic_map.get(topic.parent_topic_id) if topic.parent_topic_id else None
        prefix = f"{parent.title} > " if parent else ""
        source_lines.append(
            f"Selected topic: {prefix}{topic.title} "
            f"({float(topic.start_seconds):.1f}-{float(topic.end_seconds):.1f}s). "
            f"Summary: {topic.summary or 'Not available.'}"
        )
        concepts = topic.key_concepts or []
        if isinstance(concepts, str):
            concepts = [concepts]
        if concepts:
            source_lines.append("Key concepts: " + ", ".join(str(item) for item in concepts))
        details = topic.details or {}
        if isinstance(details, dict):
            for label, values in details.items():
                if isinstance(values, list) and values:
                    source_lines.append(f"{label.replace('_', ' ').title()}: " + "; ".join(str(value) for value in values))
    if not source_lines:
        raise HTTPException(status_code=409, detail="No source content is available for the selected topics.")
    segment_ids = list(dict.fromkeys(
        str(segment_id)
        for topic in topics
        for segment_id in (topic.evidence_segment_ids or [])
    ))
    return topics, "\n".join(source_lines), segment_ids


async def build_video_topic_context(
    db: AsyncSession,
    video: Video,
    user_id: str,
    topic_ids: Iterable[str],
) -> Tuple[List[Topic], str, List[str]]:
    return await build_topic_context(db, video, user_id, topic_ids)
