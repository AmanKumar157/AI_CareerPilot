"""Automatic Role & Custom JD Skill Inference Engine powered by all-MiniLM-L6-v2."""

import re
import threading
from typing import Dict, List, Optional, Tuple
from backend.tools.embeddings import (
    cosine_similarity,
    generate_minilm_embeddings,
    get_active_embedding_model_name,
    get_embeddings,
)
from backend.tools.llm_client import generate_json, get_active_llm_info

# Comprehensive cross-domain canonical skill catalog (Tech, Data, Cloud, Product, Business, Banking/Finance, Ops)
SKILL_CATALOG: Dict[str, Tuple[str, str]] = {
    # Software & Web Engineering
    "python": ("Python", "technical"),
    "java": ("Java", "technical"),
    "javascript": ("JavaScript", "technical"),
    "typescript": ("TypeScript", "technical"),
    "c++": ("C++", "technical"),
    "c#": ("C#", "technical"),
    ".net": (".NET", "technical"),
    "golang": ("Go", "technical"),
    "go": ("Go", "technical"),
    "rust": ("Rust", "technical"),
    "kotlin": ("Kotlin", "technical"),
    "android": ("Android SDK", "technical"),
    "swift": ("Swift", "technical"),
    "swiftui": ("SwiftUI", "technical"),
    "xcode": ("Xcode", "tool"),
    "firebase": ("Firebase", "tool"),
    "fastapi": ("FastAPI", "technical"),
    "django": ("Django", "technical"),
    "flask": ("Flask", "technical"),
    "spring boot": ("Spring Boot", "technical"),
    "react": ("React", "technical"),
    "next.js": ("Next.js", "technical"),
    "nextjs": ("Next.js", "technical"),
    "angular": ("Angular", "technical"),
    "vue": ("Vue.js", "technical"),
    "node.js": ("Node.js", "technical"),
    "nodejs": ("Node.js", "technical"),
    "expressjs": ("Express", "technical"),
    "express.js": ("Express", "technical"),
    "express": ("Express", "technical"),
    "reactjs": ("React", "technical"),
    "html": ("HTML5", "technical"),
    "css": ("CSS3", "technical"),
    "tailwind css": ("Tailwind CSS", "technical"),
    "graphql": ("GraphQL", "technical"),
    "rest api": ("REST APIs", "technical"),
    "rest apis": ("REST APIs", "technical"),
    "jwt": ("JWT Authentication", "technical"),
    "jwt authentication": ("JWT Authentication", "technical"),
    "api security": ("API Security", "technical"),
    "grpc": ("gRPC", "technical"),
    "microservices": ("Microservices Architecture", "technical"),
    "system design": ("System Design", "technical"),
    "performance optimization": ("Performance Optimization", "technical"),
    "unit testing": ("Automated Testing", "technical"),
    "selenium": ("Selenium", "tool"),
    "playwright": ("Playwright", "tool"),
    "cypress": ("Cypress", "tool"),
    # Databases & Data Engineering
    "sql": ("SQL", "technical"),
    "postgresql": ("PostgreSQL", "technical"),
    "postgres": ("PostgreSQL", "technical"),
    "mysql": ("MySQL", "technical"),
    "mongodb": ("MongoDB", "technical"),
    "redis": ("Redis", "technical"),
    "snowflake": ("Snowflake", "tool"),
    "spark": ("Apache Spark", "tool"),
    "airflow": ("Apache Airflow", "tool"),
    "kafka": ("Apache Kafka", "tool"),
    "etl": ("ETL Pipelines", "technical"),
    "data warehousing": ("Data Warehousing", "domain"),
    # AI / ML / Data Analytics
    "machine learning": ("Machine Learning", "domain"),
    "deep learning": ("Deep Learning", "domain"),
    "pytorch": ("PyTorch", "domain"),
    "tensorflow": ("TensorFlow", "domain"),
    "scikit-learn": ("Scikit-Learn", "domain"),
    "pandas": ("Pandas", "technical"),
    "numpy": ("NumPy", "technical"),
    "nlp": ("NLP", "domain"),
    "computer vision": ("Computer Vision", "domain"),
    "llm": ("LLM Integration", "domain"),
    "llm prompting": ("LLM Prompting", "domain"),
    "gemini api": ("Gemini API", "domain"),
    "rag": ("RAG Architecture", "domain"),
    "langchain": ("LangChain", "domain"),
    "langgraph": ("LangGraph", "domain"),
    "openai": ("OpenAI API", "domain"),
    "huggingface": ("Hugging Face", "domain"),
    "chromadb": ("ChromaDB", "domain"),
    "pinecone": ("Pinecone", "domain"),
    "data analysis": ("Data Analysis", "domain"),
    "statistics": ("Statistics", "domain"),
    "power bi": ("Power BI", "tool"),
    "tableau": ("Tableau", "tool"),
    "excel": ("Microsoft Excel", "tool"),
    # Cloud & DevOps & Security
    "docker": ("Docker", "tool"),
    "kubernetes": ("Kubernetes", "tool"),
    "aws": ("AWS", "tool"),
    "azure": ("Azure", "tool"),
    "gcp": ("Google Cloud", "tool"),
    "terraform": ("Terraform", "tool"),
    "ci/cd": ("CI/CD Pipelines", "tool"),
    "github actions": ("GitHub Actions", "tool"),
    "jenkins": ("Jenkins", "tool"),
    "linux": ("Linux", "tool"),
    "git": ("Git", "tool"),
    "cybersecurity": ("Cybersecurity", "domain"),
    "siem": ("SIEM Monitoring", "tool"),
    "network security": ("Network Security", "domain"),
    # Banking, Finance, Sales, Business & Management
    "client relationship": ("Client Relationship Management", "soft"),
    "relationship management": ("Relationship Management", "soft"),
    "customer relationship": ("Customer Relationship Management", "soft"),
    "crm": ("CRM Software", "tool"),
    "salesforce": ("Salesforce", "tool"),
    "stakeholder management": ("Stakeholder Management", "soft"),
    "wealth management": ("Wealth Management", "domain"),
    "portfolio management": ("Portfolio Management", "domain"),
    "retail banking": ("Retail Banking", "domain"),
    "corporate banking": ("Corporate Banking", "domain"),
    "financial analysis": ("Financial Analysis", "domain"),
    "financial modeling": ("Financial Modeling", "domain"),
    "credit analysis": ("Credit Analysis", "domain"),
    "risk management": ("Risk Management", "domain"),
    "kyc": ("KYC & AML Compliance", "domain"),
    "compliance": ("Regulatory Compliance", "domain"),
    "cross-selling": ("Cross-Selling & Upselling", "domain"),
    "lead generation": ("Lead Generation", "domain"),
    "account management": ("Account Management", "domain"),
    "b2b sales": ("B2B Sales", "domain"),
    "sales": ("Sales & Business Development", "domain"),
    "negotiation": ("Negotiation", "soft"),
    "communication": ("Communication", "soft"),
    "presentation": ("Presentation Skills", "soft"),
    "project management": ("Project Management", "soft"),
    "product management": ("Product Management", "domain"),
    "product roadmap": ("Product Roadmap & Strategy", "domain"),
    "agile": ("Agile / Scrum", "soft"),
    "scrum": ("Agile / Scrum", "soft"),
    "jira": ("JIRA", "tool"),
    "figma": ("Figma", "tool"),
    "seo": ("SEO & SEM", "domain"),
    "digital marketing": ("Digital Marketing", "domain"),
    "content strategy": ("Content Strategy", "domain"),
    "google analytics": ("Google Analytics", "tool"),
    "talent acquisition": ("Talent Acquisition", "domain"),
    "recruitment": ("End-to-End Recruitment", "domain"),
    "hr operations": ("HR Operations", "domain"),
    "supply chain": ("Supply Chain Management", "domain"),
    "business analysis": ("Business Analysis", "domain"),
    "requirement gathering": ("Requirement Gathering", "domain"),
    "structured problem solving": ("Structured Problem Solving", "soft"),
    "process mapping": ("Process Mapping", "domain"),
    "customer support": ("Customer Support", "domain"),
    "issue resolution": ("Issue Resolution", "domain"),
    "client retention": ("Client Retention", "domain"),
    "documentation": ("Documentation", "soft"),
    "leadership": ("Leadership", "soft"),
    "mentoring": ("Mentorship", "soft"),
}

# Curated role knowledge profiles used when Custom JD provides only a role title or minimal description
ROLE_PROFILES: Dict[str, Dict[str, object]] = {
    "relationship_manager": {
        "description": "Relationship Manager, Client Advisor, Retail Banking, Private Banking, Wealth Management, Customer Portfolio",
        "skills": [
            "Client Relationship Management",
            "Portfolio Management",
            "Cross-Selling & Upselling",
            "Financial Analysis",
            "KYC & AML Compliance",
            "CRM Software",
            "Stakeholder Management",
            "Negotiation",
        ],
    },
    "financial_analyst": {
        "description": "Financial Analyst, Investment Banking, Corporate Finance, FP&A, Budgeting, Valuation",
        "skills": [
            "Financial Analysis",
            "Financial Modeling",
            "Microsoft Excel",
            "Risk Management",
            "SQL",
            "Power BI",
            "Stakeholder Management",
            "Presentation Skills",
        ],
    },
    "business_analyst": {
        "description": "Business Analyst, Requirement Gathering, Process Mapping, Product Operations, KPI Reporting",
        "skills": [
            "Business Analysis",
            "Requirement Gathering",
            "SQL",
            "Microsoft Excel",
            "Power BI",
            "Tableau",
            "Stakeholder Management",
            "Agile / Scrum",
        ],
    },
    "product_manager": {
        "description": "Product Manager, Product Owner, Roadmap Strategy, User Research, Cross-functional Delivery",
        "skills": [
            "Product Management",
            "Product Roadmap & Strategy",
            "Stakeholder Management",
            "Data Analysis",
            "Agile / Scrum",
            "JIRA",
            "Figma",
            "Communication",
        ],
    },
    "sales_executive": {
        "description": "Sales Manager, Business Development Executive, Account Executive, B2B Sales, Revenue Growth",
        "skills": [
            "Sales & Business Development",
            "B2B Sales",
            "Lead Generation",
            "Account Management",
            "CRM Software",
            "Salesforce",
            "Negotiation",
            "Communication",
        ],
    },
    "digital_marketing": {
        "description": "Digital Marketing Manager, SEO Specialist, Growth Marketer, Performance Campaigns, Brand",
        "skills": [
            "Digital Marketing",
            "SEO & SEM",
            "Google Analytics",
            "Content Strategy",
            "CRM Software",
            "Data Analysis",
            "Communication",
        ],
    },
    "hr_recruiter": {
        "description": "HR Executive, Human Resources Manager, Talent Acquisition Specialist, Technical Recruiter",
        "skills": [
            "Talent Acquisition",
            "End-to-End Recruitment",
            "HR Operations",
            "Stakeholder Management",
            "Communication",
            "Negotiation",
            "Microsoft Excel",
        ],
    },
    "software_engineer": {
        "description": "Software Engineer, Software Developer, Application Development, APIs, Testing, Git",
        "skills": [
            "Python",
            "JavaScript",
            "SQL",
            "REST APIs",
            "Git",
            "Docker",
            "System Design",
            "CI/CD Pipelines",
        ],
    },
    "fullstack_engineer": {
        "description": "Full-Stack Developer, Web Application Engineer, React, Next.js, Backend APIs, Databases",
        "skills": [
            "TypeScript",
            "React",
            "Next.js",
            "Python",
            "Node.js",
            "PostgreSQL",
            "REST APIs",
            "Docker",
        ],
    },
    "backend_engineer": {
        "description": "Backend Engineer, Distributed Systems, Microservices, APIs, Caching, Databases",
        "skills": [
            "Python",
            "FastAPI",
            "PostgreSQL",
            "Redis",
            "Microservices Architecture",
            "Docker",
            "REST APIs",
            "System Design",
        ],
    },
    "frontend_engineer": {
        "description": "Frontend Engineer, UI Developer, React, Next.js, TypeScript, Web Performance, CSS",
        "skills": [
            "React",
            "Next.js",
            "TypeScript",
            "JavaScript",
            "Tailwind CSS",
            "REST APIs",
            "Git",
            "Performance Optimization",
        ],
    },
    "ai_ml_engineer": {
        "description": "AI Engineer, Machine Learning Engineer, LLM Applications, RAG, PyTorch, Vector Databases",
        "skills": [
            "Python",
            "PyTorch",
            "Machine Learning",
            "LLM Integration",
            "RAG Architecture",
            "LangGraph",
            "FastAPI",
            "Docker",
        ],
    },
    "data_scientist": {
        "description": "Data Analyst, Data Scientist, Predictive Modeling, BI Dashboards, SQL, Statistics",
        "skills": [
            "Python",
            "SQL",
            "Data Analysis",
            "Statistics",
            "Pandas",
            "Scikit-Learn",
            "Power BI",
            "Tableau",
        ],
    },
    "data_engineer": {
        "description": "Data Engineer, ETL Pipelines, Data Warehousing, Spark, Airflow, Snowflake, SQL",
        "skills": [
            "Python",
            "SQL",
            "ETL Pipelines",
            "Apache Spark",
            "Apache Airflow",
            "Snowflake",
            "AWS",
            "Data Warehousing",
        ],
    },
    "devops_engineer": {
        "description": "DevOps Engineer, Cloud Infrastructure, SRE, Kubernetes, Terraform, AWS, CI/CD",
        "skills": [
            "Docker",
            "Kubernetes",
            "AWS",
            "Terraform",
            "CI/CD Pipelines",
            "Linux",
            "Git",
            "Python",
        ],
    },
    "qa_engineer": {
        "description": "QA Engineer, SDET, Test Automation, Selenium, Playwright, API Testing, Regression",
        "skills": [
            "Automated Testing",
            "Selenium",
            "Playwright",
            "Python",
            "JavaScript",
            "REST APIs",
            "CI/CD Pipelines",
            "SQL",
        ],
    },
    "cybersecurity_analyst": {
        "description": "Cybersecurity Analyst, SOC Analyst, Security Operations, SIEM, Network Security, Risk",
        "skills": [
            "Cybersecurity",
            "Network Security",
            "SIEM Monitoring",
            "Risk Management",
            "Linux",
            "Python",
            "Regulatory Compliance",
        ],
    },
    "customer_success": {
        "description": "Customer Success Associate, Technical Support Specialist, Client Onboarding, Retention, Ticketing, Explaining Concepts",
        "skills": [
            "Client Relationship Management",
            "Customer Support",
            "Issue Resolution",
            "Client Retention",
            "Communication",
            "Documentation",
            "Microsoft Excel",
            "SQL",
            "JIRA",
        ],
    },
    "mobile_developer": {
        "description": "Mobile Developer, Android Developer, iOS Developer, Kotlin, Swift, SwiftUI, Xcode, Mobile Apps",
        "skills": [
            "Kotlin",
            "Android SDK",
            "Swift",
            "SwiftUI",
            "Xcode",
            "Firebase",
            "REST APIs",
            "Git",
        ],
    },
}

_role_lock = threading.Lock()
_cached_role_vecs: Optional[Tuple[str, List[str], List[List[float]]]] = None


def _get_role_profile_embeddings() -> Tuple[str, List[str], List[List[float]]]:
    global _cached_role_vecs
    model_name = get_active_embedding_model_name()
    if _cached_role_vecs is not None and _cached_role_vecs[0] == model_name:
        return _cached_role_vecs

    with _role_lock:
        model_name = get_active_embedding_model_name()
        if _cached_role_vecs is not None and _cached_role_vecs[0] == model_name:
            return _cached_role_vecs

        keys = list(ROLE_PROFILES.keys())
        texts = [f"{k.replace('_', ' ')}: {ROLE_PROFILES[k]['description']}" for k in keys]
        vecs = generate_minilm_embeddings(texts)
        _cached_role_vecs = (model_name, keys, vecs)
        return _cached_role_vecs


def _extract_skills_from_jd_text(text: str) -> List[str]:
    """Extract canonical catalog skills, known aliases, and explicit JD terms."""
    found: List[str] = []
    seen = set()
    lower = text.lower()

    for key, (canon, _) in SKILL_CATALOG.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", lower) and canon.lower() not in seen:
            found.append(canon)
            seen.add(canon.lower())

    # Reverse-resolve common JD aliases (e.g. "node", "github", "crm", "rest api", "jwt")
    canonical_display = {canon.lower(): canon for canon, _ in SKILL_CATALOG.values()}
    for canon_lower, aliases in SKILL_ALIASES.items():
        display = canonical_display.get(canon_lower)
        if not display or canon_lower in seen:
            continue
        if any(_word_boundary_match(alias, lower) for alias in aliases):
            found.append(display)
            seen.add(canon_lower)

    # Extract explicit skills listed after common JD requirement phrases
    phrase_patterns = [
        r"(?:skills|requirements|qualifications|experience\s+(?:with|in)|proficiency\s+in|knowledge\s+of)[:\s]+([^\n.]+)",
    ]
    for pat in phrase_patterns:
        for match in re.finditer(pat, text, re.IGNORECASE):
            segment = match.group(1)
            for item in re.split(r"[,;/|]|\band\b", segment):
                clean = item.strip(" .:-•*")
                words = clean.split()
                if 1 <= len(words) <= 4 and 2 <= len(clean) <= 38:
                    # Skip generic filler words
                    if clean.lower() in {"etc", "more", "years", "degree", "bachelor", "master", "strong", "good", "excellent"}:
                        continue
                    if clean.lower() not in seen:
                        found.append(clean)
                        seen.add(clean.lower())

    return found


async def infer_requirements_for_role(
    title: str,
    description: str = "",
    explicit_reqs: Optional[List[str]] = None,
    max_skills: int = 8,
) -> List[str]:
    """Automatically infer required skills for any role or Custom JD using all-MiniLM-L6-v2.

    If explicit_reqs is provided and non-empty, returns deduplicated items directly.
    Otherwise extracts skills from the JD text AND augments via semantic role-profile matching.
    """
    dedup_explicit: List[str] = []
    seen_exp = set()
    for r in explicit_reqs or []:
        clean_r = (r or "").strip()
        if clean_r and clean_r.lower() not in seen_exp:
            dedup_explicit.append(clean_r)
            seen_exp.add(clean_r.lower())
    if dedup_explicit:
        return dedup_explicit

    acronym_map = {
        "rm": "Relationship Manager",
        "pm": "Product Manager",
        "ba": "Business Analyst",
        "sde": "Software Engineer",
        "swe": "Software Engineer",
        "qa": "QA & Test Automation Engineer",
        "sdet": "QA & Test Automation Engineer",
    }
    norm_title = acronym_map.get(title.strip().lower(), title.strip())
    norm_desc = acronym_map.get(description.strip().lower(), description.strip())
    combined_jd = f"{norm_title}. {norm_desc}".strip()
    if not combined_jd or combined_jd == ".":
        return []

    direct_skills = _extract_skills_from_jd_text(combined_jd)
    if len(direct_skills) < 4 and len(norm_desc.split()) >= 8 and get_active_llm_info()["configured_providers"]:
        extracted = await generate_json(
            prompt=(
                "Extract up to 8 concise required skills/tools mentioned in this job posting as strict JSON.\n"
                f"Job Title: {norm_title}\nDescription: {norm_desc[:1500]}\n"
                'Return JSON: {"skills": ["Skill 1", "Skill 2"]}'
            ),
            temperature=0.1,
            max_tokens=200,
        )
        llm_skills = extracted.get("skills") if isinstance(extracted, dict) else None
        if isinstance(llm_skills, list):
            seen_direct = {s.lower() for s in direct_skills}
            for s in llm_skills:
                clean_s = str(s).strip()
                if 2 <= len(clean_s) <= 40 and clean_s.lower() not in seen_direct:
                    direct_skills.append(clean_s)
                    seen_direct.add(clean_s.lower())

    # Semantic role matching with all-MiniLM-L6-v2 (title weighted higher so JD mentions of Jira/issues don't hijack role type)
    _, role_keys, role_vecs = _get_role_profile_embeddings()
    if norm_title and norm_desc and norm_title.lower() != norm_desc.lower():
        title_vec, jd_vec = await get_embeddings([norm_title, combined_jd])
        scored_roles = sorted(
            (
                (0.60 * cosine_similarity(title_vec, r_vec) + 0.40 * cosine_similarity(jd_vec, r_vec), r_key)
                for r_key, r_vec in zip(role_keys, role_vecs)
            ),
            key=lambda x: x[0],
            reverse=True,
        )
    else:
        jd_vec = (await get_embeddings([combined_jd]))[0]
        scored_roles = sorted(
            ((cosine_similarity(jd_vec, r_vec), r_key) for r_key, r_vec in zip(role_keys, role_vecs)),
            key=lambda x: x[0],
            reverse=True,
        )

    candidate_pool: List[str] = list(direct_skills)
    seen = {s.lower() for s in candidate_pool}

    # Pull skills from top semantically matching role profile(s)
    if scored_roles and scored_roles[0][0] >= 0.30:
        top_score, top_role = scored_roles[0]
        for s in ROLE_PROFILES[top_role]["skills"]:  # type: ignore[index]
            if s.lower() not in seen:
                candidate_pool.append(s)
                seen.add(s.lower())
        # Blend secondary role only if the primary role + direct skills still need padding
        if len(candidate_pool) < max_skills and len(scored_roles) > 1 and scored_roles[1][0] >= max(0.38, top_score - 0.08):
            for s in ROLE_PROFILES[scored_roles[1][1]]["skills"]:  # type: ignore[index]
                if s.lower() not in seen:
                    candidate_pool.append(s)
                    seen.add(s.lower())

    if not candidate_pool:
        return []

    # Rank candidate pool by semantic relevance to the Custom JD, keeping directly mentioned skills prioritized
    skill_vecs = await get_embeddings(candidate_pool)
    direct_set = {s.lower() for s in direct_skills}
    ranked = sorted(
        (
            (
                cosine_similarity(jd_vec, s_vec) + (0.25 if skill.lower() in direct_set else 0.0),
                skill,
            )
            for skill, s_vec in zip(candidate_pool, skill_vecs)
        ),
        key=lambda x: x[0],
        reverse=True,
    )

    return [skill for _, skill in ranked[:max_skills]]


# Explicit synonym/alias pairs for strict word-boundary skill matching (never substring!)
SKILL_ALIASES: Dict[str, List[str]] = {
    "python": ["python3", "py"],
    "javascript": ["js", "ecmascript"],
    "typescript": ["ts"],
    "react": ["reactjs", "react.js"],
    "next.js": ["nextjs"],
    "node.js": ["nodejs", "node"],
    "express": ["expressjs", "express.js"],
    "postgresql": ["postgres"],
    "microsoft excel": ["excel", "ms excel"],
    "crm software": ["crm", "salesforce", "hubspot"],
    "ci/cd pipelines": ["ci/cd", "github actions", "jenkins"],
    "automated testing": ["unit testing", "pytest", "jest", "selenium", "playwright", "cypress"],
    "git": ["git", "github", "gitlab"],
    "rest apis": ["rest", "restful", "rest api"],
    "client relationship management": ["relationship management", "customer relationship", "relationship building"],
    "stakeholder management": ["stakeholder communication", "stakeholder coordination"],
    "communication": ["written & verbal communication", "presentation skills", "communication"],
    "presentation skills": ["presentation", "presentations"],
    "docker & kubernetes": ["docker", "kubernetes"],
    "vector databases": ["chromadb", "pinecone", "weaviate", "faiss", "qdrant"],
    "rag architecture": ["rag", "retrieval-augmented generation", "retrieval augmented"],
    "llm integration": ["llm", "llm prompting", "openai api", "gemini api"],
    "kyc & aml compliance": ["kyc", "aml"],
    "regulatory compliance": ["kyc", "aml", "compliance"],
    "sales & business development": ["sales", "b2b sales", "business development", "sales-driven"],
    "portfolio management": ["portfolio", "portfolios", "wealth management", "retail banking portfolios"],
    "financial analysis": ["finance", "financial", "wealth products"],
}

# Soft / conceptual skills where controlled semantic similarity (>= 0.65) is meaningful
CONCEPTUAL_SKILLS = {
    "client relationship management",
    "relationship management",
    "customer relationship management",
    "stakeholder management",
    "communication",
    "presentation skills",
    "negotiation",
    "leadership",
    "mentorship",
    "structured problem solving",
    "customer support",
    "issue resolution",
    "client retention",
    "cross-selling & upselling",
    "documentation",
    "agile / scrum",
}


def is_conceptual_skill(skill_name: str) -> bool:
    return skill_name.strip().lower() in CONCEPTUAL_SKILLS


def _word_boundary_match(term: str, haystack_lower: str) -> bool:
    clean = term.strip().lower()
    if not clean:
        return False
    # Handle special characters like C++, C#, .NET, CI/CD, Node.js, and prevent ".js" in "node.js" matching "js"
    escaped = re.escape(clean)
    if clean in {"js", "ts", "py"}:
        return bool(re.search(rf"(?<![a-z0-9.]){escaped}(?![a-z0-9.])", haystack_lower))
    return bool(re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", haystack_lower))


def skill_matches_evidence(req: str, candidate_skill_names: List[str], raw_text_lower: str) -> bool:
    """Strictly match a job requirement (including 'X or Y' clauses) against candidate skills/text without substring bugs."""
    # Support OR clauses like "Next.js or React" or "LangChain or LangGraph"
    parts = [p.strip() for p in re.split(r"\s+or\s+|/", req) if p.strip()]
    if len(parts) > 1 and "ci/cd" not in req.lower() and "ui/ux" not in req.lower():
        return any(skill_matches_evidence(p, candidate_skill_names, raw_text_lower) for p in parts)

    req_l = req.strip().lower()
    terms_to_check = [req_l] + SKILL_ALIASES.get(req_l, [])
    skills_joined = " | ".join(candidate_skill_names)

    for term in terms_to_check:
        if _word_boundary_match(term, skills_joined) or _word_boundary_match(term, raw_text_lower):
            return True
    return False

