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
