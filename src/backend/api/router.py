from api.routes.documents import router as documents_router
from fastapi import APIRouter

from api.routes.health import router as health_router
from api.routes.market import router as market_router
from api.routes.reports import router as reports_router
from api.routes.conversations import router as conversations_router
from api.routes.ingestion_batches import (
    router as ingestion_batches_router,
)

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(health_router)
api_router.include_router(market_router)
api_router.include_router(documents_router)
api_router.include_router(reports_router)
api_router.include_router(conversations_router)
api_router.include_router(ingestion_batches_router)