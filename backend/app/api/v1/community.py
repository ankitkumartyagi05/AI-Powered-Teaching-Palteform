import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_optional_user
from app.core.database import get_db
from app.models import FeedbackSubmission, PlatformMessage, Review, User, Video
from app.schemas.community import FeedbackRequest, MessageRequest, ReviewRequest

router = APIRouter(tags=["community"])


@router.get("/public/overview")
async def public_overview(reviews_limit: int = Query(6, ge=1, le=20), db: AsyncSession = Depends(get_db)):
    total_users = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    total_videos = (
        await db.execute(select(func.count()).select_from(Video).where(Video.deleted_at.is_(None)))
    ).scalar_one()
    rev_stats = (
        await db.execute(
            select(func.count(Review.id), func.avg(Review.rating)).where(Review.is_approved.is_(True))
        )
    ).one()
    total_reviews = rev_stats[0]
    avg_rating = rev_stats[1]

    reviews = (
        await db.execute(
            select(Review, User.display_name)
            .join(User, User.id == Review.user_id)
            .where(Review.is_approved.is_(True))
            .order_by(Review.created_at.desc())
            .limit(reviews_limit)
        )
    ).all()

    return {
        "stats": {
            "total_users": total_users,
            "total_videos": total_videos,
            "total_reviews": total_reviews,
            "average_rating": round(float(avg_rating), 2) if avg_rating is not None else None,
        },
        "reviews": [
            {
                "id": r.id,
                "rating": r.rating,
                "title": r.title,
                "comment": r.comment,
                "institution_or_role": r.institution_or_role,
                "author_name": name,
                "admin_reply": r.admin_reply,
                "created_at": r.created_at,
            }
            for r, name in reviews
        ],
    }


@router.get("/reviews")
async def list_reviews(
    rating: Optional[int] = Query(default=None, ge=1, le=5),
    search: Optional[str] = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Review, User.display_name).join(User, User.id == Review.user_id).where(Review.is_approved.is_(True))
    if rating is not None:
        stmt = stmt.where(Review.rating == rating)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(Review.title.ilike(like) | Review.comment.ilike(like))
    rows = (await db.execute(stmt.order_by(Review.created_at.desc()).offset(offset).limit(limit))).all()
    return {
        "items": [
            {
                "id": r.id,
                "rating": r.rating,
                "title": r.title,
                "comment": r.comment,
                "institution_or_role": r.institution_or_role,
                "author_name": name,
                "admin_reply": r.admin_reply,
                "created_at": r.created_at,
            }
            for r, name in rows
        ]
    }


@router.get("/reviews/me")
async def get_my_review(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rev = (await db.execute(select(Review).where(Review.user_id == user.id))).scalar_one_or_none()
    if not rev:
        return None
    return {
        "id": rev.id,
        "rating": rev.rating,
        "title": rev.title,
        "comment": rev.comment,
        "institution_or_role": rev.institution_or_role,
        "created_at": rev.created_at,
    }


@router.post("/reviews", status_code=status.HTTP_201_CREATED)
async def upsert_review(
    payload: ReviewRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rev = (await db.execute(select(Review).where(Review.user_id == user.id))).scalar_one_or_none()
    if not rev:
        rev = Review(user_id=user.id, rating=payload.rating, title=payload.title, comment=payload.comment)
        db.add(rev)
    else:
        rev.rating = payload.rating
        rev.title = payload.title
        rev.comment = payload.comment
    rev.institution_or_role = payload.institution_or_role
    await db.commit()
    await db.refresh(rev)
    return {"id": rev.id, "rating": rev.rating, "title": rev.title, "comment": rev.comment}


@router.delete("/reviews/me")
async def delete_my_review(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rev = (await db.execute(select(Review).where(Review.user_id == user.id))).scalar_one_or_none()
    if rev:
        await db.delete(rev)
        await db.commit()
    return {"message": "Review deleted."}


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    payload: FeedbackRequest,
    user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    fb = FeedbackSubmission(
        user_id=user.id if user else None,
        sender_name=payload.sender_name,
        sender_email=str(payload.sender_email),
        category=payload.category,
        subject=payload.subject,
        message=payload.message,
        rating=payload.rating,
    )
    db.add(fb)
    await db.commit()
    await db.refresh(fb)
    return {"id": fb.id, "status": fb.status, "message": "Feedback received."}


@router.get("/feedback/mine")
async def my_feedback(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(FeedbackSubmission).where(FeedbackSubmission.user_id == user.id).order_by(FeedbackSubmission.created_at.desc())
        )
    ).scalars().all()
    return {"items": [{"id": f.id, "subject": f.subject, "status": f.status, "created_at": f.created_at} for f in rows]}


@router.post("/messages", status_code=status.HTTP_201_CREATED)
async def send_message(
    payload: MessageRequest,
    user: Optional[User] = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
):
    if not user and not (payload.sender_name and payload.sender_email):
        raise HTTPException(status_code=422, detail="Name and email are required for guest messages.")
    msg = PlatformMessage(
        thread_id=payload.thread_id or str(uuid.uuid4()),
        sender_id=user.id if user else None,
        recipient_id=user.id if user else None,
        sender_name=user.display_name if user else (payload.sender_name or "Guest"),
        sender_email=user.email if user else str(payload.sender_email),
        subject=payload.subject,
        body=payload.body,
        is_from_admin=False,
        is_read=False,
    )
    db.add(msg)
    await db.commit()
    await db.refresh(msg)
    return {"id": msg.id, "thread_id": msg.thread_id, "message": "Message sent."}


@router.get("/messages/mine")
async def my_messages(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(PlatformMessage)
            .where((PlatformMessage.sender_id == user.id) | (PlatformMessage.recipient_id == user.id))
            .order_by(PlatformMessage.created_at.desc())
        )
    ).scalars().all()
    unread = sum(1 for m in rows if m.is_from_admin and not m.is_read)
    return {
        "items": [
            {
                "id": m.id,
                "thread_id": m.thread_id,
                "subject": m.subject,
                "body": m.body,
                "is_from_admin": m.is_from_admin,
                "is_read": m.is_read,
                "created_at": m.created_at,
            }
            for m in rows
        ],
        "unread_from_admin": unread,
    }


@router.put("/messages/{message_id}/read")
async def mark_read(message_id: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    msg = (
        await db.execute(
            select(PlatformMessage).where(PlatformMessage.id == message_id, PlatformMessage.recipient_id == user.id)
        )
    ).scalar_one_or_none()
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found.")
    msg.is_read = True
    await db.commit()
    return {"message": "Marked as read."}

