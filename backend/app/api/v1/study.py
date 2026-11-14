import json
import uuid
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
from app.schemas.video import TopicProgressUpdateRequest
from app.services.ai_service import (
    generate_grounded_notes,
    generate_mermaid_code,
    generate_quiz_questions,
    generate_topic_explanation_text,
)

router = APIRouter(tags=["study"])


@router.put("/topics/{topic_id}/progress")
async def update_topic_progress(
    topic_id: str,
    payload: TopicProgressUpdateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    topic = (await db.execute(select(Topic).where(Topic.id == topic_id))).scalar_one_or_none()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")
    prog = (
        await db.execute(
            select(TopicProgress).where(TopicProgress.user_id == user.id, TopicProgress.topic_id == topic_id)
        )
    ).scalar_one_or_none()
    if not prog:
        prog = TopicProgress(user_id=user.id, topic_id=topic_id)
        db.add(prog)
    prog.watched_seconds = payload.watched_seconds
    prog.completion_percent = payload.completion_percent
    prog.completed_manually = payload.completed_manually
    prog.last_position_seconds = payload.last_position_seconds
    await db.commit()
    return {"topic_id": topic_id, "completion_percent": float(prog.completion_percent)}


@router.post("/topics/{topic_id}/explanation")
async def explain_topic(
    topic_id: str,
    payload: ExplanationRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    topic = (await db.execute(select(Topic).where(Topic.id == topic_id))).scalar_one_or_none()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")
    content = generate_topic_explanation_text(
        topic.title, [topic.summary or ""], payload.reading_level, payload.custom_question or ""
    )
    asset = StudyAsset(
        video_id=topic.video_id,
        topic_id=topic.id,
        user_id=user.id,
        asset_type="explanation",
        content=content,
        model_name="pathzeo-grounded",
        source_segment_ids=topic.evidence_segment_ids,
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
    topic = (await db.execute(select(Topic).where(Topic.id == topic_id))).scalar_one_or_none()
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")
    code = generate_mermaid_code(topic.title, payload.diagram_type)
    asset = StudyAsset(
        video_id=topic.video_id,
        topic_id=topic.id,
        user_id=user.id,
        asset_type="diagram",
        content=code,
        model_name="pathzeo-mermaid",
        source_segment_ids=topic.evidence_segment_ids,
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
    tr = (await db.execute(select(Transcript).where(Transcript.video_id == video.id))).scalar_one_or_none()
    lines = []
    seg_ids = []
    if tr:
        segs = (
            await db.execute(
                select(TranscriptSegment).where(TranscriptSegment.transcript_id == tr.id).order_by(TranscriptSegment.sequence_no)
            )
        ).scalars().all()
        lines = [s.text for s in segs]
        seg_ids = [s.id for s in segs]
    content = generate_grounded_notes(video.title, lines, payload.format_type)
    asset = StudyAsset(
        video_id=video.id,
        user_id=user.id,
        asset_type="notes",
        content=content,
        model_name="pathzeo-notes",
        source_segment_ids=json.dumps(seg_ids),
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
    topics = (await db.execute(select(Topic).where(Topic.video_id == video.id))).scalars().all()
    q_specs = generate_quiz_questions(
        video.title,
        [{"id": t.id, "title": t.title, "summary": t.summary} for t in topics],
        payload.question_count,
    )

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
            topic_id=spec.get("topic_id"),
            question_text=spec["question_text"],
            explanation=spec["explanation"],
            source_segment_ids="[]",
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

