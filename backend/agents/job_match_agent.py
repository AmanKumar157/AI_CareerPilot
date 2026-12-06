"""Semantic Job Matching & AI Reasoning Agent.

Computes dense vector embeddings, cosine similarity rankings,
and synthesizes 'Why You Fit' vs 'Skill Gap' reasoning.
"""

import re
from typing import List, Dict, Any, Optional
from backend.models.schemas import (
    CandidateProfile,
    JobDescription,
    JobMatchResult,
    JobMatchReasoning
)
from backend.tools.embeddings import get_embedding, get_embeddings, raw_cosine_similarity
from backend.tools.job_api import derive_query_from_profile, job_source_manager
from backend.tools.role_skills import skill_matches_evidence
from backend.core.state import session_manager


class JobMatchAgent:
    """Agent that ranks job requisitions against a candidate profile

    using vector embeddings, strict skill overlap, and role-domain affinity.
    """

    def _detect_candidate_tracks(self, profile: CandidateProfile, text_lower: str) -> Dict[str, Any]:
        """Classify candidate target role tracks and career level from headline, skills, and history."""
        headline_l = (profile.headline or "").lower()
        skill_set = {s.name.lower() for s in profile.skills}
        is_fresher_or_junior = bool(
            re.search(r"\b(?:undergraduate|fresher|student|expected\s+202\d|entry|junior)\b", text_lower)
        )
        # Note: treat Senior Web Developer with undergraduate degree carefully for senior exec roles
        is_exec_senior = bool(
            re.search(r"\b(?:lead|principal|staff|architect|5\+\s*years|7\+\s*years)\b", headline_l + " " + (profile.summary or "").lower())
        ) and not is_fresher_or_junior

        tracks = set()
        if any(k in text_lower for k in ("react", "node.js", "express", "fastapi", "django", "full-stack", "web developer", "software engineer", "rest apis")):
            tracks.add("software_web")
        if any(k in text_lower for k in ("qa", "testing", "postman", "quality assurance", "selenium", "playwright", "sdet")) or "jira" in skill_set:
            tracks.add("qa_testing")
        if any(k in text_lower for k in ("relationship", "requirement gathering", "process mapping", "stakeholder", "business", "workflow design", "customer pain", "crm", "sales")):
            tracks.add("business_rm_sales")
        if any(k in text_lower for k in ("sql", "data analysis", "excel", "analytics", "data science", "llm", "machine learning")):
            tracks.add("data_ai")
        return {
            "tracks": tracks or {"software_web"},
            "headline": headline_l,
            "summary": (profile.summary or "").lower(),
            "is_fresher_or_junior": is_fresher_or_junior,
            "is_exec_senior": is_exec_senior,
        }

    def _role_alignment_adjustment(self, cand_info: Dict[str, Any], job: JobDescription) -> float:
        """Reward jobs aligned with candidate's role track and penalize off-domain professions."""
        title_l = (job.title or "").lower()
        body_l = f"{title_l} {job.description or ''}".lower()
        tracks = cand_info["tracks"]
        adj = 0.0

        # Strongly unrelated non-aligned specialties unless explicitly matching candidate profile
        off_domain_title = {
            "recruiter": ("recruiter", "talent acquisition", "sourcing specialist"),
            "healthcare": ("nurse", "therapist", "clinical", "medical", "healthcare education", "pharmacy", "veterin"),
            "content": ("copywriter", "freelance writer", "editor", "journalist", "translator", "voice actor"),
            "trades": ("electrician", "mechanic", "plumber", "driver", "carpenter", "warehouse"),
        }
        for _cat, kws in off_domain_title.items():
            if any(k in title_l for k in kws) and not any(k in cand_info["headline"] + " " + cand_info["summary"] for k in kws):
                adj -= 24.0

        # Penalize mismatched senior leadership roles for undergraduates/entry candidates
        if cand_info["is_fresher_or_junior"]:
            if re.search(r"\b(?:vp|director|chief|head of|principal|staff)\b", title_l):
                adj -= 16.0
            elif re.search(r"\b(?:senior|sr\.?|lead|architect)\b", title_l) and "senior" not in cand_info["headline"]:
                adj -= 8.0
            if re.search(r"\b(?:intern|junior|jr\.?|associate|entry|graduate|fresher)\b", title_l):
                adj += 7.0

        # Domain alignment rewards based on title + core track
        is_swe_job = bool(re.search(r"\b(?:full[\s-]?stack|web\s+developer|software\s+(?:engineer|developer)|back[\s-]?end|front[\s-]?end|node|react|python\s+developer|api\s+engineer|junior.*developer)\b", title_l))
        is_qa_job = bool(re.search(r"\b(?:qa|quality\s+(?:assurance|engineer)|test(?:er|ing)|sdet|automation\s+engineer)\b", title_l))
        is_biz_job = bool(re.search(r"\b(?:business\s+analyst|solutions?|relationship|account\s+(?:manager|executive)|sales|client|customer\s+success|operations|product\s+(?:analyst|manager)|project\s+coordinator|support\s+(?:engineer|specialist))\b", title_l))
        is_data_ai_job = bool(re.search(r"\b(?:data\s+(?:analyst|scientist|engineer)|analytics|ai\s+engineer|ml\s+engineer|bi\s+analyst)\b", title_l))

        if "software_web" in tracks and is_swe_job:
            adj += 15.0 if any(k in cand_info["headline"] for k in ("developer", "engineer")) else 9.0
        if "qa_testing" in tracks and is_qa_job:
            adj += 16.0
        if "business_rm_sales" in tracks and is_biz_job:
            adj += 15.0
        if "data_ai" in tracks and is_data_ai_job:
            adj += 10.0

        # Extra boost when headline explicitly mentions a role keyword present in job title
        headline_words = [
            w for w in re.findall(r"[a-z]{3,}", cand_info["headline"])
            if w not in {"senior", "undergraduate", "b.tech", "computer", "science", "candidate", "profile", "final"}
        ]
        if any(w in title_l for w in headline_words):
            adj += 6.0
        elif "software_web" in tracks and not any(k in body_l for k in ("react", "python", "node", "sql", "api", "javascript", "software", "web", "business", "analyst", "data", "customer", "qa")):
            adj -= 10.0

        return adj

    async def match_jobs_for_candidate(
        self,
        profile: CandidateProfile,
        session_id: str = "default-session",
        jobs: Optional[List[JobDescription]] = None
    ) -> List[JobMatchResult]:
        """Calculates semantic match percentages and generates fit reasoning for each job."""
        job_pool = (
            jobs
            if jobs is not None
            else await job_source_manager.search_jobs(candidate_hint=derive_query_from_profile(profile))
        )

        # Broadcast SSE: Job Matching Initiated
        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="job_matching_started",
            message=f"Semantic Job Matcher analyzing {len(job_pool)} positions for candidate '{profile.full_name}'...",
            data={"jobs_count": len(job_pool), "candidate_skills": len(profile.skills)}
        )

        # Build candidate semantic representation text
        candidate_skills_str = " ".join(s.name for s in profile.skills)
        candidate_exp_str = " ".join(
            f"{e.title} at {e.company}: {' '.join(e.bullets)}" for e in profile.experience
        )
        candidate_text = f"{profile.headline or ''} {profile.summary or ''} {candidate_skills_str} {candidate_exp_str}"
        candidate_vec = await get_embedding(candidate_text)

        candidate_skill_names = [s.name.lower() for s in profile.skills]
        candidate_text_lower = candidate_text.lower()
        cand_info = self._detect_candidate_tracks(profile, candidate_text_lower)

        job_texts = [
            f"{job.title} at {job.company}. {job.description} Requirements: {' '.join(job.requirements)}"
            for job in job_pool
        ]
        job_vecs = await get_embeddings(job_texts)

        results: List[JobMatchResult] = []

        for job, job_vec in zip(job_pool, job_vecs):
            # 1. Raw Vector Cosine Similarity (all-MiniLM-L6-v2, clamped >= 0 so negative correlation never boosts score)
            vec_sim = max(0.0, raw_cosine_similarity(candidate_vec, job_vec))

            # 2. Strict Word-Boundary & Alias Skill Overlap Analysis (prevents 'sql' matching 'PostgreSQL')
            matched_skills: List[str] = []
            missing_skills: List[str] = []

            for req in job.requirements:
                if skill_matches_evidence(req, candidate_skill_names, candidate_text_lower):
                    matched_skills.append(req)
                else:
                    missing_skills.append(req)

            skill_ratio = len(matched_skills) / max(len(job.requirements), 4)

            # 3. Composite Match Percentage (50% vector similarity + 35% skill overlap + role/domain affinity)
            role_adj = self._role_alignment_adjustment(cand_info, job)
            raw_match = (0.50 * vec_sim + 0.35 * skill_ratio) * 100 + max(0.0, role_adj) if role_adj >= 0 else (0.50 * vec_sim + 0.35 * skill_ratio) * 100 + role_adj
            # Extra differentiation from number of matched requirements
            raw_match += min(12.0, len(matched_skills) * 2.5)
            match_percentage = int(min(97, max(12, round(raw_match))))

            # 4. Synthesize AI Fit Reasoning
            reasoning = self._synthesize_reasoning(
                profile=profile,
                job=job,
                matched_skills=matched_skills,
                missing_skills=missing_skills,
                match_percentage=match_percentage
            )

            results.append(JobMatchResult(
                job=job,
                match_percentage=match_percentage,
                reasoning=reasoning
            ))

        # Sort jobs strictly descending: directly related high-match roles first, then lower matches
        results.sort(
            key=lambda x: (
                x.match_percentage,
                len([s for s in x.reasoning.matched_skills if "None" not in s]),
            ),
            reverse=True,
        )

        # Store in session state
        session_manager.update_session(
            session_id,
            "matched_jobs",
            [r.model_dump() for r in results]
        )

        top_match = results[0] if results else None
        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="job_matching_completed",
            message=f"Ranked {len(results)} jobs. Top Match: {top_match.job.title} ({top_match.match_percentage}%)",
            data={
                "top_job_id": top_match.job.id if top_match else None,
                "top_match_percentage": top_match.match_percentage if top_match else 0
            }
        )

        return results

    def _synthesize_reasoning(
        self,
        profile: CandidateProfile,
        job: JobDescription,
        matched_skills: List[str],
        missing_skills: List[str],
        match_percentage: int
    ) -> JobMatchReasoning:
        """Synthesizes narrative fit summary, potential challenges, and tailoring tips."""
        top_skills = matched_skills[:3] if matched_skills else ["Transferable Problem Solving"]
        skills_summary = ", ".join(top_skills)

        if match_percentage >= 85:
            fit_summary = (
                f"Exceptional alignment with {job.company}'s requirements. Candidate demonstrates strong hands-on "
                f"competency in {skills_summary}, directly addressing the core needs of the {job.title} role."
            )
        elif match_percentage >= 70:
            fit_summary = (
                f"Solid foundational match for {job.title}. The candidate brings verified strengths in {skills_summary}, "
                f"though there are a few specialized qualifications to bridge."
            )
        else:
            fit_summary = (
                f"Moderate transferable match. While the candidate possesses strengths in {skills_summary}, "
                f"the position prioritizes specific requirements not prominent in the candidate's verified history."
            )

        potential_challenges: List[str] = []
        if missing_skills:
            potential_challenges.append(
                f"Role explicitly requires {missing_skills[0]}, which was not directly indexed in your primary resume profile."
            )
        potential_challenges.append(
            f"Interviews will likely assess practical depth across {job.title} workflows and core requirements."
        )

        tailoring_tips: List[str] = [
            f"Highlight real-world outcomes featuring {top_skills[0]} in your top bullet points.",
            f"Address {missing_skills[0] if missing_skills else 'key domain workflows'} in your cover letter by framing relevant transferable experience."
        ]

        return JobMatchReasoning(
            fit_summary=fit_summary,
            matched_skills=matched_skills if matched_skills else ["None directly matched"],
            missing_critical_skills=missing_skills[:3] if missing_skills else ["None identified"],
            potential_challenges=potential_challenges,
            tailoring_tips=tailoring_tips
        )


job_match_agent = JobMatchAgent()
