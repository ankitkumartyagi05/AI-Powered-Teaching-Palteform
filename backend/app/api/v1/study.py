import uuid
import asyncio
import logging
import math
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import (
    AnswerOption,
    ExamAttempt,
    ExamResponse,
    Question,
    StudyAsset,
    Topic,
    TopicProgress,
    TopicSelection,
    TopicScratchpad,
    Transcript,
    TranscriptSegment,
    User,
    Video,
)
from app.schemas.study import (
    DiagramRequest,
    ExamGenerateRequest,
    ExamSubmitRequest,
    ExplanationRequest,
    NotesRequest,
)
from app.schemas.video import ScratchpadUpdateRequest, TopicProgressUpdateRequest
from app.services.ai_service import (
    AIConfigurationError,
    AIProviderError,
    generate_learning_content,
    parse_quiz_questions,
)
from app.services.segment_service import build_segments_payload
from app.services.topic_context_service import build_topic_context

router = APIRouter(tags=["study"])
logger = logging.getLogger(__name__)


async def _owned_topic(topic_id: str, user_id: str, db: AsyncSession):
    topic = (
        await db.execute(
            select(Topic)
            .join(Video, Topic.video_id == Video.id)
            .where(Topic.id == topic_id, Video.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")
    return topic


async def _owned_topic_context(
    topic_id: str,
    user_id: str,
    db: AsyncSession,
    topic_ids: Optional[list[str]] = None,
):
    topic = await _owned_topic(topic_id, user_id, db)
    video = (
        await db.execute(select(Video).where(Video.id == topic.video_id, Video.user_id == user_id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    selected_ids = list(dict.fromkeys(topic_ids or [topic.id]))
    if topic.id not in selected_ids:
        raise HTTPException(status_code=422, detail="The requested topic must be part of the selected topics.")
    selected_topics, source_text, segment_ids = await build_topic_context(
        db, video, user_id, selected_ids
    )
    return topic, source_text, selected_topics, segment_ids


async def _generate(instruction: str, topic_title: str, source_text: str) -> str:
    try:
        return await asyncio.to_thread(generate_learning_content, instruction, topic_title, source_text)
    except AIConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AIProviderError as exc:
        logger.warning("Topic AI generation failed: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _asset_response(asset: StudyAsset):
    return {"id": asset.id, "asset_type": asset.asset_type, "content": asset.content}


@router.get("/topics/{topic_id}/assets")
async def list_topic_assets(
    topic_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    topic = await _owned_topic(topic_id, user.id, db)
    assets = (
        await db.execute(
            select(StudyAsset)
            .where(
                StudyAsset.topic_id == topic.id,
                StudyAsset.video_id == topic.video_id,
                StudyAsset.user_id == user.id,
                StudyAsset.asset_type.in_(["notes", "diagram", "explanation"]),
            )
            .order_by(StudyAsset.created_at.desc())
        )
    ).scalars().all()
    return [_asset_response(asset) for asset in assets]


@router.get("/topics/{topic_id}/scratchpad")
async def get_topic_scratchpad(
    topic_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    topic = await _owned_topic(topic_id, user.id, db)
    row = (
        await db.execute(
            select(TopicScratchpad).where(
                TopicScratchpad.user_id == user.id,
                TopicScratchpad.topic_id == topic.id,
            )
        )
    ).scalar_one_or_none()
    return {"topic_id": topic.id, "content": row.content if row else ""}


@router.put("/topics/{topic_id}/scratchpad")
async def save_topic_scratchpad(
    topic_id: str,
    payload: ScratchpadUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    topic = await _owned_topic(topic_id, user.id, db)
    row = (
        await db.execute(
            select(TopicScratchpad).where(
                TopicScratchpad.user_id == user.id,
                TopicScratchpad.topic_id == topic.id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = TopicScratchpad(user_id=user.id, topic_id=topic.id, content=payload.content)
        db.add(row)
    else:
        row.content = payload.content
    await db.commit()
    return {"topic_id": topic.id, "content": row.content}


@router.post("/topics/{topic_id}/notes")
async def generate_topic_notes(
    topic_id: str,
    payload: NotesRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    topic, source_text, selected_topics, segment_ids = await _owned_topic_context(
        topic_id, user.id, db, payload.topic_ids
    )
    context_title = ", ".join(item.title for item in selected_topics)
    format_names = {"structured": "detailed structured study notes", "bullet": "concise bullet-point notes", "cornell": "Cornell notes with cues, detailed notes, and a summary"}
    content = await _generate(
        f"Create {format_names[payload.format_type]} using only the lecture source.",
        context_title,
        source_text,
    )
    asset = StudyAsset(
        video_id=topic.video_id,
        topic_id=topic.id,
        user_id=user.id,
        asset_type="notes",
        content=content,
        model_name="gemini",
        source_segment_ids=segment_ids,
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    return _asset_response(asset)


@router.put("/topics/{topic_id}/progress")
async def update_topic_progress(
    topic_id: str,
    payload: TopicProgressUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    topic = await _owned_topic(topic_id, user.id, db)
    video = (
        await db.execute(select(Video).where(Video.id == topic.video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")

    prog = (
        await db.execute(
            select(TopicProgress).where(TopicProgress.user_id == user.id, TopicProgress.topic_id == topic_id)
        )
    ).scalar_one_or_none()
    if prog and float(prog.completion_percent or 0) >= 99.9:
        return {"topic_id": topic_id, "completion_percent": float(prog.completion_percent)}

    state = await build_segments_payload(db, video, user.id)
    locked_hour = state.get("locked_hour")
    segment = next(
        (item for item in state.get("segments", []) if item["hour"] == locked_hour),
        None,
    )
    if not segment:
        raise HTTPException(status_code=409, detail="No unfinished study session is available.")
    if not (
        float(topic.start_seconds) < float(segment["end_seconds"])
        and float(topic.end_seconds) > float(segment["start_seconds"])
    ):
        raise HTTPException(
            status_code=409,
            detail=f"Complete Study Session {locked_hour} before updating this topic.",
        )

    if not prog:
        prog = TopicProgress(
            user_id=user.id,
            topic_id=topic_id,
            watched_seconds=0,
            completion_percent=0,
            completed_manually=False,
            last_position_seconds=0,
        )
        db.add(prog)
    topic_duration = max(1, math.ceil(float(topic.end_seconds) - float(topic.start_seconds)))
    prog.watched_seconds = min(
        topic_duration,
        max(int(prog.watched_seconds or 0), payload.watched_seconds),
    )
    if payload.completed_manually:
        prog.completion_percent = 100.0
        prog.completed_manually = True
    elif prog.watched_seconds >= topic_duration - 1:
        prog.completion_percent = 100.0
    else:
        derived_percent = (prog.watched_seconds / topic_duration) * 100
        prog.completion_percent = max(
            float(prog.completion_percent or 0),
            min(99.9, derived_percent),
        )
    prog.last_position_seconds = min(
        max(0, payload.last_position_seconds),
        math.ceil(float(topic.end_seconds)),
    )
    await db.commit()
    return {"topic_id": topic_id, "completion_percent": float(prog.completion_percent)}


@router.post("/topics/{topic_id}/explanation")
async def explain_topic(
    topic_id: str,
    payload: ExplanationRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    topic, source_text, selected_topics, segment_ids = await _owned_topic_context(
        topic_id, user.id, db, payload.topic_ids
    )
    context_title = ", ".join(item.title for item in selected_topics)
    question = f" Answer this learner question if supported by the source: {payload.custom_question}" if payload.custom_question else ""
    content = await _generate(
        f"Explain this topic at a {payload.reading_level} reading level, using relevant examples from the source.{question}",
        context_title,
        source_text,
    )
    asset = StudyAsset(
        video_id=topic.video_id,
        topic_id=topic.id,
        user_id=user.id,
        asset_type="explanation",
        content=content,
        model_name="gemini",
        source_segment_ids=segment_ids,
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    return {"id": asset.id, "asset_type": asset.asset_type, "content": asset.content}


@router.post("/topics/{topic_id}/diagram")
async def diagram_topic(
    topic_id: str,
    payload: DiagramRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    topic, source_text, selected_topics, segment_ids = await _owned_topic_context(
        topic_id, user.id, db, payload.topic_ids
    )
    context_title = ", ".join(item.title for item in selected_topics)
    code = await _generate(
        f"Create a valid Mermaid {payload.diagram_type} diagram that visually explains the key ideas and relationships. Return only Mermaid source code, without fences.",
        context_title,
        source_text,
    )
    asset = StudyAsset(
        video_id=topic.video_id,
        topic_id=topic.id,
        user_id=user.id,
        asset_type="diagram",
        content=code,
        model_name="gemini",
        source_segment_ids=segment_ids,
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    return {"id": asset.id, "asset_type": asset.asset_type, "content": asset.content}


@router.post("/videos/{video_id}/notes")
async def generate_notes(
    video_id: str,
    payload: NotesRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    selected_ids = payload.topic_ids
    if not selected_ids:
        selection = (
            await db.execute(
                select(TopicSelection).where(
                    TopicSelection.user_id == user.id,
                    TopicSelection.video_id == video.id,
                )
            )
        ).scalar_one_or_none()
        selected_ids = list(selection.topic_ids or []) if selection else []
    if not selected_ids:
        selected_ids = list(
            (
                await db.execute(
                    select(Topic.id)
                    .where(Topic.video_id == video.id, Topic.parent_topic_id.is_(None))
                    .order_by(Topic.sort_order)
                )
            ).scalars().all()
        )
    if selected_ids:
        selected_topics, source_text, segment_ids = await build_topic_context(
            db, video, user.id, selected_ids
        )
        title = ", ".join(item.title for item in selected_topics)
    else:
        selected_topics = []
        segment_ids = []
        title = video.title
        source_text = ""
        tr = (await db.execute(select(Transcript).where(Transcript.video_id == video.id))).scalar_one_or_none()
        if tr:
            segs = (
                await db.execute(
                    select(TranscriptSegment)
                    .where(TranscriptSegment.transcript_id == tr.id)
                    .order_by(TranscriptSegment.sequence_no)
                )
            ).scalars().all()
            source_text = "\n".join(segment.text for segment in segs if segment.text.strip())
            segment_ids = [segment.id for segment in segs]
        if not source_text:
            raise HTTPException(status_code=409, detail="No lecture source content is available yet.")
    format_names = {"structured": "detailed structured study notes", "bullet": "concise bullet-point notes", "cornell": "Cornell notes with cues, detailed notes, and a summary"}
    content = await _generate(
        f"Create {format_names[payload.format_type]} using only the lecture source.",
        title,
        source_text,
    )
    asset = StudyAsset(
        video_id=video.id,
        user_id=user.id,
        topic_id=selected_topics[0].id if selected_topics else None,
        asset_type="notes",
        content=content,
        model_name="gemini",
        source_segment_ids=segment_ids,
    )
    db.add(asset)
    await db.commit()
    await db.refresh(asset)
    return {"id": asset.id, "asset_type": asset.asset_type, "content": asset.content}


@router.get("/study-assets")
async def list_study_assets(
    video_id: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(StudyAsset).where(StudyAsset.user_id == user.id)
    if video_id:
        stmt = stmt.where(StudyAsset.video_id == video_id)
    rows = (await db.execute(stmt.order_by(StudyAsset.created_at.desc()))).scalars().all()
    return [{"id": a.id, "video_id": a.video_id, "asset_type": a.asset_type, "content": a.content} for a in rows]


@router.get("/study-assets/{asset_id}")
async def get_study_asset(asset_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    asset = (
        await db.execute(select(StudyAsset).where(StudyAsset.id == asset_id, StudyAsset.user_id == user.id))
    ).scalar_one_or_none()
    if not asset:
        raise HTTPException(status_code=404, detail="Study asset not found.")
    return {"id": asset.id, "video_id": asset.video_id, "asset_type": asset.asset_type, "content": asset.content}


@router.post("/videos/{video_id}/exams")
async def generate_exam(
    video_id: str,
    payload: ExamGenerateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    video = (
        await db.execute(select(Video).where(Video.id == video_id, Video.user_id == user.id))
    ).scalar_one_or_none()
    if not video:
        raise HTTPException(status_code=404, detail="Video not found.")
    topic_id = None
    selected_ids = payload.topic_ids or ([payload.topic_id] if payload.topic_id else [])
    if not selected_ids:
        selected_ids = list(
            (
                await db.execute(
                    select(Topic.id)
                    .where(Topic.video_id == video.id, Topic.parent_topic_id.is_(None))
                    .order_by(Topic.sort_order)
                )
            ).scalars().all()
        )
    if selected_ids:
        selected_topics, source_text, segment_ids = await build_topic_context(
            db, video, user.id, selected_ids
        )
        topic_id = selected_topics[0].id
        title = ", ".join(item.title for item in selected_topics)
    else:
        if video.processing_status != "ready":
            raise HTTPException(status_code=409, detail="Lecture processing must finish before generating a quiz.")
        transcript = (
            await db.execute(select(Transcript).where(Transcript.video_id == video.id))
        ).scalar_one_or_none()
        if not transcript:
            raise HTTPException(status_code=409, detail="No lecture source content is available yet.")
        segments = (
            await db.execute(
                select(TranscriptSegment)
                .where(TranscriptSegment.transcript_id == transcript.id)
                .order_by(TranscriptSegment.sequence_no)
            )
        ).scalars().all()
        source_text = "\n".join(segment.text for segment in segments if segment.text.strip())
        segment_ids = [segment.id for segment in segments]
        if not source_text:
            raise HTTPException(status_code=409, detail="No lecture source content is available yet.")
        title = video.title

    raw_questions = await _generate(
        (
            f"Create exactly {payload.question_count} multiple-choice questions based only on this lecture section. "
            'Return JSON with shape {"questions":[{"question_text":"...","explanation":"...","options":[{"text":"...","is_correct":true}]}]}. '
            "Each question must have four options and exactly one correct answer."
        ),
        title,
        source_text,
    )
    try:
        q_specs = parse_quiz_questions(raw_questions, payload.question_count)
    except AIProviderError as exc:
        logger.warning("Quiz generation returned an invalid response: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    attempt_id = str(uuid.uuid4())
    attempt = ExamAttempt(id=attempt_id, user_id=user.id, video_id=video.id, total_questions=len(q_specs))
    db.add(attempt)

    all_questions = []
    all_options = []
    all_responses = []

    for spec in q_specs:
        q_id = str(uuid.uuid4())
        q = Question(
            id=q_id,
            video_id=video.id,
            topic_id=topic_id,
            question_text=spec["question_text"],
            explanation=spec["explanation"],
            source_segment_ids=[],
        )
        all_questions.append(q)
        for idx, opt in enumerate(spec["options"]):
            all_options.append(
                AnswerOption(
                    id=str(uuid.uuid4()),
                    question_id=q_id,
                    option_text=opt["text"],
                    is_correct=opt["is_correct"],
                    sort_order=idx,
                )
            )
        all_responses.append(ExamResponse(id=str(uuid.uuid4()), attempt_id=attempt_id, question_id=q_id))

    db.add_all(all_questions)
    db.add_all(all_options)
    db.add_all(all_responses)
    await db.commit()
    await db.refresh(attempt)
    return {"id": attempt.id, "video_id": attempt.video_id, "status": attempt.status, "total_questions": attempt.total_questions}


@router.get("/attempts/{attempt_id}")
async def get_attempt(attempt_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    attempt = (
        await db.execute(select(ExamAttempt).where(ExamAttempt.id == attempt_id, ExamAttempt.user_id == user.id))
    ).scalar_one_or_none()
    if not attempt:
        raise HTTPException(status_code=404, detail="Exam attempt not found.")
    responses = (await db.execute(select(ExamResponse).where(ExamResponse.attempt_id == attempt.id))).scalars().all()
    q_ids = [r.question_id for r in responses]
    if q_ids:
        questions = (await db.execute(select(Question).where(Question.id.in_(q_ids)))).scalars().all()
        q_map = {q.id: q for q in questions}
        all_opts = (
            await db.execute(
                select(AnswerOption)
                .where(AnswerOption.question_id.in_(q_ids))
                .order_by(AnswerOption.sort_order)
            )
        ).scalars().all()
        opts_by_q = {}
        for o in all_opts:
            opts_by_q.setdefault(o.question_id, []).append(o)
    else:
        q_map = {}
        opts_by_q = {}

    out_questions = []
    for r in responses:
        q = q_map.get(r.question_id)
        if not q:
            continue
        opts = opts_by_q.get(q.id, [])
        out_questions.append(
            {
                "id": q.id,
                "question_text": q.question_text,
                "explanation": q.explanation if attempt.status == "submitted" else None,
                "is_correct": r.is_correct,
                "selected_option_id": r.selected_option_id,
                "options": [
                    {
                        "id": o.id,
                        "option_text": o.option_text,
                        **({"is_correct": o.is_correct} if attempt.status == "submitted" else {}),
                    }
                    for o in opts
                ],
            }
        )

    return {
        "id": attempt.id,
        "video_id": attempt.video_id,
        "status": attempt.status,
        "score_percent": float(attempt.score_percent) if attempt.score_percent is not None else None,
        "correct_count": attempt.correct_count,
        "total_questions": attempt.total_questions,
        "questions": out_questions,
    }


@router.post("/attempts/{attempt_id}/submit")
async def submit_attempt(
    attempt_id: str,
    payload: ExamSubmitRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    attempt = (
        await db.execute(select(ExamAttempt).where(ExamAttempt.id == attempt_id, ExamAttempt.user_id == user.id))
    ).scalar_one_or_none()
    if not attempt:
        raise HTTPException(status_code=404, detail="Exam attempt not found.")

    ans_map = {a.question_id: a.selected_option_id for a in payload.answers}
    responses = (await db.execute(select(ExamResponse).where(ExamResponse.attempt_id == attempt.id))).scalars().all()

    selected_ids = [sel_id for sel_id in ans_map.values() if sel_id]
    if selected_ids:
        opt_rows = (await db.execute(select(AnswerOption).where(AnswerOption.id.in_(selected_ids)))).scalars().all()
        opt_map = {o.id: o for o in opt_rows}
    else:
        opt_map = {}

    correct_count = 0
    for r in responses:
        sel_id = ans_map.get(r.question_id)
        r.selected_option_id = sel_id
        is_corr = False
        if sel_id:
            opt = opt_map.get(sel_id)
            is_corr = bool(opt and opt.question_id == r.question_id and opt.is_correct)
        r.is_correct = is_corr
        if is_corr:
            correct_count += 1

    total = max(1, len(responses))
    attempt.correct_count = correct_count
    attempt.score_percent = round((correct_count / total) * 100.0, 2)
    attempt.status = "submitted"
    attempt.submitted_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.commit()
    return await get_attempt(attempt_id, user, db)

