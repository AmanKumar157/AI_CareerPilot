from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from typing import Optional
from backend.models.schemas import (
    PipelineRunRequest,
    PipelineRunResult,
    CoPilotStartResponse,
    CoPilotApplyRequest,
    CoPilotApplyResponse,
)
from backend.agents.orchestrator import orchestrator
from backend.core.state import session_manager
from backend.tools.pdf_parser import extract_text_from_bytes
from backend.tools.resume_validator import validate_resume_document

router = APIRouter(prefix="/pipeline", tags=["Pipeline Orchestrator"])


@router.post("/run", response_model=PipelineRunResult)
async def run_full_pipeline(request: PipelineRunRequest):
    """Execute the end-to-end multi-agent StateGraph pipeline with live SSE telemetry."""
    try:
        return await orchestrator.run(request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("/status/{session_id}", response_model=Optional[PipelineRunResult])
async def get_pipeline_status(session_id: str):
    """Retrieve the latest StateGraph pipeline execution trace for a session."""
    session = session_manager.get_session(session_id)
    last_run = session.get("last_pipeline_run")
    if isinstance(last_run, dict):
        return PipelineRunResult(**last_run)
    return None


@router.post("/copilot/upload", response_model=CoPilotStartResponse)
async def copilot_upload_and_discover(
    file: UploadFile = File(...),
    session_id: str = Form("default-session"),
):
    """Stage 1 of Autonomous Co-Pilot: upload resume -> parse -> match jobs -> ask student which job to apply for."""
    if not file.filename or not file.filename.lower().endswith((".pdf", ".docx", ".txt")):
        raise HTTPException(status_code=400, detail="Only PDF, DOCX, and TXT files are supported.")

    content = await file.read()
    raw_text = extract_text_from_bytes(content, file.filename)
    if not raw_text or len(raw_text.strip()) < 20:
        raise HTTPException(
            status_code=400,
            detail="Could not extract enough readable text from this file. Please upload a valid resume.",
        )

    # First job: verify via all-MiniLM-L6-v2 embeddings whether uploaded file is a resume
    validation = await validate_resume_document(raw_text, filename=file.filename)
    await session_manager.broadcast_event(
        session_id=session_id,
        event_type="resume_validation" if validation.is_resume else "resume_rejected",
        message=validation.reason,
        data=validation.model_dump(),
    )
    if not validation.is_resume:
        raise HTTPException(status_code=422, detail=validation.reason)

    return await orchestrator.start_autonomous_flow(
        raw_text, session_id=session_id, validation=validation
    )


@router.post("/copilot/apply", response_model=CoPilotApplyResponse)
async def copilot_tailor_and_apply(request: CoPilotApplyRequest):
    """Stage 2 of Autonomous Co-Pilot: tailor resume to chosen job -> generate cover letter -> prep interview."""
    try:
        return await orchestrator.complete_autonomous_flow(
            session_id=request.session_id,
            job_id=request.job_id,
            tone=request.tone,
            raw_resume_text=request.raw_resume_text,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
