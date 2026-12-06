import asyncio
import os
import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.agents.orchestrator import orchestrator
from backend.agents.resume_agent import resume_agent
from backend.agents.job_match_agent import job_match_agent
from backend.tools.job_api import job_source_manager
from backend.tools.embeddings import (
    cosine_similarity,
    get_active_embedding_model_name,
    get_embedding,
    is_minilm_active,
)
from backend.tools.pdf_parser import extract_text_from_pdf
from backend.tools.resume_validator import validate_resume_document, verify_resume_text

client = TestClient(app)

SAMPLE_PDF_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "data", "sample_resumes", "alex_morgan_resume.pdf",
)
SAMPLE_TXT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "data", "sample_resumes", "alex_morgan_resume.txt",
)


def test_minilm_model_active_and_semantic_similarity():
    """Verify sentence-transformers/all-MiniLM-L6-v2 is active and produces 384-dim semantic vectors."""
    assert is_minilm_active() is True
    assert get_active_embedding_model_name() == "sentence-transformers/all-MiniLM-L6-v2"

    v_resume = asyncio.run(
        get_embedding("Senior Python FastAPI developer with Kubernetes and PostgreSQL experience")
    )
    v_job = asyncio.run(
        get_embedding("Backend Engineer building FastAPI microservices in Python on Kubernetes")
    )
    v_invoice = asyncio.run(
        get_embedding("Invoice #4920 subtotal $450.00 sales tax $36.00 total amount due")
    )

    assert len(v_resume) == 384
    assert abs(np.linalg.norm(v_resume) - 1.0) < 1e-4
    assert cosine_similarity(v_resume, v_job) > cosine_similarity(v_resume, v_invoice)


def test_resume_validator_accepts_diverse_resumes():
    """Verify all-MiniLM-L6-v2 accepts tech, non-tech, fresher, and PDF resumes."""
    with open(SAMPLE_TXT_PATH, "r", encoding="utf-8") as f:
        txt_res = verify_resume_text(f.read(), filename="alex_morgan_resume.txt")
    assert txt_res.is_resume is True
    assert txt_res.model_name == "sentence-transformers/all-MiniLM-L6-v2"

    with open(SAMPLE_PDF_PATH, "rb") as f:
        pdf_text = extract_text_from_pdf(f.read())
    pdf_res = verify_resume_text(pdf_text, filename="alex_morgan_resume.pdf")
    assert pdf_res.is_resume is True

    marketing_cv = (
        "Sarah Jenkins | sarah.jenkins@email.com | Chicago, IL\n"
        "Marketing Manager with 6 years of experience in digital campaigns and SEO.\n"
        "Experience:\nGrowth Marketing Lead at BrightRetail (2021 - Present)\n"
        "- Grew organic search traffic by 85% year-over-year.\n"
        "Education: B.A. in Marketing, Northwestern University, 2018\n"
        "Skills: SEO, Google Analytics, Content Strategy, HubSpot"
    )
    assert verify_resume_text(marketing_cv).is_resume is True

    teacher_cv = (
        "David Clark | david@school.edu | (415) 555-9911\n"
        "High School Mathematics Teacher with 7 years of classroom instruction.\n"
        "Experience:\nMath Teacher at Lincoln High School (2019 - Present)\n"
        "- Taught AP Calculus and Algebra to 120+ students.\n"
        "Education: M.Ed. in Education, State University (2018)\n"
        "Skills: Curriculum Development, Classroom Management, Assessment"
    )
    assert verify_resume_text(teacher_cv).is_resume is True


@pytest.mark.parametrize(
    "label,doc_text",
    [
        (
            "invoice",
            "INVOICE #INV-2026-0419\nBill To: Acme Corp.\nQty 2 Unit Price $500\n"
            "Subtotal: $1,000.00\nTax: $80.00\nTotal Amount Due: $1,080.00\nRemit payment Net 30.",
        ),
        (
            "python_code",
            "import os\nfrom fastapi import FastAPI\napp = FastAPI()\n"
            "@app.get('/health')\ndef health():\n    return {'status': 'ok'}\n",
        ),
        (
            "recipe",
            "Chocolate Chip Cookies Recipe\nPrep time: 15 mins\n"
            "Ingredients: 2 cups flour, 1 cup butter, 1 cup sugar, 2 eggs, vanilla extract.\n"
            "Instructions: Preheat oven to 350F and bake for 12 minutes until golden brown.",
        ),
        (
            "job_posting",
            "Senior Backend Engineer - Job Posting\nWe are hiring! We are seeking a motivated candidate "
            "to join our team. Responsibilities: Design microservices. Minimum Qualifications: 5+ years Python, "
            "Kubernetes, AWS. Benefits: 401k match, health insurance. Equal Opportunity Employer. Apply Now!",
        ),
        (
            "meeting_notes",
            "Weekly Sync Meeting Notes\nAttendees: Alice, Bob\nAgenda: Q4 budget allocation, "
            "office relocation timeline, and updating internal wiki pages for onboarding.",
        ),
        (
            "too_short",
            "hello world",
        ),
    ],
)
def test_resume_validator_rejects_non_resumes(label, doc_text):
    """Verify all-MiniLM-L6-v2 rejects non-resume documents."""
    res = asyncio.run(validate_resume_document(doc_text, filename=f"{label}.txt"))
    assert res.is_resume is False, f"Expected {label} to be rejected, got {res}"


def test_resume_upload_blocks_non_resume_before_analysis(monkeypatch):
    """Uploading a non-resume to /api/resume/upload must stop before resume_agent.analyze_resume."""
    called = {"analyze": False}

    async def fail_if_called(*args, **kwargs):
        called["analyze"] = True
        raise AssertionError("resume_agent.analyze_resume should not be called for non-resume files")

    monkeypatch.setattr(resume_agent, "analyze_resume", fail_if_called)

    invoice_bytes = (
        b"INVOICE #2026-991\nBill To: Globex Inc.\n"
        b"Item: Consulting Services | Qty: 10 | Price: $200.00\n"
        b"Subtotal: $2,000.00 | Tax: $160.00 | Total Amount Due: $2,160.00\n"
        b"Please wire payment within 30 days."
    )
    res = client.post(
        "/api/resume/upload",
        data={"session_id": "test-non-resume-upload"},
        files={"file": ("invoice.txt", invoice_bytes, "text/plain")},
    )
    assert res.status_code == 422
    assert called["analyze"] is False
    assert "does not appear to be a resume" in res.json()["detail"]


def test_copilot_upload_blocks_non_resume_before_analysis_and_job_fetch(monkeypatch):
    """Uploading a non-resume to /api/pipeline/copilot/upload must stop before analysis or job fetch."""
    called = {"analyze": False, "search_jobs": False, "match_jobs": False}

    async def fail_analyze(*args, **kwargs):
        called["analyze"] = True
        raise AssertionError("resume_agent.analyze_resume must not run for non-resume files")

    async def fail_search(*args, **kwargs):
        called["search_jobs"] = True
        raise AssertionError("job_source_manager.search_jobs must not run for non-resume files")

    async def fail_match(*args, **kwargs):
        called["match_jobs"] = True
        raise AssertionError("job_match_agent.match_jobs_for_candidate must not run for non-resume files")

    monkeypatch.setattr(resume_agent, "analyze_resume", fail_analyze)
    monkeypatch.setattr(job_source_manager, "search_jobs", fail_search)
    monkeypatch.setattr(job_match_agent, "match_jobs_for_candidate", fail_match)

    recipe_bytes = (
        b"Classic Pasta Sauce Recipe\nPrep time: 10 mins | Cook time: 30 mins\n"
        b"Ingredients: 2 tbsp olive oil, 4 cloves garlic, crushed tomatoes, basil, salt.\n"
        b"Instructions: Heat oil, saute garlic, add tomatoes and simmer for 25 minutes."
    )
    res = client.post(
        "/api/pipeline/copilot/upload",
        data={"session_id": "test-non-resume-copilot"},
        files={"file": ("recipe.txt", recipe_bytes, "text/plain")},
    )
    assert res.status_code == 422
    assert called == {"analyze": False, "search_jobs": False, "match_jobs": False}


def test_pipeline_run_blocks_non_resume_text(monkeypatch):
    """Submitting non-resume raw_resume_text to /api/pipeline/run must stop before job matching."""
    called = {"match_jobs": False}

    async def fail_match(*args, **kwargs):
        called["match_jobs"] = True
        raise AssertionError("job_match_agent must not run when raw_resume_text is not a resume")

    monkeypatch.setattr(job_match_agent, "match_jobs_for_candidate", fail_match)

    res = client.post(
        "/api/pipeline/run",
        json={
            "session_id": "test-non-resume-pipeline",
            "raw_resume_text": (
                "INVOICE #8821\nBill To: Client Corp\nSubtotal: $500.00\n"
                "Tax: $40.00\nTotal Amount Due: $540.00\nPayment Terms: Net 30."
            ),
        },
    )
    assert res.status_code == 422
    assert called["match_jobs"] is False


def test_resume_upload_accepts_valid_pdf_and_returns_validation():
    """Uploading a valid resume PDF passes all-MiniLM-L6-v2 check and completes analysis."""
    with open(SAMPLE_PDF_PATH, "rb") as f:
        pdf_bytes = f.read()

    res = client.post(
        "/api/resume/upload",
        data={"session_id": "test-valid-pdf-upload"},
        files={"file": ("alex_morgan_resume.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["profile"]["full_name"] == "Alex Morgan"
    assert data["validation"]["is_resume"] is True
    assert data["validation"]["model_name"] == "sentence-transformers/all-MiniLM-L6-v2"


def test_different_roles_produce_distinct_missing_skills_and_scores():
    """Same resume scored against DevOps, Frontend, and Relationship Manager must not leak default Python/FastAPI skills."""
    banking_resume = (
        b"Aman Kumar\nRelationship Manager | aman.kumar@example.com | +91-9876543210\n"
        b"Summary: Relationship manager with 4 years of banking, client advisory, and portfolio growth.\n"
        b"Skills: Customer Relationship, Stakeholder Management, CRM, Microsoft Excel, Financial Analysis, Communication\n"
        b"Experience:\n"
        b"ICICI Bank - Relationship Manager (2022 - Present)\n"
        b"- Managed high-value customer relationships and retail banking portfolios.\n"
        b"- Conducted client needs analysis and cross-functional stakeholder coordination.\n"
        b"Education:\nMBA in Finance (2021)\n"
    )

    res_devops = client.post(
        "/api/resume/upload",
        data={
            "session_id": "test-roles-diff",
            "target_job_title": "DevOps & Cloud Engineer",
            "target_job_description": "Manage AWS infrastructure, Docker, Kubernetes, and Terraform CI/CD pipelines.",
            "target_requirements": '["Docker", "Kubernetes", "AWS", "Terraform"]',
        },
        files={"file": ("aman_resume.txt", banking_resume, "text/plain")},
    )
    assert res_devops.status_code == 200
    devops_data = res_devops.json()
    assert "Fastapi" not in devops_data["missing_skills"]
    assert "Next.Js" not in devops_data["missing_skills"]
    assert any(s in devops_data["missing_skills"] for s in ["Docker", "Kubernetes", "Aws", "Terraform"])
    for sug in devops_data["bullet_suggestions"]:
        assert "25k+ peak concurrent requests" not in sug["improved_bullet"]
        assert "median latency" not in sug["improved_bullet"]

    res_rm = client.post(
        "/api/resume/analyze",
        json={
            "session_id": "test-roles-diff",
            "target_job_title": "Relationship Manager",
            "target_job_description": "Lead client relationship management, CRM, stakeholder management, and financial analysis.",
            "target_requirements": ["Customer Relationship", "Stakeholder Management", "CRM", "Financial Analysis"],
        },
    )
    assert res_rm.status_code == 200
    rm_data = res_rm.json()
    assert rm_data["score_breakdown"]["overall_score"] > devops_data["score_breakdown"]["overall_score"]
    assert rm_data["score_breakdown"]["skills_match"] > devops_data["score_breakdown"]["skills_match"]
    assert rm_data["missing_skills"] == []


def test_custom_jd_auto_infers_skills_without_explicit_list():
    """Custom JD with no skills supplied must auto-infer role requirements and isolate skills from experience bullets."""
    icici_resume = (
        "AMAN KUMAR\naman.kumar@example.com | +91-9876543210\n"
        "KEY SKILLS\n"
        "• Customer & Relationship Skills: Understanding Customer Needs, Relationship Building, Stakeholder Management\n"
        "• Communication: Presentation, Written & Verbal Communication\n"
        "EXPERIENCE\n"
        "ICICI Bank - Relationship Manager (2022 - Present)\n"
        "- Managed retail banking portfolios and advised high-net-worth clients on wealth products.\n"
        "- Conducted client reviews and coordinated cross-functional service resolution.\n"
        "EDUCATION\nMBA in Finance (2021)\n"
    )

    # 1. Custom JD with ONLY a role title ("Relationship Manager"), no skills provided
    res_rm_auto = client.post(
        "/api/resume/analyze",
        json={
            "session_id": "test-custom-jd-auto",
            "target_job_title": "Relationship Manager",
            "target_job_description": "Relationship Manager",
            "target_requirements": [],
            "raw_resume_text": icici_resume,
        },
    )
    assert res_rm_auto.status_code == 200
    rm_auto = res_rm_auto.json()
    assert rm_auto["score_breakdown"]["skills_match"] >= 50
    # Skills section bullets must NOT leak into bullet_suggestions
    for sug in rm_auto["bullet_suggestions"]:
        assert "Customer & Relationship Skills" not in sug["original_bullet"]
        assert "Relationship Manager" in sug["reason"]

    # 2. Custom JD with Data Engineer description and NO explicit skills list
    res_de_auto = client.post(
        "/api/resume/analyze",
        json={
            "session_id": "test-custom-jd-auto",
            "target_job_title": "Data Engineer",
            "target_job_description": "Build scalable ETL pipelines using Apache Spark, Airflow, Snowflake, and SQL on AWS.",
            "target_requirements": [],
            "raw_resume_text": icici_resume,
        },
    )
    assert res_de_auto.status_code == 200
    de_auto = res_de_auto.json()
    assert rm_auto["score_breakdown"]["overall_score"] > de_auto["score_breakdown"]["overall_score"]
    assert any(s in de_auto["missing_skills"] for s in ["Apache Spark", "Apache Airflow", "Snowflake", "SQL", "ETL Pipelines"])


def test_alex_morgan_pdf_education_and_multiline_experience():
    """Verify single-line University — Degree (2016 - 2020) and multi-line job header parse cleanly."""
    with open(SAMPLE_PDF_PATH, "rb") as f:
        pdf_text = extract_text_from_pdf(f.read())

    profile = resume_agent.extract_candidate_profile(pdf_text)
    assert len(profile.education) >= 1
    assert profile.education[0].institution == "University of California, Berkeley"
    assert profile.education[0].graduation_year == "2020"
    assert profile.location == "San Francisco, CA"

    with open(SAMPLE_TXT_PATH, "r", encoding="utf-8") as f:
        txt_profile = resume_agent.extract_candidate_profile(f.read())
    assert txt_profile.experience[0].company == "TechNova Solutions"
    assert txt_profile.experience[0].title == "Lead Software Engineer"


def test_indian_contact_multiline_header_verbs_and_impact_weighting():
    """Verify +91 spaced phone, Indian city, multi-line header, non-tech verbs, and quantified impact weighting."""
    quantified_resume = (
        "Aman Kumar\n"
        "+91 98765 43210 | aman.kumar@example.com | Mumbai, India\n"
        "Relationship Manager\n"
        "EXPERIENCE\n"
        "ICICI Bank\n"
        "Relationship Manager | Apr 2022 - Present\n"
        "- Managed ₹12 Cr retail portfolio across 180+ high-net-worth clients.\n"
        "- Advised customers on wealth products, increasing cross-sell revenue by 32%.\n"
        "- Negotiated and closed 45+ corporate banking accounts exceeding annual quota by 20%.\n"
        "SKILLS\n"
        "Client Relationship Management, Portfolio Management, CRM, Financial Analysis, Negotiation\n"
        "EDUCATION\n"
        "NMIMS Mumbai — MBA in Finance (2020 - 2022)\n"
    )
    unquantified_resume = (
        "Aman Kumar\n"
        "+91 98765 43210 | aman.kumar@example.com | Mumbai, India\n"
        "Relationship Manager\n"
        "EXPERIENCE\n"
        "ICICI Bank\n"
        "Relationship Manager | Apr 2022 - Present\n"
        "- Worked on retail banking portfolio and helped clients with queries.\n"
        "- Assisted with wealth products and supported cross-sell activities.\n"
        "- Handled corporate banking accounts and participated in team meetings.\n"
        "SKILLS\n"
        "Client Relationship Management, Portfolio Management, CRM, Financial Analysis, Negotiation\n"
        "EDUCATION\n"
        "NMIMS Mumbai — MBA in Finance (2020 - 2022)\n"
    )

    target = {"title": "Relationship Manager", "description": "Relationship Manager", "requirements": []}
    res_strong = asyncio.run(resume_agent.analyze_resume(quantified_resume, "test-in-strong", target_job=target))
    res_weak = asyncio.run(resume_agent.analyze_resume(unquantified_resume, "test-in-weak", target_job=target))

    assert res_strong.profile.phone == "+91 98765 43210"
    assert res_strong.profile.location == "Mumbai, India"
    assert res_strong.profile.experience[0].company == "ICICI Bank"
    assert res_strong.profile.experience[0].title == "Relationship Manager"
    assert res_strong.profile.education[0].graduation_year == "2022"
    assert res_strong.score_breakdown.action_verbs_metric > res_weak.score_breakdown.action_verbs_metric
    assert res_strong.score_breakdown.overall_score > res_weak.score_breakdown.overall_score


def test_multicolumn_pdf_layout_inspection_penalizes_parsability():
    """Verify PyMuPDF layout inspection detects 2-column PDFs and penalizes ats_readability."""
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    # Left column blocks
    page.insert_textbox(pymupdf.Rect(30, 80, 250, 220), "SKILLS\nPython, FastAPI, Docker, SQL, Kubernetes, AWS, Terraform, Git")
    page.insert_textbox(pymupdf.Rect(30, 240, 250, 380), "EDUCATION\nB.Tech Computer Science\nState University (2018 - 2022)")
    # Right column blocks overlapping vertically
    page.insert_textbox(pymupdf.Rect(310, 80, 560, 220), "SUMMARY\nExperienced software engineer building scalable distributed APIs and cloud platforms.")
    page.insert_textbox(pymupdf.Rect(310, 240, 560, 420), "EXPERIENCE\nAcme Tech - Engineer (2022 - Present)\n- Built FastAPI services.\n- Scaled Kubernetes clusters.\n- Reduced latency by 30%.")
    pdf_bytes = doc.tobytes()
    doc.close()

    res = client.post(
        "/api/resume/upload",
        data={"session_id": "test-two-col-pdf"},
        files={"file": ("two_col_resume.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    data = res.json()
    assert any("Multi-column layout detected" in msg for msg in data["ats_feedback"])
    assert data["score_breakdown"]["ats_readability"] < 90


def test_wrapped_summary_does_not_leak_into_bullet_suggestions():
    """Wrapped summary paragraph lines must never appear as broken bullet fragments in suggestions."""
    wrapped_resume = (
        "Aman Kumar\n"
        "aman@example.com | +91 98765 43210 | Mumbai, India\n"
        "CAREER SUMMARY\n"
        "understanding needs and recommending the right solution. Skilled at building rapport, explaining complex ideas in\n"
        "simple terms, and following through on commitments. Built and shipped a full-stack product that helps users act on\n"
        "clear, data-backed recommendations. Comfortable with Excel and data analysis, and motivated to build a career in\n"
        "client advisory.\n"
        "PROJECTS\n"
        "- Built and shipped a full-stack product that helps users act on clear, data-backed recommendations.\n"
        "- Worked on automated Excel reporting dashboards for weekly sales tracking.\n"
        "KEY SKILLS\n"
        "Excel, Data Analysis, Communication, Stakeholder Management, Python\n"
        "EDUCATION\n"
        "B.Tech in Computer Science (2021 - 2025)\n"
    )
    res = asyncio.run(
        resume_agent.analyze_resume(
            wrapped_resume,
            "test-wrapped-summary",
            target_job={"title": "Data Analyst / Data Scientist", "description": "Python SQL Excel Data Analysis", "requirements": ["Python", "SQL", "Microsoft Excel", "Data Analysis"]},
        )
    )
    for sug in res.bullet_suggestions:
        assert "simple terms" not in sug.original_bullet.lower()
        assert "explaining complex ideas in" not in sug.original_bullet.lower()
        assert not sug.improved_bullet.lower().startswith("delivered built")
        assert not sug.improved_bullet.lower().startswith("delivered simple")


def test_aman_undergrad_resume_strict_matching_and_no_false_seniority():
    """Verify undergrad resume gets accurate headline, 2027 grad year, fresher years, full bullets, and no false tech matches."""
    aman_resume = (
        "AMAN KUMAR\n"
        "Greater Noida, Uttar Pradesh, India | +91 8953319130 | patelamancps157@gmail.com\n"
        "GitHub | LinkedIn\n"
        "PROFESSIONAL SUMMARY\n"
        "B.Tech Computer Science undergraduate (CGPA 8.17; 91% in Class X) with a customer-first approach.\n"
        "EDUCATION\n"
        "Bennett University, Greater Noida Aug 2023 – Expected Aug 2027\n"
        "Bachelor of Technology (B.Tech), Computer Science — CGPA: 8.17\n"
        "Archies Higher Secondary School, Kanpur 84%\n"
        "Senior Secondary (Class XII)\n"
        "SKILLS\n"
        "• Data & Problem Solving: Excel, SQL, Data Analysis, Structured Problem Solving, Process Mapping\n"
        "• Technology: React, Node.js, Express, MongoDB, REST APIs, JWT Authentication, Git/GitHub, Jira\n"
        "PROJECT\n"
        "closr | AI-Powered Resume Analyzer & Upskilling Platform React, Node.js/Express, MongoDB, Gemini API\n"
        "• Identified a real customer pain point and built an end-to-end product.\n"
        "• Designed a consistent scoring formula using AI only\n"
        "to extract and classify skills.\n"
        "• Turned each user's skill gaps into a personalised learning roadmap.\n"
    )
    profile = resume_agent.extract_candidate_profile(aman_resume)
    assert profile.location == "Greater Noida, Uttar Pradesh, India"
    assert profile.headline != "GitHub | LinkedIn"
    assert profile.education[0].institution == "Bennett University, Greater Noida"
    assert profile.education[0].graduation_year == "2027"
    assert all((s.years_experience or 0) <= 1.0 for s in profile.skills if s.years_experience is not None)
    assert any("to extract and classify skills." in b for b in profile.experience[0].bullets)

    # Frontend Engineer must NOT falsely match Next.js / TypeScript / Tailwind CSS
    fe = asyncio.run(
        resume_agent.analyze_resume(
            aman_resume,
            "test-aman-fe",
            target_job={
                "title": "Frontend / UI Engineer",
                "description": "Build web interfaces using React, Next.js, TypeScript, Tailwind CSS.",
                "requirements": ["React", "Next.js", "TypeScript", "JavaScript", "Tailwind CSS", "REST APIs", "Git", "Performance Optimization"],
            },
        )
    )
    assert "Next.js" in fe.missing_skills
    assert "TypeScript" in fe.missing_skills
    assert "Tailwind CSS" in fe.missing_skills
    for sug in fe.bullet_suggestions:
        assert not sug.improved_bullet.lower().startswith("delivered identified")
        assert not sug.improved_bullet.lower().startswith("delivered turned")

    # JobMatchAgent must NOT match PostgreSQL from SQL and must differentiate scores
    matches = asyncio.run(
        job_match_agent.match_jobs_for_candidate(profile, "test-aman-jm", jobs=asyncio.run(job_source_manager.search_jobs()))
    )
    assert matches[0].match_percentage > matches[-1].match_percentage
    for m in matches:
        assert "PostgreSQL" not in m.reasoning.matched_skills


def test_multiline_pdf_education_and_project_header_and_no_js_from_node():
    """Verify real multi-line PDF education (3 entries), 2-line project header, hyphenation join, and Node.js != JavaScript."""
    multiline_pdf_text = (
        "AMAN KUMAR\n"
        "Greater Noida, Uttar Pradesh, India | +91 8953319130 | patelamancps157@gmail.com\n"
        "GitHub | LinkedIn\n"
        "EDUCATION\n"
        "Bennett University, Greater Noida\n"
        "Aug 2023 – Expected Aug 2027\n"
        "Bachelor of Technology (B.Tech), Computer Science — CGPA: 8.17\n"
        "Archies Higher Secondary School, Kanpur\n"
        "84%\n"
        "Senior Secondary (Class XII)\n"
        "Children Public School, Fatehpur\n"
        "91%\n"
        "Secondary (Class X)\n"
        "SKILLS\n"
        "• Technology: React, Node.js, Express, MongoDB, REST APIs, AI Tools (LLM Prompting)\n"
        "PROJECT\n"
        "closr | AI-Powered Resume Analyzer & Upskilling Platform\n"
        "React, Node.js/Express, MongoDB, Gemini API\n"
        "• Identified a real customer pain point and built an end-\n"
        "to-end product.\n"
    )
    profile = resume_agent.extract_candidate_profile(multiline_pdf_text)
    assert len(profile.education) == 3
    assert profile.education[0].institution == "Bennett University, Greater Noida"
    assert profile.education[0].graduation_year == "2027"
    assert profile.education[1].institution == "Archies Higher Secondary School, Kanpur"
    assert profile.education[2].institution == "Children Public School, Fatehpur"
    assert profile.experience[0].title == "closr — AI-Powered Resume Analyzer & Upskilling Platform"
    assert profile.experience[0].company == "Project"
    assert profile.experience[0].location == "React, Node.js/Express, MongoDB, Gemini API"
    assert any("end-to-end" in b for b in profile.experience[0].bullets)
    assert any(s.name == "AI Tools (LLM Prompting)" for s in profile.skills)

    # Frontend Engineer benchmark must NOT infer "JavaScript" solely from "Node.js"
    fe = asyncio.run(
        resume_agent.analyze_resume(
            multiline_pdf_text,
            "test-no-js-from-node",
            target_job={
                "title": "Frontend / UI Engineer",
                "description": "React Next.js TypeScript JavaScript",
                "requirements": ["React", "Next.js", "TypeScript", "JavaScript"],
            },
        )
    )
    assert "JavaScript" in fe.missing_skills


def test_docx_stdlib_extraction_and_dedup_explicit_reqs_and_rm_acronym():
    """Verify DOCX ZIP extraction works even without lxml DLLs, and dedup/acronym inference behave cleanly."""
    import io
    import zipfile
    import xml.sax.saxutils as saxutils
    from backend.tools.pdf_parser import extract_text_from_docx, inspect_document_layout

    lines = [
        "AMAN KUMAR",
        "Greater Noida, Uttar Pradesh, India | +91 8953319130 | patelamancps157@gmail.com",
        "SKILLS",
        "React, Node.js, SQL, Microsoft Excel, Relationship Building",
        "PROJECT",
        "closr | AI-Powered Resume Analyzer & Upskilling Platform",
        "React, Node.js/Express, MongoDB",
        "• Identified customer pain points and shipped a scoring engine.",
        "EDUCATION",
        "Bennett University, Greater Noida",
        "Aug 2023 – Expected Aug 2027",
        "Bachelor of Technology (B.Tech), Computer Science — CGPA: 8.17",
    ]
    paras = "".join(f"<w:p><w:r><w:t>{saxutils.escape(l)}</w:t></w:r></w:p>" for l in lines)
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{paras}</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml)
    docx_bytes = buf.getvalue()

    extracted = extract_text_from_docx(docx_bytes)
    assert "AMAN KUMAR" in extracted
    assert "Bennett University" in extracted
    layout = inspect_document_layout(docx_bytes, "aman.docx", extracted)
    assert layout["file_type"] == "docx"

    up = client.post(
        "/api/resume/upload",
        data={
            "session_id": "test-docx-session",
            "target_job_title": "RM",
            "target_job_description": "RM",
        },
        files={"file": ("aman.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert up.status_code == 200
    up_data = up.json()
    assert up_data["profile"]["full_name"] == "AMAN KUMAR"
    assert not any("technologies, frameworks, and architecture patterns" in fb.lower() for fb in up_data["ats_feedback"])

    an = client.post(
        "/api/resume/analyze",
        json={
            "session_id": "test-docx-session",
            "target_job_title": "Custom Role",
            "target_job_description": "Build web apps",
            "target_requirements": ["react", "React", "REACT", "Node.js"],
        },
    )
    assert an.status_code == 200
    an_data = an.json()
    assert an_data["validation"] is not None
    assert "2/2" in an_data["key_strengths"][0]


def test_multiformat_standalone_bullets_floating_dates_and_unlimited_interview():
    """Verify standalone bullets (n2), floating graduation year/Class XII (QA_Paytm), CoPilot strict session check, and unlimited Tech+HR questions."""
    n2_style_resume = (
        "AMAN KUMAR\n"
        "Greater Noida, Uttar Pradesh, India | +91 8953319130 | patelamancps157@gmail.com\n"
        "GitHub | LinkedIn\n"
        "SUMMARY\n"
        "Computer Science undergraduate skilled at workflow mapping and business solutions.\n"
        "EDUCATION\n"
        "Bennett University\n"
        "Greater Noida, India\n"
        "Bachelor of Engineering, Computer Science — CGPA: 8.17\n"
        "Aug 2023 – Expected Aug 2027\n"
        "SKILLS\n"
        "●\nRequirement Gathering, Process Mapping, SQL, Excel\n"
        "PROJECT\n"
        "closr | AI-Powered ATS Resume Analyzer & Upskilling Platform\n"
        "React, Node.js, Gemini API\n"
        "●\nBuilt a scoring engine comparing resumes with job descriptions cleanly.\n"
        "●\nGenerated personalized skill gap roadmaps cached in MongoDB.\n"
    )
    prof_n2 = resume_agent.extract_candidate_profile(n2_style_resume)
    assert prof_n2.full_name == "AMAN KUMAR"
    assert prof_n2.headline == "Computer Science Undergraduate"
    assert "Bennett University" in prof_n2.education[0].institution
    assert prof_n2.education[0].graduation_year == "2027"
    assert prof_n2.experience and prof_n2.experience[0].title != "●"
    assert len(prof_n2.experience[0].bullets) == 2

    qa_style_resume = (
        "Aug 2023 – Expected Aug 2027\n"
        "AMAN KUMAR\n"
        "Greater Noida, Uttar Pradesh, India | +91 8953319130 | patelamancps157@gmail.com\n"
        "SUMMARY\n"
        "Senior Web Developer and final-year Computer Science undergraduate.\n"
        "SKILLS\n"
        "Python, React, Node.js, PostgreSQL, REST APIs\n"
        "PROJECTS\n"
        "DormDesk | Hostel Complaint Management System\n"
        "Architected a scalable full-stack web app with PostgreSQL and clean RBAC workflows.\n"
        "Developed reporting views tracking complaint resolution times reliably.\n"
        "EDUCATION\n"
        "Bennett University, Greater Noida, India\n"
        "Bachelor of Technology, Computer Science | CGPA: 8.17\n"
        "Archies Higher Secondary School, Kanpur – Class XII (84%)\n"
        "Children Public School, Fatehpur – Class X (91%)\n"
    )
    prof_qa = resume_agent.extract_candidate_profile(qa_style_resume)
    assert prof_qa.full_name == "AMAN KUMAR"
    assert prof_qa.headline == "Senior Web Developer"
    assert prof_qa.education[0].graduation_year == "2027"
    assert len(prof_qa.education) == 3
    assert len(prof_qa.experience[0].bullets) == 2

    # CoPilot apply without any resume fails explicitly rather than leaking default Alex Morgan
    no_sess = client.post(
        "/api/pipeline/copilot/apply",
        json={"session_id": "test-missing-resume-never-alex", "job_id": "job-none"},
    )
    assert no_sess.status_code == 400

    # Unlimited Tech + HR round interview questions + append + accurate answer evaluation
    from backend.agents.interview_agent import interview_agent
    from backend.models.schemas import JobDescription

    job = JobDescription(
        id="live-test-role",
        title="Full-Stack Developer",
        company="Paytm",
        location="Noida, India",
        requirements=["Python", "React", "PostgreSQL", "REST APIs"],
        description="Build reliable REST APIs and PostgreSQL backends.",
    )
    qs_initial = asyncio.run(
        interview_agent.generate_questions(
            profile=prof_qa,
            target_job=job,
            session_id="test-unlimited-interview",
            count=12,
            round_type="both",
            append=False,
        )
    )
    assert len(qs_initial) == 12
    assert any(q.round_type == "technical" for q in qs_initial)
    assert any(q.round_type == "hr" for q in qs_initial)
    assert all(bool(q.sample_answer and len(q.sample_answer) > 30) for q in qs_initial)

    qs_more = asyncio.run(
        interview_agent.generate_questions(
            profile=prof_qa,
            target_job=job,
            session_id="test-unlimited-interview",
            count=6,
            round_type="both",
            append=True,
        )
    )
    assert len(qs_more) == 18
    assert len({q.question for q in qs_more}) == 18

    strong_ans = (
        "In the DormDesk project, our challenge was inconsistent tracking across multi-tier users. "
        "My task was to build reliable REST APIs and normalized PostgreSQL schemas using Python and Node.js. "
        "I architected strict role-based access control and tested queries under load, reducing resolution delays by 40% across 200+ tickets."
    )
    offtopic_ans = (
        "During my culinary hobby, the situation was I needed a cake. My task was to bake it on time. "
        "Action was mixing flour and sugar with vanilla. Result was it tasted great by 50%."
    )
    ev_strong = asyncio.run(
        interview_agent.evaluate_answer(qs_more[0].id, strong_ans, "test-unlimited-interview", qs_more[0].question)
    )
    ev_off = asyncio.run(
        interview_agent.evaluate_answer(qs_more[0].id, offtopic_ans, "test-unlimited-interview", qs_more[0].question)
    )
    assert ev_strong.score >= 70
    assert ev_off.score <= 45
    assert ev_strong.score > ev_off.score + 20

    # Granular correctness differentiation: gibberish, IDK, copy-paste echo, misconception, partial vs full STAR
    ev_gibberish = asyncio.run(
        interview_agent.evaluate_answer(qs_more[0].id, "asdf jkl qwerty 1234", "test-unlimited-interview", qs_more[0].question)
    )
    ev_idk = asyncio.run(
        interview_agent.evaluate_answer(qs_more[0].id, "I do not know the answer.", "test-unlimited-interview", qs_more[0].question)
    )
    ev_echo = asyncio.run(
        interview_agent.evaluate_answer(qs_more[0].id, qs_more[0].question, "test-unlimited-interview", qs_more[0].question)
    )
    ev_wrong = asyncio.run(
        interview_agent.evaluate_answer(
            qs_more[0].id,
            "PostgreSQL is a CSS styling framework used for centering HTML buttons and fonts.",
            "test-unlimited-interview",
            qs_more[0].question,
        )
    )
    ev_partial = asyncio.run(
        interview_agent.evaluate_answer(
            qs_more[0].id,
            "In DormDesk I built REST API endpoints in Python with PostgreSQL tables and checked database queries.",
            "test-unlimited-interview",
            qs_more[0].question,
        )
    )
    assert ev_gibberish.score <= 20
    assert ev_idk.score <= 22
    assert ev_echo.score <= 28
    assert ev_wrong.score <= 25
    assert 40 <= ev_partial.score < ev_strong.score
    assert "Directly addresses" not in " ".join(ev_gibberish.strengths)

    # Without job_id, GET /api/interview/questions resolves to candidate's top matched job, never unranked feed #0
    from backend.core.state import session_manager
    session_manager.update_session("test-ctx-session", "resume_data", prof_qa.model_dump())
    session_manager.update_session(
        "test-ctx-session",
        "matched_jobs",
        [{"job": job.model_dump(), "match_percentage": 84, "reasoning": {"fit_summary": "Good", "potential_challenges": [], "matched_skills": ["Python"], "missing_critical_skills": [], "tailoring_tips": []}}],
    )
    ctx_qs = client.get("/api/interview/questions", params={"session_id": "test-ctx-session", "count": 6})
    assert ctx_qs.status_code == 200
    assert any("Paytm" in q["question"] or "DormDesk" in q["question"] for q in ctx_qs.json())










