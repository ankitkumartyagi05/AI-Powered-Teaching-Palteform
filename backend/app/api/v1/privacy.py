import secrets
from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_optional_user
from app.core.audit import extract_client_ip, log_security_event
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.models.entities import (
    ConsentRecord,
    ExamAttempt,
    FeedbackSubmission,
    GrievanceTicket,
    Review,
    TopicProgress,
    TopicScratchpad,
    User,
    Video,
)
from app.schemas.privacy import (
    ConsentRecordResponse,
    ConsentSubmitRequest,
    ConsentWithdrawRequest,
    DataExportResponse,
    GrievanceResponse,
    GrievanceSubmitRequest,
)
from app.services.email_service import send_email

router = APIRouter(prefix="/privacy", tags=["privacy"])


@router.get("/policy-info")
async def get_policy_info():
    """Returns statutory Data Fiduciary identity, policy version, and Grievance Officer details under India DPDP Act, 2023."""
    return {
        "platform_name": "PathZeo Learning",
        "data_fiduciary": "PathZeo Learning Platform",
        "jurisdiction": "Republic of India",
        "applicable_regulations": [
            "Digital Personal Data Protection Act, 2023 (DPDP Act, 2023)",
            "Draft Digital Personal Data Protection Rules, 2025",
            "Information Technology Act, 2000 & IT (Reasonable Security Practices) Rules, 2011",
        ],
        "current_policy_version": "2026.1",
        "effective_date": "2026-01-01",
        "grievance_officer": {
            "name": "Ankit Kumar Tyagi",
            "designation": "Data Protection & Grievance Redressal Officer",
            "email": "privacy@pathzeo.com",
            "secondary_email": "grievance@pathzeo.com",
            "address": "PathZeo Learning Grievance Cell, New Delhi, India",
            "acknowledgement_timeline": "Within 24 hours",
            "resolution_timeline": "Within 30 calendar days",
        },
        "rights_supported": [
            "Right to Access Summary of Personal Data & Processing Activities",
            "Right to Correction and Updating of Inaccurate Data",
            "Right to Erasure / Account Deletion",
            "Right to Grievance Redressal",
            "Right to Nominate",
        ],
    }


@router.post("/consent", response_model=ConsentRecordResponse)
async def record_consent(
    payload: ConsentSubmitRequest,
    request: Request,
    user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    """Records granular, verifiable learner or guardian consent timestamp, purpose, and version."""
    client_ip = extract_client_ip(request)
    user_agent = request.headers.get("user-agent", "")[:256]
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    # Check for existing active consent for this user/type
    user_id = user.id if user else None
    existing = None
    if user_id:
        existing = (
            await db.execute(
                select(ConsentRecord).where(
                    ConsentRecord.user_id == user_id,
                    ConsentRecord.consent_type == payload.consent_type,
                )
            )
        ).scalar_one_or_none()

    if existing:
        existing.is_given = payload.is_given
        existing.policy_version = payload.policy_version
        existing.ip_address = client_ip
        existing.user_agent = user_agent
        existing.withdrawn_at = None if payload.is_given else now
        await db.commit()
        await db.refresh(existing)
        record = existing
    else:
        record = ConsentRecord(
            user_id=user_id,
            consent_type=payload.consent_type,
            policy_version=payload.policy_version,
            is_given=payload.is_given,
            ip_address=client_ip,
            user_agent=user_agent,
            withdrawn_at=None if payload.is_given else now,
        )
        db.add(record)
        await db.commit()
        await db.refresh(record)

    log_security_event(
        "DPDP_CONSENT_RECORDED",
        "consent",
        "given" if payload.is_given else "denied",
        user_id=user_id,
        details={"type": payload.consent_type, "version": payload.policy_version},
    )

    return ConsentRecordResponse(
        id=record.id,
        consent_type=record.consent_type,
        policy_version=record.policy_version,
        is_given=record.is_given,
        withdrawn_at=record.withdrawn_at,
        created_at=record.created_at,
    )


@router.get("/consent", response_model=List[ConsentRecordResponse])
async def list_consents(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lists all active and historical consent records for the authenticated learner."""
    records = (
        await db.execute(
            select(ConsentRecord)
            .where(ConsentRecord.user_id == user.id)
            .order_by(ConsentRecord.created_at.desc())
        )
    ).scalars().all()

    return [
        ConsentRecordResponse(
            id=r.id,
            consent_type=r.consent_type,
            policy_version=r.policy_version,
            is_given=r.is_given,
            withdrawn_at=r.withdrawn_at,
            created_at=r.created_at,
        )
        for r in records
    ]


@router.post("/consent/withdraw")
async def withdraw_consent(
    payload: ConsentWithdrawRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Enforces learner's DPDP right to withdraw consent without undue impediment."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    records = (
        await db.execute(
            select(ConsentRecord).where(
                ConsentRecord.user_id == user.id,
                ConsentRecord.consent_type == payload.consent_type,
            )
        )
    ).scalars().all()

    if not records:
        record = ConsentRecord(
            user_id=user.id,
            consent_type=payload.consent_type,
            policy_version="2026.1",
            is_given=False,
            ip_address=extract_client_ip(request),
            user_agent=request.headers.get("user-agent", "")[:256],
            withdrawn_at=now,
        )
        db.add(record)
    else:
        for r in records:
            r.is_given = False
            r.withdrawn_at = now

    await db.commit()
    log_security_event(
        "DPDP_CONSENT_WITHDRAWN",
        "consent",
        "withdrawn",
        user_id=user.id,
        details={"type": payload.consent_type},
    )
    return {
        "message": f"Consent for '{payload.consent_type}' has been successfully withdrawn.",
        "withdrawn_at": now.isoformat(),
    }


@router.get("/export-data", response_model=DataExportResponse)
async def export_my_data(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Enforces DPDP Right to Access (Section 11). Exports all user profile, video progress, notes, exam attempts, and consent logs as a machine-readable archive."""
    # 1. Profile
    profile = {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "role": user.role,
        "date_of_birth": user.date_of_birth.isoformat() if user.date_of_birth else None,
        "phone": user.phone,
        "institution": user.institution,
        "grade_or_course": user.grade_or_course,
        "learning_goal": user.learning_goal,
        "bio": user.bio,
        "city": user.city,
        "preferred_theme": user.preferred_theme,
        "guardian_name": user.guardian_name,
        "guardian_relationship": user.guardian_relationship,
        "guardian_phone": user.guardian_phone,
        "guardian_email": user.guardian_email,
        "totp_enabled": user.totp_enabled,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }

    # 2. Consents
    consents = (
        await db.execute(select(ConsentRecord).where(ConsentRecord.user_id == user.id))
    ).scalars().all()
    consent_list = [
        {
            "consent_type": c.consent_type,
            "policy_version": c.policy_version,
            "is_given": c.is_given,
            "withdrawn_at": c.withdrawn_at.isoformat() if c.withdrawn_at else None,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        }
        for c in consents
    ]

    # 3. Learning videos
    videos = (
        await db.execute(select(Video).where(Video.user_id == user.id))
    ).scalars().all()
    video_list = [
        {
            "id": v.id,
            "title": v.title,
            "youtube_url": v.source_url,
            "duration_seconds": v.duration_seconds,
            "status": v.processing_status,
            "created_at": v.created_at.isoformat() if v.created_at else None,
        }
        for v in videos
    ]

    # 4. Exam attempts
    progress_rows = (
        await db.execute(select(TopicProgress).where(TopicProgress.user_id == user.id))
    ).scalars().all()
    topic_progress = [
        {
            "topic_id": row.topic_id,
            "watched_seconds": row.watched_seconds,
            "completion_percent": float(row.completion_percent),
            "completed_manually": row.completed_manually,
            "last_position_seconds": row.last_position_seconds,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row in progress_rows
    ]
    scratchpad_rows = (
        await db.execute(select(TopicScratchpad).where(TopicScratchpad.user_id == user.id))
    ).scalars().all()
    topic_scratchpads = [
        {
            "topic_id": row.topic_id,
            "content": row.content,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row in scratchpad_rows
    ]

    # 5. Exam attempts
    attempts = (
        await db.execute(select(ExamAttempt).where(ExamAttempt.user_id == user.id))
    ).scalars().all()
    attempt_list = [
        {
            "id": a.id,
            "video_id": a.video_id,
            "total_questions": a.total_questions,
            "correct_count": a.correct_count,
            "score_percent": float(a.score_percent) if a.score_percent is not None else None,
            "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
        }
        for a in attempts
    ]

    # 6. Reviews
    reviews = (
        await db.execute(select(Review).where(Review.user_id == user.id))
    ).scalars().all()
    review_list = [
        {
            "id": r.id,
            "rating": r.rating,
            "title": r.title,
            "comment": r.comment,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in reviews
    ]

    # 7. Feedback submissions
    feedback = (
        await db.execute(select(FeedbackSubmission).where(FeedbackSubmission.user_id == user.id))
    ).scalars().all()
    feedback_list = [
        {
            "id": f.id,
            "category": f.category,
            "subject": f.subject,
            "message": f.message,
            "status": f.status,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }
        for f in feedback
    ]

    log_security_event("DPDP_DATA_EXPORT", "privacy", "exported", user_id=user.id, email=user.email)

    return DataExportResponse(
        export_timestamp=datetime.now(timezone.utc).replace(tzinfo=None),
        platform="PathZeo Learning",
        user_id=user.id,
        profile=profile,
        consents=consent_list,
        learning_videos=video_list,
        topic_progress=topic_progress,
        topic_scratchpads=topic_scratchpads,
        exam_attempts=attempt_list,
        reviews=review_list,
        feedback_submissions=feedback_list,
        privacy_notice="This data export is provided pursuant to Section 11 of India's Digital Personal Data Protection Act, 2023.",
    )


@router.post("/grievance", response_model=GrievanceResponse)
async def submit_grievance(
    payload: GrievanceSubmitRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    """Submits a statutory privacy grievance to the Grievance Redressal Officer under DPDP Act, 2023 Section 13."""
    client_ip = extract_client_ip(request)
    limiter.check_rate_limit(f"grievance:ip:{client_ip}", max_requests=5, window_seconds=1800)

    # Generate formal ticket number: PZ-GRV-YYYYMMDD-XXXX
    date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    random_suffix = secrets.token_hex(3).upper()
    ticket_num = f"PZ-GRV-{date_str}-{random_suffix}"

    ticket = GrievanceTicket(
        ticket_number=ticket_num,
        user_id=user.id if user else None,
        complainant_name=payload.complainant_name.strip(),
        complainant_email=str(payload.complainant_email).strip().lower(),
        category=payload.category,
        subject=payload.subject.strip(),
        description=payload.description.strip(),
        status="submitted",
    )
    db.add(ticket)
    await db.commit()
    await db.refresh(ticket)

    # Send the acknowledgement through the configured transactional email API.
    ack_subject = f"[{ticket_num}] Grievance Acknowledgement — PathZeo Learning"
    ack_body = (
        f"Dear {ticket.complainant_name},\n\n"
        f"We have received your privacy/data protection grievance under Ticket Number: {ticket_num}.\n"
        f"Category: {ticket.category}\n"
        f"Subject: {ticket.subject}\n\n"
        f"Our Grievance Redressal Officer will acknowledge your grievance within 24 hours and investigate the matter "
        f"pursuant to the Digital Personal Data Protection Act, 2023. Resolution will be provided within 30 days.\n\n"
        f"Sincerely,\n"
        f"Data Protection & Grievance Cell\n"
        f"PathZeo Learning"
    )
    ack_html = (
        f"<div style='font-family:sans-serif; color:#1e293b; max-width:600px; margin:auto;'>"
        f"<h2 style='color:#0f766e;'>Grievance Acknowledgement</h2>"
        f"<p>Dear <strong>{ticket.complainant_name}</strong>,</p>"
        f"<p>Your privacy grievance has been officially registered under the Digital Personal Data Protection Act, 2023.</p>"
        f"<div style='background:#f1f5f9; padding:15px; border-radius:8px; margin:15px 0;'>"
        f"<div><strong>Ticket Number:</strong> {ticket_num}</div>"
        f"<div><strong>Category:</strong> {ticket.category}</div>"
        f"<div><strong>Subject:</strong> {ticket.subject}</div>"
        f"<div><strong>Status:</strong> Submitted</div>"
        f"</div>"
        f"<p>Our Grievance Redressal Officer will investigate your concern and provide a written response within 30 calendar days.</p>"
        f"<p style='color:#64748b; font-size:12px;'>PathZeo Learning Grievance Redressal Cell • privacy@pathzeo.com</p>"
        f"</div>"
    )
    background_tasks.add_task(
        send_email,
        ticket.complainant_email,
        ack_subject,
        ack_html,
        ack_body,
    )

    log_security_event(
        "DPDP_GRIEVANCE_FILED",
        "grievance",
        "created",
        user_id=ticket.user_id,
        email=ticket.complainant_email,
        details={"ticket": ticket_num, "category": ticket.category},
    )

    return GrievanceResponse(
        ticket_number=ticket.ticket_number,
        status=ticket.status,
        category=ticket.category,
        subject=ticket.subject,
        created_at=ticket.created_at,
        message=f"Grievance registered under ticket number {ticket_num}. An acknowledgement has been dispatched.",
    )


@router.get("/grievance/{ticket_number}")
async def get_grievance_status(
    ticket_number: str,
    db: AsyncSession = Depends(get_db),
):
    """Enables complainants to check the statutory resolution status of their grievance."""
    ticket = (
        await db.execute(
            select(GrievanceTicket).where(GrievanceTicket.ticket_number == ticket_number.strip().upper())
        )
    ).scalar_one_or_none()

    if not ticket:
        raise HTTPException(status_code=404, detail="Grievance ticket not found.")

    return {
        "ticket_number": ticket.ticket_number,
        "category": ticket.category,
        "subject": ticket.subject,
        "status": ticket.status,
        "created_at": ticket.created_at.isoformat(),
        "resolved_at": ticket.resolved_at.isoformat() if ticket.resolved_at else None,
        "resolution_notes": ticket.resolution_notes if ticket.status == "resolved" else None,
    }
