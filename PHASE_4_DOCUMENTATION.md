# Phase 4 Documentation: Application Materials & Mock Interview Prep Agents

## Overview
Phase 4 delivers the complete application preparation toolkit:
1. **Cover Letter & Screening Q&A Agent** (`backend/agents/cover_letter_agent.py`) with an automated **Anti-Hallucination Guardrail** that cross-checks generated or user-edited claims against the candidate's parsed resume facts.
2. **Mock Interview Prep Agent** (`backend/agents/interview_agent.py`) that generates role-specific behavioral, technical, and situational questions and evaluates answers using a structured **STAR** (Situation, Task, Action, Result) rubric.

---

## Key Components Implemented

### 1. Cover Letter Agent & Guardrail (`backend/agents/cover_letter_agent.py`)
- **Context Resolution**: Pulls candidate profile (`CandidateProfile`) and target job (`JobDescription` via `job_id`, session `target_job`, or custom JD).
- **Tone Modes**: Supports `professional`, `enthusiastic`, and `concise` formats.
- **Anti-Hallucination Guardrail (`verify_against_resume`)**:
  - Audits quantitative metrics (e.g., `42%`, `10M+`), employer mentions (`at <Company>`), and years-of-experience claims against the candidate's resume corpus.
  - Flags unverified claims in `flagged_inconsistencies` and sets `guardrail_check_passed = False`.
- **Top 5 Screening Q&A (`generate_screening_qa`)**: Produces 5 grounded responses covering role motivation, high-impact project, debugging/reliability, cross-functional collaboration, and skill gap framing.

### 2. Interview Prep Agent (`backend/agents/interview_agent.py`)
- **Question Generation (`generate_questions`)**: Produces 5 role-specific questions with STAR talking points calibrated to the target role's requirements.
- **STAR Rubric Evaluator (`evaluate_answer`)**:
  - Dynamically scores responses (0–100) based on Situation context, Task ownership, strong Action verbs, and quantified Results.
  - Persists evaluation history and updates `overall_readiness_score` in `SessionStateManager` (`InterviewSessionState`).

### 3. FastAPI Routes
- `POST /api/coverletter/generate`: Generates cover letter, runs guardrail check, and returns 5 screening Q&A items.
- `POST /api/coverletter/verify`: Re-verifies user-edited cover letter drafts against resume facts.
- `GET /api/coverletter/screening-qa`: Returns top 5 screening Q&A items for the session/job.
- `GET /api/interview/questions`: Returns tailored STAR questions for the session/job.
- `POST /api/interview/evaluate-answer`: Evaluates an interview answer and updates session readiness.
- `GET /api/interview/session/{session_id}`: Returns full interview session state and average readiness score.

### 4. Frontend UI
- **`frontend/app/coverletter/page.tsx`**: Tone selector, optional custom JD input, live draft editor with word count, `.txt` download, 1-click guardrail re-verification, and Screening Q&A tab.
- **`frontend/app/interview/page.tsx`**: Target role & session readiness header, question bank selector, STAR structure hints, answer composer, and rubric breakdown cards with follow-up prompts.
