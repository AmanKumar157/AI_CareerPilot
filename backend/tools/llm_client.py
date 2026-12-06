"""Unified Free-Tier Async LLM Client (Google Gemini, Groq, and xAI Grok).

Uses lightweight async `httpx` REST requests so the backend runs with zero
additional proprietary SDK dependencies and falls back cleanly to local
all-MiniLM-L6-v2 + deterministic engines whenever no API key is configured.
"""

import json
import logging
import re
from typing import Any, Dict, List, Optional, Tuple
import httpx
from backend.core.config import get_settings

logger = logging.getLogger(__name__)

PLACEHOLDER_KEYS = {
    "",
    "your_gemini_api_key_here",
    "your_groq_api_key_here",
    "your_grok_api_key_here",
    "your_openai_api_key_here",
    "your_anthropic_api_key_here",
}


def _is_valid_key(val: Optional[str]) -> bool:
    return bool(val and val.strip() and val.strip() not in PLACEHOLDER_KEYS)


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _resolve_provider_order() -> List[Tuple[str, str, str]]:
    """Return ordered list of (provider_name, api_key, model) pairs ready for use."""
    settings = get_settings()
    pref = (settings.llm_provider or "auto").strip().lower()

    candidates: Dict[str, Tuple[str, str]] = {}
    if _is_valid_key(settings.groq_api_key):
        candidates["groq"] = (settings.groq_api_key.strip(), settings.groq_model)
    if _is_valid_key(settings.gemini_api_key):
        candidates["gemini"] = (settings.gemini_api_key.strip(), settings.gemini_model)
    if _is_valid_key(settings.grok_api_key):
        grok_key = settings.grok_api_key.strip()
        # Treat Groq keys (`gsk_...`) pasted into GROK_API_KEY cleanly alongside xAI (`xai-...`)
        if grok_key.startswith("gsk_") and "groq" not in candidates:
            candidates["groq"] = (grok_key, settings.groq_model)
        else:
            candidates["grok"] = (grok_key, settings.grok_model)

    if pref in candidates:
        ordered_names = [pref] + [k for k in ("groq", "gemini", "grok") if k != pref and k in candidates]
    else:
        ordered_names = [k for k in ("groq", "gemini", "grok") if k in candidates]

    return [(name, candidates[name][0], candidates[name][1]) for name in ordered_names]


def get_active_llm_info() -> Dict[str, Any]:
    """Return non-sensitive metadata describing which free LLM / embedding models are active."""
    from backend.tools.embeddings import get_active_embedding_model_name

    providers = _resolve_provider_order()
    return {
        "embedding_model": get_active_embedding_model_name(),
        "llm_provider": providers[0][0] if providers else "local-deterministic",
        "llm_model": providers[0][2] if providers else "all-MiniLM-L6-v2 + rule-engine",
        "configured_providers": [p[0] for p in providers],
    }


async def _call_gemini(
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str = "",
    temperature: float = 0.3,
    max_tokens: int = 550,
    json_mode: bool = False,
    timeout: float = 10.0,
) -> Optional[str]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    gen_cfg: Dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": max_tokens,
    }
    if json_mode:
        gen_cfg["responseMimeType"] = "application/json"

    payload: Dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": gen_cfg,
    }
    if system_prompt.strip():
        payload["systemInstruction"] = {"parts": [{"text": system_prompt.strip()}]}

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, params={"key": api_key}, json=payload)
        resp.raise_for_status()
        data = resp.json()

    candidates = data.get("candidates") or []
    if not candidates:
        return None
    parts = ((candidates[0].get("content") or {}).get("parts")) or []
    text = "".join(str(p.get("text") or "") for p in parts).strip()
    return text or None


async def _call_openai_compatible(
    base_url: str,
    api_key: str,
    model: str,
    prompt: str,
    system_prompt: str = "",
    temperature: float = 0.3,
    max_tokens: int = 550,
    json_mode: bool = False,
    timeout: float = 10.0,
) -> Optional[str]:
    messages = []
    if system_prompt.strip():
        messages.append({"role": "system", "content": system_prompt.strip()})
    messages.append({"role": "user", "content": prompt})

    payload: Dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(base_url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()

    choices = data.get("choices") or []
    if not choices:
        return None
    content = ((choices[0].get("message") or {}).get("content")) or ""
    return str(content).strip() or None


async def generate_text(
    prompt: str,
    system_prompt: str = "",
    temperature: float = 0.35,
    max_tokens: int = 550,
    timeout: float = 10.0,
) -> Optional[str]:
    """Generate text via configured free provider (Groq / Gemini / Grok), returning None if unconfigured/failed."""
    providers = _resolve_provider_order()
    for provider, api_key, model in providers:
        try:
            if provider == "gemini":
                out = await _call_gemini(
                    api_key=api_key,
                    model=model,
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=False,
                    timeout=timeout,
                )
            elif provider == "groq":
                out = await _call_openai_compatible(
                    base_url="https://api.groq.com/openai/v1/chat/completions",
                    api_key=api_key,
                    model=model,
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=False,
                    timeout=timeout,
                )
            else:  # xAI Grok
                out = await _call_openai_compatible(
                    base_url="https://api.x.ai/v1/chat/completions",
                    api_key=api_key,
                    model=model,
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=False,
                    timeout=timeout,
                )
            if out:
                return out
        except Exception as exc:
            logger.warning("LLM provider '%s' failed; trying next fallback: %s", provider, exc)
            continue
    return None


async def generate_json(
    prompt: str,
    system_prompt: str = "",
    temperature: float = 0.2,
    max_tokens: int = 700,
    timeout: float = 10.0,
) -> Optional[Any]:
    """Generate and parse strict JSON via Gemini / Groq / Grok, returning None on fallback."""
    providers = _resolve_provider_order()
    for provider, api_key, model in providers:
        try:
            if provider == "gemini":
                raw = await _call_gemini(
                    api_key=api_key,
                    model=model,
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=True,
                    timeout=timeout,
                )
            elif provider == "groq":
                raw = await _call_openai_compatible(
                    base_url="https://api.groq.com/openai/v1/chat/completions",
                    api_key=api_key,
                    model=model,
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=True,
                    timeout=timeout,
                )
            else:
                raw = await _call_openai_compatible(
                    base_url="https://api.x.ai/v1/chat/completions",
                    api_key=api_key,
                    model=model,
                    prompt=prompt,
                    system_prompt=system_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    json_mode=True,
                    timeout=timeout,
                )
            if raw:
                return json.loads(_strip_json_fences(raw))
        except Exception as exc:
            logger.warning("LLM JSON provider '%s' failed; trying next fallback: %s", provider, exc)
            continue
    return None

