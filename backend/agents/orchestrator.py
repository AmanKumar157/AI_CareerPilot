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
    TailoredResumeResult,
    ResumeValidationResult,
    CoPilotStartResponse,
    CoPilotApplyResponse,
)
from backend.agents.resume_agent import resume_agent
from backend.agents.job_match_agent import job_match_agent
from backend.agents.cover_letter_agent import cover_letter_agent
from backend.agents.interview_agent import interview_agent
from backend.api.routes.jobs import DEFAULT_CANDIDATE
from backend.tools.job_api import job_source_manager
from backend.tools.llm_client import generate_text, get_active_llm_info
from backend.tools.role_skills import skill_matches_evidence
from backend.tools.resume_validator import validate_resume_document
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
        if request.raw_resume_text and request.raw_resume_text.strip():
            validation = await validate_resume_document(request.raw_resume_text)
            await session_manager.broadcast_event(
                session_id=request.session_id,
                event_type="resume_validation" if validation.is_resume else "resume_rejected",
                message=validation.reason,
                data=validation.model_dump(),
            )
            if not validation.is_resume:
                raise ValueError(validation.reason)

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

    async def start_autonomous_flow(
        self,
        raw_resume_text: str,
        session_id: str = "default-session",
        validation: Optional[ResumeValidationResult] = None,
    ) -> CoPilotStartResponse:
        """Stage 1: Verify uploaded file is a resume, parse it, match jobs, and pause for selection."""
        if validation is None:
            validation = await validate_resume_document(raw_resume_text)
            await session_manager.broadcast_event(
                session_id=session_id,
                event_type="resume_validation" if validation.is_resume else "resume_rejected",
                message=validation.reason,
                data=validation.model_dump(),
            )
            if not validation.is_resume:
                raise ValueError(validation.reason)

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="pipeline_started",
            message="Autonomous Co-Pilot started: analyzing uploaded resume & discovering matching jobs.",
            data={"stage": "discovery"},
        )

        state: Dict[str, Any] = {
            "session_id": session_id,
            "raw_resume_text": raw_resume_text,
            "trace": [],
        }

        state = await self._node_resume_analyzer(state)
        state = await self._node_job_matcher(state)

        profile: CandidateProfile = state["profile"]
        matches = state.get("matched_jobs", [])
        resume_score = state.get("resume_score") or 80

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="awaiting_job_selection",
            message=f"Found {len(matches)} matching jobs. Waiting for student to select a target role.",
            data={"matched_count": len(matches)},
        )

        return CoPilotStartResponse(
            session_id=session_id,
            status="awaiting_job_selection",
            candidate_name=profile.full_name,
            resume_score=resume_score,
            matched_jobs=matches,
            trace=state["trace"],
            validation=validation,
        )

    async def _tailor_resume_for_job(
        self,
        profile: CandidateProfile,
        job: JobDescription,
        session_id: str,
    ) -> TailoredResumeResult:
        """Modify/tailor the candidate resume specifically for the chosen target job."""
        raw_text = profile.raw_text or (
            f"{profile.full_name}\n{profile.headline or ''}\n{profile.summary or ''}\n"
            + "\n".join(
                f"{e.title} at {e.company}\n" + "\n".join(f"- {b}" for b in e.bullets)
                for e in profile.experience
            )
            + "\nSkills: "
            + ", ".join(s.name for s in profile.skills)
        )

        target_job_dict = {
            "title": job.title,
            "description": job.description,
            "requirements": job.requirements,
        }
        analysis = await resume_agent.analyze_resume(
            raw_text, session_id=session_id, target_job=target_job_dict
        )

        job_reqs_lower = [r.lower() for r in job.requirements]
        jd_lower = f"{job.title} {job.description} {' '.join(job.requirements)}".lower()
        candidate_skills = [s.name for s in analysis.profile.skills]
        highlighted_skills = [
            s for s in candidate_skills if skill_matches_evidence(s, job_reqs_lower, jd_lower)
        ] or candidate_skills[:8]

        other_skills = [s for s in candidate_skills if s not in highlighted_skills]
        ordered_skills = highlighted_skills + other_skills[:6]

        updated_summary = (
            f"{analysis.profile.headline or 'Motivated Candidate'} targeting the {job.title} role at {job.company}. "
            f"Hands-on experience applying {', '.join(highlighted_skills[:5])} to deliver structured, measurable outcomes."
        )
        if get_active_llm_info()["configured_providers"]:
            llm_summary = await generate_text(
                prompt=(
                    f"Write a crisp 2-sentence tailored resume professional summary for {analysis.profile.full_name} "
                    f"targeting '{job.title}' at '{job.company}'.\n"
                    f"Candidate Headline: {analysis.profile.headline or ''}\n"
                    f"Verified Skills to highlight: {', '.join(highlighted_skills[:6])}\n"
                    "NEVER invent companies, job titles, or numbers not implied here."
                ),
                system_prompt="You are a truthful resume writer.",
                temperature=0.3,
                max_tokens=160,
            )
            if llm_summary and len(llm_summary.strip()) > 25:
                updated_summary = llm_summary.strip()

        # Apply bullet rewrites to build the tailored resume document
        rewrite_map = {
            sug.original_bullet.strip().lower(): sug.improved_bullet
            for sug in analysis.bullet_suggestions
        }

        lines = [
            analysis.profile.full_name.upper(),
            f"{analysis.profile.headline or job.title} | Target: {job.title} ({job.company})",
            " | ".join(
                p for p in [analysis.profile.email, analysis.profile.phone, analysis.profile.location] if p
            ),
            "",
            "TAILORED PROFESSIONAL SUMMARY",
            updated_summary,
            "",
            "CORE SKILLS (ALIGNED TO TARGET ROLE)",
            ", ".join(ordered_skills),
            "",
            "EXPERIENCE",
        ]

        for exp in analysis.profile.experience:
            date_suffix = f" ({exp.start_date} - {exp.end_date or 'Present'})" if (exp.start_date or exp.end_date) else ""
            if exp.company.lower() == "project":
                company_label = f" | {exp.location}" if exp.location else " (Project)"
            elif exp.company.lower() in {"organization", "resume history"}:
                company_label = f" | {exp.location}" if exp.location else ""
            else:
                company_label = f" — {exp.company}" + (f" ({exp.location})" if exp.location else "")
            lines.append(f"{exp.title}{company_label}{date_suffix}")
            for bullet in exp.bullets:
                improved = rewrite_map.get(bullet.strip().lower(), bullet)
                lines.append(f"  • {improved}")
            lines.append("")

        if analysis.profile.education:
            lines.append("EDUCATION")
            for edu in analysis.profile.education:
                lines.append(
                    f"  • {edu.degree} — {edu.institution}"
                    + (f" ({edu.graduation_year})" if edu.graduation_year else "")
                )

        tailored_text = "\n".join(lines).strip()

        return TailoredResumeResult(
            target_job_title=job.title,
            target_company=job.company,
            updated_summary=updated_summary,
            highlighted_skills=highlighted_skills,
            missing_skills_to_consider=analysis.missing_skills,
            bullet_rewrites=analysis.bullet_suggestions,
            tailored_resume_text=tailored_text,
            new_ats_score=analysis.score_breakdown.overall_score,
        )

    async def complete_autonomous_flow(
        self,
        session_id: str,
        job_id: str,
        tone: str = "professional",
        raw_resume_text: Optional[str] = None,
    ) -> CoPilotApplyResponse:
        """Stage 2: After student selects a job, tailor real uploaded resume -> generate cover letter -> prep Tech+HR interview."""
        t0 = time.perf_counter()
        trace: List[PipelineNodeTrace] = []

        session = session_manager.get_session(session_id)
        if raw_resume_text and raw_resume_text.strip():
            profile = resume_agent.extract_candidate_profile(raw_resume_text)
            session_manager.update_session(session_id, "resume_data", profile.model_dump())
        else:
            raw_prof = session.get("resume_data")
            if isinstance(raw_prof, dict):
                profile = CandidateProfile(**raw_prof)
            elif isinstance(raw_prof, CandidateProfile):
                profile = raw_prof
            else:
                raise ValueError("No uploaded resume found in session. Please upload your resume first before tailoring.")

        selected_job = job_source_manager.get_job_by_id(job_id)
        if not selected_job:
            for m in session.get("matched_jobs") or []:
                m_job = m.get("job") if isinstance(m, dict) else None
                if isinstance(m_job, dict) and m_job.get("id") == job_id:
                    selected_job = JobDescription(**m_job)
                    break
        if not selected_job:
            live_jobs = await job_source_manager.search_jobs()
            selected_job = job_source_manager.get_job_by_id(job_id) or (live_jobs[0] if live_jobs else None)
        if not selected_job:
            raise ValueError(f"Job '{job_id}' not found and no live jobs could be fetched.")
        session["target_job"] = selected_job.model_dump()

        # 1. Node: Tailor Resume to Chosen Job
        t_res = time.perf_counter()
        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="node_enter",
            message=f"Entering node [resume_tailor]: Tailoring resume for '{selected_job.title}' at {selected_job.company}...",
            data={"node": "resume_tailor", "job_id": selected_job.id},
        )
        tailored_resume = await self._tailor_resume_for_job(profile, selected_job, session_id)
        res_ms = round((time.perf_counter() - t_res) * 1000, 2)
        res_summary = (
            f"Tailored resume for '{selected_job.title}' (ATS {tailored_resume.new_ats_score}%, "
            f"{len(tailored_resume.bullet_rewrites)} bullet upgrades)."
        )
        trace.append(
            PipelineNodeTrace(
                node_name="resume_tailor",
                status="completed",
                duration_ms=res_ms,
                summary=res_summary,
            )
        )
        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="node_exit",
            message=f"Completed [resume_tailor] in {res_ms}ms: {res_summary}",
            data={"node": "resume_tailor", "duration_ms": res_ms},
        )

        # 2. Node: Generate Cover Letter + Guardrail + Screening Q&A
        state: Dict[str, Any] = {
            "session_id": session_id,
            "profile": profile,
            "selected_job": selected_job,
            "tone": tone,
            "trace": trace,
        }
        state = await self._node_cover_letter(state)

        # 3. Node: Generate STAR Interview Prep Questions
        state = await self._node_interview_prep(state)

        total_ms = round((time.perf_counter() - t0) * 1000, 2)
        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="pipeline_complete",
            message=f"Autonomous Co-Pilot finished tailoring resume, cover letter, and interview prep in {total_ms}ms.",
            data={"total_duration_ms": total_ms, "job_id": selected_job.id},
        )

        return CoPilotApplyResponse(
            session_id=session_id,
            status="completed",
            selected_job=selected_job,
            tailored_resume=tailored_resume,
            cover_letter=state["cover_letter"],
            interview_questions=state["interview_questions"],
            trace=state["trace"],
            total_duration_ms=total_ms,
        )


orchestrator = CareerPipelineOrchestrator()
