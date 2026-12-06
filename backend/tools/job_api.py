"""Live Internet Job Fetcher (Tier 1 Keyed APIs: JSearch / Adzuna + Tier 2 Free Public APIs: Jobicy, RemoteOK, Himalayas, Remotive, Arbeitnow)."""

import asyncio
import html
import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple
import httpx
from backend.core.config import get_settings
from backend.models.schemas import CandidateProfile, JobDescription
from backend.tools.role_skills import SKILL_CATALOG

logger = logging.getLogger(__name__)
settings = get_settings()

KNOWN_TECH_KEYWORDS = [
    "Python", "FastAPI", "Django", "Flask", "TypeScript", "JavaScript",
    "React", "Next.js", "Node.js", "Express", "MongoDB", "Go", "Rust", "Java",
    "PostgreSQL", "MySQL", "Redis", "Docker", "Kubernetes", "AWS", "GCP",
    "Azure", "Terraform", "LangGraph", "LangChain", "RAG", "PyTorch",
    "Machine Learning", "CI/CD", "GraphQL", "REST APIs", "Linux", "Tailwind CSS",
    "SQL", "JIRA", "Git", "Salesforce", "Excel", "Data Analysis",
]

PLACEHOLDER_KEYS = {
    "",
    "your_rapidapi_key_here",
    "your_adzuna_app_id",
    "your_adzuna_app_key",
}


def _strip_html(raw_html: str) -> str:
    """Convert HTML job descriptions to clean, readable plain text."""
    if not raw_html:
        return ""
    text = re.sub(r"<[^>]+>", " ", raw_html)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _extract_skills_from_text(text: str, tags: Optional[List[str]] = None) -> List[str]:
    """Build a deduplicated list of role requirements from tags and JD text using strict word boundaries."""
    found: List[str] = []
    seen = set()
    noise_tags = {"other", "exec", "programming", "non-tech", "non tech", "remote"}
    canonical_aliases = {k: canon for k, (canon, _) in SKILL_CATALOG.items()}

    for tag in tags or []:
        clean = str(tag).strip()
        if not clean or clean.lower() in noise_tags:
            continue
        display = canonical_aliases.get(clean.lower(), clean)
        if display.lower() not in seen:
            found.append(display)
            seen.add(display.lower())

    lower = text.lower()
    for kw in KNOWN_TECH_KEYWORDS:
        if kw == "Go":
            matched = bool(re.search(r"\b(?:Go|Golang)\b", text))
        else:
            escaped = re.escape(kw.lower())
            matched = bool(re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", lower))
        display = canonical_aliases.get(kw.lower(), kw)
        if matched and display.lower() not in seen:
            found.append(display)
            seen.add(display.lower())

    # Also match broader domain/banking/management skills from SKILL_CATALOG cleanly
    for key, (canon, _) in SKILL_CATALOG.items():
        if key == "go":
            continue
        if len(found) >= 10:
            break
        escaped = re.escape(key)
        if re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", lower) and canon.lower() not in seen:
            found.append(canon)
            seen.add(canon.lower())

    return found[:10] if found else ["Role Domain Skills", "Problem Solving"]


def derive_query_from_profile(profile: Optional[CandidateProfile]) -> Optional[str]:
    """Infer a concise live job search query from an uploaded candidate profile."""
    if profile is None:
        return None
    headline = (profile.headline or "").strip()
    summary = (profile.summary or "").lower()
    skill_terms = [s.name for s in (profile.skills or [])[:4] if s.name]
    generic_headlines = {"candidate profile", "b.tech computer science undergraduate", "engineering professional"}
    parts: List[str] = []
    if headline and headline.lower() not in generic_headlines and len(headline.split()) <= 6:
        parts.append(headline)
    elif any(k in summary for k in ("relationship", "requirement gathering", "process mapping", "stakeholder", "business")):
        parts.append("Business Analyst Relationship")
    elif any(k in summary for k in ("qa", "quality", "testing", "postman")):
        parts.append("QA Web Developer")
    if skill_terms:
        parts.append(" ".join(skill_terms[:3]))
    return " ".join(parts).strip() or None


class JobSourceManager:
    """Manages pure real-time job fetching across live external job APIs (no hardcoded jobs)."""

    CACHE_TTL_SECONDS = 300

    def __init__(self):
        self._dynamic_jobs: Dict[str, JobDescription] = {}
        self._cache: Dict[Tuple[str, str, str, bool], Tuple[float, List[JobDescription]]] = {}

    def get_all_jobs(self) -> List[JobDescription]:
        """Return all live-fetched jobs currently held in the session cache."""
        return list(self._dynamic_jobs.values())

    def get_job_by_id(self, job_id: str) -> Optional[JobDescription]:
        """Find a live-fetched job by ID."""
        return self._dynamic_jobs.get(job_id)

    def _is_configured(self, val: str) -> bool:
        return bool(val and val.strip() not in PLACEHOLDER_KEYS)

    async def _fetch_jsearch(
        self, client: httpx.AsyncClient, query: Optional[str], location: Optional[str], remote_only: bool
    ) -> List[JobDescription]:
        """Fetch live jobs from RapidAPI JSearch (Google for Jobs: LinkedIn/Indeed/Naukri/Glassdoor) when RAPIDAPI_KEY is set."""
        if not self._is_configured(settings.rapidapi_key):
            return []

        country = settings.default_job_country or "in"
        search_q = query or "Software Developer Analyst Relationship Manager"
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
        for idx, item in enumerate(items[:15]):
            raw_desc = item.get("job_description") or ""
            desc = _strip_html(raw_desc)[:550]
            loc_parts = [item.get("job_city"), item.get("job_state"), item.get("job_country")]
            loc = ", ".join(p for p in loc_parts if p) or "India"
            if item.get("job_is_remote") or remote_only:
                if "remote" not in loc.lower():
                    loc = f"Remote ({loc})"

            job_id = f"jsearch-{item.get('job_id', idx)}"
            jobs.append(
                JobDescription(
                    id=job_id[:48],
                    title=item.get("job_title") or "Open Role",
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
        """Fetch live local & remote jobs from Adzuna API (supports India 'in' endpoint) when configured."""
        if not (self._is_configured(settings.adzuna_app_id) and self._is_configured(settings.adzuna_app_key)):
            return []

        country = "in" if (not location or "india" in location.lower()) and settings.default_job_country == "in" else "us"
        params: Dict[str, Any] = {
            "app_id": settings.adzuna_app_id,
            "app_key": settings.adzuna_app_key,
            "results_per_page": 15,
            "what": query or "Developer Analyst Relationship Manager",
            "sort_by": "date",
            "max_days_old": 14,
        }
        if location and location.lower() != "india":
            params["where"] = location

        resp = await client.get(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1", params=params)
        resp.raise_for_status()
        items = resp.json().get("results", [])

        jobs: List[JobDescription] = []
        for idx, item in enumerate(items[:15]):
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
                    title=_strip_html(item.get("title") or "Open Role"),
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

    async def _fetch_jobicy(
        self,
        client: httpx.AsyncClient,
        query: Optional[str],
        location: Optional[str],
        candidate_hint: Optional[str] = None,
    ) -> List[JobDescription]:
        """Fetch live remote/global/APAC jobs from the free public Jobicy JSON API."""
        hint_l = f"{query or ''} {candidate_hint or ''}".lower()
        tag_candidates = [
            ("react", "react"),
            ("python", "python"),
            ("node", "nodejs"),
            ("qa", "qa"),
            ("test", "qa"),
            ("analyst", "analyst"),
            ("data", "data"),
            ("business", "business"),
            ("relationship", "sales"),
            ("sales", "sales"),
            ("support", "support"),
            ("developer", "dev"),
            ("engineer", "dev"),
        ]
        chosen_tag: Optional[str] = None
        for kw, tag in tag_candidates:
            if kw in hint_l:
                chosen_tag = tag
                break

        async def _pull_jobicy(params: Dict[str, Any]) -> List[Dict[str, Any]]:
            r = await client.get("https://jobicy.com/api/v2/remote-jobs", params=params)
            r.raise_for_status()
            return r.json().get("jobs", [])

        calls: List[Any] = [_pull_jobicy({"count": 20})]
        if chosen_tag:
            calls.append(_pull_jobicy({"count": 20, "tag": chosen_tag}))
        if location and "india" in location.lower():
            calls.append(_pull_jobicy({"count": 20, "geo": "apac"}))

        batches = await asyncio.gather(*calls, return_exceptions=True)
        items: List[Dict[str, Any]] = []
        seen_ids = set()
        for b in batches:
            if isinstance(b, list):
                for it in b:
                    jid = it.get("id")
                    if jid not in seen_ids:
                        seen_ids.add(jid)
                        items.append(it)

        jobs: List[JobDescription] = []
        for item in items[:25]:
            raw_desc = item.get("jobDescription") or item.get("jobExcerpt") or ""
            desc = _strip_html(raw_desc)[:550]
            loc = item.get("jobGeo") or "Worldwide"
            if "remote" not in loc.lower():
                loc = f"Remote ({loc})"

            raw_jt = item.get("jobType")
            if isinstance(raw_jt, list):
                emp_type = ", ".join(str(x) for x in raw_jt if x) or "Full-time"
            else:
                emp_type = str(raw_jt or "Full-time")

            tags = item.get("jobIndustry") if isinstance(item.get("jobIndustry"), list) else []
            jobs.append(
                JobDescription(
                    id=f"jobicy-{item.get('id')}",
                    title=_strip_html(item.get("jobTitle") or "Remote Role"),
                    company=item.get("companyName") or "Remote Employer",
                    location=loc,
                    description=desc or "Remote opportunity.",
                    requirements=_extract_skills_from_text(f"{item.get('jobTitle', '')} {raw_desc}", tags),
                    salary_range=None,
                    employment_type=emp_type,
                    posted_date="Live (Jobicy)",
                    apply_url=item.get("url"),
                )
            )
        return jobs

    async def _fetch_remoteok(self, client: httpx.AsyncClient) -> List[JobDescription]:
        """Fetch live remote postings from the free public RemoteOK JSON API."""
        resp = await client.get(
            "https://remoteok.com/api",
            headers={"User-Agent": "AI-Career-Copilot/1.0"},
        )
        resp.raise_for_status()
        raw = resp.json()
        if not isinstance(raw, list) or len(raw) < 2:
            return []

        jobs: List[JobDescription] = []
        for item in raw[1:50]:
            if not isinstance(item, dict) or not item.get("position"):
                continue
            raw_desc = item.get("description") or ""
            desc = _strip_html(raw_desc)[:550]
            loc = (item.get("location") or "").strip() or "Worldwide"
            if "remote" not in loc.lower():
                loc = f"Remote ({loc})"

            s_min, s_max = item.get("salary_min"), item.get("salary_max")
            salary = f"${int(s_min):,} - ${int(s_max):,}" if s_min and s_max else None

            jobs.append(
                JobDescription(
                    id=f"remoteok-{item.get('id', item.get('slug', len(jobs)))}",
                    title=_strip_html(item.get("position") or "Remote Role"),
                    company=item.get("company") or "Remote Company",
                    location=loc,
                    description=desc or "Remote opportunity.",
                    requirements=_extract_skills_from_text(f"{item.get('position', '')} {raw_desc}", item.get("tags")),
                    salary_range=salary,
                    employment_type="Full-time",
                    posted_date="Live (RemoteOK)",
                    apply_url=item.get("url"),
                )
            )
        return jobs

    async def _fetch_himalayas(self, client: httpx.AsyncClient) -> List[JobDescription]:
        """Fetch live remote jobs across engineering, data, product, and business from Himalayas API."""
        resp = await client.get("https://himalayas.app/jobs/api", params={"limit": 45})
        resp.raise_for_status()
        items = resp.json().get("jobs", [])

        jobs: List[JobDescription] = []
        for idx, item in enumerate(items[:30]):
            title = _strip_html(item.get("title") or "")
            if not title:
                continue
            raw_desc = item.get("description") or item.get("excerpt") or ""
            desc = _strip_html(raw_desc)[:550]
            loc_list = item.get("locationRestrictions") or []
            loc = ", ".join(str(x) for x in loc_list[:3]) if loc_list else "Worldwide"
            if "remote" not in loc.lower():
                loc = f"Remote ({loc})"

            s_min, s_max = item.get("minSalary"), item.get("maxSalary")
            curr = item.get("currency") or "USD"
            salary = f"{curr} {int(s_min):,} - {int(s_max):,}" if s_min and s_max else None
            tags = list(item.get("categories") or []) + list(item.get("parentCategories") or [])

            jobs.append(
                JobDescription(
                    id=f"himalayas-{idx}-{str(item.get('companySlug') or 'co')[:18]}",
                    title=title,
                    company=item.get("companyName") or "Remote Company",
                    location=loc,
                    description=desc or "Remote role.",
                    requirements=_extract_skills_from_text(f"{title} {raw_desc}", tags),
                    salary_range=salary,
                    employment_type=str(item.get("employmentType") or "Full-time"),
                    posted_date="Live (Himalayas)",
                    apply_url=item.get("applicationLink") or item.get("guid"),
                )
            )
        return jobs

    async def _fetch_remotive(
        self, client: httpx.AsyncClient, query: Optional[str], candidate_hint: Optional[str] = None
    ) -> List[JobDescription]:
        """Fetch live remote jobs from the free public Remotive JSON API across candidate-aligned categories."""
        hint_l = f"{query or ''} {candidate_hint or ''}".lower()
        categories: List[str] = []
        if any(k in hint_l for k in ("react", "node", "python", "java", "software", "developer", "engineer", "full-stack", "backend", "frontend", "web")):
            categories.append("software-dev")
        if any(k in hint_l for k in ("qa", "quality", "test", "postman", "automation", "sdet")):
            categories.append("qa")
        if any(k in hint_l for k in ("sql", "data", "analyst", "excel")):
            categories.append("data")
        if any(k in hint_l for k in ("relationship", "sales", "customer", "support", "marketing", "product", "business", "workflow")):
            categories.extend(["sales-business", "customer-support", "product"])
        if not categories:
            categories = ["software-dev", "data", "sales-business", "qa"]

        async def _pull(cat: Optional[str]) -> List[Dict[str, Any]]:
            p: Dict[str, Any] = {"limit": 20}
            if cat:
                p["category"] = cat
            if query:
                p["search"] = query
            r = await client.get("https://remotive.com/api/remote-jobs", params=p)
            r.raise_for_status()
            return r.json().get("jobs", [])

        batches = await asyncio.gather(*(_pull(c) for c in categories[:3]), return_exceptions=True)
        items: List[Dict[str, Any]] = []
        seen_ids = set()
        for batch in batches:
            if isinstance(batch, list):
                for it in batch:
                    jid = it.get("id")
                    if jid not in seen_ids:
                        seen_ids.add(jid)
                        items.append(it)

        jobs: List[JobDescription] = []
        for item in items[:30]:
            raw_desc = item.get("description") or ""
            desc = _strip_html(raw_desc)[:550]
            loc = item.get("candidate_required_location") or "Worldwide"
            if "remote" not in loc.lower():
                loc = f"Remote ({loc})"

            jobs.append(
                JobDescription(
                    id=f"remotive-{item.get('id')}",
                    title=item.get("title") or "Open Role",
                    company=item.get("company_name") or "Remote Company",
                    location=loc,
                    description=desc or "Remote opportunity.",
                    requirements=_extract_skills_from_text(raw_desc, item.get("tags")),
                    salary_range=item.get("salary") or None,
                    employment_type=(item.get("job_type") or "Full-time").replace("_", " ").title(),
                    posted_date="Live (Remotive)",
                    apply_url=item.get("url"),
                )
            )
        return jobs

    async def _fetch_workingnomads(self, client: httpx.AsyncClient) -> List[JobDescription]:
        """Fetch live categorized remote jobs (Development, Sales, Customer Success, Admin) from Working Nomads API."""
        resp = await client.get(
            "https://www.workingnomads.com/api/exposed_jobs/",
            headers={"User-Agent": "AI-Career-Copilot/1.0"},
        )
        resp.raise_for_status()
        items = resp.json()
        if not isinstance(items, list):
            return []

        jobs: List[JobDescription] = []
        for idx, item in enumerate(items[:30]):
            if not isinstance(item, dict) or not item.get("title"):
                continue
            raw_desc = item.get("description") or ""
            desc = _strip_html(raw_desc)[:550]
            loc = (item.get("location") or "").strip() or "Worldwide"
            if "remote" not in loc.lower():
                loc = f"Remote ({loc})"
            cat = item.get("category_name") or ""
            tags = [cat] if cat else []
            jobs.append(
                JobDescription(
                    id=f"workingnomads-{idx}-{abs(hash(item.get('url', idx))) % 100000}",
                    title=_strip_html(item.get("title") or "Remote Role"),
                    company=item.get("company_name") or "Remote Company",
                    location=loc,
                    description=desc or "Remote opportunity.",
                    requirements=_extract_skills_from_text(f"{item.get('title', '')} {raw_desc}", tags),
                    salary_range=None,
                    employment_type="Full-time",
                    posted_date="Live (WorkingNomads)",
                    apply_url=item.get("url"),
                )
            )
        return jobs

    async def _fetch_arbeitnow(
        self, client: httpx.AsyncClient, remote_only: bool
    ) -> List[JobDescription]:
        """Fetch live tech & business jobs from the free public Arbeitnow JSON API."""
        resp = await client.get("https://www.arbeitnow.com/api/job-board-api")
        resp.raise_for_status()
        items = resp.json().get("data", [])

        jobs: List[JobDescription] = []
        for idx, item in enumerate(items[:80]):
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
                    title=item.get("title") or "Open Role",
                    company=item.get("company_name") or "Company",
                    location=loc,
                    description=desc or "Open role.",
                    requirements=_extract_skills_from_text(raw_desc, item.get("tags")),
                    salary_range=None,
                    employment_type=", ".join(item.get("job_types") or []) or "Full-time",
                    posted_date="Live (Arbeitnow)",
                    apply_url=item.get("url"),
                )
            )
            if len(jobs) >= 25:
                break
        return jobs

    def _filter_jobs(
        self,
        pool: List[JobDescription],
        query: Optional[str],
        location: Optional[str],
        remote_only: bool,
    ) -> List[JobDescription]:
        """Apply consistent keyword, location, and remote filtering across fetched jobs."""
        results = list(pool)

        if remote_only and isinstance(remote_only, bool):
            results = [j for j in results if "remote" in j.location.lower()]

        if location and isinstance(location, str):
            loc_lower = location.lower()
            if loc_lower == "india":
                india_terms = {
                    "india", "bengaluru", "bangalore", "hyderabad", "pune",
                    "mumbai", "gurugram", "gurgaon", "noida", "delhi", "chennai",
                    "apac", "worldwide", "anywhere", "global",
                }
                results = [
                    j for j in results
                    if any(term in j.location.lower() for term in india_terms)
                ]
            else:
                results = [j for j in results if loc_lower in j.location.lower()]

        if query and isinstance(query, str) and query.strip():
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
        candidate_hint: Optional[str] = None,
    ) -> List[JobDescription]:
        """Fetch live jobs exclusively from external APIs (Tier 1 keyed JSearch/Adzuna -> Tier 2 free public feeds)."""
        tier1_query = query or candidate_hint
        cache_key = (query or "", location or "", tier1_query or "", bool(remote_only))
        cached = self._cache.get(cache_key)
        if cached and (time.time() - cached[0]) < self.CACHE_TTL_SECONDS:
            return cached[1]

        live_jobs: List[JobDescription] = []
        try:
            async with httpx.AsyncClient(timeout=5.5, follow_redirects=True) as client:
                # 1. Tier 1: Keyed real-time job APIs (JSearch / Adzuna) if configured
                for fetcher in (self._fetch_jsearch, self._fetch_adzuna):
                    try:
                        fetched = await fetcher(client, tier1_query, location, remote_only)
                        if fetched:
                            live_jobs.extend(fetched)
                    except Exception as exc:
                        logger.warning("Tier 1 job fetcher failed: %s", exc)

                # 2. Tier 2: Free public no-key JSON job feeds concurrently (Jobicy, Remotive, Himalayas, WorkingNomads, Arbeitnow, RemoteOK)
                if len(live_jobs) < 20:
                    tier2_results = await asyncio.gather(
                        self._fetch_jobicy(client, query, location, candidate_hint=candidate_hint),
                        self._fetch_remotive(client, query, candidate_hint),
                        self._fetch_himalayas(client),
                        self._fetch_workingnomads(client),
                        self._fetch_arbeitnow(client, remote_only),
                        self._fetch_remoteok(client),
                        return_exceptions=True,
                    )
                    # Interleave round-robin across boards so no single board (like RemoteOK) dominates
                    valid_batches = [res for res in tier2_results if isinstance(res, list) and res]
                    max_len = max((len(b) for b in valid_batches), default=0)
                    for i in range(max_len):
                        for batch in valid_batches:
                            if i < len(batch):
                                live_jobs.append(batch[i])
        except Exception as exc:
            logger.warning("Live job fetching encountered an error: %s", exc)
            return []

        # Deduplicate across boards by normalized (title, company)
        deduped: List[JobDescription] = []
        seen_keys = set()
        for job in live_jobs:
            k = (job.title.strip().lower(), job.company.strip().lower())
            if k in seen_keys:
                continue
            seen_keys.add(k)
            deduped.append(job)

        filtered_live = self._filter_jobs(deduped, query, location, remote_only)
        if filtered_live:
            self._cache[cache_key] = (time.time(), filtered_live)
            for job in filtered_live:
                self._dynamic_jobs[job.id] = job

        return filtered_live

    async def search_jobs(
        self,
        query: Optional[str] = None,
        location: Optional[str] = None,
        remote_only: bool = False,
        candidate_hint: Optional[str] = None,
    ) -> List[JobDescription]:
        """Fetch live real-world jobs exclusively from the internet (zero hardcoded jobs)."""
        if not settings.enable_live_jobs:
            return []

        clean_query = query if isinstance(query, str) and query.strip() else None
        clean_loc = location if isinstance(location, str) and location.strip() else None
        clean_remote = remote_only if isinstance(remote_only, bool) else False
        clean_hint = candidate_hint if isinstance(candidate_hint, str) and candidate_hint.strip() else None

        live_results = await self._fetch_live_jobs(
            clean_query,
            clean_loc,
            clean_remote,
            candidate_hint=clean_hint,
        )
        return live_results[:120]


job_source_manager = JobSourceManager()
