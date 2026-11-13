from fastapi import APIRouter

from app.api.v1 import admin, auth, community, privacy, study, videos
from app.core import database

api_router = APIRouter()


@api_router.get("/health", tags=["health"])
async def health():
    return {
        "status": "ok",
        "app": "PathZeo Learning",
        "database_mode": database.active_db_mode,
    }


api_router.include_router(auth.router)
api_router.include_router(videos.router)
api_router.include_router(study.router)
api_router.include_router(community.router)
api_router.include_router(admin.router)
api_router.include_router(privacy.router)

