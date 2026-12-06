"""Shared pytest fixtures mocking external live job HTTP feeds for fast, deterministic offline tests."""

import pytest
from typing import List, Optional
from backend.models.schemas import JobDescription
from backend.tools.job_api import job_source_manager

MOCK_INTERNET_JOBS = [
    JobDescription(
        id="live-ai-101",
        title="Senior AI Application Engineer",
        company="Anthropic Ecosystem Partner",
        location="Remote / San Francisco, CA",
        description="Architect agentic workflows, orchestrate LLM systems using LangGraph and FastAPI, design RAG pipelines, and build Next.js/React interfaces.",
        requirements=["Python", "FastAPI", "LangGraph or LangChain", "RAG Architecture", "TypeScript", "Next.js or React", "Docker & Kubernetes", "Vector Databases"],
        salary_range="$165,000 - $195,000",
        employment_type="Full-time",
        posted_date="Live (Mock Feed)",
    ),
    JobDescription(
        id="live-devops-104",
        title="DevOps & Cloud Infrastructure Architect",
        company="Stratos Cloud Systems",
        location="Austin, TX (Remote)",
        description="Manage Kubernetes clusters, Terraform AWS infrastructure, and automated CI/CD pipelines.",
        requirements=["Kubernetes", "Docker", "AWS", "Terraform", "CI/CD Pipelines", "Linux", "Python", "Prometheus"],
        employment_type="Full-time",
        posted_date="Live (Mock Feed)",
    ),
    JobDescription(
        id="live-mern-110",
        title="Junior Full-Stack Developer (MERN Stack)",
        company="FinBridge Digital Labs",
        location="Noida / Gurugram, India (Hybrid)",
        description="Build customer-facing web apps using React, Node.js, Express, MongoDB, REST APIs, and JWT authentication.",
        requirements=["React", "Node.js", "Express", "MongoDB", "REST APIs", "JWT Authentication", "Git", "JIRA"],
        salary_range="₹6 LPA - ₹10 LPA",
        employment_type="Full-time",
        posted_date="Live (Mock Feed)",
    ),
    JobDescription(
        id="live-ba-111",
        title="Business & Data Analyst Associate",
        company="FinSight Analytics India",
        location="Bengaluru / Mumbai, India (Hybrid)",
        description="Analyze business metrics with SQL and Excel, map processes, and present structured recommendations.",
        requirements=["SQL", "Microsoft Excel", "Data Analysis", "Process Mapping", "Structured Problem Solving", "Stakeholder Management", "Documentation", "Presentation Skills"],
        salary_range="₹6 LPA - ₹10 LPA",
        employment_type="Full-time",
        posted_date="Live (Mock Feed)",
    ),
    JobDescription(
        id="live-rm-112",
        title="Relationship Manager — Retail Banking",
        company="Axis & Premier Banking Partner",
        location="Greater Noida / Delhi NCR, India",
        description="Manage retail banking portfolios, understand customer needs, drive sales, and build client retention.",
        requirements=["Client Relationship Management", "Sales & Business Development", "Understanding Customer Needs", "Relationship Building", "Communication", "Microsoft Excel", "Data Analysis", "CRM Software"],
        salary_range="₹5 LPA - ₹9 LPA",
        employment_type="Full-time",
        posted_date="Live (Mock Feed)",
    ),
]


@pytest.fixture(autouse=True)
def mock_live_job_feed(monkeypatch):
    """Ensure pytest runs without hitting external job websites while keeping job_api strictly live-only."""
    job_source_manager._cache.clear()
    job_source_manager._dynamic_jobs = {j.id: j for j in MOCK_INTERNET_JOBS}

    async def _fake_fetch(
        query: Optional[str] = None,
        location: Optional[str] = None,
        remote_only: bool = False,
        candidate_hint: Optional[str] = None,
    ) -> List[JobDescription]:
        filtered = job_source_manager._filter_jobs(MOCK_INTERNET_JOBS, query, location, remote_only)
        for j in filtered:
            job_source_manager._dynamic_jobs[j.id] = j
        return filtered

    monkeypatch.setattr(job_source_manager, "_fetch_live_jobs", _fake_fetch)
    yield
