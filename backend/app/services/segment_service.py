import math
from typing import Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Topic, TopicProgress, Video

SEGMENT_SECONDS = 1800  # Half hour (30 minutes) focus sessions


async def build_segments_payload(db: AsyncSession, video: Video, user_id: str) -> Dict:
    topics = (
        await db.execute(
            select(Topic)
            .where(Topic.video_id == video.id, Topic.parent_topic_id.is_(None))
            .order_by(Topic.sort_order)
        )
    ).scalars().all()
    duration = max(
        max(0, int(video.duration_seconds or 0)),
        math.ceil(max((float(topic.end_seconds) for topic in topics), default=0)),
    )
    if not topics:
        if video.locked_hour is not None:
            video.locked_hour = None
            await db.commit()
        return {
            "video_id": video.id,
            "duration_seconds": duration,
            "segment_duration_seconds": SEGMENT_SECONDS,
            "locked_hour": None,
            "segments": [],
            "total_topics": 0,
            "completed_topics": 0,
            "lecture_completion_percent": 0.0,
        }

    if topics:
        progress_rows = (
            await db.execute(
                select(TopicProgress).where(
                    TopicProgress.user_id == user_id,
                    TopicProgress.topic_id.in_([t.id for t in topics]),
                )
            )
        ).scalars().all()
        prog_map = {p.topic_id: p for p in progress_rows}
    else:
        prog_map = {}

    total_segments = max(1, math.ceil(duration / SEGMENT_SECONDS)) if duration > 0 else 1
    segments: List[Dict] = []

    for h in range(1, total_segments + 1):
        start_s = (h - 1) * SEGMENT_SECONDS
        end_s = min(h * SEGMENT_SECONDS, duration) if duration > 0 else h * SEGMENT_SECONDS
        seg_topics = [
            t for t in topics if float(t.start_seconds) < end_s and float(t.end_seconds) > start_s
        ]
        if seg_topics:
            completed_topics = sum(
                1 for t in seg_topics if t.id in prog_map and float(prog_map[t.id].completion_percent or 0) >= 99.9
            )
            pct = round((completed_topics / len(seg_topics)) * 100, 1)
        else:
            completed_topics = 0
            pct = 0.0

        segments.append(
            {
                "hour": h,  # preserved as identifier for lockSegmentHour and backward compatibility
                "segment_index": h,
                "start_seconds": start_s,
                "end_seconds": end_s,
                "topic_count": len(seg_topics),
                "completed_topic_count": completed_topics,
                "completion_percent": pct,
                "is_completed": completed_topics == len(seg_topics),
            }
        )

    # Keep exactly the earliest unfinished session locked for sequential study.
    locked_hour: Optional[int] = video.locked_hour
    if locked_hour is not None:
        current_seg = next((s for s in segments if s["hour"] == locked_hour), None)
        if not current_seg or current_seg["is_completed"]:
            locked_hour = None

    if locked_hour is None:
        next_segment = next((segment for segment in segments if not segment["is_completed"]), None)
        if next_segment:
            locked_hour = next_segment["hour"]

    if video.locked_hour != locked_hour:
        video.locked_hour = locked_hour
        await db.commit()

    total_lecture_topics = len(topics)
    completed_lecture_topics = sum(
        1 for t in topics if t.id in prog_map and float(prog_map[t.id].completion_percent or 0) >= 99.9
    )
    lecture_completion_percent = (
        round((completed_lecture_topics / total_lecture_topics) * 100, 1)
        if total_lecture_topics
        else 0.0
    )

    return {
        "video_id": video.id,
        "duration_seconds": duration,
        "segment_duration_seconds": SEGMENT_SECONDS,
        "locked_hour": locked_hour,
        "segments": segments,
        "total_topics": total_lecture_topics,
        "completed_topics": completed_lecture_topics,
        "lecture_completion_percent": lecture_completion_percent,
    }
