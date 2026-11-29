from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.database import get_db
from app.core.security import hash_password
from app.models import FeedbackSubmission, PlatformMessage, Review, User, Video
from app.schemas.admin import (
    AdminFeedbackUpdateRequest,
    AdminReplyMessageRequest,
    AdminResetPasswordRequest,
    AdminReviewUpdateRequest,
    AdminUserUpdateRequest,
)
from app.services.email_service import EmailDeliveryError, send_community_response_email

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/overview")
async def admin_overview(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    total_users = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    total_videos = (await db.execute(select(func.count()).select_from(Video))).scalar_one()
    total_reviews = (await db.execute(select(func.count()).select_from(Review))).scalar_one()
    open_feedback = (
        await db.execute(
            select(func.count()).select_from(FeedbackSubmission).where(FeedbackSubmission.status.in_(["new", "in_progress"]))
        )
    ).scalar_one()
    return {
        "total_users": total_users,
        "total_videos": total_videos,
        "total_reviews": total_reviews,
        "open_feedback": open_feedback,
    }


@router.get("/users")
async def list_users(search: Optional[str] = None, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    stmt = select(User).order_by(User.created_at.desc())
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(User.email.ilike(like) | User.display_name.ilike(like))
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": u.id,
            "email": u.email,
            "display_name": u.display_name,
            "role": u.role,
            "is_active": u.is_active,
            "is_verified": getattr(u, "is_verified", True),
            "created_at": u.created_at,
        }
        for u in rows
    ]


@router.patch("/users/{user_id}")
async def update_user(
    user_id: str,
    payload: AdminUserUpdateRequest,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    u = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not u:
        raise HTTPException(status_code=404, detail="User not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(u, k, v)
    await db.commit()
    return {
        "id": u.id,
        "is_active": u.is_active,
        "is_verified": getattr(u, "is_verified", True),
        "role": u.role,
        "display_name": u.display_name,
    }


@router.delete("/users/{user_id}")
async def delete_user(user_id: str, admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete your own admin account.")
    u = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not u:
        raise HTTPException(status_code=404, detail="User not found.")
    await db.delete(u)
    await db.commit()
    return {"message": "User deleted."}


@router.post("/users/{user_id}/reset-password")
async def reset_user_password(
    user_id: str,
    payload: AdminResetPasswordRequest,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    u = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not u:
        raise HTTPException(status_code=404, detail="User not found.")
    u.password_hash = hash_password(payload.new_password)
    await db.commit()
    return {"message": "Password reset."}


@router.get("/feedback")
async def list_feedback(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(FeedbackSubmission).order_by(FeedbackSubmission.created_at.desc()))).scalars().all()
    return [
        {
            "id": f.id,
            "sender_name": f.sender_name,
            "sender_email": f.sender_email,
            "category": f.category,
            "subject": f.subject,
            "message": f.message,
            "admin_notes": f.admin_notes,
            "status": f.status,
            "created_at": f.created_at,
        }
        for f in rows
    ]


@router.patch("/feedback/{feedback_id}")
async def update_feedback(
    feedback_id: str,
    payload: AdminFeedbackUpdateRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    fb = (await db.execute(select(FeedbackSubmission).where(FeedbackSubmission.id == feedback_id))).scalar_one_or_none()
    if not fb:
        raise HTTPException(status_code=404, detail="Feedback not found.")
    if payload.status is not None:
        fb.status = payload.status
        if payload.status == "resolved":
            fb.resolved_by_id = admin.id
            fb.resolved_at = datetime.now(timezone.utc).replace(tzinfo=None)
    if payload.admin_notes is not None:
        fb.admin_notes = payload.admin_notes
    if payload.response is not None:
        fb.admin_notes = payload.response
    await db.commit()
    if payload.response is not None:
        try:
            await send_community_response_email(
                fb.sender_email,
                fb.sender_name,
                fb.subject,
                payload.response,
                "feedback",
            )
        except EmailDeliveryError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Feedback response was saved, but its email could not be delivered. Retry the response to send it.",
            ) from exc
    return {"id": fb.id, "status": fb.status, "email_sent": payload.response is not None}


@router.delete("/feedback/{feedback_id}")
async def delete_feedback(feedback_id: str, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    fb = (await db.execute(select(FeedbackSubmission).where(FeedbackSubmission.id == feedback_id))).scalar_one_or_none()
    if fb:
        await db.delete(fb)
        await db.commit()
    return {"message": "Feedback deleted."}


@router.get("/reviews")
async def list_reviews(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(Review, User.display_name).join(User, User.id == Review.user_id).order_by(Review.created_at.desc())
        )
    ).all()
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "author_name": name,
            "rating": r.rating,
            "title": r.title,
            "comment": r.comment,
            "is_approved": r.is_approved,
            "admin_reply": r.admin_reply,
        }
        for r, name in rows
    ]


@router.patch("/reviews/{review_id}")
async def update_review(
    review_id: str,
    payload: AdminReviewUpdateRequest,
    _: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    record = (
        await db.execute(
            select(Review, User).join(User, User.id == Review.user_id).where(Review.id == review_id)
        )
    ).one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="Review not found.")
    rev, review_user = record
    if payload.is_approved is not None:
        rev.is_approved = payload.is_approved
    if payload.admin_reply is not None:
        rev.admin_reply = payload.admin_reply
        rev.admin_replied_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.commit()
    if payload.admin_reply is not None:
        try:
            await send_community_response_email(
                review_user.email,
                review_user.display_name,
                rev.title,
                payload.admin_reply,
                "review",
            )
        except EmailDeliveryError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Review reply was saved, but its email could not be delivered. Retry the reply to send it.",
            ) from exc
    return {"id": rev.id, "is_approved": rev.is_approved, "email_sent": payload.admin_reply is not None}


@router.delete("/reviews/{review_id}")
async def delete_review(review_id: str, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    rev = (await db.execute(select(Review).where(Review.id == review_id))).scalar_one_or_none()
    if rev:
        await db.delete(rev)
        await db.commit()
    return {"message": "Review deleted."}


@router.get("/messages")
async def list_messages(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(PlatformMessage).order_by(PlatformMessage.created_at.desc()))).scalars().all()
    return [
        {
            "id": m.id,
            "thread_id": m.thread_id,
            "sender_name": m.sender_name,
            "sender_email": m.sender_email,
            "subject": m.subject,
            "body": m.body,
            "is_from_admin": m.is_from_admin,
            "is_read": m.is_read,
            "created_at": m.created_at,
        }
        for m in rows
    ]


@router.post("/messages/{message_id}/reply")
async def reply_message(
    message_id: str,
    payload: AdminReplyMessageRequest,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    orig = (await db.execute(select(PlatformMessage).where(PlatformMessage.id == message_id))).scalar_one_or_none()
    if not orig:
        raise HTTPException(status_code=404, detail="Message not found.")
    reply = PlatformMessage(
        thread_id=orig.thread_id,
        sender_id=admin.id,
        recipient_id=orig.sender_id or orig.recipient_id,
        sender_name=admin.display_name,
        sender_email=admin.email,
        subject=f"Re: {orig.subject}",
        body=payload.body,
        is_from_admin=True,
        is_read=False,
    )
    db.add(reply)
    orig.is_read = True
    await db.commit()
    try:
        await send_community_response_email(
            orig.sender_email,
            orig.sender_name,
            reply.subject,
            payload.body,
            "support message",
        )
    except EmailDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Support reply was saved, but its email could not be delivered. Retry the reply to send it.",
        ) from exc
    return {"id": reply.id, "message": "Reply sent.", "email_sent": True}


@router.patch("/messages/{message_id}/read")
async def admin_mark_read(message_id: str, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    m = (await db.execute(select(PlatformMessage).where(PlatformMessage.id == message_id))).scalar_one_or_none()
    if m:
        m.is_read = True
        await db.commit()
    return {"message": "Marked read."}


@router.delete("/messages/{message_id}")
async def admin_delete_message(message_id: str, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    m = (await db.execute(select(PlatformMessage).where(PlatformMessage.id == message_id))).scalar_one_or_none()
    if m:
        await db.delete(m)
        await db.commit()
    return {"message": "Message deleted."}


@router.get("/videos")
async def list_all_videos(_: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Video).order_by(Video.created_at.desc()))).scalars().all()
    return [
        {
            "id": v.id,
            "user_id": v.user_id,
            "title": v.title,
            "source_type": v.source_type,
            "processing_status": v.processing_status,
            "created_at": v.created_at,
        }
        for v in rows
    ]


@router.delete("/videos/{video_id}")
async def admin_delete_video(video_id: str, _: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    v = (await db.execute(select(Video).where(Video.id == video_id))).scalar_one_or_none()
    if v:
        await db.delete(v)
        await db.commit()
    return {"message": "Video deleted."}

