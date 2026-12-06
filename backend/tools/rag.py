"""RAG Knowledge Base Engine for ATS Optimization and Resume Best Practices."""

import os
import re
import math
import threading
from typing import List, Dict, Any, Optional, Tuple
from backend.tools.embeddings import (
    cosine_similarity,
    generate_minilm_embeddings,
    get_active_embedding_model_name,
)

# Pre-defined curated ATS rules in case directory is missing or on fresh install
DEFAULT_ATS_RULES = [
    {
        "id": "ats_layout_single_column",
        "category": "layout",
        "title": "Standard Single-Column Layout",
        "rule": "Use standard single-column layouts for maximum parser compatibility. Avoid tables, multi-column text boxes, and non-standard graphics.",
        "weight": 15
    },
    {
        "id": "ats_clear_headings",
        "category": "structure",
        "title": "Standard Section Headings",
        "rule": "Use standard section headings: Professional Summary, Core Competencies/Technical Skills, Experience, Education. Do not invent non-standard headers.",
        "weight": 10
    },
    {
        "id": "ats_contact_info",
        "category": "contact",
        "title": "Parseable Contact Information",
        "rule": "Place email address, phone number, and location in body text rather than headers or footers, so ATS parsers reliably extract candidate identity.",
        "weight": 10
    },
    {
        "id": "star_xyz_formula",
        "category": "impact",
        "title": "Google XYZ Impact Formula",
        "rule": "Every bullet should follow the Google XYZ formula: 'Accomplished [X] as measured by [Y], by doing [Z]'. Include numerical metrics (% improvements, volume, latency).",
        "weight": 25
    },
    {
        "id": "action_verbs_strong",
        "category": "verbiage",
        "title": "Strong Action Verbs",
        "rule": "Begin each bullet with a strong action verb (Architected, Spearheaded, Engineered, Automated, Streamlined) rather than passive verbs (Worked on, Assisted, Helped with).",
        "weight": 20
    },
    {
        "id": "keyword_contextual_density",
        "category": "skills",
        "title": "Contextual Skill Mention",
        "rule": "Mention primary technologies and domain keywords from the target job description both in the skills section and contextualized inside actual experience bullets.",
        "weight": 20
    }
]

STRONG_ACTION_VERBS = {
    # Engineering & Technical
    "architected", "spearheaded", "engineered", "built", "designed", "deployed",
    "developed", "automated", "optimized", "implemented", "scaled", "orchestrated",
    "led", "reduced", "increased", "accelerated", "streamlined", "eliminated",
    "refactored", "integrated", "benchmarked", "mentored", "delivered", "transformed",
    "championed", "formulated", "pioneered", "maximized", "minimized", "enhanced",
    # Business, Finance, Banking, Sales, PM & Operations
    "managed", "advised", "negotiated", "closed", "generated", "retained",
    "onboarded", "coordinated", "executed", "analyzed", "audited", "forecasted",
    "resolved", "trained", "supervised", "secured", "exceeded", "expanded",
    "launched", "collaborated", "presented", "standardized", "structured", "evaluated",
    "cultivated", "drove", "achieved", "authored", "consolidated", "established",
    "directed", "facilitated", "guided", "improved", "initiated", "modernized",
    "owned", "partnered", "planned", "prioritized", "produced", "strengthened",
    "identified", "turned", "protected", "added", "created", "shipped",
    "tracked", "tested", "mapped", "documented", "compiled", "investigated",
    "verified", "validated", "customized", "prepared", "conducted", "earned",
}

WEAK_VERBS = {
    "worked on", "assisted with", "assisted", "helped", "helped with", "handled",
    "responsible for", "participated in", "supported", "involved in", "did", "made",
    "tasked with", "duties included",
}


class ATSKnowledgeBase:
    """Retrieval-Augmented Generation Knowledge Base for ATS benchmarks."""

    def __init__(self, data_dir: Optional[str] = None):
        self.rules: List[Dict[str, Any]] = []
        self._rule_lock = threading.Lock()
        self._cached_rule_embeddings: Optional[Tuple[str, List[List[float]]]] = None
        if not data_dir:
            base_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            data_dir = os.path.join(base_dir, "data", "resume_best_practices")
        self.data_dir = data_dir
        self.load_rules()

    def load_rules(self):
        """Loads and parses rules from the markdown documentation or defaults."""
        self.rules = list(DEFAULT_ATS_RULES)
        self._cached_rule_embeddings = None
        if os.path.exists(self.data_dir):
            for filename in os.listdir(self.data_dir):
                if filename.endswith(".md"):
                    file_path = os.path.join(self.data_dir, filename)
                    try:
                        with open(file_path, "r", encoding="utf-8") as f:
                            content = f.read()
                            chunks = re.split(r"\n##\s+", content)
                            for idx, chunk in enumerate(chunks):
                                if not chunk.strip():
                                    continue
                                lines = chunk.strip().split("\n")
                                heading = lines[0].strip("# ")
                                body = "\n".join(lines[1:]).strip()
                                self.rules.append({
                                    "id": f"{filename}_{idx}",
                                    "category": "guide",
                                    "title": heading,
                                    "rule": body,
                                    "weight": 10
                                })
                    except Exception:
                        pass

    def _get_rule_embeddings(self) -> List[List[float]]:
        model_name = get_active_embedding_model_name()
        if self._cached_rule_embeddings and self._cached_rule_embeddings[0] == model_name:
            return self._cached_rule_embeddings[1]
        with self._rule_lock:
            model_name = get_active_embedding_model_name()
            if self._cached_rule_embeddings and self._cached_rule_embeddings[0] == model_name:
                return self._cached_rule_embeddings[1]
            texts = [f"{r['title']}. {r['rule']}" for r in self.rules]
            vecs = generate_minilm_embeddings(texts)
            self._cached_rule_embeddings = (model_name, vecs)
            return vecs

    def retrieve_relevant_rules(self, query: str, top_k: int = 4) -> List[Dict[str, Any]]:
        """Semantic retrieval for ATS rules powered by all-MiniLM-L6-v2 (with token fallback)."""
        if not self.rules:
            return []
        try:
            rule_vecs = self._get_rule_embeddings()
            query_vec = generate_minilm_embeddings([query])[0]
            scored_rules = [
                (cosine_similarity(query_vec, r_vec), rule)
                for rule, r_vec in zip(self.rules, rule_vecs)
            ]
            scored_rules.sort(key=lambda x: x[0], reverse=True)
            return [item[1] for item in scored_rules[:top_k]]
        except Exception:
            query_tokens = set(re.findall(r"\w+", query.lower()))
            scored_rules = []
            for rule in self.rules:
                rule_text = f"{rule['title']} {rule['rule']}".lower()
                rule_tokens = set(re.findall(r"\w+", rule_text))
                overlap = len(query_tokens.intersection(rule_tokens))
                score = overlap / (math.sqrt(len(query_tokens) + 1) * math.sqrt(len(rule_tokens) + 1))
                scored_rules.append((score, rule))
            scored_rules.sort(key=lambda x: x[0], reverse=True)
            return [item[1] for item in scored_rules[:top_k]]

    def analyze_action_verbs(self, bullets: List[str]) -> Dict[str, Any]:
        """Calculates action verb score and flags weak verbs across all industries."""
        if not bullets:
            return {"score": 55, "strong_count": 0, "weak_count": 0, "weak_examples": []}

        strong_count = 0
        weak_count = 0
        weak_examples = []
        adverb_prefix = re.compile(r"^(?:successfully|effectively|proactively|consistently|actively)\s+", re.I)

        for bullet in bullets:
            b_clean = adverb_prefix.sub("", bullet.strip()).lower()
            words = b_clean.split()
            first_word = re.sub(r"[^a-z]", "", words[0]) if words else ""

            is_weak = False
            for weak in WEAK_VERBS:
                if b_clean.startswith(weak):
                    weak_count += 1
                    weak_examples.append(bullet)
                    is_weak = True
                    break

            if not is_weak and first_word in STRONG_ACTION_VERBS:
                strong_count += 1

        total = len(bullets)
        ratio = (strong_count - (weak_count * 1.5)) / max(total, 1)
        score = int(max(30, min(100, 60 + ratio * 40)))

        return {
            "score": score,
            "strong_count": strong_count,
            "weak_count": weak_count,
            "weak_examples": weak_examples[:3]
        }

    def analyze_impact_metrics(self, bullets: List[str]) -> Dict[str, Any]:
        """Detects whether bullets have quantifiable numbers, currency, scale, or business metrics."""
        if not bullets:
            return {"score": 50, "metric_bullets_count": 0, "total_bullets": 0, "unquantified": []}

        metric_pattern = re.compile(
            r"("
            r"\d+(?:\.\d+)?%"
            r"|[₹$€£]\s*\d+(?:,\d+)*(?:\.\d+)?"
            r"|\b(?:INR|USD|EUR)\s*\d+(?:,\d+)*(?:\.\d+)?"
            r"|\b\d+(?:\.\d+)?\s*(?:LPA|Cr|Crores?|Lakhs?)\b"
            r"|\b\d+(?:\.\d+)?[xX]\b"
            r"|\b\d+[kKmMbB]\+?"
            r"|\b\d+\+?\s*(?:users|clients|customers|accounts|transactions|deals|leads|tickets|events|rps|ms|seconds|minutes|hours|days|weeks|months|team members|engineers|employees|projects|candidates|students|patients|stores|branches)"
            r"|\b(?:CSAT|NPS|SLA|ROI|ARR|MRR)\b.{0,12}\d+"
            r")",
            re.IGNORECASE,
        )

        metric_count = 0
        unquantified = []

        for b in bullets:
            if metric_pattern.search(b):
                metric_count += 1
            elif len(b.split()) > 4:
                unquantified.append(b)

        ratio = metric_count / max(len(bullets), 1)
        score = int(max(35, min(100, 45 + ratio * 55)))

        return {
            "score": score,
            "metric_bullets_count": metric_count,
            "total_bullets": len(bullets),
            "unquantified": unquantified
        }


ats_knowledge_base = ATSKnowledgeBase()
