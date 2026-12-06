import json
import pytest
import httpx
from backend.core.config import get_settings
from backend.tools import llm_client
from backend.agents.cover_letter_agent import cover_letter_agent
from backend.agents.interview_agent import interview_agent
from backend.agents.resume_agent import resume_agent
from backend.api.routes.jobs import DEFAULT_CANDIDATE


def test_default_offline_llm_info_uses_minilm_without_keys(monkeypatch):
    """Without external API keys, active engine reports MiniLM + local deterministic fallback."""
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "grok_api_key", "")

    info = llm_client.get_active_llm_info()
    assert info["embedding_model"] == "sentence-transformers/all-MiniLM-L6-v2"
    assert info["llm_provider"] == "local-deterministic"
    assert info["configured_providers"] == []


@pytest.mark.anyio
async def test_gemini_and_groq_routing_and_automatic_fallback(monkeypatch):
    """Verify Groq -> Gemini automatic failover, xAI Grok URL routing, and agent integration."""
    settings = get_settings()
    monkeypatch.setattr(settings, "groq_api_key", "gsk_test_groq_key")
    monkeypatch.setattr(settings, "gemini_api_key", "AIza_test_gemini_key")
    monkeypatch.setattr(settings, "grok_api_key", "")
    monkeypatch.setattr(settings, "llm_provider", "auto")

    calls = []

    class FakeResponse:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise httpx.HTTPStatusError("rate limited", request=None, response=self)

        def json(self):
            return self._body

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, **kwargs):
            calls.append(url)
            if "api.groq.com" in url:
                # Simulate Groq rate-limit so failover to Gemini must trigger
                return FakeResponse(429, {"error": "rate_limit"})
            if "generativelanguage.googleapis.com" in url:
                payload = kwargs.get("json", {})
                if (payload.get("generationConfig") or {}).get("responseMimeType") == "application/json":
                    text_prompt = payload["contents"][0]["parts"][0]["text"]
                    if "rewrites" in text_prompt:
                        body_json = json.dumps({
                            "rewrites": [{
                                "index": 0,
                                "improved_bullet": "Engineered scalable rule-based ATS scoring in Node.js, improving repeatability across [N+ users].",
                                "reason": "Gemini Google XYZ rewrite with factual scope.",
                            }]
                        })
                    elif "questions" in text_prompt:
                        body_json = json.dumps({
                            "questions": [
                                {"id": "q1", "question": "Walk me through closr scoring design.", "category": "technical", "expected_competency": "Architecture", "sample_star_points": ["S", "T", "A", "R"]},
                                {"id": "q2", "question": "Describe a compliance safeguard you built.", "category": "situational", "expected_competency": "Security", "sample_star_points": ["S", "T", "A", "R"]},
                                {"id": "q3", "question": "How did you prioritize roadmap items?", "category": "behavioral", "expected_competency": "Ownership", "sample_star_points": ["S", "T", "A", "R"]},
                            ]
                        })
                    else:
                        body_json = json.dumps({
                            "score": 88,
                            "star_breakdown": {"Situation": "Clear", "Task": "Focused", "Action": "Detailed", "Result": "Quantified"},
                            "strengths": ["Clear ownership"],
                            "areas_for_improvement": ["Add timeframe"],
                            "ideal_response_excerpt": "Ideal summary",
                            "suggested_follow_up": "How did it scale?",
                        })
                    return FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": f"```json\n{body_json}\n```"}]}}]})
                return FakeResponse(200, {
                    "candidates": [{"content": {"parts": [{"text": "Dear Hiring Team,\n\nAlex Morgan brings Python and FastAPI experience from TechNova Solutions.\n\nSincerely,\nAlex Morgan"}]}}]
                })
            if "api.x.ai" in url:
                return FakeResponse(200, {"choices": [{"message": {"content": "xAI Grok response"}}]})
            raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    # 1. Cover letter with Groq 429 -> Gemini failover + guardrail
    cl = await cover_letter_agent.generate(profile=DEFAULT_CANDIDATE, tone="professional", session_id="test-llm-failover")
    assert "api.groq.com" in calls[0]
    assert any("generativelanguage.googleapis.com" in c for c in calls)
    assert "Alex Morgan" in cl.content
    assert cl.guardrail_check_passed is True

    # 2. Interview question gen + STAR evaluation via Gemini JSON mode
    iqs = await interview_agent.generate_questions(profile=DEFAULT_CANDIDATE, session_id="test-llm-failover")
    assert len(iqs) == 3
    assert iqs[0].question == "Walk me through closr scoring design."
    ev = await interview_agent.evaluate_answer("q1", "Handled Situation, Task, Action, Result cleanly.", "test-llm-failover", iqs[0].question)
    assert ev.score == 88

    # 3. Resume bullet enhancement via Gemini JSON mode (scores remain deterministic)
    sample_resume = (
        "AMAN KUMAR\nGreater Noida, India | +91 8953319130 | aman@example.com\n"
        "SKILLS\nNode.js, React, MongoDB, REST APIs\n"
        "PROJECT\nclosr | Platform\n"
        "• Built scoring engine for resumes and tracked user improvements cleanly.\n"
        "• Added JWT authentication and compliance checks.\n"
        "• Created learning roadmap.\n"
        "EDUCATION\nBennett University — B.Tech Computer Science (2027)\n"
    )
    res_an = await resume_agent.analyze_resume(sample_resume, "test-llm-resume")
    assert any("Gemini Google XYZ rewrite" in s.reason for s in res_an.bullet_suggestions)

    # 4. xAI Grok key routing test
    calls.clear()
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "grok_api_key", "xai-test-grok-key")
    grok_text = await llm_client.generate_text("Hello Grok")
    assert grok_text == "xAI Grok response"
    assert calls == ["https://api.x.ai/v1/chat/completions"]
