"""Resume Ingestion, Extraction, and RAG Scoring Agent."""

import re
from typing import Dict, Any, List, Optional, Tuple
from backend.models.schemas import (
    CandidateProfile,
    WorkExperience,
    Education,
    Skill,
    ScoreBreakdown,
    BulletRewriteSuggestion,
    ResumeAnalysisResult,
    JobDescription,
)
from backend.tools.pdf_parser import parse_resume_sections, inspect_document_layout
from backend.tools.rag import ats_knowledge_base
from backend.tools.embeddings import get_embeddings, cosine_similarity
from backend.tools.llm_client import generate_json, get_active_llm_info
from backend.tools.role_skills import (
    SKILL_CATALOG,
    infer_requirements_for_role,
    is_conceptual_skill,
    skill_matches_evidence,
)
from backend.core.state import session_manager

# Unified cross-domain skills taxonomy
TECH_SKILLS_TAXONOMY = SKILL_CATALOG

DEFAULT_TARGET_JOB = {
    "id": "target-job-001",
    "title": "Senior AI Application Engineer",
    "company": "Anthropic Ecosystem Partner",
    "location": "Remote / San Francisco, CA",
    "description": "We are seeking a Senior AI Application Engineer to design and implement production-grade multi-agent LLM systems, scalable async APIs using FastAPI/Python, and responsive modern UIs using Next.js/TypeScript. You will leverage RAG architectures, LangGraph state machines, and vector databases to deliver high-throughput AI platforms.",
    "requirements": [
        "Python",
        "FastAPI",
        "Next.js",
        "TypeScript",
        "LangChain or LangGraph",
        "RAG Architecture",
        "Vector Databases (ChromaDB / Pinecone)",
        "Docker & Kubernetes",
        "Microservices Architecture",
        "REST APIs"
    ]
}


class ResumeAgent:
    """Agent responsible for parsing resumes, extracting structured candidate profiles,

    and scoring against target job descriptions using ATS best-practice RAG.
    """

    def __init__(self):
        self.rag = ats_knowledge_base

    def extract_candidate_profile(self, raw_text: str) -> CandidateProfile:
        """Extracts structured contact info, skills, work history, and education from raw text."""
        raw_text = re.sub(r"(?m)^[ \t]*([•●▪▫◦‣\-\*])[ \t]*\r?\n+", r"\1 ", raw_text)
        sections = parse_resume_sections(raw_text)

        # 1. Contact Information (global phone & location support)
        email_match = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", raw_text)
        email = email_match.group(0) if email_match else None

        phone = self._extract_phone(raw_text)
        location = self._extract_location(raw_text)

        # Candidate Name extraction from header or first lines
        full_name = self._extract_candidate_name(raw_text, email)

        # Headline / Title extraction
        headline = self._extract_headline(raw_text, candidate_name=full_name)

        # Summary
        raw_summary = sections.get("summary") or self._extract_summary(raw_text)
        summary = re.sub(r"([A-Za-z])-\s*\n\s*([a-z])", r"\1-\2", raw_summary)
        summary = re.sub(r"\s*\n\s*", " ", summary).strip()

        # 2. Skills Extraction
        skills = self._extract_skills(raw_text, sections.get("skills", ""))

        # 3. Work Experience & Projects Extraction (isolate from summary/skills/education)
        exp_parts = [p for p in (sections.get("experience"), sections.get("projects")) if p]
        exp_source = "\n".join(exp_parts)
        if not exp_source:
            exp_source = "\n".join(
                v for k, v in sections.items()
                if k not in {"summary", "skills", "education", "certifications", "header"}
            )
        experience = self._extract_experience(exp_source) if exp_source.strip() else []

        # 4. Education Extraction
        education = self._extract_education(sections.get("education", ""), raw_text=raw_text)

        return CandidateProfile(
            full_name=full_name,
            email=email,
            phone=phone,
            location=location,
            headline=headline,
            summary=summary,
            skills=skills,
            experience=experience,
            education=education,
            raw_text=raw_text
        )

    def _extract_phone(self, raw_text: str) -> Optional[str]:
        """Extracts US, Indian (+91 XXXXX XXXXX), and international phone numbers."""
        candidates = re.findall(
            r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{2,5}\)?[\s.-]?){2,3}\d{3,5}",
            raw_text,
        )
        for cand in candidates:
            digits = re.sub(r"\D", "", cand)
            if 10 <= len(digits) <= 13:
                return cand.strip()
        return None

    def _extract_location(self, raw_text: str) -> str:
        """Extracts US, Indian, and international city/state/country locations."""
        header_text = "\n".join(raw_text.split("\n")[:10])
        # Match full City, State, Country patterns on a single line (use [ \t]+ to avoid crossing newlines)
        city_state = re.search(
            r"\b([A-Z][a-zA-Z]+(?:[ \t]+[A-Z][a-zA-Z]+){0,2}(?:,[ \t]*[A-Z][a-zA-Z]+(?:[ \t]+[A-Z][a-zA-Z]+){0,2}){0,2},[ \t]*(?:[A-Z]{2}|India|USA|UK|Canada|Singapore|UAE|Australia|California|New York|Texas|Washington|Maharashtra|Karnataka|Telangana|Tamil Nadu|Uttar Pradesh|Delhi|Gujarat|Haryana|Remote))\b",
            header_text,
        )
        if city_state:
            return city_state.group(1).strip()

        known_cities = re.search(
            r"\b(Greater Noida|Mumbai|Bengaluru|Bangalore|New Delhi|Delhi|Hyderabad|Pune|Chennai|Kolkata|Gurugram|Gurgaon|Noida|Ahmedabad|San Francisco|New York|Seattle|Austin|Boston|Chicago|London|Toronto|Singapore|Dubai)\b",
            header_text,
        )
        if known_cities:
            return known_cities.group(1).strip()

        return "Remote / Flexible"

    def _extract_candidate_name(self, raw_text: str, email: Optional[str]) -> str:
        """Infers candidate full name from header or email."""
        lines = [line.strip() for line in raw_text.split("\n") if line.strip()]
        for line in lines[:7]:
            if re.search(r"\b(?:19|20)\d{2}\b", line):
                continue
            # Clean unwanted characters
            clean = re.sub(r"[#*|•●]", "", line).strip()
            # If line is short and looks like a person's name (2-3 capitalized words)
            words = clean.split()
            if 2 <= len(words) <= 4 and all(w[0].isupper() for w in words if w.isalpha()):
                if not any(kw in clean.lower() for kw in ["resume", "curriculum", "page", "developer", "engineer", "summary"]):
                    return clean

        if email:
            name_part = email.split("@")[0].replace(".", " ").replace("_", " ")
            return name_part.title()

        return "Candidate Profile"

    def _extract_headline(self, raw_text: str, candidate_name: str = "") -> str:
        """Detects a primary professional headline, skipping candidate name, date ranges, and link bars."""
        common_titles = [
            "Senior AI Application Engineer", "Senior Full-Stack Engineer",
            "Senior Web Developer", "Web Developer", "Software Developer", "QA Engineer",
            "Lead Software Engineer", "Software Engineer", "Full Stack Developer",
            "Backend Engineer", "Machine Learning Engineer", "DevOps Engineer",
            "Data Scientist", "Data Analyst", "Solutions Architect",
            "Relationship Manager", "Business Analyst", "Product Manager",
            "Financial Analyst", "Project Manager", "Marketing Manager",
            "Customer Success Associate",
        ]
        text_lower = raw_text.lower()
        for title in common_titles:
            if title.lower() in text_lower:
                return title

        cand_low = candidate_name.strip().lower()
        lines = [l.strip() for l in raw_text.split("\n") if l.strip()]
        for line in lines[1:7]:
            low = line.lower()
            if cand_low and low == cand_low:
                continue
            if re.search(r"\b(?:19|20)\d{2}\b", line):
                continue
            if "@" in line or re.search(r"\d{3}[-.\s]\d{3}", line):
                continue
            if any(link_kw in low for link_kw in ("github", "linkedin", "http", "portfolio", "leetcode")):
                continue
            if re.match(r"^(?:education|skills|projects?|project|experience)$", low):
                break
            if re.match(r"^(?:professional\s+summary|summary)$", low):
                continue
            if 2 <= len(line.split()) <= 8 and not line.endswith(":"):
                return line[:80]

        # Infer headline cleanly from opening summary phrase (e.g. "B.Tech Computer Science undergraduate")
        summary_match = re.search(
            r"\b((?:B\.?Tech|B\.?S\.?|M\.?Tech|M\.?S\.?|MBA|Computer\s+Science|Engineering)\s+(?:[A-Za-z&\s]*?)(?:undergraduate|graduate|student|engineer|developer))\b",
            raw_text,
            re.I,
        )
        if summary_match:
            return summary_match.group(1).strip().title()[:80]
        return "Candidate Profile"

    def _extract_summary(self, raw_text: str) -> str:
        """Extracts a short executive summary."""
        lines = [line.strip() for line in raw_text.split("\n") if line.strip()]
        for idx, line in enumerate(lines[:15]):
            if len(line.split()) > 10 and not any(line.startswith(c) for c in ["*", "-", "•"]):
                return line
        return ""

    def _extract_skills(self, raw_text: str, skills_section_text: str) -> List[Skill]:
        """Detects categorized skills from taxonomy and explicit skills section items."""
        detected_skills: Dict[str, Skill] = {}
        combined_text = f"{skills_section_text}\n{raw_text}".lower()

        # Do not mistake "Senior Secondary (Class XII)" for senior work experience
        seniority_text = re.sub(r"senior\s+secondary", "", combined_text)
        is_fresher = bool(re.search(r"\b(?:undergraduate|fresher|expected\s+(?:202\d)|student)\b", combined_text))
        if is_fresher:
            default_years: Optional[float] = 1.0
        elif re.search(r"\b(?:senior|lead|principal|staff)\b", seniority_text):
            default_years = 4.5
        else:
            default_years = 2.5

        for key, (display_name, category) in TECH_SKILLS_TAXONOMY.items():
            pattern = rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])"
            if re.search(pattern, combined_text):
                detected_skills[display_name] = Skill(
                    name=display_name,
                    category=category,
                    years_experience=default_years,
                )

        # Extract explicit bullet/comma-separated skills listed in the resume's Skills section
        if skills_section_text:
            joined_skills = re.sub(r"\n(?![•●▪▫◦‣\-\*])", " ", skills_section_text)
            for line in joined_skills.split("\n"):
                clean_line = re.sub(r"^[•●▪▫◦‣\-\*]\s*", "", line).strip()
                if ":" in clean_line:
                    clean_line = clean_line.split(":", 1)[1].strip()
                for token in re.split(r"[,;/]", clean_line):
                    item = re.sub(r"\s{2,}", " ", token).strip(" .•●-*")
                    if item.startswith("(") and item.endswith(")"):
                        item = item[1:-1].strip()
                    if 2 <= len(item) <= 45 and len(item.split()) <= 5:
                        if not any(existing.lower() == item.lower() for existing in detected_skills):
                            detected_skills[item] = Skill(name=item, category="domain")
                    if len(detected_skills) >= 40:
                        break
                if len(detected_skills) >= 40:
                    break

        return list(detected_skills.values())

    def _extract_experience(self, exp_text: str) -> List[WorkExperience]:
        """Extracts structured roles, projects, and wrapped bullet points cleanly."""
        lines = [line.strip() for line in exp_text.split("\n") if line.strip()]
        experiences: List[WorkExperience] = []

        current_title: Optional[str] = None
        current_company: Optional[str] = None
        current_location: Optional[str] = None
        current_bullets: List[str] = []
        start_date: Optional[str] = None
        end_date: Optional[str] = None
        pending_headers: List[str] = []
        in_bullet = False

        bullet_prefix_regex = re.compile(r"^[•●▪▫◦‣\-\*]\s+|^\d+\.\s+")
        sentence_start_verb_regex = re.compile(
            r"^(?:architected|designed|engineered|developed|built|implemented|created|delivered|identified|turned|added|protected|generated|executed|managed|led|spearheaded|automated|optimized|reduced|increased|integrated|analyzed)\b",
            re.I,
        )
        date_range_regex = re.compile(
            r"(?:\(?\b(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+)?(?:19|20)\d{2}(?:-\d{2})?\s*[-–—to]+\s*(?:Present|Current|(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+)?(?:19|20)\d{2}(?:-\d{2})?)\)?)",
            re.IGNORECASE,
        )

        for line in lines:
            is_implicit_bullet = (
                not bullet_prefix_regex.match(line)
                and (pending_headers or current_title)
                and not in_bullet
                and "|" not in line
                and len(line.split()) >= 7
                and (line.endswith(".") or sentence_start_verb_regex.match(line))
            )
            if bullet_prefix_regex.match(line) or is_implicit_bullet:
                if not current_title and pending_headers:
                    if len(pending_headers) >= 2 and "|" in pending_headers[-2] and "|" not in pending_headers[-1]:
                        hdr = pending_headers[-2]
                        stack_line = pending_headers[-1]
                        parts = [p.strip() for p in hdr.split("|") if p.strip()]
                        current_title = f"{parts[0]} — {parts[1]}" if len(parts) >= 2 else parts[0]
                        current_company = "Project"
                        current_location = stack_line
                    else:
                        hdr = pending_headers[-1]
                        if "|" in hdr:
                            parts = [p.strip() for p in hdr.split("|") if p.strip()]
                            current_title = f"{parts[0]} — {parts[1]}" if len(parts) >= 2 else parts[0]
                            current_company = "Project"
                        else:
                            current_title = hdr
                            current_company = "Organization"
                clean_bullet = bullet_prefix_regex.sub("", line).strip()
                if len(clean_bullet) > 8:
                    current_bullets.append(clean_bullet)
                    in_bullet = True
                pending_headers.clear()
                continue

            has_date = bool(re.search(r"\b(20\d{2}|19\d{2})\b", line))
            is_pipe_header = ("|" in line) and len(line) < 130 and not line.endswith(".")
            is_section_word = bool(re.match(r"^(experience|work|employment|projects?)$", line, re.I))

            # Continuation line of a wrapped bullet point (when the previous bullet isn't finished cleanly or this doesn't start a new action sentence)
            if in_bullet and current_bullets and not has_date and not is_pipe_header and not is_section_word:
                prev = current_bullets[-1].rstrip()
                if prev.endswith(".") and sentence_start_verb_regex.match(line) and len(line.split()) >= 6:
                    # Bullet-less PDF where each achievement is a separate paragraph starting with a strong verb
                    current_bullets.append(line)
                elif re.search(r"[A-Za-z]-$", prev) and re.match(r"^[a-z]", line):
                    current_bullets[-1] = f"{prev}{line}"
                else:
                    current_bullets[-1] = f"{prev} {line}"
                continue

            in_bullet = False
            if has_date and len(line) < 120:
                if current_bullets:
                    experiences.append(WorkExperience(
                        title=current_title or "Experience Role",
                        company=current_company or "Organization",
                        location=current_location,
                        start_date=start_date,
                        end_date=end_date,
                        bullets=current_bullets,
                    ))
                    current_bullets = []

                years = re.findall(r"\b(?:19|20)\d{2}(?:-\d{2})?\b", line)
                start_date = years[0] if years else None
                end_date = "Present" if re.search(r"\b(?:present|current)\b", line, re.I) else (years[1] if len(years) > 1 else None)

                text_without_dates = date_range_regex.sub("", line)
                text_without_dates = re.sub(r"\b(?:19|20)\d{2}(?:-\d{2})?\b", "", text_without_dates)
                text_without_dates = text_without_dates.strip(" |-–—(),")
                parts = [p.strip() for p in re.split(r"[-–—|]", text_without_dates) if p.strip()]

                if len(parts) >= 2:
                    current_company = parts[0]
                    current_title = parts[1]
                    current_location = parts[2] if len(parts) > 2 else None
                elif len(parts) == 1:
                    if pending_headers:
                        comp_parts = [p.strip() for p in re.split(r"[-–—|]", pending_headers[-1]) if p.strip()]
                        current_company = comp_parts[0]
                        current_location = comp_parts[1] if len(comp_parts) > 1 else None
                        current_title = parts[0]
                    else:
                        current_title = parts[0]
                        current_company = "Organization"
                elif pending_headers:
                    if len(pending_headers) >= 2:
                        current_company = pending_headers[-2]
                        current_title = pending_headers[-1]
                    else:
                        hdr_parts = [p.strip() for p in re.split(r"[-–—|]", pending_headers[-1]) if p.strip()]
                        current_company = hdr_parts[0]
                        current_title = hdr_parts[1] if len(hdr_parts) > 1 else hdr_parts[0]

                pending_headers.clear()
            elif len(line) < 130 and not is_section_word:
                if is_pipe_header and current_bullets:
                    # Starting a new date-less project block
                    experiences.append(WorkExperience(
                        title=current_title or "Project",
                        company=current_company or "Project",
                        location=current_location,
                        start_date=start_date,
                        end_date=end_date,
                        bullets=current_bullets,
                    ))
                    current_bullets = []
                    current_title = None
                    current_company = None
                    start_date = None
                    end_date = None
                pending_headers.append(line)
                if len(pending_headers) > 2:
                    pending_headers.pop(0)

        if current_bullets:
            experiences.append(WorkExperience(
                title=current_title or "Experience & Project Highlights",
                company=current_company or "Resume History",
                location=current_location,
                start_date=start_date,
                end_date=end_date,
                bullets=current_bullets,
            ))

        # Fallback: rejoin wrapped PDF lines into complete sentences rather than cutting lines mid-sentence
        if not experiences and lines:
            filtered_lines = [
                l for l in lines
                if not re.match(r"^(experience|work|employment|projects?)$", l, re.I)
            ]
            joined = re.sub(r"\s+", " ", " ".join(filtered_lines)).strip()
            sentences = [
                s.strip() for s in re.split(r"(?<=[.!?])\s+", joined)
                if len(s.strip().split()) >= 6
            ][:6]
            if sentences:
                experiences.append(WorkExperience(
                    title=current_title or "Experience & Project Highlights",
                    company=current_company or "Resume History",
                    bullets=sentences,
                ))

        return experiences

    def _extract_education(self, edu_text: str, raw_text: str = "") -> List[Education]:
        """Extracts degrees, institutions, field of study, and graduation year accurately."""
        lines = [l.strip() for l in edu_text.split("\n") if l.strip()]
        institutions: List[Education] = []

        deg_regex = re.compile(
            r"(?:\b(?:B\.?S\.?|B\.?Sc\.?|B\.?Tech|B\.?E\.?|B\.?A\.?|B\.?Com|B\.?B\.?A\.?|M\.?S\.?|M\.?Sc\.?|M\.?Tech|M\.?B\.?A\.?|M\.?Ed\.?|Ph\.?D\.?|Bachelor|Master|Diploma|Degree)\b|\bSenior\s+Secondary(?:\s*\(Class\s+[XIV0-9]+\))?(?!\s+School)|\bSecondary\s*\(Class\s+[XIV0-9]+\)|\bClass\s+[XIV0-9]+)",
            re.IGNORECASE,
        )
        inst_regex = re.compile(
            r"\b(University|Institute|College|School|Academy|Polytechnic|IIT|NIT|IIM|IIIT|BITS)\b",
            re.IGNORECASE,
        )
        date_tail_regex = re.compile(
            r"\s+(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+)?(?:19|20)\d{2}.*$",
            re.IGNORECASE,
        )
        meta_only_regex = re.compile(
            r"^(?:(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+)?(?:19|20)\d{2}.*|\d+(?:\.\d+)?%?|cgpa[:\s]*\d+(?:\.\d+)?(?:/\d+)?)$",
            re.IGNORECASE,
        )

        for idx, line in enumerate(lines):
            if deg_regex.search(line):
                # Check current line, previous line(s), and next line for graduation year
                years = re.findall(r"\b(?:19|20)\d{2}\b", line)
                date_source = line
                if not years and idx > 0:
                    prev_years = re.findall(r"\b(?:19|20)\d{2}\b", lines[idx - 1])
                    if prev_years:
                        years = prev_years
                        date_source = lines[idx - 1]
                if not years and idx + 1 < len(lines):
                    next_years = re.findall(r"\b(?:19|20)\d{2}\b", lines[idx + 1])
                    if next_years:
                        years = next_years
                        date_source = lines[idx + 1]

                grad_year = "Present" if "present" in date_source.lower() else (years[-1] if years else None)

                inst: Optional[str] = None
                degree_text = line
                if inst_regex.search(line):
                    parts = [p.strip() for p in re.split(r"[—–|]|\s+-\s+", line) if p.strip()]
                    if len(parts) >= 2:
                        if inst_regex.search(parts[0]) and not deg_regex.search(parts[0]):
                            inst = parts[0]
                            degree_text = " — ".join(parts[1:])
                        elif inst_regex.search(parts[-1]) and not deg_regex.search(parts[-1]):
                            inst = parts[-1]
                            degree_text = " — ".join(parts[:-1])

                if not inst:
                    # Scan up to 2 preceding non-degree lines, skipping date-only or percentage-only lines
                    for back in (1, 2):
                        if idx - back < 0:
                            break
                        cand_line = lines[idx - back]
                        if deg_regex.search(cand_line):
                            break
                        if meta_only_regex.match(cand_line):
                            continue
                        raw_inst = re.split(r"[|]", cand_line)[0].strip()
                        raw_inst = date_tail_regex.sub("", raw_inst).strip()
                        raw_inst = re.sub(r"\s+\d+(?:\.\d+)?%$", "", raw_inst).strip()
                        if raw_inst:
                            if (
                                back == 1
                                and not inst_regex.search(raw_inst)
                                and idx - 2 >= 0
                                and inst_regex.search(lines[idx - 2])
                                and not deg_regex.search(lines[idx - 2])
                            ):
                                raw_inst = f"{lines[idx - 2].strip()}, {raw_inst}"
                            inst = raw_inst[:80]
                            break
                if not inst:
                    inst = "Institution listed in resume"

                field_match = re.search(
                    r"(?:\bin\b|\),\s*|,\s+)([A-Za-z&\s]+?)(?:\s*\(|\s*\||\s*[—–-]|\s*\d{4}|$)",
                    degree_text,
                    re.I,
                )
                field_of_study = field_match.group(1).strip() if field_match else None
                if field_of_study and field_of_study.lower().startswith("cgpa"):
                    field_of_study = None

                clean_degree = re.sub(r"\s*\(?\b(?:19|20)\d{2}.*$", "", degree_text).strip()
                if not grad_year and not institutions and raw_text and re.search(r"University|Institute|College|Bachelor|B\.?Tech", f"{inst} {degree_text}", re.I):
                    exp_yr = re.search(r"Expected\s+(?:[A-Za-z]+\s+)?(20\d{2})\b", raw_text, re.I)
                    if exp_yr:
                        grad_year = exp_yr.group(1)
                institutions.append(Education(
                    institution=inst[:80],
                    degree=(clean_degree or degree_text)[:80],
                    field_of_study=field_of_study,
                    graduation_year=grad_year,
                ))

        return institutions

    async def analyze_resume(
        self,
        raw_text: str,
        session_id: str = "default-session",
        target_job: Optional[Dict[str, Any]] = None,
        layout_info: Optional[Dict[str, Any]] = None,
    ) -> ResumeAnalysisResult:
        """End-to-end resume extraction, RAG best-practices scoring, and bullet rewriting."""
        job_context = target_job or DEFAULT_TARGET_JOB

        # Broadcast SSE: Document Parsing
        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="resume_parsing",
            message="PyMuPDF parsing document sections and layout boundaries...",
            data={"session_id": session_id}
        )

        # 1. Structured Candidate Profile Extraction
        profile = self.extract_candidate_profile(raw_text)

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="profile_extracted",
            message=f"Extracted candidate profile: '{profile.full_name}' with {len(profile.skills)} skills and {len(profile.experience)} roles.",
            data={
                "name": profile.full_name,
                "skills_count": len(profile.skills),
                "experience_count": len(profile.experience)
            }
        )

        # 2. RAG Knowledge Retrieval
        retrieved_rules = self.rag.retrieve_relevant_rules(
            query=f"{profile.headline} {' '.join(s.name for s in profile.skills)} {job_context.get('title', '')}",
            top_k=4
        )

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="rag_retrieval",
            message=f"Retrieved {len(retrieved_rules)} ATS scoring benchmarks from Knowledge Base.",
            data={"rules": [r["title"] for r in retrieved_rules]}
        )

        # 3. Compute Sub-scores & Metrics
        all_bullets: List[str] = []
        for exp in profile.experience:
            all_bullets.extend(exp.bullets)

        # Action Verbs & Quantified Impact Metrics (combined into action_verbs_metric)
        verb_analysis = self.rag.analyze_action_verbs(all_bullets)
        metric_analysis = self.rag.analyze_impact_metrics(all_bullets)
        action_verbs_metric = int(
            round(0.55 * verb_analysis["score"] + 0.45 * metric_analysis["score"])
        )

        # Automatically infer required skills from role title & JD when not explicitly supplied
        raw_reqs = await infer_requirements_for_role(
            title=job_context.get("title", ""),
            description=job_context.get("description", ""),
            explicit_reqs=job_context.get("requirements") or [],
        )
        job_context["requirements"] = raw_reqs

        candidate_skill_names = [s.name.lower() for s in profile.skills]
        raw_lower = raw_text.lower()

        # Batch-embed requirements + candidate evidence (skills & bullets/headers) using all-MiniLM-L6-v2
        exp_header_snippets = [
            f"{exp.title} {exp.company} {exp.location or ''}".strip()
            for exp in profile.experience
        ]
        skills_text = f"{profile.headline or ''} {', '.join(s.name for s in profile.skills)}"
        exp_text_for_embed = " ".join(exp_header_snippets + all_bullets) if (exp_header_snippets or all_bullets) else raw_text[:1500]
        job_text_for_embed = (
            f"{job_context.get('title', '')}. {job_context.get('description', '')} "
            f"Requirements: {', '.join(raw_reqs)}"
        ).strip()

        evidence_items = [s.name for s in profile.skills] + all_bullets[:15]
        embed_batch = [skills_text, exp_text_for_embed, job_text_for_embed] + raw_reqs + evidence_items
        all_vecs = await get_embeddings(embed_batch)

        skills_vec, exp_vec, job_vec = all_vecs[0], all_vecs[1], all_vecs[2]
        req_vecs = all_vecs[3 : 3 + len(raw_reqs)]
        evidence_vecs = all_vecs[3 + len(raw_reqs) :]

        matched_skills: List[str] = []
        missing_skills: List[str] = []
        for req, r_vec in zip(raw_reqs, req_vecs):
            exact_hit = skill_matches_evidence(req, candidate_skill_names, raw_lower)
            # Only allow semantic fallback for conceptual/soft skills (never let React fake Next.js or SQL fake PostgreSQL)
            sem_hit = (
                is_conceptual_skill(req)
                and bool(evidence_vecs)
                and any(cosine_similarity(r_vec, e_vec) >= 0.62 for e_vec in evidence_vecs)
            )
            if exact_hit or sem_hit:
                matched_skills.append(req)
            else:
                missing_skills.append(req)

        sem_skills_sim = cosine_similarity(skills_vec, job_vec)
        sem_exp_sim = cosine_similarity(exp_vec, job_vec)

        if raw_reqs:
            skills_match_ratio = len(matched_skills) / len(raw_reqs)
            skills_score_float = (0.72 * skills_match_ratio + 0.28 * sem_skills_sim) * 100
        else:
            skills_score_float = sem_skills_sim * 100
        skills_match = int(min(100, max(0, round(skills_score_float))))

        exp_text_combined = " ".join(exp_header_snippets + all_bullets).lower()
        sem_exp_norm = min(1.0, max(0.0, (sem_exp_sim - 0.12) / 0.45))
        if raw_reqs:
            bullet_vecs = evidence_vecs[len(profile.skills) :]
            exp_hits = 0
            for req, r_vec in zip(raw_reqs, req_vecs):
                exact_exp_hit = skill_matches_evidence(req, [], exp_text_combined)
                sem_exp_hit = (
                    is_conceptual_skill(req)
                    and bool(bullet_vecs)
                    and any(cosine_similarity(r_vec, b_vec) >= 0.58 for b_vec in bullet_vecs)
                )
                if exact_exp_hit or sem_exp_hit:
                    exp_hits += 1
            exp_ratio = exp_hits / len(raw_reqs)
            exp_score_float = (0.60 * exp_ratio + 0.40 * sem_exp_norm) * 100
        else:
            exp_score_float = sem_exp_norm * 100
        experience_relevance = int(min(100, max(0, round(exp_score_float))))

        # Real ATS Readability & Structural Parsability Score
        layout = layout_info or inspect_document_layout(None, None, raw_text)
        ats_readability = 100
        ats_feedback: List[str] = []

        if layout.get("is_multi_column"):
            ats_readability -= 15
            ats_feedback.append("Multi-column layout detected; some legacy ATS parsers scramble side-by-side columns.")
        else:
            ats_feedback.append("Single-column reading flow detected, well-suited for automated ATS parsers.")

        table_count = int(layout.get("table_count") or 0)
        if table_count > 0:
            ats_readability -= 10
            ats_feedback.append(f"Detected {table_count} table(s); avoid placing experience or skills inside tables.")

        if profile.email and profile.phone:
            ats_feedback.append("Contact information (email and phone) parsed cleanly from document text.")
        else:
            if not profile.email:
                ats_readability -= 12
                ats_feedback.append("Missing parseable email address in document body.")
            if not profile.phone:
                ats_readability -= 10
                ats_feedback.append("Missing parseable phone number in standard format.")

        detected_sections = set(layout.get("detected_sections") or [])
        has_work_or_projects = ("experience" in detected_sections) or ("projects" in detected_sections)
        missing_core_sections: List[str] = []
        if not has_work_or_projects:
            missing_core_sections.append("Experience / Projects")
        if "skills" not in detected_sections:
            missing_core_sections.append("Skills")
        if "education" not in detected_sections:
            missing_core_sections.append("Education")

        if missing_core_sections:
            penalty = min(20, len(missing_core_sections) * 7)
            ats_readability -= penalty
            ats_feedback.append(
                f"Standard section heading(s) missing or non-standard: {', '.join(missing_core_sections)}."
            )
        elif "experience" not in detected_sections and "projects" in detected_sections:
            ats_feedback.append("Core ATS sections (Projects, Skills, Education) clearly identified.")
        else:
            ats_feedback.append("Core ATS section headings (Experience, Skills, Education) clearly identified.")

        if len(all_bullets) < 3:
            ats_readability -= 10
            ats_feedback.append("Fewer than 3 bullet points detected; use concise bulleted achievements for stronger ATS indexing.")

        word_count = int(layout.get("word_count") or len(raw_text.split()))
        page_count = int(layout.get("page_count") or 1)
        if word_count < 120:
            ats_readability -= 8
            ats_feedback.append(f"Resume is very brief ({word_count} words); expand project/role details to 300–800 words.")
        elif word_count > 1400 or page_count > 3:
            ats_readability -= 8
            ats_feedback.append(f"Resume length ({word_count} words, {page_count} pages) exceeds typical 1–2 page ATS guidelines.")

        is_tech_target = bool(
            re.search(
                r"\b(?:engineer|developer|devops|architect|sdet|qa|data\s+scientist|ml|ai|backend|frontend|full-stack|software|mobile)\b",
                (job_context.get("title", "") + " " + " ".join(raw_reqs[:4])).lower(),
            )
        )
        if not is_tech_target and (missing_skills or raw_reqs):
            sample_kws = ", ".join((missing_skills or raw_reqs)[:3])
            ats_feedback.append(
                f"ATS Benchmark (Role Keyword Alignment): Include exact domain keywords ({sample_kws}) in both your skills summary and achievement bullets."
            )
        elif retrieved_rules:
            top_rule = retrieved_rules[0]
            first_sentence = re.split(r"(?<=[.!?])\s+|\n", top_rule["rule"].strip())[0].strip()
            first_sentence = re.sub(r"^[-*•]\s+", "", first_sentence)
            ats_feedback.append(f"ATS Benchmark ({top_rule['title']}): {first_sentence[:180]}")

        ats_readability = max(25, min(100, ats_readability))

        # Composite Overall Score (Weighted)
        overall_score = int(
            0.35 * skills_match +
            0.25 * experience_relevance +
            0.20 * ats_readability +
            0.20 * action_verbs_metric
        )

        score_breakdown = ScoreBreakdown(
            overall_score=overall_score,
            skills_match=skills_match,
            experience_relevance=experience_relevance,
            ats_readability=ats_readability,
            action_verbs_metric=action_verbs_metric
        )

        # 4. Key Strengths
        key_strengths: List[str] = []
        if matched_skills:
            shown = ", ".join(matched_skills[:4])
            extra = f", +{len(matched_skills) - 4} more" if len(matched_skills) > 4 else ""
            key_strengths.append(
                f"Matched {len(matched_skills)}/{max(len(raw_reqs), 1)} target role skills ({shown}{extra})"
            )
        if verb_analysis["strong_count"] >= 3:
            key_strengths.append(f"Effective use of impactful action verbs ({verb_analysis['strong_count']} strong leadership verbs identified)")
        if metric_analysis["metric_bullets_count"] > 0:
            key_strengths.append(f"Demonstrated quantified business outcomes across {metric_analysis['metric_bullets_count']} experience bullets")
        if not key_strengths:
            key_strengths.append("Clear chronological progression and clean contact layout structure")

        # 5. Generate role-aware Bullet Rewrites using STAR / Google XYZ formula (upgraded with free LLM when configured)
        bullet_suggestions = self._generate_bullet_rewrites(
            all_bullets,
            verb_analysis,
            metric_analysis,
            target_title=job_context.get("title", ""),
            missing_skills=missing_skills,
        )
        if get_active_llm_info()["configured_providers"] and bullet_suggestions:
            bullet_suggestions = await self._enhance_bullet_rewrites_with_llm(
                bullet_suggestions,
                target_title=job_context.get("title", ""),
                missing_skills=missing_skills,
            )

        await session_manager.broadcast_event(
            session_id=session_id,
            event_type="scoring_completed",
            message=f"Resume analysis complete. Overall Match: {overall_score}%, ATS Parsability: {ats_readability}%.",
            data={
                "overall_score": overall_score,
                "skills_match": skills_match,
                "rewrites_count": len(bullet_suggestions)
            }
        )

        result = ResumeAnalysisResult(
            profile=profile,
            score_breakdown=score_breakdown,
            key_strengths=key_strengths,
            missing_skills=missing_skills[:6],
            bullet_suggestions=bullet_suggestions,
            ats_feedback=ats_feedback
        )

        # Store in session state
        session_manager.update_session(session_id, "resume_data", profile.model_dump())
        session_manager.update_session(session_id, "analysis_results", result.model_dump())
        session_manager.update_session(session_id, "target_job", job_context)
        if layout_info is not None:
            session_manager.update_session(session_id, "layout_info", layout_info)

        return result

    def _generate_bullet_rewrites(
        self,
        bullets: List[str],
        verb_analysis: Dict[str, Any],
        metric_analysis: Dict[str, Any],
        target_title: str = "",
        missing_skills: Optional[List[str]] = None,
    ) -> List[BulletRewriteSuggestion]:
        """Generates role-aware STAR and Google XYZ rewrites for weak or unquantified bullets."""
        suggestions: List[BulletRewriteSuggestion] = []
        focus_skills = [s for s in (missing_skills or [])[:2]]
        role_hint = f" for '{target_title}'" if target_title else ""
        skill_hint = f" Incorporating {', '.join(focus_skills)} where applicable will strengthen ATS match." if focus_skills else ""

        # Check weak verb bullets first
        for weak_bullet in verb_analysis.get("weak_examples", []):
            improved = self._rewrite_with_xyz(weak_bullet, target_title=target_title)
            suggestions.append(BulletRewriteSuggestion(
                original_bullet=weak_bullet,
                improved_bullet=improved,
                reason=f"Replaced passive verb with strong ownership phrasing{role_hint} and added Google XYZ outcome structure.{skill_hint}",
                impact_metric_added=True
            ))

        # Check unquantified bullets
        for unquant in metric_analysis.get("unquantified", []):
            if len(suggestions) >= 3:
                break
            if not any(s.original_bullet == unquant for s in suggestions):
                improved = self._rewrite_with_metric(unquant, target_title=target_title)
                suggestions.append(BulletRewriteSuggestion(
                    original_bullet=unquant,
                    improved_bullet=improved,
                    reason=f"Preserved your core achievement and added measurable outcome placeholders tailored{role_hint}.{skill_hint}",
                    impact_metric_added=True
                ))

        # If no weak/unquantified bullets or no experience bullets parsed, provide role-aligned guidance
        if not suggestions and bullets:
            target = bullets[0]
            suggestions.append(BulletRewriteSuggestion(
                original_bullet=target,
                improved_bullet=self._rewrite_with_metric(target, target_title=target_title),
                reason=f"Framed with Google XYZ outcome placeholders{role_hint}.{skill_hint}",
                impact_metric_added=True
            ))
        elif not suggestions and focus_skills:
            suggestions.append(BulletRewriteSuggestion(
                original_bullet=f"Add role-relevant experience or project bullets for {target_title or 'target role'}.",
                improved_bullet=(
                    f"Delivered [key initiative] using {focus_skills[0]}"
                    + (f" and {focus_skills[1]}" if len(focus_skills) > 1 else "")
                    + self._outcome_suffix(target_title)
                ),
                reason=f"No experience bullets were detected outside your summary; adding quantified project/work bullets featuring {', '.join(focus_skills)} directly improves ATS relevance{role_hint}.",
                impact_metric_added=True,
            ))

        return suggestions[:3]

    async def _enhance_bullet_rewrites_with_llm(
        self,
        suggestions: List[BulletRewriteSuggestion],
        target_title: str = "",
        missing_skills: Optional[List[str]] = None,
    ) -> List[BulletRewriteSuggestion]:
        """Polish bullet suggestions in Google XYZ format using Gemini/Groq/Grok while preserving factual truth."""
        items_payload = [{"index": i, "original": s.original_bullet} for i, s in enumerate(suggestions)]
        data = await generate_json(
            prompt=(
                f"Rewrite these resume bullets into crisp Google XYZ format tailored for '{target_title or 'target role'}'.\n"
                f"Target keywords to weave in ONLY if truthful to the bullet: {', '.join((missing_skills or [])[:3])}.\n"
                "Rules: NEVER invent concrete fake percentages or dollar amounts — use [X%] / [N+ users] placeholders where metrics are missing. Keep original accomplishments truthful.\n"
                f"Bullets: {items_payload}\n"
                'Return strict JSON: {"rewrites": [{"index": 0, "improved_bullet": "...", "reason": "..."}]}'
            ),
            system_prompt="You are a truthful ATS resume editor. Output strict JSON.",
            temperature=0.3,
            max_tokens=650,
        )
        raw_list = data.get("rewrites") if isinstance(data, dict) else None
        if not isinstance(raw_list, list):
            return suggestions

        updated = list(suggestions)
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            idx = item.get("index")
            improved = str(item.get("improved_bullet") or "").strip()
            if isinstance(idx, int) and 0 <= idx < len(updated) and len(improved) > 15:
                reason = str(item.get("reason") or updated[idx].reason).strip()
                updated[idx] = BulletRewriteSuggestion(
                    original_bullet=updated[idx].original_bullet,
                    improved_bullet=improved,
                    reason=reason,
                    impact_metric_added=True,
                )
        return updated

    def _outcome_suffix(self, target_title: str = "", bullet: str = "") -> str:
        t = target_title.lower()
        b = bullet.lower()
        if any(k in b for k in ("jwt", "auth", "security", "compliance", "token", "rate limit", "protect")):
            return ", reducing unauthorized access and compliance risk across [N+ requests / user accounts]"
        if any(k in b for k in ("roadmap", "retention", "engagement", "recommend", "customer", "pain point", "client")):
            return ", lifting [task completion / user retention] by [X%] across [N+ users / clients]"
        if any(k in b for k in ("scoring", "formula", "track", "comparison", "analytics", "classify", "score")):
            return ", achieving [X% repeatability / time savings] across [N+ evaluations]"
        if any(k in t for k in ("relationship", "sales", "bank", "account", "finance", "marketing")):
            return ", improving [client retention / revenue / conversion] by [X%] across [N+ accounts]"
        if any(k in t for k in ("data", "analyst", "scientist", "ml", "ai")):
            return ", improving [accuracy / pipeline efficiency] by [X%] on [N+ records / models]"
        if any(k in t for k in ("devops", "cloud", "backend", "software", "frontend", "engineer", "qa")):
            return ", improving [performance / reliability / delivery speed] by [X%] across [N+ users / services]"
        return ", achieving [X% measurable improvement] across [N+ deliverables / stakeholders]"

    def _rewrite_with_xyz(self, bullet: str, target_title: str = "") -> str:
        """Converts a weak bullet into grammatical Google XYZ format without fabricating fake metrics."""
        b_clean = re.sub(
            r"^(?:worked on|assisted with|assisted|helped with|helped|handled|responsible for|tasked with|participated in|supported)\s+",
            "",
            bullet.strip(),
            flags=re.I,
        ).strip(" .,-;")
        b_clean = b_clean[0].lower() + b_clean[1:] if b_clean else "key initiatives"
        return f"Spearheaded {b_clean}{self._outcome_suffix(target_title, bullet=bullet)}."

    def _rewrite_with_metric(self, bullet: str, target_title: str = "") -> str:
        """Grammatically reframes an unquantified bullet with role-relevant XYZ outcome placeholders."""
        from backend.tools.rag import STRONG_ACTION_VERBS

        b_clean = bullet.strip().strip(" .,-;")
        if not b_clean:
            return f"Delivered [key project or initiative]{self._outcome_suffix(target_title)}."

        words = b_clean.split()
        first_word = re.sub(r"[^a-z]", "", words[0].lower())
        suffix = self._outcome_suffix(target_title, bullet=bullet)

        # Already starts with a strong action verb or regular/irregular past-tense verb -> preserve cleanly
        irregular_past = {
            "built", "led", "drove", "wrote", "made", "ran", "sold", "won",
            "kept", "sent", "grew", "cut", "set", "taught", "spent", "held", "found", "paid",
        }
        if first_word in STRONG_ACTION_VERBS or first_word in irregular_past or (
            first_word.endswith("ed") and len(first_word) > 4
        ):
            normalized = b_clean[0].upper() + b_clean[1:]
            return f"{normalized}{suffix}."

        # Starts with non-verb adjective/gerund traits like "Skilled at ...", "Comfortable with ..."
        if re.match(r"^(?:skilled at|comfortable with|proficient in|experienced in|knowledge of)\s+", b_clean, re.I):
            rest = re.sub(r"^(?:skilled at|comfortable with|proficient in|experienced in|knowledge of)\s+", "", b_clean, flags=re.I).strip()
            return f"Applied {rest}{suffix}."

        # Starts with a gerund like "Understanding ..." or "Building ..."
        if first_word.endswith("ing") and len(words) > 1:
            return f"Executed {b_clean[0].lower() + b_clean[1:]}{suffix}."

        return f"Delivered {b_clean[0].lower() + b_clean[1:]}{suffix}."


resume_agent = ResumeAgent()
