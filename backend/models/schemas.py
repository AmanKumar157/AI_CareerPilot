from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime

# --- Health Check ---
class HealthCheckResponse(BaseModel):
    status: str = "ok"
    app_name: str
    version: str
    timestamp: str
    embedding_model: Optional[str] = None
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None

# --- Candidate Profile Models ---
class WorkExperience(BaseModel):
    title: str
    company: str
    location: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    bullets: List[str] = Field(default_factory=list)

class Education(BaseModel):
    institution: str
    degree: str
    field_of_study: Optional[str] = None
    graduation_year: Optional[str] = None

class Skill(BaseModel):
    name: str
    category: str = "general" # technical, soft, domain, tool
    years_experience: Optional[float] = None

class CandidateProfile(BaseModel):
    full_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    headline: Optional[str] = None
    summary: Optional[str] = None
    skills: List[Skill] = Field(default_factory=list)
    experience: List[WorkExperience] = Field(default_factory=list)
    education: List[Education] = Field(default_factory=list)
    raw_text: Optional[str] = None

# --- Job Models ---
class JobDescription(BaseModel):
    id: str
    title: str
    company: str
    location: str
    description: str
    requirements: List[str] = Field(default_factory=list)
    salary_range: Optional[str] = None
    employment_type: Optional[str] = "Full-time"
    posted_date: Optional[str] = None
    apply_url: Optional[str] = None

# --- Resume Analysis & Scoring Models ---
class ScoreBreakdown(BaseModel):
    overall_score: int = Field(..., ge=0, le=100)
    skills_match: int = Field(..., ge=0, le=100)
    experience_relevance: int = Field(..., ge=0, le=100)
    ats_readability: int = Field(..., ge=0, le=100)
    action_verbs_metric: int = Field(..., ge=0, le=100)

class BulletRewriteSuggestion(BaseModel):
    original_bullet: str
    improved_bullet: str
    reason: str
    impact_metric_added: bool = False

class ResumeAnalysisRequest(BaseModel):
    session_id: str = "default-session"
    target_job_title: Optional[str] = "Senior AI Application Engineer"
    target_job_description: Optional[str] = None
    target_requirements: List[str] = Field(default_factory=list)
    raw_resume_text: Optional[str] = None

class ResumeValidationResult(BaseModel):
    is_resume: bool
    confidence: float = Field(..., ge=0.0, le=1.0)
    resume_similarity: float
    non_resume_similarity: float
    margin: float
    matched_resume_category: str
    closest_non_resume_category: str
    model_name: str
    reason: str

class ResumeAnalysisResult(BaseModel):
    profile: CandidateProfile
    score_breakdown: ScoreBreakdown
    key_strengths: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    bullet_suggestions: List[BulletRewriteSuggestion] = Field(default_factory=list)
    ats_feedback: List[str] = Field(default_factory=list)
    validation: Optional[ResumeValidationResult] = None

# --- Job Match Models ---
class JobMatchReasoning(BaseModel):
    fit_summary: str
    matched_skills: List[str]
    missing_critical_skills: List[str]
    potential_challenges: List[str]
    tailoring_tips: List[str]

class JobMatchResult(BaseModel):
    job: JobDescription
    match_percentage: int = Field(..., ge=0, le=100)
    reasoning: JobMatchReasoning

class SelectJobRequest(BaseModel):
    session_id: str = "default-session"
    job_id: str

# --- Cover Letter Models ---
class CoverLetterRequest(BaseModel):
    session_id: str = "default-session"
    job_id: Optional[str] = None
    custom_job_description: Optional[str] = None
    tone: str = "professional" # professional, enthusiastic, concise

class ScreeningQAItem(BaseModel):
    question: str
    category: str # behavioral, technical, motivation
    suggested_answer: str
    key_points_used: List[str] = Field(default_factory=list)

class CoverLetterResult(BaseModel):
    content: str
    tone: str
    word_count: int
    matched_qualifications: List[str]
    guardrail_check_passed: bool = True
    flagged_inconsistencies: List[str] = Field(default_factory=list)
    target_role: Optional[str] = None
    target_company: Optional[str] = None
    screening_qa: List[ScreeningQAItem] = Field(default_factory=list)

class CoverLetterVerifyRequest(BaseModel):
    session_id: str = "default-session"
    content: str
    job_id: Optional[str] = None

class CoverLetterVerifyResult(BaseModel):
    guardrail_check_passed: bool
    flagged_inconsistencies: List[str] = Field(default_factory=list)
    verified_claims: List[str] = Field(default_factory=list)

# --- Interview Prep Models ---
class InterviewQuestion(BaseModel):
    id: str
    question: str
    category: str # behavioral, technical, situational
    round_type: str = "technical" # "technical" (Tech/Role Round) or "hr" (HR/Behavioral Round)
    expected_competency: str
    sample_star_points: List[str] = Field(default_factory=list)
    sample_answer: str = ""

class InterviewAnswerEvaluation(BaseModel):
    question_id: str
    user_answer: str
    score: int = Field(..., ge=0, le=100) # Rubric score
    star_breakdown: Dict[str, str] = Field(default_factory=dict) # Situation, Task, Action, Result
    strengths: List[str]
    areas_for_improvement: List[str]
    ideal_response_excerpt: str
    suggested_follow_up: Optional[str] = None

class InterviewSessionState(BaseModel):
    session_id: str
    role_title: str
    questions: List[InterviewQuestion] = Field(default_factory=list)
    history: List[InterviewAnswerEvaluation] = Field(default_factory=list)
    overall_readiness_score: Optional[int] = None

# --- Observability / SSE Models ---
class AgentEventLog(BaseModel):
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    session_id: str
    event_type: str # 'node_enter', 'node_exit', 'tool_call', 'llm_thought', 'guardrail_alert'
    message: str
    data: Optional[Dict[str, Any]] = None

# --- Pipeline Orchestration Models (Phase 5) ---
class PipelineRunRequest(BaseModel):
    session_id: str = "default-session"
    raw_resume_text: Optional[str] = None
    target_job_id: Optional[str] = None
    tone: str = "professional"
    include_cover_letter: bool = True
    include_interview: bool = True

class PipelineNodeTrace(BaseModel):
    node_name: str
    status: str # completed, skipped, failed
    duration_ms: float
    summary: str

class PipelineRunResult(BaseModel):
    session_id: str
    status: str
    total_duration_ms: float
    trace: List[PipelineNodeTrace] = Field(default_factory=list)
    resume_score: Optional[int] = None
    top_matched_job: Optional[str] = None
    top_match_percentage: Optional[int] = None
    cover_letter_word_count: Optional[int] = None
    guardrail_passed: Optional[bool] = None
    interview_questions_count: int = 0

# --- Autonomous Co-Pilot Flow Models ---
class TailoredResumeResult(BaseModel):
    target_job_title: str
    target_company: str
    updated_summary: str
    highlighted_skills: List[str] = Field(default_factory=list)
    missing_skills_to_consider: List[str] = Field(default_factory=list)
    bullet_rewrites: List[BulletRewriteSuggestion] = Field(default_factory=list)
    tailored_resume_text: str
    new_ats_score: int = Field(..., ge=0, le=100)

class CoPilotStartResponse(BaseModel):
    session_id: str
    status: str = "awaiting_job_selection"
    candidate_name: str
    resume_score: int
    matched_jobs: List[JobMatchResult] = Field(default_factory=list)
    trace: List[PipelineNodeTrace] = Field(default_factory=list)
    validation: Optional[ResumeValidationResult] = None

class CoPilotApplyRequest(BaseModel):
    session_id: str = "default-session"
    job_id: str
    tone: str = "professional"
    raw_resume_text: Optional[str] = None

class CoPilotApplyResponse(BaseModel):
    session_id: str
    status: str = "completed"
    selected_job: JobDescription
    tailored_resume: TailoredResumeResult
    cover_letter: CoverLetterResult
    interview_questions: List[InterviewQuestion] = Field(default_factory=list)
    trace: List[PipelineNodeTrace] = Field(default_factory=list)
    total_duration_ms: float
