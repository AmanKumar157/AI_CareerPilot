"""Mock Interview Prep & STAR Rubric Evaluation Agent.

Generates role-specific behavioral, technical, and situational questions
tailored to the candidate's profile and target job, and evaluates answers
using a structured STAR-method rubric.
"""

import re
from typing import List, Optional, Dict
from backend.models.schemas import (
    CandidateProfile,
    JobDescription,
    InterviewQuestion,
    InterviewAnswerEvaluation,
    InterviewSessionState,
)
from backend.core.state import session_manager
from backend.core.config import get_settings


STRONG_ACTION_VERBS = {
    "architected", "built", "designed", "implemented", "led", "spearheaded",
    "optimized", "reduced", "automated", "deployed", "refactored", "migrated",
    "scaled", "resolved", "created", "developed", "integrated", "established",
}


class InterviewPrepAgent:
    """Agent that conducts role-specific mock interviews and scores responses with STAR rubrics."""

    async def generate_questions(
        self,
        profile: CandidateProfile,
        target_job: Optional[JobDescription] = None,
        session_id: str = "default-session",
    ) -> List[InterviewQuestion]:
        """Generate role-specific interview questions calibrated to candidate & target job."""
        role_title = target_job.title if target_job else "Senior Software & AI Engineer"
        company = target_job.company if target_job else "the engineering team"
        reqs = target_job.requirements if target_job else [s.name for s in profile.skills[:5]]

        primary_stack = ", ".join(reqs[:3]) if reqs else "Python, FastAPI, and cloud infrastructure"
        gap_or_advanced = reqs[-1] if reqs else "distributed systems reliability"
        latest_company = profile.experience[0].company if profile.experience else "your previous team"

        questions = [
            InterviewQuestion(
                id="q1",
                question=(
                    f"For the {role_title} role at {company}, walk me through a complex system you "
                    f"designed using {primary_stack}. What architectural trade-offs did you evaluate?"
                ),
                category="technical",
                expected_competency=f"System Design & {reqs[0] if reqs else 'Architecture'}",
                sample_star_points=[
                    f"Situation: Production bottleneck or scaling constraint at {latest_company}",
                    "Task: Design a maintainable, low-latency architecture",
                    f"Action: Applied {primary_stack} with clear service boundaries",
                    "Result: Quantified latency, throughput, or reliability improvement",
                ],
            ),
            InterviewQuestion(
                id="q2",
                question=(
                    "Describe a time an automated pipeline, model, or third-party integration behaved "
                    "unpredictably in production. How did you detect, contain, and prevent recurrence?"
                ),
                category="situational",
                expected_competency="Reliability, Guardrails & Debugging",
                sample_star_points=[
                    "Situation: Unexpected output or failure mode in a live workflow",
                    "Task: Restore correctness and protect downstream users",
                    "Action: Added schema validation, observability alerts, or fallback logic",
                    "Result: Measurable drop in error rate or recovery time",
                ],
            ),
            InterviewQuestion(
                id="q3",
                question=(
                    f"Tell me about a time you had to quickly learn or adopt a new technology "
                    f"(such as {gap_or_advanced}) under a tight delivery deadline."
                ),
                category="behavioral",
                expected_competency="Adaptability & Technical Ramp-Up",
                sample_star_points=[
                    "Situation: New project requirement outside immediate comfort zone",
                    "Task: Deliver a production-ready milestone on schedule",
                    "Action: Prototyped early, reviewed docs/benchmarks, sought peer feedback",
                    "Result: Shipped on time and shared learnings with the team",
                ],
            ),
            InterviewQuestion(
                id="q4",
                question=(
                    "Give an example of a disagreement with a teammate or stakeholder over a technical "
                    "approach. How did you navigate it and reach alignment?"
                ),
                category="behavioral",
                expected_competency="Cross-Functional Communication & Ownership",
                sample_star_points=[
                    "Situation: Competing proposals on architecture or timeline",
                    "Task: Align the team without stalling delivery",
                    "Action: Framed trade-offs with data, benchmarks, and user impact",
                    "Result: Shared decision reached and milestone delivered",
                ],
            ),
            InterviewQuestion(
                id="q5",
                question=(
                    f"If you joined {company} as {role_title}, how would you prioritize your first 30 days "
                    "to build context and ship a meaningful improvement?"
                ),
                category="situational",
                expected_competency="Onboarding Strategy & Product Impact",
                sample_star_points=[
                    "Situation: Stepping into an active codebase and team roadmap",
                    "Task: Build domain understanding while delivering early value",
                    "Action: Audit telemetry/pain points, pair with teammates, ship a scoped win",
                    "Result: Faster ramp-up and tangible improvement in team velocity",
                ],
            ),
        ]

        # Initialize or update session interview state
        session = session_manager.get_session(session_id)
        existing_state = session.get("interview_session")
        history = existing_state.get("history", []) if isinstance(existing_state, dict) else []
        overall_score = existing_state.get("overall_readiness_score") if isinstance(existing_state, dict) else None

        state = InterviewSessionState(
            session_id=session_id,
            role_title=role_title,
            questions=questions,
            history=[InterviewAnswerEvaluation(**h) if isinstance(h, dict) else h for h in history],
            overall_readiness_score=overall_score,
        )
        session["interview_session"] = state.model_dump()

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="interview_questions_ready",
            message=f"Generated {len(questions)} tailored STAR interview questions for '{role_title}'.",
            data={"role_title": role_title, "question_count": len(questions)},
        )

        return questions

    async def evaluate_answer(
        self,
        question_id: str,
        user_answer: str,
        session_id: str = "default-session",
        question_text: Optional[str] = None,
    ) -> InterviewAnswerEvaluation:
        """Evaluate a candidate's mock interview answer against the STAR rubric."""
        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="interview_evaluation_started",
            message=f"Evaluating response for question '{question_id}' against STAR rubric...",
            data={"question_id": question_id, "answer_length": len(user_answer.split())},
        )

        # Optional LLM evaluation if OpenAI key is configured
        settings = get_settings()
        evaluation: Optional[InterviewAnswerEvaluation] = None
        if settings.openai_api_key and question_text:
            evaluation = await self._evaluate_with_llm(question_id, question_text, user_answer, settings.openai_api_key)

        if evaluation is None:
            evaluation = self._evaluate_with_rubric(question_id, user_answer, question_text)

        # Persist to session interview_session
        session = session_manager.get_session(session_id)
        if not session.get("interview_session"):
            session["interview_session"] = InterviewSessionState(
                session_id=session_id,
                role_title="Target Engineering Role",
                questions=[],
                history=[],
                overall_readiness_score=evaluation.score,
            ).model_dump()

        interview_state = session["interview_session"]
        history_list = interview_state.get("history", [])
        # Replace if same question_id re-answered, otherwise append
        history_list = [h for h in history_list if h.get("question_id") != question_id]
        history_list.append(evaluation.model_dump())
        interview_state["history"] = history_list

        avg_score = round(sum(h["score"] for h in history_list) / len(history_list))
        interview_state["overall_readiness_score"] = avg_score

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="interview_coach",
            message=f"STAR rubric evaluation complete: {evaluation.score}/100 (Session avg: {avg_score}/100).",
            data={"question_id": question_id, "score": evaluation.score, "overall_readiness": avg_score},
        )

        return evaluation

    def _evaluate_with_rubric(
        self,
        question_id: str,
        user_answer: str,
        question_text: Optional[str] = None,
    ) -> InterviewAnswerEvaluation:
        """Deterministic STAR rubric analyzer checking structure, action verbs, and metrics."""
        text = user_answer.strip()
        lower = text.lower()
        words = text.split()
        word_count = len(words)

        # Detect STAR dimensions
        has_situation = any(
            kw in lower
            for kw in ["situation", "when", "at ", "during", "project", "team", "system", "bottleneck", "problem", "context"]
        )
        has_task = any(
            kw in lower
            for kw in ["task", "goal", "needed to", "objective", "responsible", "had to", "challenge", "requirement", "target"]
        )
        found_verbs = [v for v in STRONG_ACTION_VERBS if re.search(rf"\b{v}\b", lower)]
        has_action = len(found_verbs) >= 1 or any(
            kw in lower for kw in ["action", "i built", "i designed", "i implemented", "we migrated", "added", "created"]
        )
        metrics_found = re.findall(r"\b\d+(?:\.\d+)?%|\b\d+x\b|\b\d+\s*(?:ms|s|sec|seconds|minutes|hours|days|users|requests|rps)\b", lower)
        has_result = len(metrics_found) >= 1 or any(
            kw in lower for kw in ["result", "impact", "outcome", "improved", "reduced", "increased", "saved", "uptime", "achieved"]
        )

        # Score calculation (0 - 100)
        score = 28  # Base score for attempting
        if word_count >= 25:
            score += 10
        if word_count >= 55:
            score += 8
        if has_situation:
            score += 12
        if has_task:
            score += 10
        if has_action:
            score += 14 + min(6, len(found_verbs) * 2)
        if has_result:
            score += 10
        if len(metrics_found) >= 1:
            score += 10
        if word_count < 12:
            score = min(score, 42)

        score = max(25, min(96, score))

        star_breakdown: Dict[str, str] = {
            "Situation": (
                "Clear context and background established."
                if has_situation
                else "Missing explicit context—briefly state the team, system, or constraint upfront."
            ),
            "Task": (
                "Objective or responsibility is identifiable."
                if has_task
                else "Clarify what your specific goal or ownership was in this scenario."
            ),
            "Action": (
                f"Strong ownership demonstrated ({', '.join(found_verbs[:3])})."
                if found_verbs
                else "Use first-person action verbs ('architected', 'implemented', 'optimized') to highlight your exact steps."
            ),
            "Result": (
                f"Quantified outcome included ({', '.join(metrics_found[:3])})."
                if metrics_found
                else (
                    "Outcome mentioned, but adding a concrete metric (%, latency, hours saved) would make it much stronger."
                    if has_result
                    else "Missing measurable result—end with the concrete impact of your work."
                )
            ),
        }

        strengths: List[str] = []
        if has_situation:
            strengths.append("Sets clear technical/project context for the interviewer.")
        if found_verbs:
            strengths.append(f"Uses strong ownership verbs ({', '.join(found_verbs[:3])}).")
        if metrics_found:
            strengths.append(f"Backs up claims with concrete numbers ({', '.join(metrics_found[:2])}).")
        if word_count >= 45:
            strengths.append("Provides sufficient detail without being overly terse.")
        if not strengths:
            strengths.append("Addresses the prompt directly with a relevant starting point.")

        improvements: List[str] = []
        if not has_situation:
            improvements.append("Open with 1–2 sentences setting the Situation (scale, team, or constraint).")
        if not has_task:
            improvements.append("Explicitly state the Task/goal you were accountable for.")
        if not found_verbs:
            improvements.append("Replace passive phrasing with specific technical actions you personally drove.")
        if not metrics_found:
            improvements.append("Quantify the Result (e.g., '% latency reduction', 'hours saved per week', or 'uptime').")
        if word_count < 30:
            improvements.append("Expand your response to ~60–120 words so each STAR step is well-supported.")
        if not improvements:
            improvements.append("Consider briefly mentioning a trade-off or alternative you ruled out.")

        ideal_excerpt = (
            "In [System/Team], we faced [specific bottleneck] (Situation). My goal was to [objective] without "
            "disrupting production (Task). I [designed/implemented specific solution & trade-off] (Action), "
            "which reduced [latency/errors/manual effort] by [X%] (Result)."
        )

        follow_up = (
            "What trade-offs did you consider with that approach, and how would you adapt it at 10x scale?"
            if metrics_found
            else "How did you measure whether your solution succeeded in production?"
        )

        return InterviewAnswerEvaluation(
            question_id=question_id,
            user_answer=user_answer,
            score=score,
            star_breakdown=star_breakdown,
            strengths=strengths,
            areas_for_improvement=improvements,
            ideal_response_excerpt=ideal_excerpt,
            suggested_follow_up=follow_up,
        )

    async def _evaluate_with_llm(
        self,
        question_id: str,
        question_text: str,
        user_answer: str,
        api_key: str,
    ) -> Optional[InterviewAnswerEvaluation]:
        """Optional OpenAI rubric evaluation when an API key is configured."""
        try:
            import json
            from openai import AsyncOpenAI

            client = AsyncOpenAI(api_key=api_key)
            prompt = (
                "Evaluate this mock interview answer using the STAR rubric. Return strict JSON with keys: "
                "score (int 0-100), star_breakdown (dict with Situation, Task, Action, Result), "
                "strengths (list of strings), areas_for_improvement (list of strings), "
                "ideal_response_excerpt (string), suggested_follow_up (string).\n\n"
                f"Question: {question_text}\nCandidate Answer: {user_answer}"
            )
            resp = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                temperature=0.3,
                max_tokens=450,
            )
            raw = resp.choices[0].message.content
            if not raw:
                return None
            data = json.loads(raw)
            return InterviewAnswerEvaluation(
                question_id=question_id,
                user_answer=user_answer,
                score=int(data.get("score", 75)),
                star_breakdown=data.get("star_breakdown", {}),
                strengths=data.get("strengths", []),
                areas_for_improvement=data.get("areas_for_improvement", []),
                ideal_response_excerpt=data.get("ideal_response_excerpt", ""),
                suggested_follow_up=data.get("suggested_follow_up"),
            )
        except Exception:
            return None


interview_agent = InterviewPrepAgent()
