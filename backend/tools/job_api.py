"""Job data source integrating curated datasets and live external Job APIs (JSearch, Adzuna, Remotive, Arbeitnow)."""

import html
import re
import time
from typing import List, Dict, Any, Optional, Tuple
import httpx
from backend.models.schemas import JobDescription
from backend.core.config import get_settings

settings = get_settings()

KNOWN_TECH_KEYWORDS = [
    "Python", "FastAPI", "Django", "Flask", "TypeScript", "JavaScript",
    "React", "Next.js", "Node.js", "Go", "Rust", "Java", "PostgreSQL",
    "Redis", "Docker", "Kubernetes", "AWS", "GCP", "Azure", "Terraform",
    "LangGraph", "LangChain", "RAG", "PyTorch", "Machine Learning",
    "CI/CD", "GraphQL", "REST APIs", "Linux", "Tailwind CSS",
]

PLACEHOLDER_KEYS = {
    "",
    "your_rapidapi_key_here",
    "your_adzuna_app_id",
    "your_adzuna_app_key",
}

# Curated benchmark dataset of diverse tech roles for reliable offline dev & testing
CURATED_JOBS: List[Dict[str, Any]] = [
    {
        "id": "job-101",
        "title": "Senior AI Application Engineer",
        "company": "Anthropic Ecosystem Partner",
        "location": "Remote / San Francisco, CA",
        "description": "Architect agentic workflows, orchestrate LLM systems using LangGraph and FastAPI, and build intuitive user experiences. You will design RAG pipelines and integrate vector stores with low-latency APIs.",
        "requirements": [
            "Python",
            "FastAPI",
            "LangGraph or LangChain",
            "RAG Architecture",
            "TypeScript",
            "Next.js or React",
            "Docker & Kubernetes",
            "Vector Databases"
        ],
        "salary_range": "$165,000 - $195,000",
        "employment_type": "Full-time",
        "posted_date": "1 day ago",
        "apply_url": "https://example.com/jobs/ai-app-eng-101"
    },
    {
        "id": "job-102",
        "title": "Full-Stack AI Solutions Architect",
        "company": "ScaleAI Partner Labs",
        "location": "San Francisco, CA (Hybrid)",
        "description": "Build production-grade multi-agent platforms and evaluation testbeds for Fortune 500 enterprise clients. High emphasis on distributed systems, event streams, and modern React interfaces.",
        "requirements": [
            "Python",
            "TypeScript",
            "Next.js",
            "FastAPI",
            "Distributed Systems",
            "Vector Databases (Chroma / Pinecone)",
            "PostgreSQL",
            "Redis"
        ],
        "salary_range": "$175,000 - $210,000",
        "employment_type": "Full-time",
        "posted_date": "2 days ago",
        "apply_url": "https://example.com/jobs/scale-solutions-102"
    },
    {
        "id": "job-103",
        "title": "Lead Backend Engineer (Python & Distributed Systems)",
        "company": "DataPulse Cloud",
        "location": "Remote / New York, NY",
        "description": "Lead a team of 6 engineers architecting event-driven microservices processing 50M+ daily events. You will optimize Redis caching, PostgreSQL query plans, and automated CI/CD pipelines.",
        "requirements": [
            "Python",
            "FastAPI",
            "Redis",
            "PostgreSQL",
            "Microservices Architecture",
            "Docker",
            "Kubernetes",
            "AWS",
            "System Design"
        ],
        "salary_range": "$170,000 - $205,000",
        "employment_type": "Full-time",
        "posted_date": "3 days ago",
        "apply_url": "https://example.com/jobs/datapulse-lead-103"
    },
    {
        "id": "job-104",
        "title": "DevOps & Cloud Infrastructure Architect",
        "company": "CloudForge Systems",
        "location": "Austin, TX (Remote)",
        "description": "Orchestrate multi-region cloud infrastructure on AWS, manage Kubernetes clusters, automate Terraform provisioning, and ensure 99.99% uptime across production services.",
        "requirements": [
            "Kubernetes",
            "Docker",
            "AWS",
            "Terraform",
            "CI/CD Pipelines",
            "Linux",
            "Python or Go",
            "Monitoring & Observability"
        ],
        "salary_range": "$160,000 - $190,000",
        "employment_type": "Full-time",
        "posted_date": "4 days ago",
        "apply_url": "https://example.com/jobs/cloudforge-devops-104"
    },
    {
        "id": "job-105",
        "title": "Senior Frontend Engineer (Next.js & TypeScript)",
        "company": "Vercel Partner Studio",
        "location": "Remote / Seattle, WA",
        "description": "Craft responsive, accessible, dark-glassmorphic user interfaces using Next.js 14 App Router, TypeScript, and Tailwind CSS. Connect reactive SSE and WebSocket feeds for real-time AI observability.",
        "requirements": [
            "Next.js",
            "React",
            "TypeScript",
            "Tailwind CSS",
            "State Management",
            "SSE / WebSockets",
            "Performance Optimization",
            "REST APIs"
        ],
        "salary_range": "$150,000 - $185,000",
        "employment_type": "Full-time",
        "posted_date": "5 days ago",
        "apply_url": "https://example.com/jobs/vercel-frontend-105"
    },
    {
        "id": "job-106",
        "title": "Machine Learning Engineer (LLM & Fine-Tuning)",
        "company": "CognitiveAI Labs",
        "location": "Boston, MA (Hybrid)",
        "description": "Train, evaluate, and fine-tune open-source models (Llama, Mistral) using PyTorch, Hugging Face, and LoRA/QLoRA. Deploy low-latency inference endpoints with vLLM and FastAPI.",
        "requirements": [
            "Python",
            "PyTorch",
            "Hugging Face",
            "FastAPI",
            "Model Fine-Tuning (LoRA)",
            "Docker",
            "GPU Optimization",
            "Evaluation Metrics"
        ],
        "salary_range": "$180,000 - $220,000",
        "employment_type": "Full-time",
        "posted_date": "6 days ago",
        "apply_url": "https://example.com/jobs/cognitive-ml-106"
    },
    {
        "id": "job-107",
        "title": "AI & Backend Engineer (Python / FastAPI)",
        "company": "BharatAI Systems",
        "location": "Bengaluru, India (Hybrid)",
        "description": "Build scalable GenAI and RAG backend services using Python, FastAPI, LangGraph, and PostgreSQL for high-growth Indian fintech and enterprise SaaS products.",
        "requirements": [
            "Python",
            "FastAPI",
            "LangGraph",
            "RAG Architecture",
            "PostgreSQL",
            "Redis",
            "Docker",
            "REST APIs"
        ],
        "salary_range": "₹24 LPA - ₹38 LPA",
        "employment_type": "Full-time",
        "posted_date": "1 day ago",
        "apply_url": "https://example.com/jobs/bharatai-blr-107"
    },
    {
        "id": "job-108",
        "title": "Full-Stack Software Engineer (Next.js & Python)",
        "company": "FinStack India",
        "location": "Hyderabad, India (Remote / Hybrid)",
        "description": "Develop modern web applications with Next.js, TypeScript, and Python FastAPI microservices serving millions of users across India.",
        "requirements": [
            "TypeScript",
            "Next.js",
            "React",
            "Python",
            "FastAPI",
            "Docker",
            "CI/CD Pipelines",
            "PostgreSQL"
        ],
        "salary_range": "₹18 LPA - ₹30 LPA",
        "employment_type": "Full-time",
        "posted_date": "2 days ago",
        "apply_url": "https://example.com/jobs/finstack-hyd-108"
    },
    {
        "id": "job-109",
        "title": "Cloud & DevOps Engineer (AWS / Kubernetes)",
        "company": "VeloCloud Tech",
        "location": "Pune, India (Remote)",
        "description": "Automate cloud deployments on AWS using Terraform, Docker, Kubernetes, and GitHub Actions with strong observability and zero-downtime releases.",
        "requirements": [
            "AWS",
            "Kubernetes",
            "Docker",
            "Terraform",
            "CI/CD Pipelines",
            "Linux",
            "Python"
        ],
        "salary_range": "₹20 LPA - ₹32 LPA",
        "employment_type": "Full-time",
        "posted_date": "3 days ago",
        "apply_url": "https://example.com/jobs/velocload-pune-109"
    }
]


def _strip_html(raw_html: str) -> str:
    """Convert HTML job descriptions to clean, readable plain text."""
    if not raw_html:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw_html)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _extract_skills_from_text(text: str, tags: Optional[List[str]] = None) -> List[str]:
    """Build a deduplicated list of technical requirements from tags and description."""
    found: List[str] = []
    seen = set()

    for tag in tags or []:
        clean = str(tag).strip()
        if clean and clean.lower() not in seen:
            found.append(clean)
            seen.add(clean.lower())

    lower = text.lower()
    for kw in KNOWN_TECH_KEYWORDS:
        if kw.lower() in lower and kw.lower() not in seen:
            found.append(kw)
            seen.add(kw.lower())

    return found[:10] if found else ["Software Engineering", "Problem Solving"]


class JobSourceManager:
    """Manages job retrieval from live external APIs with automatic fallback to CURATED_JOBS."""

    CACHE_TTL_SECONDS = 300

    def __init__(self):
        self._curated_jobs: List[JobDescription] = [JobDescription(**item) for item in CURATED_JOBS]
        self._dynamic_jobs: Dict[str, JobDescription] = {j.id: j for j in self._curated_jobs}
        self._cache: Dict[Tuple[str, str, bool], Tuple[float, List[JobDescription]]] = {}

    def get_all_jobs(self) -> List[JobDescription]:
        """Returns all curated + cached jobs in the catalog."""
        return list(self._dynamic_jobs.values())

    def get_job_by_id(self, job_id: str) -> Optional[JobDescription]:
        """Finds a specific job by its ID across curated and live-fetched jobs."""
        return self._dynamic_jobs.get(job_id)

    def _is_configured(self, val: str) -> bool:
        return bool(val and val.strip() not in PLACEHOLDER_KEYS)

    async def _fetch_jsearch(
        self, client: httpx.AsyncClient, query: Optional[str], location: Optional[str], remote_only: bool
    ) -> List[JobDescription]:
        """Fetch live jobs from RapidAPI JSearch when RAPIDAPI_KEY is configured."""
        if not self._is_configured(settings.rapidapi_key):
            return []

        country = settings.default_job_country or "in"
        search_q = query or "Software Engineer AI Python"
        if location:
            search_q = f"{search_q} in {location}"
        elif country == "in":
            search_q = f"{search_q} in India"

        params: Dict[str, Any] = {
            "query": search_q,
            "page": "1",
            "num_pages": "1",
            "country": country,
            "date_posted": "week",
        }
        if remote_only:
            params["remote_jobs_only"] = "true"

        headers = {
            "X-RapidAPI-Key": settings.rapidapi_key,
            "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
        }
        resp = await client.get("https://jsearch.p.rapidapi.com/search", params=params, headers=headers)
        resp.raise_for_status()
        items = resp.json().get("data", [])

        jobs: List[JobDescription] = []
        for idx, item in enumerate(items[:10]):
            raw_desc = item.get("job_description") or ""
            desc = _strip_html(raw_desc)[:550]
            loc_parts = [item.get("job_city"), item.get("job_state"), item.get("job_country")]
            loc = ", ".join(p for p in loc_parts if p) or "United States"
            if item.get("job_is_remote") or remote_only:
                if "remote" not in loc.lower():
                    loc = f"Remote ({loc})"

            job_id = f"jsearch-{item.get('job_id', idx)}"
            jobs.append(
                JobDescription(
                    id=job_id[:48],
                    title=item.get("job_title") or "Software Engineer",
                    company=item.get("employer_name") or "Employer",
                    location=loc,
                    description=desc or "See full job posting for details.",
                    requirements=_extract_skills_from_text(raw_desc),
                    salary_range=(
                        f"${int(item['job_min_salary']):,} - ${int(item['job_max_salary']):,}"
                        if item.get("job_min_salary") and item.get("job_max_salary")
                        else None
                    ),
                    employment_type=item.get("job_employment_type") or "Full-time",
                    posted_date="Live (JSearch)",
                    apply_url=item.get("job_apply_link"),
                )
            )
        return jobs

    async def _fetch_adzuna(
        self, client: httpx.AsyncClient, query: Optional[str], location: Optional[str], remote_only: bool
    ) -> List[JobDescription]:
        """Fetch live jobs from Adzuna API when ADZUNA_APP_ID & ADZUNA_APP_KEY are configured."""
        if not (self._is_configured(settings.adzuna_app_id) and self._is_configured(settings.adzuna_app_key)):
            return []

        country = "in" if (not location or "india" in location.lower()) and settings.default_job_country == "in" else "us"
        params: Dict[str, Any] = {
            "app_id": settings.adzuna_app_id,
            "app_key": settings.adzuna_app_key,
            "results_per_page": 10,
            "what": query or "Software Engineer Python",
            "sort_by": "date",
            "max_days_old": 7,
        }
        if location and location.lower() != "india":
            params["where"] = location

        resp = await client.get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1", params=params)
        resp.raise_for_status()
        items = resp.json().get("results", [])

        jobs: List[JobDescription] = []
        for idx, item in enumerate(items[:10]):
            raw_desc = item.get("description") or ""
            desc = _strip_html(raw_desc)[:550]
            loc = (item.get("location") or {}).get("display_name") or ("India" if country == "in" else "United States")
            if remote_only and "remote" not in loc.lower():
                if "remote" not in desc.lower():
                    continue
                loc = f"Remote ({loc})"

            s_min, s_max = item.get("salary_min"), item.get("salary_max")
            currency = "₹" if country == "in" else "$"
            salary = f"{currency}{int(s_min):,} - {currency}{int(s_max):,}" if s_min and s_max else None

            jobs.append(
                JobDescription(
                    id=f"adzuna-{item.get('id', idx)}",
                    title=item.get("title") or "Software Engineer",
                    company=(item.get("company") or {}).get("display_name") or "Employer",
                    location=loc,
                    description=desc or "See full job posting for details.",
                    requirements=_extract_skills_from_text(raw_desc),
                    salary_range=salary,
                    employment_type=item.get("contract_time") or "Full-time",
                    posted_date="Live (Adzuna)",
                    apply_url=item.get("redirect_url"),
                )
            )
        return jobs

    async def _fetch_remotive(
        self, client: httpx.AsyncClient, query: Optional[str]
    ) -> List[JobDescription]:
        """Fetch live remote software jobs from the free public Remotive JSON API."""
        params: Dict[str, Any] = {"category": "software-dev", "limit": 12}
        if query:
            params["search"] = query

        resp = await client.get("https://remotive.com/api/remote-jobs", params=params)
        resp.raise_for_status()
        items = resp.json().get("jobs", [])

        jobs: List[JobDescription] = []
        for item in items[:10]:
            raw_desc = item.get("description") or ""
            desc = _strip_html(raw_desc)[:550]
            loc = item.get("candidate_required_location") or "Worldwide"
            if "remote" not in loc.lower():
                loc = f"Remote ({loc})"

            jobs.append(
                JobDescription(
                    id=f"remotive-{item.get('id')}",
                    title=item.get("title") or "Software Engineer",
                    company=item.get("company_name") or "Remote Company",
                    location=loc,
                    description=desc or "Remote software engineering opportunity.",
                    requirements=_extract_skills_from_text(raw_desc, item.get("tags")),
                    salary_range=item.get("salary") or None,
                    employment_type=(item.get("job_type") or "Full-time").replace("_", " ").title(),
                    posted_date="Live (Remotive)",
                    apply_url=item.get("url"),
                )
            )
        return jobs

    async def _fetch_arbeitnow(
        self, client: httpx.AsyncClient, remote_only: bool
    ) -> List[JobDescription]:
        """Fetch live tech jobs from the free public Arbeitnow JSON API."""
        resp = await client.get("https://www.arbeitnow.com/api/job-board-api")
        resp.raise_for_status()
        items = resp.json().get("data", [])

        jobs: List[JobDescription] = []
        for idx, item in enumerate(items[:15]):
            is_remote = bool(item.get("remote"))
            if remote_only and not is_remote:
                continue

            raw_desc = item.get("description") or ""
            desc = _strip_html(raw_desc)[:550]
            loc = item.get("location") or "Europe / Global"
            if is_remote and "remote" not in loc.lower():
                loc = f"Remote ({loc})"

            jobs.append(
                JobDescription(
                    id=f"arbeitnow-{item.get('slug', idx)[:32]}",
                    title=item.get("title") or "Software Engineer",
                    company=item.get("company_name") or "Tech Company",
                    location=loc,
                    description=desc or "Software engineering opportunity.",
                    requirements=_extract_skills_from_text(raw_desc, item.get("tags")),
                    salary_range=None,
                    employment_type=", ".join(item.get("job_types") or []) or "Full-time",
                    posted_date="Live (Arbeitnow)",
                    apply_url=item.get("url"),
                )
            )
        return jobs[:10]

    async def _fetch_jobicy(
        self, client: httpx.AsyncClient, query: Optional[str], location: Optional[str]
    ) -> List[JobDescription]:
        """Fetch recent remote/APAC/India tech jobs from the free public Jobicy JSON API."""
        geo = "india" if (location and "india" in location.lower()) or settings.default_job_country == "in" else "apac"
        params: Dict[str, Any] = {"count": 12, "geo": geo}
        if query:
            params["tag"] = query.split()[0]

        resp = await client.get("https://jobicy.com/api/v2/remote-jobs", params=params)
        resp.raise_for_status()
        items = resp.json().get("jobs", [])

        # Fallback to broader APAC region if geo=india returned few results
        if not items and geo == "india":
            resp = await client.get("https://jobicy.com/api/v2/remote-jobs", params={"count": 12, "geo": "apac"})
            resp.raise_for_status()
            items = resp.json().get("jobs", [])

        jobs: List[JobDescription] = []
        for item in items[:10]:
            raw_desc = item.get("jobDescription") or item.get("jobExcerpt") or ""
            desc = _strip_html(raw_desc)[:550]
            loc = item.get("jobGeo") or "Remote (India / APAC)"
            if "remote" not in loc.lower():
                loc = f"Remote ({loc})"

            jobs.append(
                JobDescription(
                    id=f"jobicy-{item.get('id')}",
                    title=_strip_html(item.get("jobTitle") or "Software Engineer"),
                    company=item.get("companyName") or "Tech Company",
                    location=loc,
                    description=desc or "Remote technology opportunity.",
                    requirements=_extract_skills_from_text(raw_desc),
                    salary_range=None,
                    employment_type=item.get("jobType") or "Full-time",
                    posted_date="Live (Jobicy)",
                    apply_url=item.get("url"),
                )
            )
        return jobs

    def _filter_jobs(
        self,
        pool: List[JobDescription],
        query: Optional[str],
        location: Optional[str],
        remote_only: bool,
    ) -> List[JobDescription]:
        """Apply consistent keyword, location, and remote filtering across any job pool."""
        results = list(pool)

        if remote_only and isinstance(remote_only, bool):
            results = [j for j in results if "remote" in j.location.lower()]

        if location and isinstance(location, str):
            loc_lower = location.lower()
            if loc_lower == "india":
                india_terms = {
                    "india", "bengaluru", "bangalore", "hyderabad", "pune",
                    "mumbai", "gurugram", "gurgaon", "noida", "delhi", "chennai",
                    "apac", "worldwide",
                }
                results = [
                    j for j in results
                    if any(term in j.location.lower() for term in india_terms)
                ]
            else:
                results = [j for j in results if loc_lower in j.location.lower()]

        if query and isinstance(query, str):
            q_terms = query.lower().split()
            filtered = []
            for j in results:
                target_str = f"{j.title} {j.description} {' '.join(j.requirements)} {j.company}".lower()
                if any(term in target_str for term in q_terms):
                    filtered.append(j)
            results = filtered

        return results

    async def _fetch_live_jobs(
        self,
        query: Optional[str],
        location: Optional[str],
        remote_only: bool,
    ) -> List[JobDescription]:
        """Try configured paid APIs first, then free public APIs (Jobicy / Remotive / Arbeitnow)."""
        cache_key = (query or "", location or "", bool(remote_only))
        cached = self._cache.get(cache_key)
        if cached and (time.time() - cached[0]) < self.CACHE_TTL_SECONDS:
            return cached[1]

        live_jobs: List[JobDescription] = []
        try:
            async with httpx.AsyncClient(timeout=4.5, follow_redirects=True) as client:
                # 1. Paid / API-keyed providers if configured
                for fetcher in (self._fetch_jsearch, self._fetch_adzuna):
                    try:
                        fetched = await fetcher(client, query, location, remote_only)
                        if fetched:
                            live_jobs.extend(fetched)
                            break
                    except Exception:
                        continue

                # 2. Free public JSON APIs (Jobicy India/APAC -> Remotive -> Arbeitnow)
                if not live_jobs:
                    try:
                        jobicy_jobs = await self._fetch_jobicy(client, query, location)
                        live_jobs.extend(jobicy_jobs)
                    except Exception:
                        pass

                    if len(live_jobs) < 5:
                        try:
                            remotive_jobs = await self._fetch_remotive(client, query)
                            live_jobs.extend(remotive_jobs)
                        except Exception:
                            pass

                    if len(live_jobs) < 5:
                        try:
                            arbeitnow_jobs = await self._fetch_arbeitnow(client, remote_only)
                            live_jobs.extend(arbeitnow_jobs)
                        except Exception:
                            pass
        except Exception:
            return []

        filtered_live = self._filter_jobs(live_jobs, query, location, remote_only)
        if filtered_live:
            self._cache[cache_key] = (time.time(), filtered_live)
            for job in filtered_live:
                self._dynamic_jobs[job.id] = job

        return filtered_live

    async def search_jobs(
        self,
        query: Optional[str] = None,
        location: Optional[str] = None,
        remote_only: bool = False
    ) -> List[JobDescription]:
        """Fetch live real-world jobs if enabled, falling back automatically to CURATED_JOBS."""
        clean_query = query if isinstance(query, str) else None
        clean_loc = location if isinstance(location, str) else None
        clean_remote = remote_only if isinstance(remote_only, bool) else False

        curated_matches = self._filter_jobs(self._curated_jobs, clean_query, clean_loc, clean_remote)

        if settings.enable_live_jobs:
            live_results = await self._fetch_live_jobs(clean_query, clean_loc, clean_remote)
            if live_results:
                seen_ids = {j.id for j in live_results}
                combined = list(live_results) + [j for j in curated_matches if j.id not in seen_ids]
                return combined[:15]

        # Automatic fallback to local CURATED_JOBS catalog
        return curated_matches


job_source_manager = JobSourceManager()
