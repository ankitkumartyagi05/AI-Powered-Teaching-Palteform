import math
from typing import Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Topic, TopicProgress, Video

HOUR_SECONDS = 3600


async def build_segments_payload(db: AsyncSession, video: Video, user_id: str) -> Dict:
    duration = max(0, int(video.duration_seconds or 0))
    topics = (
        await db.execute(select(Topic).where(Topic.video_id == video.id).order_by(Topic.sort_order))
    ).scalars().all()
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

    total_hours = max(1, math.ceil(duration / HOUR_SECONDS)) if duration > 0 else 1
    segments: List[Dict] = []

    for h in range(1, total_hours + 1):
        start_s = (h - 1) * HOUR_SECONDS
        end_s = min(h * HOUR_SECONDS, duration) if duration > 0 else h * HOUR_SECONDS
        seg_topics = [
            t for t in topics if float(t.start_seconds) < end_s and float(t.end_seconds) > start_s
        ]
        if seg_topics:
            pct = sum(float(prog_map[t.id].completion_percent) if t.id in prog_map else 0.0 for t in seg_topics) / len(seg_topics)
        else:
            pct = 0.0
        segments.append(
            {
                "hour": h,
                "start_seconds": start_s,
                "end_seconds": end_s,
                "topic_count": len(seg_topics),
                "completion_percent": round(pct, 1),
                "is_completed": bool(seg_topics and pct >= 99.9),
            }
        )

    # Auto-lock Hour 1 if video hasn't unlocked yet and Hour 1 isn't completed
    locked_hour: Optional[int] = video.locked_hour
    if locked_hour is None and segments and not segments[0]["is_completed"]:
        locked_hour = 1
        video.locked_hour = 1
        await db.commit()
    elif locked_hour is not None:
        current_seg = next((s for s in segments if s["hour"] == locked_hour), None)
        if current_seg and current_seg["is_completed"]:
            video.locked_hour = None
            locked_hour = None
            await db.commit()

    return {
        "video_id": video.id,
        "duration_seconds": duration,
        "locked_hour": locked_hour,
        "segments": segments,
    }

