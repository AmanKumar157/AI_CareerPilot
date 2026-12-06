import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.agents.cover_letter_agent import cover_letter_agent
from backend.agents.interview_agent import interview_agent
from backend.api.routes.jobs import DEFAULT_CANDIDATE

client = TestClient(app)


@pytest.mark.anyio
async def test_cover_letter_generation_and_guardrail_pass():
    """Generated cover letter should be grounded in candidate facts and pass guardrail."""
    result = await cover_letter_agent.generate(
        profile=DEFAULT_CANDIDATE,
        tone="professional",
        session_id="test-phase4-cl",
    )
    assert result.word_count > 40
    assert result.guardrail_check_passed is True
    assert len(result.flagged_inconsistencies) == 0
    assert len(result.screening_qa) == 5
    assert DEFAULT_CANDIDATE.full_name in result.content


def test_cover_letter_guardrail_catches_hallucination():
    """Guardrail must flag fabricated metrics, companies, or inflated years of experience."""
    hallucinated_text = (
        "With 18 years of experience at FakeMegaCorp, I improved throughput by 97% "
        "using distributed systems."
    )
    verification = cover_letter_agent.verify_against_resume(
        content=hallucinated_text,
        profile=DEFAULT_CANDIDATE,
        target_company="Anthropic Ecosystem Partner",
    )
    assert verification.guardrail_check_passed is False
    assert len(verification.flagged_inconsistencies) >= 2


@pytest.mark.anyio
async def test_interview_questions_and_star_scoring():
    """Interview agent should generate 5 role-specific questions and score answers dynamically."""
    questions = await interview_agent.generate_questions(
        profile=DEFAULT_CANDIDATE,
        session_id="test-phase4-int",
    )
    assert len(questions) == 5
    assert all(q.sample_star_points for q in questions)

    weak_eval = await interview_agent.evaluate_answer(
        question_id="q1",
        user_answer="I worked on an API.",
        session_id="test-phase4-int",
    )
    strong_eval = await interview_agent.evaluate_answer(
        question_id="q1",
        user_answer=(
            "Situation: At TechNova Solutions, our support triage pipeline had high latency during peak traffic. "
            "Task: My goal was to reduce response time without dropping events. "
            "Action: I architected and implemented an asynchronous FastAPI and Redis queue with LangGraph orchestration. "
            "Result: We reduced triage time by 42% and maintained 99.9% uptime across 10M requests."
        ),
        session_id="test-phase4-int",
    )
    assert strong_eval.score > weak_eval.score
    assert strong_eval.score >= 80
    assert "Situation" in strong_eval.star_breakdown
    assert "Result" in strong_eval.star_breakdown


def test_phase4_api_endpoints():
    """Verify Phase 4 REST endpoints end-to-end."""
    # 1. Cover letter generate
    res_gen = client.post(
        "/api/coverletter/generate",
        json={"session_id": "test-p4-api", "job_id": "live-ai-101", "tone": "concise"},
    )
    assert res_gen.status_code == 200
    data_gen = res_gen.json()
    assert data_gen["tone"] == "concise"
    assert data_gen["guardrail_check_passed"] is True
    assert len(data_gen["screening_qa"]) == 5

    # 2. Cover letter verify with hallucinated claim
    res_ver = client.post(
        "/api/coverletter/verify",
        json={
            "session_id": "test-p4-api",
            "content": "At InventedCorp I boosted sales by 88%.",
            "job_id": "live-ai-101",
        },
    )
    assert res_ver.status_code == 200
    assert res_ver.json()["guardrail_check_passed"] is False

    # 3. Screening Q&A direct endpoint
    res_qa = client.get("/api/coverletter/screening-qa?session_id=test-p4-api&job_id=live-ai-101")
    assert res_qa.status_code == 200
    assert len(res_qa.json()) == 5

    # 4. Interview questions & evaluate & session
    res_qs = client.get("/api/interview/questions?session_id=test-p4-api&job_id=live-ai-101")
    assert res_qs.status_code == 200
    assert len(res_qs.json()) == 5

    res_eval = client.post(
        "/api/interview/evaluate-answer",
        json={
            "session_id": "test-p4-api",
            "question_id": "q1",
            "user_answer": "When our FastAPI service slowed down, my goal was to cut latency. I designed a Redis cache and reduced latency by 35%.",
        },
    )
    assert res_eval.status_code == 200
    assert res_eval.json()["score"] >= 60

    res_sess = client.get("/api/interview/session/test-p4-api")
    assert res_sess.status_code == 200
    assert res_sess.json()["overall_readiness_score"] is not None
