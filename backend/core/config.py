import os
from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="allow")
    
    app_name: str = "AI Career Co-Pilot API"
    app_version: str = "0.1.0"
    debug: bool = True
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: List[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    
    # Free-Tier LLM & Local Embedding Providers (automatic fallback to local rules when keys are empty)
    llm_provider: str = "auto"  # "auto" | "groq" | "gemini" | "grok"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    grok_api_key: str = ""
    grok_model: str = "grok-3-mini"
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    resume_similarity_threshold: float = 0.28
    resume_margin_threshold: float = 0.03

    # Live Job Board API keys (optional Tier 1 JSearch/Adzuna; Tier 2 falls back to public live feeds Jobicy/RemoteOK/Himalayas/Remotive/Arbeitnow)
    rapidapi_key: str = ""
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    enable_live_jobs: bool = True
    default_job_country: str = "in"
    
    # Storage / DB Paths
    chroma_db_dir: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "chroma")

@lru_cache()
def get_settings() -> Settings:
    return Settings()
