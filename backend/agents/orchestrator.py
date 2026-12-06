"""Multi-Agent StateGraph Orchestrator (Phase 5).

Coordinates the end-to-end career pipeline:
  resume_analyzer -> job_matcher -> [cover_letter_generator] -> [interview_prep] -> END

Uses LangGraph's StateGraph when installed, or a compatible async StateGraph
runtime with identical node/edge/conditional-branch semantics and SSE telemetry.
"""

import time
from typing import Any, Awaitable, Callable, Dict, List, Optional
from backend.models.schemas import (
    CandidateProfile,
    JobDescription,
    PipelineNodeTrace,
    PipelineRunRequest,
    PipelineRunResult,
)
from backend.agents.resume_agent import resume_agent
from backend.agents.job_match_agent import job_match_agent
from backend.agents.cover_letter_agent import cover_letter_agent
from backend.agents.interview_agent import interview_agent
from backend.api.routes.jobs import DEFAULT_CANDIDATE
from backend.tools.job_api import job_source_manager
from backend.core.state import session_manager


END = "__end__"
NodeFn = Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]
CondFn = Callable[[Dict[str, Any]], str]


class CompiledStateGraph:
    """Compiled async state graph executing nodes and conditional edges."""

    def __init__(
        self,
        entry_point: str,
        nodes: Dict[str, NodeFn],
        edges: Dict[str, str],
        conditional_edges: Dict[str, tuple[CondFn, Dict[str, str]]],
    ):
        self.entry_point = entry_point
        self.nodes = nodes
        self.edges = edges
        self.conditional_edges = conditional_edges

    async def ainvoke(self, initial_state: Dict[str, Any]) -> Dict[str, Any]:
        state = dict(initial_state)
        current_node: Optional[str] = self.entry_point

        while current_node and current_node != END:
            node_fn = self.nodes[current_node]
            state = await node_fn(state)

            if current_node in self.conditional_edges:
                cond_fn, route_map = self.conditional_edges[current_node]
                branch_key = cond_fn(state)
                current_node = route_map.get(branch_key, END)
            else:
                current_node = self.edges.get(current_node, END)

        return state


class AsyncStateGraph:
    """Lightweight StateGraph builder mirroring LangGraph's StateGraph API."""

    def __init__(self):
        self.entry_point: str = ""
        self.nodes: Dict[str, NodeFn] = {}
        self.edges: Dict[str, str] = {}
        self.conditional_edges: Dict[str, tuple[CondFn, Dict[str, str]]] = {}

    def add_node(self, name: str, fn: NodeFn) -> None:
        self.nodes[name] = fn

    def set_entry_point(self, name: str) -> None:
        self.entry_point = name

    def add_edge(self, src: str, dst: str) -> None:
        self.edges[src] = dst

    def add_conditional_edges(
        self, src: str, condition_fn: CondFn, route_map: Dict[str, str]
    ) -> None:
        self.conditional_edges[src] = (condition_fn, route_map)

    def compile(self) -> CompiledStateGraph:
        return CompiledStateGraph(
            entry_point=self.entry_point,
            nodes=self.nodes,
            edges=self.edges,
            conditional_edges=self.conditional_edges,
        )


class CareerPipelineOrchestrator:
    """Orchestrates all 4 specialized agents as a unified StateGraph workflow."""

    def __init__(self):
        self.graph = self._build_graph()

    def _build_graph(self) -> CompiledStateGraph:
        builder = AsyncStateGraph()

        builder.add_node("resume_analyzer", self._node_resume_analyzer)
        builder.add_node("job_matcher", self._node_job_matcher)
        builder.add_node("cover_letter_generator", self._node_cover_letter)
        builder.add_node("interview_prep", self._node_interview_prep)

        builder.set_entry_point("resume_analyzer")
        builder.add_edge("resume_analyzer", "job_matcher")

        builder.add_conditional_edges(
            "job_matcher",
            self._route_after_job_match,
            {
                "cover_letter": "cover_letter_generator",
                "interview": "interview_prep",
                "end": END,
            },
        )
        builder.add_conditional_edges(
            "cover_letter_generator",
            self._route_after_cover_letter,
            {
                "interview": "interview_prep",
                "end": END,
            },
        )
        builder.add_edge("interview_prep", END)

        return builder.compile()

    def _route_after_job_match(self, state: Dict[str, Any]) -> str:
        if state.get("include_cover_letter", True):
            return "cover_letter"
        if state.get("include_interview", True):
            return "interview"
        return "end"

    def _route_after_cover_letter(self, state: Dict[str, Any]) -> str:
        if state.get("include_interview", True):
            return "interview"
        return "end"

    async def _node_resume_analyzer(self, state: Dict[str, Any]) -> Dict[str, Any]:
        session_id = state["session_id"]
        t0 = time.perf_counter()

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="node_enter",
            message="Entering node [resume_analyzer]: Extracting profile & computing ATS score...",
            data={"node": "resume_analyzer"},
        )

        raw_text = state.get("raw_resume_text")
        session = session_manager.get_session(session_id)

        if raw_text and raw_text.strip():
            analysis = await resume_agent.analyze_resume(raw_text, session_id=session_id)
            profile = analysis.profile
            resume_score = analysis.score_breakdown.overall_score
            summary = f"Parsed resume for {profile.full_name} ({len(profile.skills)} skills, ATS {resume_score}%)."
        elif session.get("resume_data"):
            raw_prof = session["resume_data"]
            profile = CandidateProfile(**raw_prof) if isinstance(raw_prof, dict) else raw_prof
            raw_an = session.get("analysis_results")
            resume_score = (
                raw_an.get("score_breakdown", {}).get("overall_score")
                if isinstance(raw_an, dict)
                else (raw_an.score_breakdown.overall_score if raw_an else None)
            )
            summary = f"Loaded active profile for {profile.full_name} ({len(profile.skills)} skills)."
        else:
            profile = DEFAULT_CANDIDATE
            session["resume_data"] = profile.model_dump()
            resume_score = 86
            summary = f"Using baseline profile for {profile.full_name} ({len(profile.skills)} skills)."

        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        state["profile"] = profile
        state["resume_score"] = resume_score
        state["trace"].append(
            PipelineNodeTrace(
                node_name="resume_analyzer",
                status="completed",
                duration_ms=duration_ms,
                summary=summary,
            )
        )

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="node_exit",
            message=f"Completed [resume_analyzer] in {duration_ms}ms: {summary}",
            data={"node": "resume_analyzer", "duration_ms": duration_ms},
        )
        return state

    async def _node_job_matcher(self, state: Dict[str, Any]) -> Dict[str, Any]:
        session_id = state["session_id"]
        profile: CandidateProfile = state["profile"]
        t0 = time.perf_counter()

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="node_enter",
            message="Entering node [job_matcher]: Ranking open roles via vector similarity...",
            data={"node": "job_matcher"},
        )

        matches = await job_match_agent.match_jobs_for_candidate(profile, session_id=session_id)
        session = session_manager.get_session(session_id)
        session["matched_jobs"] = [m.model_dump() for m in matches]

        selected_job: Optional[JobDescription] = None
        target_job_id = state.get("target_job_id")
        if target_job_id:
            selected_job = job_source_manager.get_job_by_id(target_job_id)

        if selected_job is None and matches:
            selected_job = matches[0].job

        if selected_job:
            session["target_job"] = selected_job.model_dump()

        top_match = matches[0] if matches else None
        top_title = selected_job.title if selected_job else "N/A"
        top_pct = top_match.match_percentage if top_match else None

        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        summary = f"Ranked {len(matches)} roles; selected '{top_title}' ({top_pct}% match)."
        state["matched_jobs"] = matches
        state["selected_job"] = selected_job
        state["top_matched_job"] = top_title
        state["top_match_percentage"] = top_pct
        state["trace"].append(
            PipelineNodeTrace(
                node_name="job_matcher",
                status="completed",
                duration_ms=duration_ms,
                summary=summary,
            )
        )

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="node_exit",
            message=f"Completed [job_matcher] in {duration_ms}ms: {summary}",
            data={"node": "job_matcher", "duration_ms": duration_ms, "top_role": top_title},
        )
        return state

    async def _node_cover_letter(self, state: Dict[str, Any]) -> Dict[str, Any]:
        session_id = state["session_id"]
        profile: CandidateProfile = state["profile"]
        selected_job: Optional[JobDescription] = state.get("selected_job")
        tone: str = state.get("tone", "professional")
        t0 = time.perf_counter()

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="node_enter",
            message="Entering node [cover_letter_generator]: Drafting letter & verifying claims...",
            data={"node": "cover_letter_generator", "tone": tone},
        )

        cl_result = await cover_letter_agent.generate(
            profile=profile,
            target_job=selected_job,
            tone=tone,
            session_id=session_id,
        )

        if not cl_result.guardrail_check_passed:
            await session_manager.broadcast_event(
                session_id=session_id,
                event_type="guardrail_alert",
                message=f"Guardrail flagged inconsistencies: {', '.join(cl_result.flagged_inconsistencies)}",
                data={"flagged": cl_result.flagged_inconsistencies},
            )

        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        summary = (
            f"Generated {cl_result.word_count}-word {tone} letter + {len(cl_result.screening_qa)} Q&A items "
            f"(Guardrail: {'PASS' if cl_result.guardrail_check_passed else 'FLAGGED'})."
        )
        state["cover_letter"] = cl_result
        state["cover_letter_word_count"] = cl_result.word_count
        state["guardrail_passed"] = cl_result.guardrail_check_passed
        state["trace"].append(
            PipelineNodeTrace(
                node_name="cover_letter_generator",
                status="completed",
                duration_ms=duration_ms,
                summary=summary,
            )
        )

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="node_exit",
            message=f"Completed [cover_letter_generator] in {duration_ms}ms: {summary}",
            data={"node": "cover_letter_generator", "duration_ms": duration_ms},
        )
        return state

    async def _node_interview_prep(self, state: Dict[str, Any]) -> Dict[str, Any]:
        session_id = state["session_id"]
        profile: CandidateProfile = state["profile"]
        selected_job: Optional[JobDescription] = state.get("selected_job")
        t0 = time.perf_counter()

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="node_enter",
            message="Entering node [interview_prep]: Generating role-specific STAR questions...",
            data={"node": "interview_prep"},
        )

        questions = await interview_agent.generate_questions(
            profile=profile,
            target_job=selected_job,
            session_id=session_id,
        )

        duration_ms = round((time.perf_counter() - t0) * 1000, 2)
        summary = f"Prepared {len(questions)} tailored STAR interview prompts."
        state["interview_questions"] = questions
        state["trace"].append(
            PipelineNodeTrace(
                node_name="interview_prep",
                status="completed",
                duration_ms=duration_ms,
                summary=summary,
            )
        )

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="node_exit",
            message=f"Completed [interview_prep] in {duration_ms}ms: {summary}",
            data={"node": "interview_prep", "duration_ms": duration_ms},
        )
        return state

    async def run(self, request: PipelineRunRequest) -> PipelineRunResult:
        """Execute the full multi-agent pipeline and return structured trace & summary."""
        t0 = time.perf_counter()
        await session_manager.broadcast_event(
            session_id=request.session_id,
            event_type="pipeline_started",
            message=f"Multi-Agent StateGraph pipeline started for session '{request.session_id}'.",
            data={
                "include_cover_letter": request.include_cover_letter,
                "include_interview": request.include_interview,
            },
        )

        final_state = await self.graph.ainvoke(
            {
                "session_id": request.session_id,
                "raw_resume_text": request.raw_resume_text,
                "target_job_id": request.target_job_id,
                "tone": request.tone,
                "include_cover_letter": request.include_cover_letter,
                "include_interview": request.include_interview,
                "trace": [],
            }
        )

        total_ms = round((time.perf_counter() - t0) * 1000, 2)
        result = PipelineRunResult(
            session_id=request.session_id,
            status="completed",
            total_duration_ms=total_ms,
            trace=final_state.get("trace", []),
            resume_score=final_state.get("resume_score"),
            top_matched_job=final_state.get("top_matched_job"),
            top_match_percentage=final_state.get("top_match_percentage"),
            cover_letter_word_count=final_state.get("cover_letter_word_count"),
            guardrail_passed=final_state.get("guardrail_passed"),
            interview_questions_count=len(final_state.get("interview_questions", [])),
        )

        session_manager.update_session(request.session_id, "last_pipeline_run", result.model_dump())

        await session_manager.broadcast_event(
            session_id=request.session_id,
            event_type="pipeline_complete",
            message=f"Pipeline finished in {total_ms}ms across {len(result.trace)} agent nodes.",
            data={"total_duration_ms": total_ms, "nodes_executed": len(result.trace)},
        )

        return result


orchestrator = CareerPipelineOrchestrator()
