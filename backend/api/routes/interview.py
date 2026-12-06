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
from backend.api.routes.jobs import DEFAULT_CANDIDATE
from backend.tools.job_api import job_source_manager
from backend.core.state import session_manager

router = APIRouter(prefix="/interview", tags=["Interview Prep"])


def _resolve_interview_context(session_id: str, job_id: Optional[str] = None):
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
        target_job = all_jobs[0] if all_jobs else None

    return profile, target_job


@router.get("/questions", response_model=List[InterviewQuestion])
async def get_role_questions(
    session_id: str = Query("default-session"),
    job_id: Optional[str] = Query(None),
):
    """Retrieve tailored STAR interview questions for the candidate's target role."""
    clean_session = session_id if isinstance(session_id, str) else "default-session"
    clean_job_id = job_id if isinstance(job_id, str) else None
    profile, target_job = _resolve_interview_context(clean_session, clean_job_id)
    return await interview_agent.generate_questions(
        profile=profile,
        target_job=target_job,
        session_id=clean_session,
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
