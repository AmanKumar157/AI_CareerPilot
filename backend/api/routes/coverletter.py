from fastapi import APIRouter, Query
from typing import List, Optional
from backend.models.schemas import (
    CandidateProfile,
    JobDescription,
    CoverLetterRequest,
    CoverLetterResult,
    CoverLetterVerifyRequest,
    CoverLetterVerifyResult,
    ScreeningQAItem,
)
from backend.agents.cover_letter_agent import cover_letter_agent
from backend.api.routes.jobs import DEFAULT_CANDIDATE
from backend.tools.job_api import derive_query_from_profile, job_source_manager
from backend.core.state import session_manager

router = APIRouter(prefix="/coverletter", tags=["Cover Letter"])


async def _resolve_context(session_id: str, job_id: Optional[str] = None):
    """Resolve candidate profile and live target job from session state or external feeds."""
    session = session_manager.get_session(session_id)

    raw_profile = session.get("resume_data")
    profile = (
        CandidateProfile(**raw_profile)
        if isinstance(raw_profile, dict)
        else (raw_profile if isinstance(raw_profile, CandidateProfile) else DEFAULT_CANDIDATE)
    )

    target_job: Optional[JobDescription] = None
    if job_id:
        target_job = job_source_manager.get_job_by_id(job_id)

    if target_job is None:
        raw_job = session.get("target_job")
        if isinstance(raw_job, dict):
            target_job = JobDescription(**raw_job)
        elif isinstance(raw_job, JobDescription):
            target_job = raw_job

    if target_job is None:
        all_jobs = job_source_manager.get_all_jobs()
        if not all_jobs:
            all_jobs = await job_source_manager.search_jobs(candidate_hint=derive_query_from_profile(profile))
        if job_id:
            target_job = job_source_manager.get_job_by_id(job_id)
        if target_job is None and all_jobs:
            target_job = all_jobs[0]

    return profile, target_job


@router.post("/generate", response_model=CoverLetterResult)
async def generate_cover_letter(request: CoverLetterRequest):
    """Generate a tailored cover letter with hallucination guardrail checks and screening Q&A."""
    profile, target_job = await _resolve_context(request.session_id, request.job_id)
    return await cover_letter_agent.generate(
        profile=profile,
        target_job=target_job,
        custom_job_description=request.custom_job_description,
        tone=request.tone,
        session_id=request.session_id,
    )


@router.post("/verify", response_model=CoverLetterVerifyResult)
async def verify_cover_letter(request: CoverLetterVerifyRequest):
    """Cross-verify any edited cover letter text against parsed resume facts."""
    profile, target_job = await _resolve_context(request.session_id, request.job_id)
    return cover_letter_agent.verify_against_resume(
        content=request.content,
        profile=profile,
        target_company=target_job.company if target_job else None,
    )


@router.get("/screening-qa", response_model=List[ScreeningQAItem])
async def get_screening_qa(
    session_id: str = Query("default-session"),
    job_id: Optional[str] = Query(None),
):
    """Generate top 5 behavioral and technical screening question responses."""
    clean_session = session_id if isinstance(session_id, str) else "default-session"
    clean_job_id = job_id if isinstance(job_id, str) else None
    profile, target_job = await _resolve_context(clean_session, clean_job_id)
    return cover_letter_agent.generate_screening_qa(
        profile=profile,
        role_title=target_job.title if target_job else "Senior Software & AI Engineer",
        company_name=target_job.company if target_job else "the engineering team",
        job_reqs=target_job.requirements if target_job else [],
    )
