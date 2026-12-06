"""Mock Interview Prep & STAR Rubric Evaluation Agent.

Generates unlimited role-specific Technical Round and HR Round interview
questions calibrated to the candidate profile and target job description,
includes complete model STAR answers, and evaluates candidate responses using
all-MiniLM-L6-v2 semantic alignment + STAR rubric scoring (plus Gemini/Groq when configured).
"""

import re
from typing import Dict, List, Optional
from backend.models.schemas import (
    CandidateProfile,
    InterviewAnswerEvaluation,
    InterviewQuestion,
    InterviewSessionState,
    JobDescription,
)
from backend.core.state import session_manager
from backend.tools.embeddings import get_embeddings, raw_cosine_similarity
from backend.tools.llm_client import generate_json, get_active_llm_info
from backend.tools.rag import STRONG_ACTION_VERBS as RAG_STRONG_VERBS
from backend.tools.role_skills import SKILL_CATALOG, skill_matches_evidence

STRONG_ACTION_VERBS = RAG_STRONG_VERBS


class InterviewPrepAgent:
    """Agent that conducts Technical & HR mock interviews and scores answers with semantic + STAR rubrics."""

    def _build_deterministic_bank(
        self,
        profile: CandidateProfile,
        role_title: str,
        company: str,
        reqs: List[str],
        job_desc: str,
        is_tech_role: bool,
        start_idx: int = 1,
        needed_count: int = 10,
        round_type: str = "both",
        seen_questions: Optional[set] = None,
    ) -> List[InterviewQuestion]:
        """Construct diverse, non-repeating Tech/Role & HR questions with grounded model answers."""
        seen = seen_questions if seen_questions is not None else set()
        clean_reqs = [r.strip() for r in reqs if r and r.strip() and "none" not in r.lower()]
        if not clean_reqs:
            clean_reqs = [s.name for s in profile.skills[:6]] or ["Problem Solving", "Communication"]

        latest_exp = profile.experience[0] if profile.experience else None
        latest_title = latest_exp.title if latest_exp else "my primary project"
        lead_bullet = (
            latest_exp.bullets[0]
            if latest_exp and latest_exp.bullets
            else "designed and delivered structured solutions for end users"
        )
        second_bullet = (
            latest_exp.bullets[1]
            if latest_exp and len(latest_exp.bullets) > 1
            else lead_bullet
        )
        primary_stack = ", ".join(clean_reqs[:3])
        cand_skills_str = ", ".join(s.name for s in profile.skills[:5]) or primary_stack
        cand_skill_names_l = [s.name.lower() for s in profile.skills]
        cand_body_l = f"{profile.headline or ''} {profile.summary or ''} {' '.join(cand_skill_names_l)} {lead_bullet}".lower()
        matched_reqs = [r for r in clean_reqs if skill_matches_evidence(r, cand_skill_names_l, cand_body_l)]
        missing_reqs = [r for r in clean_reqs if r not in matched_reqs]
        jd_sentences = [
            s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", job_desc or "")
            if 5 <= len(s.strip().split()) <= 28
        ]
        jd_snippet = jd_sentences[0][:140] if jd_sentences else f"delivering {primary_stack} workflows for {role_title}"

        edu_str = (
            f"{profile.education[0].degree} at {profile.education[0].institution}"
            if profile.education
            else (profile.headline or "my academic and project work")
        )
        edu_intro = (
            f"I am completing {profile.education[0].degree} at {profile.education[0].institution}, where I combined strong analytical foundations with practical execution."
            if profile.education
            else f"My background as a {profile.headline or 'practitioner'} combines strong analytical foundations with hands-on execution."
        )

        # 1. Technical / Domain Round question candidates (strictly grounded in job + candidate resume)
        tech_candidates: List[Dict[str, object]] = [
            {
                "question": (
                    f"For the {role_title} role at {company}, walk me through how you designed or executed a solution using {primary_stack} in {latest_title}. What key trade-offs did you evaluate?"
                    if is_tech_role
                    else f"For the {role_title} position at {company}, walk me through a concrete workflow from {latest_title} where you applied {primary_stack}. How did you decide on the best approach?"
                ),
                "category": "technical" if is_tech_role else "role_specific",
                "round_type": "technical",
                "expected_competency": f"{'Architecture & ' if is_tech_role else 'Execution & '}{clean_reqs[0]}",
                "star": [
                    f"Situation: Challenge or problem tackled inside {latest_title}",
                    f"Task: Deliver a reliable, accurate solution leveraging {primary_stack}",
                    f"Action: Applied clean modular logic ({lead_bullet[:85]})",
                    "Result: Achieved repeatable results and measurable reliability",
                ],
                "answer": (
                    f"Situation: While building {latest_title}, users needed clear, dependable results rather than inconsistent outcomes. "
                    f"Task: My responsibility was to structure the workflow cleanly using {cand_skills_str}. "
                    f"Action: Specifically, I {lead_bullet[0].lower() + lead_bullet[1:]}. I separated deterministic rules from helper components so results remained transparent and easy to debug. "
                    f"Result: This delivered reliable, repeatable behavior and directly prepared me to apply {primary_stack} effectively in the {role_title} role at {company}."
                ),
            },
        ]

        if missing_reqs:
            gap_skill = missing_reqs[0]
            strong_cand = (matched_reqs[0] if matched_reqs else (profile.skills[0].name if profile.skills else "analytical fundamentals"))
            tech_candidates.append({
                "question": (
                    f"The {role_title} job at {company} emphasizes '{gap_skill}', which isn't prominent on your resume alongside {strong_cand}. "
                    f"Drawing on your work in {latest_title}, how would you ramp up quickly and deliver your first task using {gap_skill}?"
                ),
                "category": "technical" if is_tech_role else "role_specific",
                "round_type": "technical",
                "expected_competency": f"Skill Transfer & {gap_skill} Readiness",
                "star": [
                    f"Situation: Transitioning from {strong_cand} ({latest_title}) to {gap_skill} at {company}",
                    f"Task: Deliver an accurate, production-ready deliverable with {gap_skill}",
                    f"Action: Map core concepts from {strong_cand}, study official docs, prototype with edge-case tests",
                    f"Result: Fast, low-risk onboarding on {gap_skill}",
                ],
                "answer": (
                    f"Situation: While my primary work in {latest_title} centered on {strong_cand} ({cand_skills_str}), the underlying patterns map closely to {gap_skill}. "
                    f"Task: Deliver reliable work in {gap_skill} for {company} without slowing the team down. "
                    f"Action: First I compare the core primitives of {gap_skill} against how I {lead_bullet[0].lower() + lead_bullet[1:]}, review {company}'s conventions and official documentation, and build a verified small prototype with clear error checks. "
                    f"Result: I bridge the tool gap rapidly while maintaining consistent quality."
                ),
            })

        tech_candidates.append({
            "question": (
                f"Given {company}'s focus on \"{jd_snippet}\", describe how you would debug an unexpected data, API, or edge-case failure using lessons from {latest_title}."
                if is_tech_role
                else f"In the {role_title} role at {company} (\"{jd_snippet}\"), describe how you would investigate an inconsistent metric, client issue, or workflow blocker based on {latest_title}."
            ),
            "category": "situational",
            "round_type": "technical",
            "expected_competency": "Debugging & Reliability" if is_tech_role else "Root-Cause Analysis & Client Quality",
            "star": [
                "Situation: Unexpected defect, edge case, or workflow discrepancy",
                f"Task: Diagnose root cause safely for {company}'s {role_title} workflow",
                "Action: Reproduce reliably, check logs/inputs, validate boundaries, add permanent checks",
                "Result: Prevented repeat failures and raised stakeholder trust",
            ],
            "answer": (
                f"Situation: During work on {latest_title}, subtle edge-case inputs could skew outputs or expose weak validation paths. "
                f"Task: Isolate the failing step quickly without disrupting active users or reporting. "
                f"Action: I {second_bullet[0].lower() + second_bullet[1:]}, inspected boundary conditions step-by-step, added explicit validation and fallback checks, and tested end-to-end. "
                f"Result: Behavior became deterministic and directly applicable to keeping {role_title} workflows at {company} reliable."
            ),
        })

        # Dynamically generate one dedicated deep-dive technical question per job requirement!
        req_templates = [
            (
                "How would you apply {req} when handling real-world scale, edge cases, or data accuracy requirements as a {role}?",
                "Applied {req} & Edge-Case Handling",
            ),
            (
                "If tasked with designing or troubleshooting a core module centered on {req} for {company}, what design checks, metrics, or validation steps would you prioritize first?",
                "{req} Design & Validation",
            ),
            (
                "What common pitfalls do teams run into with {req}, and how have your projects ({project}) or coursework shaped how you avoid them?",
                "{req} Best Practices",
            ),
        ]
        for r_idx, req in enumerate(clean_reqs):
            tmpl_q, tmpl_comp = req_templates[r_idx % len(req_templates)]
            q_text = tmpl_q.format(req=req, role=role_title, company=company, project=latest_title)
            tech_candidates.append({
                "question": q_text,
                "category": "technical" if is_tech_role else "role_specific",
                "round_type": "technical",
                "expected_competency": tmpl_comp.format(req=req),
                "star": [
                    f"Situation: Scenario requiring dependable use of {req}",
                    f"Task: Ensure {req} meets accuracy, performance, or stakeholder needs",
                    f"Action: Combine {req} best practices with structured verification from {latest_title}",
                    "Result: Measurable reduction in errors or faster execution",
                ],
                "answer": (
                    f"Situation: In complex workflows like {latest_title}, {req} succeeds only when boundaries and validation criteria are clear. "
                    f"Task: As a {role_title}, my goal would be to apply {req} consistently while preventing silent failure modes. "
                    f"Action: First I establish clear inputs, constraints, and error handling—drawing on my hands-on work where I {lead_bullet[0].lower() + lead_bullet[1:]}. "
                    f"Next I verify edge cases systematically and track measurable output quality. "
                    f"Result: Teams get predictable, maintainable outcomes rather than brittle one-off fixes."
                ),
            })

        # 2. HR & Behavioral Round question candidates
        hr_candidates: List[Dict[str, object]] = [
            {
                "question": f"Tell me about yourself, your academic background, and why you want to join {company} as a {role_title}.",
                "category": "hr_motivation",
                "round_type": "hr",
                "expected_competency": "Role Fit, Communication & Motivation",
                "star": [
                    f"Background: {edu_str}",
                    f"Core Experience: {latest_title} ({cand_skills_str})",
                    f"Alignment: How your strengths connect directly to {company}",
                    "Goal: Immediate value and long-term growth in the role",
                ],
                "answer": (
                    f"{edu_intro} "
                    f"Most recently in {latest_title}, I {lead_bullet[0].lower() + lead_bullet[1:]}, building hands-on strengths in {cand_skills_str}. "
                    f"What draws me to the {role_title} role at {company} is the opportunity to apply this structured problem-solving mindset and communication skill directly to {clean_reqs[0]} and deliver measurable value from day one."
                ),
            },
            {
                "question": "Give an example of a disagreement or conflicting priority with a teammate or stakeholder. How did you handle it and reach alignment?",
                "category": "hr_behavioral",
                "round_type": "hr",
                "expected_competency": "Stakeholder Alignment & Conflict Resolution",
                "star": [
                    "Situation: Competing preferences on approach, timeline, or scope",
                    "Task: Maintain collaboration while reaching an objective decision",
                    "Action: Listened actively, framed trade-offs using facts, and proposed a win-win milestone",
                    "Result: Consensus achieved cleanly without delaying delivery",
                ],
                "answer": (
                    f"Situation: While collaborating on an academic/project milestone ({latest_title}), there were differing views on whether to ship quickly with minimal validation or invest upfront in consistency. "
                    f"Task: I needed to align everyone quickly without stalling progress. "
                    f"Action: Instead of debating opinions, I walked through concrete user pain points and data showing how upfront structure saves rework later, then proposed a phased milestone so both goals were met. "
                    f"Result: We stayed aligned, shipped on schedule, and prevented rework during final testing."
                ),
            },
            {
                "question": f"Tell me about a time you had to quickly learn a new skill or tool (such as {clean_reqs[-1]}) under a tight deadline.",
                "category": "hr_adaptability",
                "round_type": "hr",
                "expected_competency": "Learning Agility & Ownership",
                "star": [
                    f"Situation: Unfamiliar capability ({clean_reqs[-1]}) required quickly",
                    "Task: Become productive fast without sacrificing output quality",
                    "Action: Studied core documentation, built a small proof-of-concept, and iterated on feedback",
                    "Result: Completed deliverable on time and documented learnings",
                ],
                "answer": (
                    f"Situation: While building {latest_title}, I needed to integrate unfamiliar tooling and workflows quickly alongside existing deliverables. "
                    f"Task: Ramp up fast on {clean_reqs[-1] if len(clean_reqs) > 1 else 'new tooling'} while maintaining high code and UX quality. "
                    f"Action: I broke the requirement into a minimal working prototype first, validated edge cases using official documentation, and documented patterns clearly so I could move rapidly. "
                    f"Result: Shipped the complete workflow cleanly ahead of review and strengthened my confidence picking up new stacks independently."
                ),
            },
            {
                "question": "Describe a mistake or setback in a project or team setting. What did you take ownership for, and what did you change afterward?",
                "category": "hr_accountability",
                "round_type": "hr",
                "expected_competency": "Self-Awareness, Accountability & Continuous Improvement",
                "star": [
                    "Situation: Assumption or oversight caused unexpected rework or delay",
                    "Task: Acknowledge the gap transparently and fix the underlying habit",
                    "Action: Corrected the issue immediately and introduced a repeatable checklist/test",
                    "Result: Zero repeat mistakes and stronger execution discipline",
                ],
                "answer": (
                    f"Situation: Early while developing {latest_title}, I underestimated how edge-case formatting differences could affect downstream results. "
                    f"Task: Own the gap instead of patching symptoms superficially and prevent it from recurring. "
                    f"Action: I audited the full pipeline step-by-step, introduced clear validation tests across realistic sample inputs, and documented edge cases clearly. "
                    f"Result: Output consistency improved immediately and I adopted test-first validation on all subsequent features."
                ),
            },
            {
                "question": f"How would you structure your first 30, 60, and 90 days as a {role_title} at {company} to start creating impact?",
                "category": "hr_planning",
                "round_type": "hr",
                "expected_competency": "Onboarding Initiative & Strategic Execution",
                "star": [
                    "First 30 Days: Learn core workflows, product/client context, and expectations",
                    "First 60 Days: Own focused deliverables using existing strengths",
                    "First 90 Days: Propose measurable improvements and collaborate cross-functionally",
                    "Result: Faster ramp-up and reliable contribution",
                ],
                "answer": (
                    f"In the first 30 days at {company}, I would focus on understanding your workflows, customer expectations, and tooling around {primary_stack}. "
                    f"By day 60, I would take full ownership of scoped deliverables—applying my hands-on background in {cand_skills_str} to contribute consistently. "
                    f"By day 90, I would look for recurring bottlenecks I can document or streamline to deliver measurable team improvements."
                ),
            },
            {
                "question": "How do you prioritize tasks when multiple urgent deadlines or requests arrive at the same time?",
                "category": "hr_prioritization",
                "round_type": "hr",
                "expected_competency": "Time Management & Structured Prioritization",
                "star": [
                    "Situation: Competing academic, project, or stakeholder deadlines",
                    "Task: Deliver highest-impact items first without dropping commitments",
                    "Action: Ranked work by impact/urgency, communicated ETAs upfront, executed focused sprints",
                    "Result: Met all critical deadlines calmly with clear stakeholder visibility",
                ],
                "answer": (
                    f"Situation: Balancing {edu_str} alongside shipping {latest_title} often meant juggling overlapping deliverables. "
                    f"Task: Deliver core features on time without cutting corners on quality. "
                    f"Action: I separated must-have blockers from nice-to-haves, broke tasks into measurable milestones, set realistic timelines proactively, and tracked completion systematically. "
                    f"Result: Kept quality consistent and delivered key project milestones without missed commitments."
                ),
            },
            {
                "question": f"How do you explain a complex technical concept or analytical insight to a non-technical client or stakeholder?",
                "category": "hr_communication",
                "round_type": "hr",
                "expected_competency": "Clear Communication & Empathy",
                "star": [
                    "Situation: Stakeholder needed clarity without technical jargon",
                    "Task: Translate technical trade-offs into practical outcomes",
                    "Action: Framed around user impact, used simple analogies and concrete examples",
                    "Result: Stakeholder understood options clearly and approved next steps faster",
                ],
                "answer": (
                    f"Situation: When presenting recommendations in {latest_title}, raw technical metrics alone didn't immediately show users why something mattered. "
                    f"Task: Communicate the 'why' clearly so anyone could act on the recommendation. "
                    f"Action: I led with the direct benefit or risk first, skipped unnecessary jargon, backed my point with one concrete data example, and confirmed understanding via follow-up questions. "
                    f"Result: Stakeholders grasped recommendations quickly and could make confident decisions."
                ),
            },
            {
                "question": f"Where do you see yourself growing over the next 2–3 years, and how does the {role_title} opportunity fit into that path?",
                "category": "hr_career_growth",
                "round_type": "hr",
                "expected_competency": "Career Clarity & Long-Term Commitment",
                "star": [
                    "Short-term: Master core fundamentals of the role and earn trust",
                    "Medium-term: Own higher-impact outcomes and mentor peers",
                    f"Alignment: How {company}'s environment supports steady progression",
                    "Result: Mutual long-term growth",
                ],
                "answer": (
                    f"Over the next 2–3 years, I want to build deep operational and domain mastery starting from hands-on fundamentals in {primary_stack}. "
                    f"The {role_title} position at {company} fits directly because it lets me contribute immediately using my strengths from {latest_title} while taking on progressively larger ownership and delivering dependable results."
                ),
            },
        ]

        # Infinite/unbounded spillover scenarios if needed beyond base bank (combines requirements x HR/tech angles)
        spillover_round = 1
        while len(tech_candidates) + len(hr_candidates) < needed_count + len(seen) + 6:
            req_a = clean_reqs[spillover_round % len(clean_reqs)]
            req_b = clean_reqs[(spillover_round + 1) % len(clean_reqs)]
            tech_candidates.append({
                "question": f"Scenario Deep-Dive #{spillover_round}: Suppose {company} needs to integrate {req_a} alongside {req_b} under a tight deadline. How would you sequence design, testing, and rollout?",
                "category": "technical" if is_tech_role else "role_specific",
                "round_type": "technical",
                "expected_competency": f"{req_a} & {req_b} Integration",
                "star": [
                    f"Situation: Tight deadline combining {req_a} and {req_b}",
                    "Task: Deliver safely without breaking existing workflows",
                    f"Action: Define clean interfaces, test assumptions early, verify {req_a} outputs before coupling {req_b}",
                    "Result: Predictable rollout with zero regressions",
                ],
                "answer": (
                    f"I would decouple {req_a} and {req_b} behind clear contracts, validate {req_a} behavior in isolation first (similar to my work on {latest_title}), add automated or checklist verification around edge cases, and roll out incrementally while monitoring key quality metrics."
                ),
            })
            hr_candidates.append({
                "question": f"HR Scenario #{spillover_round}: Imagine receiving critical feedback about how a deliverable involving {req_a} was communicated. How would you respond and rebuild trust?",
                "category": "hr_behavioral",
                "round_type": "hr",
                "expected_competency": "Coachability & Professionalism",
                "star": [
                    "Situation: Constructive criticism on communication or expectation mismatch",
                    "Task: Respond without defensiveness and clarify expectations",
                    "Action: Thank reviewer, summarize concrete changes, confirm revised format early",
                    "Result: Stronger working relationship and clearer alignment",
                ],
                "answer": (
                    f"I welcome specific feedback openly, ask clarifying questions to ensure I understand the exact gap around {req_a}, follow up promptly with an improved draft/action plan, and confirm expectations earlier on future tasks."
                ),
            })
            spillover_round += 1

        # Filter out questions already shown to user
        tech_fresh = [c for c in tech_candidates if str(c["question"]).strip().lower() not in seen]
        hr_fresh = [c for c in hr_candidates if str(c["question"]).strip().lower() not in seen]

        chosen: List[Dict[str, object]] = []
        if round_type == "technical":
            chosen = tech_fresh[:needed_count]
        elif round_type == "hr":
            chosen = hr_fresh[:needed_count]
        else:
            # Interleave Technical & HR evenly (e.g. 5 => 3 Tech + 2 HR, 10 => 5 Tech + 5 HR)
            t_i, h_i = 0, 0
            turn_tech = True
            while len(chosen) < needed_count and (t_i < len(tech_fresh) or h_i < len(hr_fresh)):
                if turn_tech and t_i < len(tech_fresh):
                    chosen.append(tech_fresh[t_i])
                    t_i += 1
                elif not turn_tech and h_i < len(hr_fresh):
                    chosen.append(hr_fresh[h_i])
                    h_i += 1
                elif t_i < len(tech_fresh):
                    chosen.append(tech_fresh[t_i])
                    t_i += 1
                elif h_i < len(hr_fresh):
                    chosen.append(hr_fresh[h_i])
                    h_i += 1
                turn_tech = not turn_tech

        out: List[InterviewQuestion] = []
        for offset, item in enumerate(chosen):
            q_id = f"q{start_idx + offset}"
            out.append(
                InterviewQuestion(
                    id=q_id,
                    question=str(item["question"]),
                    category=str(item["category"]),
                    round_type=str(item["round_type"]),
                    expected_competency=str(item["expected_competency"]),
                    sample_star_points=[str(p) for p in item["star"]],  # type: ignore[attr-defined]
                    sample_answer=str(item["answer"]),
                )
            )
        return out

    async def generate_questions(
        self,
        profile: CandidateProfile,
        target_job: Optional[JobDescription] = None,
        session_id: str = "default-session",
        count: int = 5,
        round_type: str = "both",
        append: bool = False,
    ) -> List[InterviewQuestion]:
        """Generate unlimited Technical Round & HR Round interview questions calibrated to candidate & target job."""
        safe_count = max(1, count)
        norm_round = round_type.strip().lower() if round_type in {"both", "technical", "hr"} else "both"

        role_title = target_job.title if target_job else (profile.headline or "Target Role")
        company = target_job.company if target_job else "the hiring team"
        reqs = list(target_job.requirements) if (target_job and target_job.requirements) else [s.name for s in profile.skills[:6]]
        job_desc = target_job.description if target_job else ""

        latest_exp = profile.experience[0] if profile.experience else None
        latest_context = f"{latest_exp.title} ({latest_exp.company})" if latest_exp else "your projects and skills"

        is_tech_role = bool(
            re.search(
                r"\b(?:engineer|developer|devops|architect|sdet|qa|data\s+scientist|ml|ai|backend|frontend|full-stack|software)\b",
                f"{role_title} {' '.join(reqs[:3])}".lower(),
            )
        )

        session = session_manager.get_session(session_id)
        existing_state = session.get("interview_session")
        existing_qs: List[InterviewQuestion] = []
        if append and isinstance(existing_state, dict):
            existing_qs = [
                InterviewQuestion(**q) if isinstance(q, dict) else q
                for q in existing_state.get("questions", [])
            ]

        seen_questions = {q.question.strip().lower() for q in existing_qs}
        start_idx = len(existing_qs) + 1

        new_questions: Optional[List[InterviewQuestion]] = None
        if get_active_llm_info()["configured_providers"]:
            avoid_snippet = "; ".join(list(seen_questions)[:10])
            round_instruction = (
                "only Technical / Role-Specific questions (round_type='technical')"
                if norm_round == "technical"
                else (
                    "only HR / Behavioral questions (round_type='hr')"
                    if norm_round == "hr"
                    else "a balanced mix of BOTH Technical/Role Round (round_type='technical') and HR/Behavioral Round (round_type='hr') questions"
                )
            )
            q_data = await generate_json(
                prompt=(
                    f"Generate exactly {safe_count} tailored STAR interview questions as strict JSON for the role '{role_title}' at '{company}'.\n"
                    f"Round distribution: {round_instruction}.\n"
                    f"Role description: {job_desc[:600]}\n"
                    f"Role requirements: {', '.join(reqs[:10])}\n"
                    f"Candidate headline: {profile.headline or ''}\n"
                    f"Candidate project/experience: {latest_context}\n"
                    f"Candidate skills: {', '.join(s.name for s in profile.skills[:10])}\n"
                    + (f"Do NOT repeat these existing questions: {avoid_snippet}\n" if avoid_snippet else "")
                    + 'Return JSON: {"questions": [{"id": "q1", "question": "...", "category": "technical|role_specific|hr_behavioral", '
                    '"round_type": "technical|hr", "expected_competency": "...", '
                    '"sample_star_points": ["Situation: ...", "Task: ...", "Action: ...", "Result: ..."], '
                    '"sample_answer": "Full 3-4 sentence STAR model answer grounded cleanly in candidate facts."}]}'
                ),
                system_prompt="You are an expert interviewer conducting both Technical and HR rounds. Output strictly valid JSON.",
                temperature=0.35,
                max_tokens=1600,
            )
            raw_qs = q_data.get("questions") if isinstance(q_data, dict) else None
            if isinstance(raw_qs, list) and raw_qs:
                parsed_qs: List[InterviewQuestion] = []
                for idx, item in enumerate(raw_qs):
                    if isinstance(item, dict) and item.get("question"):
                        q_str = str(item["question"]).strip()
                        if q_str.lower() in seen_questions:
                            continue
                        seen_questions.add(q_str.lower())
                        star_pts = item.get("sample_star_points") or []
                        r_type = str(item.get("round_type") or "").lower()
                        if r_type not in {"technical", "hr"}:
                            r_type = "hr" if "hr" in str(item.get("category", "")).lower() or "behavioral" in str(item.get("category", "")).lower() else "technical"
                        fallback_answer = (
                            " ".join(str(p) for p in star_pts[:4])
                            if star_pts and len(" ".join(str(p) for p in star_pts[:4])) > 25
                            else (
                                f"Situation: In {latest_context}, I tackled a core challenge around {reqs[0] if reqs else role_title}. "
                                f"Task: Deliver a dependable, structured outcome aligned with {role_title} goals. "
                                f"Action: Applied clean methodology and validated edge cases carefully. "
                                f"Result: Achieved reliable results and measurable improvements."
                            )
                        )
                        parsed_qs.append(
                            InterviewQuestion(
                                id=f"q{start_idx + len(parsed_qs)}",
                                question=q_str,
                                category=str(item.get("category") or ("hr_behavioral" if r_type == "hr" else "technical")),
                                round_type=r_type,
                                expected_competency=str(item.get("expected_competency") or "Role Alignment"),
                                sample_star_points=[str(p) for p in star_pts[:4]] or ["Situation, Task, Action, Result"],
                                sample_answer=str(item.get("sample_answer") or fallback_answer),
                            )
                        )
                if len(parsed_qs) >= safe_count:
                    new_questions = parsed_qs[:safe_count]
                elif parsed_qs and not append and safe_count <= 5 and len(parsed_qs) >= 3:
                    new_questions = parsed_qs
                elif parsed_qs:
                    # Top up seamlessly if LLM returned fewer than requested
                    remainder = self._build_deterministic_bank(
                        profile=profile,
                        role_title=role_title,
                        company=company,
                        reqs=reqs,
                        job_desc=job_desc,
                        is_tech_role=is_tech_role,
                        start_idx=start_idx + len(parsed_qs),
                        needed_count=safe_count - len(parsed_qs),
                        round_type=norm_round,
                        seen_questions=seen_questions,
                    )
                    new_questions = parsed_qs + remainder

        if new_questions is None:
            new_questions = self._build_deterministic_bank(
                profile=profile,
                role_title=role_title,
                company=company,
                reqs=reqs,
                job_desc=job_desc,
                is_tech_role=is_tech_role,
                start_idx=start_idx,
                needed_count=safe_count,
                round_type=norm_round,
                seen_questions=seen_questions,
            )

        combined_questions = (existing_qs + new_questions) if append else new_questions

        history = existing_state.get("history", []) if (append and isinstance(existing_state, dict)) else (
            existing_state.get("history", []) if isinstance(existing_state, dict) else []
        )
        overall_score = existing_state.get("overall_readiness_score") if isinstance(existing_state, dict) else None

        state = InterviewSessionState(
            session_id=session_id,
            role_title=f"{role_title} — {company}" if company else role_title,
            questions=combined_questions,
            history=[InterviewAnswerEvaluation(**h) if isinstance(h, dict) else h for h in history],
            overall_readiness_score=overall_score,
        )
        session_manager.update_session(session_id, "interview_session", state.model_dump())

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="interview_questions_ready",
            message=f"Generated {len(new_questions)} Tech & HR STAR interview questions for '{role_title}' (Total bank: {len(combined_questions)}).",
            data={"role_title": role_title, "question_count": len(combined_questions)},
        )

        return combined_questions

    async def evaluate_answer(
        self,
        question_id: str,
        user_answer: str,
        session_id: str = "default-session",
        question_text: Optional[str] = None,
    ) -> InterviewAnswerEvaluation:
        """Evaluate a candidate's mock interview answer accurately using semantic alignment + STAR rubric."""
        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="interview_evaluation_started",
            message=f"Evaluating response for question '{question_id}' against semantic & STAR rubric...",
            data={"question_id": question_id, "answer_length": len(user_answer.split())},
        )

        session = session_manager.get_session(session_id)
        matched_question: Optional[InterviewQuestion] = None
        existing_state = session.get("interview_session")
        if isinstance(existing_state, dict):
            for q_raw in existing_state.get("questions", []):
                q_obj = InterviewQuestion(**q_raw) if isinstance(q_raw, dict) else q_raw
                if q_obj.id == question_id:
                    matched_question = q_obj
                    break

        q_text_resolved = question_text or (matched_question.question if matched_question else "")
        expected_comp = matched_question.expected_competency if matched_question else ""
        sample_ans = matched_question.sample_answer if matched_question else ""

        # Optional free LLM evaluation (Groq / Gemini / Grok) when configured
        evaluation: Optional[InterviewAnswerEvaluation] = None
        if get_active_llm_info()["configured_providers"] and q_text_resolved:
            evaluation = await self._evaluate_with_llm(question_id, q_text_resolved, user_answer)

        if evaluation is None:
            # Compute separate all-MiniLM-L6-v2 raw cosine similarities (never boosting negative cosine)
            sim_q: Optional[float] = None
            sim_ref: Optional[float] = None
            ans_clean = user_answer.strip()
            if q_text_resolved and len(ans_clean.split()) >= 2:
                try:
                    ref_target = f"{expected_comp}. {sample_ans}".strip() if sample_ans else q_text_resolved
                    ans_vec, q_vec, ref_vec = await get_embeddings([ans_clean, q_text_resolved, ref_target])
                    sim_q = max(0.0, raw_cosine_similarity(ans_vec, q_vec))
                    sim_ref = max(0.0, raw_cosine_similarity(ans_vec, ref_vec))
                except Exception:
                    sim_q = None
                    sim_ref = None

            evaluation = self._evaluate_with_rubric(
                question_id=question_id,
                user_answer=user_answer,
                question_text=q_text_resolved or None,
                sample_answer=sample_ans or None,
                sim_q=sim_q,
                sim_ref=sim_ref,
            )

        if not session.get("interview_session"):
            session["interview_session"] = InterviewSessionState(
                session_id=session_id,
                role_title="Target Role",
                questions=[],
                history=[],
                overall_readiness_score=evaluation.score,
            ).model_dump()

        interview_state = session["interview_session"]
        history_list = interview_state.get("history", [])
        history_list = [h for h in history_list if h.get("question_id") != question_id]
        history_list.append(evaluation.model_dump())
        interview_state["history"] = history_list

        avg_score = round(sum(h["score"] for h in history_list) / len(history_list))
        interview_state["overall_readiness_score"] = avg_score
        session_manager.update_session(session_id, "interview_session", interview_state)

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="interview_coach",
            message=f"Evaluation complete: {evaluation.score}/100 (Session avg: {avg_score}/100).",
            data={"question_id": question_id, "score": evaluation.score, "overall_readiness": avg_score},
        )

        return evaluation

    def _evaluate_with_rubric(
        self,
        question_id: str,
        user_answer: str,
        question_text: Optional[str] = None,
        sample_answer: Optional[str] = None,
        sim_q: Optional[float] = None,
        sim_ref: Optional[float] = None,
    ) -> InterviewAnswerEvaluation:
        """Fine-grained correctness + semantic + STAR rubric evaluator that differentiates weak, echoed, wrong, partial, and expert answers."""
        text = user_answer.strip()
        lower = text.lower()
        words = text.split()
        word_count = len(words)

        stop_words = {
            "the", "and", "for", "with", "that", "this", "from", "have", "your", "you",
            "are", "was", "were", "can", "could", "would", "what", "how", "when", "where",
            "why", "tell", "about", "time", "describe", "walk", "using", "into", "role",
            "team", "work", "project", "scenario", "situation", "task", "action", "result",
            "how", "give", "example", "explain", "through", "make", "used", "did", "not",
        }
        q_tokens = {
            t for t in re.findall(r"[a-z0-9+#.]{3,}", (question_text or "").lower())
            if t not in stop_words
        }
        ref_tokens = {
            t for t in re.findall(r"[a-z0-9+#.]{3,}", (sample_answer or "").lower())
            if t not in stop_words
        }
        ans_all_tokens = re.findall(r"[a-z0-9+#.]{2,}", lower)
        ans_content_tokens = {t for t in ans_all_tokens if len(t) >= 3 and t not in stop_words}

        # 1. Refusal / "I don't know" check
        is_refusal = bool(
            re.search(
                r"\b(?:i\s+don'?t\s+know|i\s+do\s+not\s+know|no\s+idea|not\s+sure|skip\s+this|pass\s+question|cannot\s+answer)\b",
                lower,
            )
        )

        # 2. Gibberish / nonsense token check (e.g. "asdf jkl qwerty 1234")
        gibberish_ratio = 0.0
        if ans_all_tokens:
            weird = 0
            common_tech_short = {"sql", "api", "aws", "gcp", "jwt", "css", "html", "llm", "rag", "git", "crm", "erp", "kpi", "roi", "ui", "ux", "ci", "cd", "qa"}
            for tok in ans_all_tokens:
                if tok.isdigit():
                    continue
                if tok in common_tech_short or tok in q_tokens or tok in ref_tokens:
                    continue
                if not re.search(r"[aeiouy]", tok) or re.search(r"^(?:asdf|qwer|zxcv|test|blah|lorem)", tok):
                    weird += 1
            gibberish_ratio = weird / len(ans_all_tokens)
        is_gibberish = gibberish_ratio >= 0.45 or len(ans_content_tokens) < 2

        # 3. Copy-paste / echo-the-question check
        novel_tokens = ans_content_tokens - q_tokens
        q_echo_ratio = (len(ans_content_tokens & q_tokens) / max(1, len(ans_content_tokens))) if ans_content_tokens and q_tokens else 0.0
        is_echo = bool(q_tokens and q_echo_ratio >= 0.75 and len(novel_tokens) <= 3)

        # 4. Technical misconception check (obviously false factual claims)
        misconception = False
        if re.search(r"\b(?:postgresql|mysql|sql|mongodb|python|fastapi|node\.js)\b.{0,45}\b(?:css|styling|colors|fonts|center\s+buttons)\b", lower):
            misconception = True
        if re.search(r"\b(?:html|css)\b.{0,35}\b(?:relational\s+database|sql\s+queries)\b", lower):
            misconception = True

        # 5. STAR dimensions
        has_situation = any(
            kw in lower
            for kw in ["situation", "when ", "during", "while ", "at ", "in ", "project", "company", "team", "system", "hostel", "client", "workflow", "problem"]
        )
        has_task = any(
            kw in lower
            for kw in ["task", "goal", "needed to", "objective", "responsible", "responsibility", "had to", "challenge", "requirement", "target", "my focus"]
        )
        found_verbs = [v for v in STRONG_ACTION_VERBS if re.search(rf"\b{v}\b", lower)]
        has_action = len(found_verbs) >= 1 or any(
            kw in lower for kw in ["action", "i built", "i designed", "i implemented", "we migrated", "created", "developed", "indexed", "tested"]
        )
        metrics_found = re.findall(
            r"(?:\d+(?:\.\d+)?%|[₹$€£]\s*\d+(?:,\d+)*(?:\.\d+)?|\b\d+(?:\.\d+)?\s*(?:LPA|Cr|Crores?|Lakhs?)|\b\d+x\b|\b\d+\s*(?:ms|s|sec|seconds|minutes|hours|days|users|clients|customers|requests|complaints|tickets|records))",
            text,
            re.IGNORECASE,
        )
        has_result = len(metrics_found) >= 1 or any(
            kw in lower for kw in ["result", "impact", "outcome", "improved", "reduced", "increased", "cut ", "saved", "uptime", "achieved", "faster"]
        )

        # 6. Domain & Concept Accuracy (excluding copied prompt words)
        ref_only_tokens = ref_tokens - q_tokens
        novel_ref_hits = len(novel_tokens & ref_only_tokens)
        q_overlap = len(ans_content_tokens & q_tokens)
        domain_terms_hit = [
            canon for key, (canon, _) in SKILL_CATALOG.items()
            if key != "go" and re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", lower)
        ]

        # Continuous multi-dimensional score breakdown (0 - 100)
        # (a) Semantic Alignment (0 - 26 pts)
        sem_pts = 0
        combined_sim = 0.0
        if sim_q is not None or sim_ref is not None:
            sq = sim_q if sim_q is not None else 0.0
            sr = sim_ref if sim_ref is not None else sq
            combined_sim = 0.45 * sq + 0.55 * sr
            sem_pts = int(round(min(1.0, max(0.0, (combined_sim - 0.11) / 0.44)) * 26))

        # (b) Technical/Domain Specificity & Concept Coverage (0 - 22 pts)
        concept_pts = min(10, novel_ref_hits * 2) + min(12, len(set(domain_terms_hit)) * 4 + min(4, q_overlap))

        # (c) STAR Execution (0 - 24 pts) + completeness bonus (6 pts) when all 4 S-T-A-R steps exist
        has_full_star = has_situation and has_task and has_action and has_result
        star_pts = (
            (5 if has_situation else 0)
            + (5 if has_task else 0)
            + (min(5, 3 + len(found_verbs)) if has_action else 0)
            + (5 if has_result else 0)
            + (5 if has_full_star else 0)
        )

        # (d) Concrete Metrics & Evidence (0 - 15 pts)
        evidence_pts = min(11, 7 + max(0, len(metrics_found) - 1) * 4 if metrics_found else 0) + (
            4 if len(novel_tokens) >= 8 and (found_verbs or domain_terms_hit) else 0
        )

        # (e) Response Depth (0 - 14 pts continuous)
        depth_pts = int(round(min(14, max(0, (len(novel_tokens) - 3) * 14 / 20))))

        score = sem_pts + concept_pts + star_pts + evidence_pts + depth_pts

        # Explicit accuracy guardrails
        low_relevance = False
        if is_gibberish:
            score = min(score, 15)
            low_relevance = True
        elif is_refusal:
            score = min(score, 18)
            low_relevance = True
        elif misconception:
            score = min(score, 22)
            low_relevance = True
        elif is_echo:
            score = min(score, 26)
            low_relevance = True
        elif (sim_q is not None and sim_ref is not None) and (sim_ref < 0.20 and sim_q < 0.20 and q_overlap == 0 and len(domain_terms_hit) == 0):
            score = min(score, 34)
            low_relevance = True
        elif len(novel_tokens) < 8 and len(domain_terms_hit) < 2:
            score = min(score, int(16 + len(novel_tokens) * 2.5))

        score = max(10, min(97, int(round(score))))

        star_breakdown: Dict[str, str] = {
            "Situation": (
                "Clear context and background established."
                if (has_situation and not low_relevance)
                else "Missing concrete context—open with the project, role, or operational challenge."
            ),
            "Task": (
                "Objective or responsibility is identifiable."
                if (has_task and not low_relevance)
                else "Clarify what exact deliverable or decision you were personally responsible for."
            ),
            "Action": (
                f"Strong ownership demonstrated ({', '.join(found_verbs[:3])})."
                if (found_verbs and not low_relevance)
                else "Detail the exact technical or analytical steps you drove using first-person verbs."
            ),
            "Result": (
                f"Quantified or concrete outcome included ({', '.join(metrics_found[:3])})."
                if (metrics_found and not low_relevance)
                else (
                    "Outcome mentioned; add a concrete number (%, latency, users, revenue) for higher credibility."
                    if (has_result and not low_relevance)
                    else "Missing measurable impact—close with how your solution improved performance or outcomes."
                )
            ),
        }

        strengths: List[str] = []
        if not low_relevance and (combined_sim >= 0.36 or len(domain_terms_hit) >= 2):
            strengths.append("Directly addresses the technical/domain focus of the question.")
        if not low_relevance and has_situation:
            strengths.append("Sets clear project or workplace context for the interviewer.")
        if not low_relevance and found_verbs:
            strengths.append(f"Uses strong ownership verbs ({', '.join(found_verbs[:3])}).")
        if not low_relevance and metrics_found:
            strengths.append(f"Backs up claims with concrete numbers ({', '.join(metrics_found[:2])}).")
        if not strengths:
            strengths.append("Attempted answer recorded; compare against the suggested model answer below to strengthen content & accuracy.")

        improvements: List[str] = []
        if is_gibberish or is_refusal:
            improvements.append("Provide an actual answer grounded in your project experience—avoid placeholder text or skipping.")
        elif misconception:
            improvements.append("Technical inaccuracy detected in your explanation; verify the core purpose of each tool mentioned.")
        elif is_echo:
            improvements.append("You mostly repeated the question prompt—answer with your own specific design choices, actions, and metrics.")
        elif low_relevance:
            improvements.append("Stay focused on the exact technology, scenario, or role requirement asked in the prompt.")
        if not has_situation:
            improvements.append("Open with 1–2 sentences setting the Situation (project, team, or user constraint).")
        if not has_task:
            improvements.append("Explicitly state the Task/goal you were personally accountable for.")
        if not found_verbs:
            improvements.append("Replace passive phrasing with concrete actions you personally drove.")
        if not metrics_found:
            improvements.append("Quantify the Result (e.g., '% repeatability', 'response time', or user/client scale).")
        if word_count < 30 and not is_echo:
            improvements.append("Expand your answer to ~60–120 words with technical trade-offs and measured outcomes.")
        if not improvements:
            improvements.append("Mention one key trade-off or alternative you evaluated to elevate seniority.")

        ideal_excerpt = (
            sample_answer
            or "Start with concise Situation context, define your specific Task, detail 2 concrete technical or stakeholder Actions you drove, and finish with a quantified Result."
        )

        return InterviewAnswerEvaluation(
            question_id=question_id,
            user_answer=user_answer,
            score=score,
            star_breakdown=star_breakdown,
            strengths=strengths,
            areas_for_improvement=improvements,
            ideal_response_excerpt=ideal_excerpt,
            suggested_follow_up=(
                f"Follow-up: If key constraints changed on '{question_text[:65]}...', what alternative would you choose and why?"
                if question_text
                else "Follow-up: What trade-off or edge case would you handle differently next time?"
            ),
        )

    async def _evaluate_with_llm(
        self,
        question_id: str,
        question_text: str,
        user_answer: str,
    ) -> Optional[InterviewAnswerEvaluation]:
        """Optional free LLM (Gemini / Groq / Grok) STAR rubric evaluation when configured."""
        data = await generate_json(
            prompt=(
                "Evaluate this mock interview answer accurately for topical correctness + STAR structure and return strict JSON with keys: "
                "score (int 0-100), star_breakdown (dict with Situation, Task, Action, Result), "
                "strengths (list of strings), areas_for_improvement (list of strings), "
                "ideal_response_excerpt (string), suggested_follow_up (string).\n\n"
                f"Question: {question_text}\nCandidate Answer: {user_answer}"
            ),
            system_prompt="You are a fair, accurate technical & HR interview evaluator. Output strict JSON.",
            temperature=0.2,
            max_tokens=550,
        )
        if not isinstance(data, dict):
            return None
        try:
            raw_score = int(data.get("score", 70))
            return InterviewAnswerEvaluation(
                question_id=question_id,
                user_answer=user_answer,
                score=max(0, min(100, raw_score)),
                star_breakdown={str(k): str(v) for k, v in (data.get("star_breakdown") or {}).items()}
                or {"Situation": "Evaluated", "Task": "Evaluated", "Action": "Evaluated", "Result": "Evaluated"},
                strengths=[str(s) for s in (data.get("strengths") or ["Clear structured response."])][:4],
                areas_for_improvement=[str(a) for a in (data.get("areas_for_improvement") or ["Quantify outcomes cleanly."])][:4],
                ideal_response_excerpt=str(data.get("ideal_response_excerpt") or ""),
                suggested_follow_up=data.get("suggested_follow_up"),
            )
        except Exception:
            return None


interview_agent = InterviewPrepAgent()
