from fastapi import APIRouter
from datetime import datetime, timezone
from backend.core.config import get_settings
from backend.models.schemas import HealthCheckResponse
from backend.tools.llm_client import get_active_llm_info

router = APIRouter()
settings = get_settings()


@router.get("/health", response_model=HealthCheckResponse)
async def health_check():
    ai_info = get_active_llm_info()
    return HealthCheckResponse(
        status="healthy",
        app_name=settings.app_name,
        version=settings.app_version,
        timestamp=datetime.now(timezone.utc).isoformat(),
        embedding_model=ai_info["embedding_model"],
        llm_provider=ai_info["llm_provider"],
        llm_model=ai_info["llm_model"],
    )
