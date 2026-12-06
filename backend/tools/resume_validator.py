"""Embedding-based Resume Document Verification using sentence-transformers/all-MiniLM-L6-v2."""

import asyncio
import threading
from typing import Dict, List, Optional, Tuple
from backend.core.config import get_settings
from backend.models.schemas import ResumeValidationResult
from backend.tools.embeddings import (
    generate_minilm_embedding,
    generate_minilm_embeddings,
    get_active_embedding_model_name,
    raw_cosine_similarity,
)

settings = get_settings()

# Diverse positive exemplars representing real-world resume/CV formats across domains
RESUME_EXEMPLARS: Dict[str, str] = {
    "tech_resume": (
        "John Doe | john.doe@email.com | (555) 123-4567 | San Francisco, CA\n"
        "Senior Software Engineer\n"
        "Professional Summary: Software engineer with 5 years of experience building Python, FastAPI, React, and cloud systems.\n"
        "Experience:\nLead Developer at Acme Tech (2021 - Present)\n"
        "- Architected scalable REST APIs and microservices using Python, PostgreSQL, and Docker.\n"
        "- Reduced API latency by 35% and mentored 4 junior engineers.\n"
        "Skills: Python, JavaScript, TypeScript, SQL, Docker, AWS, Git\n"
        "Education: B.S. in Computer Science, State University (2019)"
    ),
    "fresher_resume": (
        "Ananya Patel | ananya@gmail.com | +91-9812345678\n"
        "Education: B.Tech in Computer Science and Engineering, 2025\n"
        "Projects:\n- Developed a full-stack web application using React, Node.js, and MongoDB.\n"
        "- Built a machine learning model in Python and scikit-learn.\n"
        "Internship: Software Engineering Intern at TechCorp (May 2024 - Aug 2024)\n"
        "Technical Skills: C++, Python, Java, SQL, HTML, CSS, Git\n"
        "Certifications: AWS Cloud Practitioner"
    ),
    "business_resume": (
        "Michael Brown | michael.brown@email.com | New York, NY\n"
        "Marketing & Operations Manager\n"
        "Summary: Results-driven manager with 6+ years leading cross-functional teams, SEO campaigns, and client growth.\n"
        "Work Experience:\nMarketing Manager at Global Brands (2020 - Present)\n"
        "- Grew customer acquisition by 45% and managed a $300k annual marketing budget.\n"
        "- Coordinated product launches across sales and design teams.\n"
        "Education: MBA in Marketing, Business School (2018)\n"
        "Skills: Project Management, Strategy, Analytics, HubSpot, Excel, Leadership"
    ),
    "healthcare_resume": (
        "Sarah Miller, RN | sarah.miller@mail.com | (555) 890-1234 | Chicago, IL\n"
        "Registered Nurse / Healthcare Specialist\n"
        "Summary: Compassionate clinician with 4+ years of patient care, ICU monitoring, and clinical coordination.\n"
        "Experience:\nStaff Nurse at City General Hospital (2021 - Present)\n"
        "- Administered medications, monitored vital signs, and collaborated with interdisciplinary care teams.\n"
        "Education: B.S. in Nursing (BSN), State University (2020)\n"
        "Certifications & Licenses: RN License, BLS, ACLS"
    ),
    "education_resume": (
        "David Clark | david.clark@school.edu | (415) 555-9911\n"
        "Mathematics Teacher & Academic Instructor\n"
        "Summary: Dedicated educator with 7 years of classroom instruction, curriculum design, and student mentoring.\n"
        "Work Experience:\nHigh School Teacher at Lincoln High School (2019 - Present)\n"
        "- Taught AP Calculus and Algebra to 120+ students and improved exam pass rates by 18%.\n"
        "Education: M.Ed. in Education, State University (2018)\n"
        "Skills: Curriculum Development, Classroom Management, Assessment, Tutoring"
    ),
    "general_cv": (
        "Curriculum Vitae\nContact Information: Email, Phone, Address, LinkedIn.\n"
        "Career Objective: Seeking a challenging role utilizing my skills and experience.\n"
        "Employment History: Job Title, Company Name, Start Date - End Date, Key Responsibilities and Achievements.\n"
        "Academic Qualifications: Bachelor's / Master's Degree, University, Graduation Year.\n"
        "Core Skills, Languages, Certifications, Awards."
    ),
}

# Negative exemplars representing non-resume documents commonly uploaded by mistake
NON_RESUME_EXEMPLARS: Dict[str, str] = {
    "invoice": (
        "INVOICE #10492\nInvoice Date: 2026-11-15 | Due Date: 2026-12-15\n"
        "Bill To: Client Corp, 450 Market St.\n"
        "Item: Monthly Subscription Fee | Qty: 1 | Unit Price: $499.00 | Total: $499.00\n"
        "Subtotal: $499.00 | Tax: $44.91 | Total Amount Due: $543.91\n"
        "Remit payment via wire transfer to Routing #123456."
    ),
    "research_paper": (
        "Abstract: This study examines the longitudinal impact of macroeconomic policy on inflation dynamics.\n"
        "1. Introduction: Central banks face complex trade-offs when calibrating interest rates.\n"
        "2. Literature Review: Prior empirical studies (Doe, 2019) demonstrate lagged transmission effects.\n"
        "3. Methodology & Data: We apply panel regression across 24 OECD economies.\n"
        "4. Conclusion & References."
    ),
    "legal_contract": (
        "MASTER SERVICES AGREEMENT\n"
        "This Agreement is made effective as of January 1, 2026, by and between Provider LLC and Customer Inc.\n"
        "1. Scope of Services. 2. Confidentiality and Non-Disclosure. 3. Limitation of Liability and Indemnification.\n"
        "4. Term and Termination. 5. Governing Law. IN WITNESS WHEREOF, the parties have executed this Agreement."
    ),
    "source_code": (
        "import os\nimport sys\nfrom typing import List, Dict\n\n"
        "def process_items(items: List[str]) -> Dict[str, int]:\n"
        "    counts = {}\n"
        "    for item in items:\n"
        "        counts[item] = counts.get(item, 0) + 1\n"
        "    return counts\n"
    ),
    "job_posting": (
        "Senior Software Engineer - Job Posting\n"
        "We are hiring! We are seeking a motivated candidate to join our engineering team.\n"
        "Responsibilities: Design and scale microservices, collaborate with product managers, write clean code.\n"
        "Minimum Qualifications: 5+ years of experience with Python, Kubernetes, AWS, SQL, or React.\n"
        "Benefits: Competitive salary, 401(k) match, health insurance. Equal Opportunity Employer. Apply Now!"
    ),
    "cover_letter": (
        "Dear Hiring Manager,\n"
        "I am writing to express my enthusiastic interest in the open position at your company. "
        "With my background and passion for your mission, I am confident I would be a great fit for your team. "
        "Thank you for considering my application. I look forward to hearing from you.\nSincerely, Applicant"
    ),
    "meeting_notes": (
        "Weekly Team Sync - Meeting Notes\nAttendees: Alice, Bob, Charlie\n"
        "Agenda:\n1. Review Q4 sprint velocity and backlog grooming.\n"
        "2. Discuss upcoming office move and holiday schedule.\n"
        "Action Items: Bob to update the internal wiki; Alice to send calendar invites."
    ),
    "recipe_story": (
        "Classic Homemade Pasta Sauce\nPrep Time: 10 minutes | Cook Time: 30 minutes\n"
        "Ingredients: 2 tbsp olive oil, 4 cloves garlic, 1 can crushed tomatoes, fresh basil, salt, pepper.\n"
        "Directions: Heat olive oil in a skillet over medium heat. Saute garlic until fragrant, add tomatoes and simmer."
    ),
}

_proto_lock = threading.Lock()
_cached_prototypes: Optional[Tuple[str, Dict[str, List[float]], Dict[str, List[float]]]] = None


def _get_prototype_embeddings() -> Tuple[str, Dict[str, List[float]], Dict[str, List[float]]]:
    """Compute and cache exemplar embeddings for the active embedding model."""
    global _cached_prototypes
    model_name = get_active_embedding_model_name()
    if _cached_prototypes is not None and _cached_prototypes[0] == model_name:
        return _cached_prototypes

    with _proto_lock:
        model_name = get_active_embedding_model_name()
        if _cached_prototypes is not None and _cached_prototypes[0] == model_name:
            return _cached_prototypes

        res_keys = list(RESUME_EXEMPLARS.keys())
        non_keys = list(NON_RESUME_EXEMPLARS.keys())
        all_vecs = generate_minilm_embeddings(
            [RESUME_EXEMPLARS[k] for k in res_keys] + [NON_RESUME_EXEMPLARS[k] for k in non_keys]
        )
        res_map = {k: all_vecs[i] for i, k in enumerate(res_keys)}
        offset = len(res_keys)
        non_map = {k: all_vecs[offset + i] for i, k in enumerate(non_keys)}
        _cached_prototypes = (model_name, res_map, non_map)
        return _cached_prototypes


def verify_resume_text(raw_text: str, filename: Optional[str] = None) -> ResumeValidationResult:
    """Synchronously embed document text with all-MiniLM-L6-v2 and classify resume vs non-resume."""
    cleaned = (raw_text or "").strip()
    words = cleaned.split()
    model_name = get_active_embedding_model_name()

    if len(cleaned) < 20 or len(words) < 5:
        return ResumeValidationResult(
            is_resume=False,
            confidence=0.0,
            resume_similarity=0.0,
            non_resume_similarity=0.0,
            margin=0.0,
            matched_resume_category="none",
            closest_non_resume_category="insufficient_text",
            model_name=model_name,
            reason="Uploaded file does not contain enough readable text to be a valid resume.",
        )

    doc_vec = generate_minilm_embedding(cleaned)
    model_name, res_map, non_map = _get_prototype_embeddings()

    res_scores = {k: raw_cosine_similarity(doc_vec, v) for k, v in res_map.items()}
    non_scores = {k: raw_cosine_similarity(doc_vec, v) for k, v in non_map.items()}

    best_res_cat = max(res_scores, key=res_scores.get)
    best_non_cat = max(non_scores, key=non_scores.get)
    best_res_sim = res_scores[best_res_cat]
    best_non_sim = non_scores[best_non_cat]
    margin = best_res_sim - best_non_sim

    is_resume = (
        best_res_sim >= settings.resume_similarity_threshold
        and margin >= settings.resume_margin_threshold
    )

    # Calibrated confidence score in [0.0, 1.0] combining margin and resume similarity
    raw_conf = 0.5 + margin * 1.5 if is_resume else 0.5 + margin * 1.2
    if best_res_sim < settings.resume_similarity_threshold:
        raw_conf = min(raw_conf, best_res_sim)
    confidence = round(max(0.0, min(1.0, raw_conf)), 3)

    file_label = f"'{filename}'" if filename else "Uploaded document"
    if is_resume:
        reason = (
            f"{file_label} verified as a resume using {model_name} "
            f"(resume_sim={best_res_sim:.3f}, non_resume_sim={best_non_sim:.3f}, margin={margin:+.3f})."
        )
    else:
        reason = (
            f"{file_label} does not appear to be a resume "
            f"(closest match: '{best_non_cat}' at {best_non_sim:.2f} vs resume {best_res_sim:.2f}, "
            f"checked with {model_name}). Please upload a valid resume or CV."
        )

    return ResumeValidationResult(
        is_resume=is_resume,
        confidence=confidence,
        resume_similarity=round(best_res_sim, 4),
        non_resume_similarity=round(best_non_sim, 4),
        margin=round(margin, 4),
        matched_resume_category=best_res_cat,
        closest_non_resume_category=best_non_cat,
        model_name=model_name,
        reason=reason,
    )


async def validate_resume_document(raw_text: str, filename: Optional[str] = None) -> ResumeValidationResult:
    """Async wrapper to verify whether an uploaded document is a resume using all-MiniLM-L6-v2."""
    return await asyncio.to_thread(verify_resume_text, raw_text, filename)

