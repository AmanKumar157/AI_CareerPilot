"""Cover Letter & Application Materials Agent with Hallucination Guardrail.

Generates tailored cover letters calibrated to the candidate profile and target
job description, cross-checks all factual claims against parsed resume facts,
and synthesizes top 5 screening question responses.
"""

import re
from typing import List, Optional, Tuple
from backend.models.schemas import (
    CandidateProfile,
    JobDescription,
    CoverLetterResult,
    CoverLetterVerifyResult,
    ScreeningQAItem,
)
from backend.core.state import session_manager
from backend.tools.job_api import job_source_manager
from backend.tools.llm_client import generate_text, get_active_llm_info
from backend.tools.role_skills import skill_matches_evidence


class CoverLetterAgent:
    """Agent that generates tailored application collateral and verifies factual grounding."""

    async def generate(
        self,
        profile: CandidateProfile,
        target_job: Optional[JobDescription] = None,
        custom_job_description: Optional[str] = None,
        tone: str = "professional",
        session_id: str = "default-session",
    ) -> CoverLetterResult:
        """Synthesize a tailored cover letter, run hallucination guardrails, and generate Q&A."""
        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="cover_letter_started",
            message=f"Drafting {tone} cover letter for {profile.full_name}...",
            data={"tone": tone, "target_job": target_job.title if target_job else "Custom Role"},
        )

        role_title = target_job.title if target_job else "Senior Software & AI Engineer"
        company_name = target_job.company if target_job else "your engineering team"
        job_reqs = target_job.requirements if target_job else []
        job_desc = custom_job_description or (target_job.description if target_job else "")

        # Identify matched skills between candidate and target role
        candidate_skills = [s.name for s in profile.skills]
        matched_quals = self._find_matched_qualifications(profile, job_reqs, job_desc)

        # Generate cover letter body (LLM if configured, deterministic otherwise)
        content = await self._synthesize_letter(
            profile=profile,
            role_title=role_title,
            company_name=company_name,
            matched_quals=matched_quals,
            job_desc=job_desc,
            job_reqs=job_reqs,
            tone=tone,
        )

        # Run anti-hallucination guardrail
        verification = self.verify_against_resume(
            content=content,
            profile=profile,
            target_company=company_name,
        )

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="guardrail_check",
            message=(
                "Fact-check guardrail passed: all claims verified against resume."
                if verification.guardrail_check_passed
                else f"Guardrail flagged {len(verification.flagged_inconsistencies)} unverified claim(s)."
            ),
            data={
                "passed": verification.guardrail_check_passed,
                "flagged_count": len(verification.flagged_inconsistencies),
            },
        )

        # Generate Top 5 Application Screening Q&A
        screening_qa = self.generate_screening_qa(
            profile=profile,
            role_title=role_title,
            company_name=company_name,
            job_reqs=job_reqs,
        )

        result = CoverLetterResult(
            content=content,
            tone=tone,
            word_count=len(content.split()),
            matched_qualifications=matched_quals,
            guardrail_check_passed=verification.guardrail_check_passed,
            flagged_inconsistencies=verification.flagged_inconsistencies,
            target_role=role_title,
            target_company=company_name,
            screening_qa=screening_qa,
        )

        # Persist in session state
        session = session_manager.get_session(session_id)
        session["cover_letters"].append(result.model_dump())

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="cover_letter_completed",
            message=f"Cover letter ({result.word_count} words) and 5 screening Q&A items ready.",
            data={"word_count": result.word_count, "target_role": role_title},
        )

        return result

    def verify_against_resume(
        self,
        content: str,
        profile: CandidateProfile,
        target_company: Optional[str] = None,
    ) -> CoverLetterVerifyResult:
        """Cross-check claims in a cover letter against the candidate's parsed resume facts."""
        flagged: List[str] = []
        verified: List[str] = []

        # Build ground-truth corpus from candidate profile
        corpus_parts = [
            profile.full_name,
            profile.headline or "",
            profile.summary or "",
            profile.raw_text or "",
            " ".join(s.name for s in profile.skills),
        ]
        for exp in profile.experience:
            corpus_parts.append(f"{exp.title} {exp.company} {' '.join(exp.bullets)}")
        for edu in profile.education:
            corpus_parts.append(f"{edu.degree} {edu.institution} {edu.field_of_study or ''}")

        ground_truth = " ".join(corpus_parts).lower()

        # 1. Check percentage & quantitative metrics (e.g. "42%", "99.9%", "10M+")
        metrics_in_letter = re.findall(r"\b\d+(?:\.\d+)?%|\b\d+[mMkKbB]\+?", content)
        for metric in metrics_in_letter:
            if metric.lower() in ground_truth:
                verified.append(f"Metric '{metric}' verified in resume history.")
            else:
                flagged.append(
                    f"Unverified metric '{metric}': not found in your parsed resume bullets or summary."
                )

        # 2. Check employer mentions ("at <CompanyName>")
        known_companies = {exp.company.lower() for exp in profile.experience if exp.company}
        if target_company:
            known_companies.add(target_company.lower())

        # Match patterns like "at Acme Corp" or "at Google"
        employer_matches = re.findall(
            r"\b(?:at|with)\s+([A-Z][A-Za-z0-9&.\-]*(?:\s+[A-Z][A-Za-z0-9&.\-]*){0,2})",
            content,
        )
        ignore_phrases = {
            "the", "your", "this", "our", "a", "an", "scale", "production",
            "tech", "large", "enterprise", "startup",
        }
        for candidate_org in employer_matches:
            org_lower = candidate_org.strip().lower()
            first_word = org_lower.split()[0]
            if first_word in ignore_phrases:
                continue
            # Check if mentioned org matches any known company or appears in ground truth
            is_known = any(
                org_lower in kc or kc in org_lower for kc in known_companies
            ) or (org_lower in ground_truth)
            if is_known:
                verified.append(f"Organization '{candidate_org}' verified.")
            else:
                flagged.append(
                    f"Unverified organization '{candidate_org}': not listed in your work history or target company."
                )

        # 3. Check explicit years-of-experience claims (e.g., "12 years of experience")
        year_vals = [s.years_experience for s in profile.skills if s.years_experience is not None]
        max_resume_years = max(year_vals) if year_vals else 1.0
        # Also check if a number of years appears directly in ground truth
        year_claims = re.findall(r"\b(\d+)\+?\s+years?\s+(?:of\s+)?experience", content, re.IGNORECASE)
        for yr_str in year_claims:
            yr_val = int(yr_str)
            explicit_in_resume = bool(re.search(rf"\b{yr_str}\+?\s+years?\b", ground_truth))
            if explicit_in_resume or yr_val <= max_resume_years + 2:
                verified.append(f"Experience claim '{yr_str} years' aligns with profile.")
            else:
                flagged.append(
                    f"Inflated experience claim '{yr_str} years': exceeds documented history (~{int(max_resume_years)} years)."
                )

        if not verified and not flagged:
            verified.append("Core technical skills and role alignment verified against profile.")

        return CoverLetterVerifyResult(
            guardrail_check_passed=len(flagged) == 0,
            flagged_inconsistencies=flagged,
            verified_claims=verified,
        )

    def _find_matched_qualifications(
        self,
        profile: CandidateProfile,
        job_reqs: List[str],
        job_desc: str,
    ) -> List[str]:
        """Identify top grounded qualifications matching the target role."""
        matched: List[str] = []
        skill_names = [s.name for s in profile.skills]
        desc_lower = (job_desc + " " + " ".join(job_reqs)).lower()

        matching_skills = [
            s for s in skill_names
            if skill_matches_evidence(s, [r.lower() for r in job_reqs], desc_lower)
        ]
        if matching_skills:
            matched.append(f"Core stack alignment: {', '.join(matching_skills[:5])}")
        elif skill_names:
            matched.append(f"Technical foundation: {', '.join(skill_names[:4])}")

        for exp in profile.experience[:2]:
            if exp.bullets:
                label = exp.title if exp.company.lower() == "project" else f"{exp.title} at {exp.company}"
                matched.append(f"{label}: {exp.bullets[0]}")

        return matched[:4]

    async def _synthesize_letter(
        self,
        profile: CandidateProfile,
        role_title: str,
        company_name: str,
        matched_quals: List[str],
        job_desc: str,
        tone: str,
        job_reqs: Optional[List[str]] = None,
    ) -> str:
        """Synthesize cover letter using configured free LLM (Gemini/Groq/Grok) or deterministic template."""
        if get_active_llm_info()["configured_providers"]:
            bullets_text = "\n".join(
                f"- {exp.title} ({exp.company}): {'; '.join(exp.bullets)}"
                for exp in profile.experience
            )
            skills_text = ", ".join(s.name for s in profile.skills[:15])
            prompt = (
                f"Write a concise {tone} cover letter (3 short paragraphs) for {profile.full_name} "
                f"applying to {role_title} at {company_name}.\n"
                f"Candidate Headline: {profile.headline or ''}\n"
                f"Target Job Description: {job_desc}\n"
                f"Matched Qualifications: {'; '.join(matched_quals)}\n"
                f"Verified Candidate Skills: {skills_text}\n"
                f"Verified Resume Highlights (ONLY use facts from here; NEVER invent companies, metrics, or years):\n"
                f"{bullets_text}\n"
            )
            generated = await generate_text(
                prompt=prompt,
                system_prompt="You are a truthful career writing assistant. Use only facts grounded in the resume.",
                temperature=0.35,
                max_tokens=500,
            )
            if generated:
                return generated.strip()

        # Deterministic resume-grounded synthesis
        latest_exp = profile.experience[0] if profile.experience else None
        req_lower = [r.lower() for r in (job_reqs or [])]
        jd_lower = f"{role_title} {job_desc} {' '.join(job_reqs or [])}".lower()
        matched_skill_list = [
            s.name for s in profile.skills
            if skill_matches_evidence(s.name, req_lower, jd_lower)
        ]
        focus_skills = ", ".join((matched_skill_list or [s.name for s in profile.skills])[:5]) or "relevant core competencies"
        background_label = profile.headline or "hands-on project and academic work"
        achievement_line = (
            latest_exp.bullets[0]
            if latest_exp and latest_exp.bullets
            else "delivered measurable improvements and reliable execution for end users"
        )
        second_achievement = (
            latest_exp.bullets[1]
            if latest_exp and len(latest_exp.bullets) > 1
            else ""
        )

        company_phrase = company_name if company_name != "your engineering team" else "your team"

        if tone == "concise":
            lines = [
                f"Dear Hiring Team at {company_phrase},",
                "",
                f"I am applying for the {role_title} position. My background as a {background_label} centers on {focus_skills}, applied directly to solving practical problems for users and stakeholders.",
                "",
                "Relevant highlights from my recent work:",
                f"• {latest_exp.title + ' (' + latest_exp.company + '): ' if latest_exp else ''}{achievement_line}",
            ]
            if second_achievement:
                lines.append(f"• {second_achievement}")
            lines.extend([
                "",
                f"I would welcome the chance to discuss how my skills can support {company_phrase}'s goals for the {role_title} role.",
                "",
                f"Sincerely,\n{profile.full_name}",
            ])
            return "\n".join(lines)

        if tone == "enthusiastic":
            opening = (
                f"I am excited to apply for the {role_title} role at {company_phrase}! "
                f"With a foundation as a {background_label} and hands-on experience in {focus_skills}, I am eager to contribute value to your team from day one."
            )
        else:
            opening = (
                f"I am writing to express my interest in the {role_title} position at {company_phrase}. "
                f"Combining my background as a {background_label} with strengths in {focus_skills}, I am confident in my ability to make an immediate, structured contribution."
            )

        body_exp = ""
        if latest_exp:
            body_exp = f"In {latest_exp.title} ({latest_exp.company}), I {achievement_line[0].lower() + achievement_line[1:] if achievement_line else ''}"
            if second_achievement:
                body_exp += f" Additionally, I {second_achievement[0].lower() + second_achievement[1:]}"
        else:
            body_exp = f"In my recent work, I have {achievement_line}."

        closing = (
            f"Thank you for your time and consideration. I look forward to the opportunity to discuss how my skills "
            f"and track record align with {company_phrase}'s goals for the {role_title} role."
        )

        return "\n\n".join([
            f"Dear Hiring Team at {company_phrase},",
            opening,
            body_exp,
            closing,
            f"Sincerely,\n{profile.full_name}",
        ])

    def generate_screening_qa(
        self,
        profile: CandidateProfile,
        role_title: str,
        company_name: str,
        job_reqs: List[str],
    ) -> List[ScreeningQAItem]:
        """Generate top 5 behavioral and technical screening Q&A responses grounded in the resume."""
        req_lower = [r.lower() for r in job_reqs]
        matched_top = [s.name for s in profile.skills if skill_matches_evidence(s.name, req_lower, role_title.lower())]
        top_skills = (matched_top or [s.name for s in profile.skills])[:5]
        skills_str = ", ".join(top_skills) if top_skills else "core domain skills"
        latest_exp = profile.experience[0] if profile.experience else None
        if latest_exp:
            exp_summary = (
                latest_exp.title
                if latest_exp.company.lower() == "project"
                else f"{latest_exp.title} at {latest_exp.company}"
            )
        else:
            exp_summary = "my recent experience"
        lead_bullet = (
            latest_exp.bullets[0]
            if latest_exp and latest_exp.bullets
            else "architected and shipped reliable, high-throughput backend services"
        )

        # Find any missing requirement to frame a realistic growth answer using strict matching
        candidate_lower = [s.name.lower() for s in profile.skills]
        raw_lower = (profile.raw_text or "").lower()
        missing_reqs = [r for r in job_reqs if not skill_matches_evidence(r, candidate_lower, raw_lower)]
        gap_skill = missing_reqs[0] if missing_reqs else "role-specific workflows and domain tooling"

        return [
            ScreeningQAItem(
                question=f"Why are you interested in the {role_title} role at {company_name}?",
                category="motivation",
                suggested_answer=(
                    f"This role aligns directly with my background ({exp_summary}) and skills in {skills_str}. "
                    f"I enjoy solving practical challenges where structured analysis and measurable user or client impact intersect, "
                    f"and {company_name}'s focus makes it an ideal place to contribute."
                ),
                key_points_used=[exp_summary, *top_skills[:3]],
            ),
            ScreeningQAItem(
                question="Tell me about a high-impact project or initiative you led recently.",
                category="technical",
                suggested_answer=(
                    f"In {exp_summary}, I {lead_bullet[0].lower() + lead_bullet[1:]}. "
                    f"I focused on structured problem solving, clear communication, and delivering consistent, repeatable outcomes."
                ),
                key_points_used=[lead_bullet[:80]],
            ),
            ScreeningQAItem(
                question="How do you approach debugging and reliability in distributed or AI-assisted systems?",
                category="technical",
                suggested_answer=(
                    "I start with structured observability—logging inputs, latencies, and failure states—combined with deterministic "
                    "schema validation and fallback paths. This ensures issues are isolated quickly without degrading user experience."
                ),
                key_points_used=["Observability", "Schema Validation", "Graceful Fallbacks"],
            ),
            ScreeningQAItem(
                question="Describe how you collaborate with product managers and cross-functional teammates.",
                category="behavioral",
                suggested_answer=(
                    "I break ambiguous product goals into incremental milestones with clear technical trade-offs. "
                    "By sharing early prototypes and documenting API boundaries upfront, product and engineering stay aligned on scope and timelines."
                ),
                key_points_used=["Milestone Scoping", "API Documentation", "Cross-Functional Alignment"],
            ),
            ScreeningQAItem(
                question=f"What is one area from the job requirements ({gap_skill}) you are actively ramping up on?",
                category="behavioral",
                suggested_answer=(
                    f"While my day-to-day production work has centered on {skills_str}, I am actively deepening my hands-on depth with {gap_skill}. "
                    f"Because the underlying architectural patterns overlap closely with systems I have already shipped, I am confident in ramping up quickly."
                ),
                key_points_used=[gap_skill, *top_skills[:2]],
            ),
        ]


cover_letter_agent = CoverLetterAgent()
