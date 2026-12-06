from fastapi import APIRouter, Query
from typing import List, Optional
from backend.models.schemas import (
    CandidateProfile,
    JobDescription,
    InterviewQuestion,
    InterviewAnswerEvaluation,
    InterviewSessionState,
)
from backend.agents.interview_agent import interview_agent
from backend.agents.job_match_agent import job_match_agent
from backend.api.routes.jobs import DEFAULT_CANDIDATE
from backend.tools.job_api import job_source_manager
from backend.core.state import session_manager

router = APIRouter(prefix="/interview", tags=["Interview Prep"])


def _find_job_in_session_matches(session: dict, job_id: Optional[str]) -> Optional[JobDescription]:
    if not job_id:
        return None
    for item in session.get("matched_jobs") or []:
        if isinstance(item, dict):
            raw_j = item.get("job")
            if isinstance(raw_j, dict) and raw_j.get("id") == job_id:
                return JobDescription(**raw_j)
    return None


async def _resolve_interview_context(session_id: str, job_id: Optional[str] = None):
    session = session_manager.get_session(session_id)
    raw_profile = session.get("resume_data")
    profile = (
        CandidateProfile(**raw_profile)
        if isinstance(raw_profile, dict)
        else (raw_profile if isinstance(raw_profile, CandidateProfile) else DEFAULT_CANDIDATE)
    )

    target_job: Optional[JobDescription] = None
    if job_id:
        target_job = job_source_manager.get_job_by_id(job_id) or _find_job_in_session_matches(session, job_id)
        if target_job is not None:
            session_manager.update_session(session_id, "target_job", target_job.model_dump())

    if target_job is None:
        raw_job = session.get("target_job")
        if isinstance(raw_job, dict):
            target_job = JobDescription(
                id=str(raw_job.get("id") or "custom-target-role"),
                title=str(raw_job.get("title") or "Target Role"),
                company=str(raw_job.get("company") or "Target Company"),
                location=str(raw_job.get("location") or "Remote / Flexible"),
                description=str(raw_job.get("description") or ""),
                requirements=list(raw_job.get("requirements") or []),
                salary_range=raw_job.get("salary_range"),
                employment_type=str(raw_job.get("employment_type") or "Full-time"),
                posted_date=raw_job.get("posted_date"),
                apply_url=raw_job.get("apply_url"),
            )
        elif isinstance(raw_job, JobDescription):
            target_job = raw_job

    # Never fall back to an unranked raw job; use candidate's top matched job
    if target_job is None:
        saved_matches = session.get("matched_jobs") or []
        if saved_matches and isinstance(saved_matches[0], dict) and isinstance(saved_matches[0].get("job"), dict):
            target_job = JobDescription(**saved_matches[0]["job"])
        else:
            ranked = await job_match_agent.match_jobs_for_candidate(profile, session_id=session_id)
            if job_id:
                target_job = job_source_manager.get_job_by_id(job_id)
            if target_job is None and ranked:
                target_job = ranked[0].job

    return profile, target_job


@router.get("/questions", response_model=List[InterviewQuestion])
async def get_role_questions(
    session_id: str = Query("default-session"),
    job_id: Optional[str] = Query(None),
    count: int = Query(5, ge=1),
    round_type: str = Query("both"),
    append: bool = Query(False),
):
    """Retrieve unlimited Tech Round & HR Round STAR interview questions for the target role."""
    clean_session = session_id if isinstance(session_id, str) else "default-session"
    clean_job_id = job_id if isinstance(job_id, str) else None
    clean_count = count if isinstance(count, int) and count >= 1 else 5
    clean_round = round_type if isinstance(round_type, str) else "both"
    clean_append = append if isinstance(append, bool) else False
    profile, target_job = await _resolve_interview_context(clean_session, clean_job_id)
    return await interview_agent.generate_questions(
        profile=profile,
        target_job=target_job,
        session_id=clean_session,
        count=clean_count,
        round_type=clean_round,
        append=clean_append,
    )


@router.post("/evaluate-answer", response_model=InterviewAnswerEvaluation)
async def evaluate_interview_answer(payload: dict):
    """Rubric-based STAR evaluation of user's mock interview response."""
    question_id = payload.get("question_id", "q1")
    user_answer = payload.get("user_answer", "")
    session_id = payload.get("session_id", "default-session")
    question_text = payload.get("question_text")

    return await interview_agent.evaluate_answer(
        question_id=question_id,
        user_answer=user_answer,
        session_id=session_id,
        question_text=question_text,
    )


@router.get("/session/{session_id}", response_model=InterviewSessionState)
async def get_interview_session(session_id: str):
    """Retrieve current mock interview session state and overall readiness score."""
    session = session_manager.get_session(session_id)
    state = session.get("interview_session")
    if isinstance(state, dict):
        return InterviewSessionState(**state)
    return InterviewSessionState(
        session_id=session_id,
        role_title="Target Engineering Role",
        questions=[],
        history=[],
        overall_readiness_score=None,
    )
