from fastapi import APIRouter
from typing import Optional
from backend.models.schemas import PipelineRunRequest, PipelineRunResult
from backend.agents.orchestrator import orchestrator
from backend.core.state import session_manager

router = APIRouter(prefix="/pipeline", tags=["Pipeline Orchestrator"])


@router.post("/run", response_model=PipelineRunResult)
async def run_full_pipeline(request: PipelineRunRequest):
    """Execute the end-to-end multi-agent StateGraph pipeline with live SSE telemetry."""
    return await orchestrator.run(request)


@router.get("/status/{session_id}", response_model=Optional[PipelineRunResult])
async def get_pipeline_status(session_id: str):
    """Retrieve the latest StateGraph pipeline execution trace for a session."""
    session = session_manager.get_session(session_id)
    last_run = session.get("last_pipeline_run")
    if isinstance(last_run, dict):
        return PipelineRunResult(**last_run)
    return None
