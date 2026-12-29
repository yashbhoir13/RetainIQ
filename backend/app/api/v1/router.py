from fastapi import APIRouter

from app.api.v1 import analytics, auth, events, ml_recs, platform

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(events.router)
api_router.include_router(analytics.router)
api_router.include_router(ml_recs.router)
api_router.include_router(platform.router)
