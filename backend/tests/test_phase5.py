import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.agents.orchestrator import orchestrator
from backend.models.schemas import PipelineRunRequest
from backend.core.state import session_manager

client = TestClient(app)


@pytest.mark.anyio
async def test_full_stategraph_pipeline_execution():
    """Verify end-to-end 4-node StateGraph execution with resume text."""
    sample_resume = (
        "Jordan Lee\nSenior Python & AI Engineer\njordan@example.com\n"
        "Summary: 6 years building FastAPI, Next.js, Docker, and LangGraph systems.\n"
        "Experience:\n"
        "Staff Engineer at CloudCore Inc (2021 - Present)\n"
        "- Built distributed FastAPI microservices handling 5M+ requests/day.\n"
        "- Reduced inference latency by 38% using Redis caching.\n"
        "Skills: Python, FastAPI, TypeScript, Next.js, Docker, Kubernetes, PostgreSQL, Redis, LangGraph\n"
    )
    req = PipelineRunRequest(
        session_id="test-phase5-full",
        raw_resume_text=sample_resume,
        tone="professional",
        include_cover_letter=True,
        include_interview=True,
    )
    result = await orchestrator.run(req)

    assert result.status == "completed"
    assert result.total_duration_ms >= 0
    assert len(result.trace) == 4
    node_names = [n.node_name for n in result.trace]
    assert node_names == [
        "resume_analyzer",
        "job_matcher",
        "cover_letter_generator",
        "interview_prep",
    ]
    assert result.resume_score is not None and result.resume_score > 0
    assert result.top_matched_job is not None
    assert result.guardrail_passed is True
    assert result.interview_questions_count == 5

    # Verify SSE events were recorded in session
    session = session_manager.get_session("test-phase5-full")
    event_types = {e["event_type"] for e in session["agent_events"]}
    assert "pipeline_started" in event_types
    assert "node_enter" in event_types
    assert "node_exit" in event_types
    assert "pipeline_complete" in event_types


@pytest.mark.anyio
async def test_stategraph_conditional_branching():
    """Verify conditional edges skip cover letter & interview when disabled."""
    req = PipelineRunRequest(
        session_id="test-phase5-branch",
        include_cover_letter=False,
        include_interview=False,
    )
    result = await orchestrator.run(req)
    node_names = [n.node_name for n in result.trace]
    assert node_names == ["resume_analyzer", "job_matcher"]
    assert result.cover_letter_word_count is None
    assert result.interview_questions_count == 0


def test_pipeline_api_endpoints():
    """Verify POST /api/pipeline/run and GET /api/pipeline/status/{session_id}."""
    res_run = client.post(
        "/api/pipeline/run",
        json={
            "session_id": "test-p5-api",
            "tone": "concise",
            "include_cover_letter": True,
            "include_interview": True,
        },
    )
    assert res_run.status_code == 200
    data = res_run.json()
    assert data["status"] == "completed"
    assert len(data["trace"]) == 4

    res_status = client.get("/api/pipeline/status/test-p5-api")
    assert res_status.status_code == 200
    status_data = res_status.json()
    assert status_data["session_id"] == "test-p5-api"
    assert len(status_data["trace"]) == 4


def test_autonomous_copilot_two_stage_flow():
    """Verify student upload -> job selection prompt -> resume tailoring -> cover letter & interview prep."""
    sample_txt = (
        b"Priya Sharma\nBackend & AI Engineer\npriya@example.com\n"
        b"Summary: Built Python FastAPI APIs and Dockerized ML pipelines.\n"
        b"Experience:\n"
        b"Software Engineer at FinTech Labs (2022 - Present)\n"
        b"- Built REST APIs with FastAPI and PostgreSQL.\n"
        b"- Reduced latency by 30% using Redis.\n"
        b"Skills: Python, FastAPI, PostgreSQL, Redis, Docker, TypeScript\n"
    )

    # Stage 1: Upload resume -> orchestrator parses & returns matched jobs asking student to choose
    res_upload = client.post(
        "/api/pipeline/copilot/upload",
        data={"session_id": "test-copilot-flow"},
        files={"file": ("priya_resume.txt", sample_txt, "text/plain")},
    )
    assert res_upload.status_code == 200
    stage1 = res_upload.json()
    assert stage1["status"] == "awaiting_job_selection"
    assert stage1["candidate_name"] == "Priya Sharma"
    assert len(stage1["matched_jobs"]) >= 1

    chosen_job_id = stage1["matched_jobs"][0]["job"]["id"]

    # Stage 2: Student picks a job -> orchestrator tailors resume -> generates cover letter & interview prep
    res_apply = client.post(
        "/api/pipeline/copilot/apply",
        json={"session_id": "test-copilot-flow", "job_id": chosen_job_id, "tone": "professional"},
    )
    assert res_apply.status_code == 200
    stage2 = res_apply.json()
    assert stage2["status"] == "completed"
    assert stage2["selected_job"]["id"] == chosen_job_id
    assert "TAILORED PROFESSIONAL SUMMARY" in stage2["tailored_resume"]["tailored_resume_text"]
    assert stage2["cover_letter"]["guardrail_check_passed"] is True
    assert len(stage2["interview_questions"]) == 5
    assert [n["node_name"] for n in stage2["trace"]] == [
        "resume_tailor",
        "cover_letter_generator",
        "interview_prep",
    ]
