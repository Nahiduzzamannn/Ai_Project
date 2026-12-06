import os
from pathlib import Path
from dotenv import load_dotenv, find_dotenv
from pydantic_settings import BaseSettings

# Load .env from current dir, ancestors, or explicit backend dir
load_dotenv(find_dotenv())
backend_env = Path(__file__).resolve().parents[2] / ".env"
if backend_env.exists():
    load_dotenv(backend_env)

class Settings(BaseSettings):
    APP_NAME: str = "AI PDF RAG Backend"
    API_V1_PREFIX: str = "/api/v1"

    # Load from environment with os.getenv for explicit control
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg2://postgres:12345@localhost:5432/AI_ML_project"
    )

    # Local embedding model (fastembed, free, runs on CPU). Must match EMBEDDING_DIM.
    # After changing it, re-index every document: vectors of two models cannot be compared.
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")

    # Elasticsearch (keyword / BM25 search). App falls back to Postgres if it's down.
    ELASTICSEARCH_URL: str = os.getenv("ELASTICSEARCH_URL", "http://localhost:9200")
    ELASTICSEARCH_API_KEY: str | None = os.getenv("ELASTICSEARCH_API_KEY")
    ES_INDEX_PREFIX: str = os.getenv("ES_INDEX_PREFIX", "aiml")

    # AI agent: any OpenAI-compatible API. Default is Groq's free tier.
    LLM_API_KEY: str | None = os.getenv("LLM_API_KEY") or os.getenv("GROQ_API_KEY")
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
    # Max characters of chapter text sent to the LLM (keeps us under free-tier token limits)
    LLM_CONTEXT_CHARS: int = int(os.getenv("LLM_CONTEXT_CHARS", "12000"))

    # Google Gemini Vision API for fast, cloud-based Scan Questions OCR (single key or comma-separated list)
    GEMINI_API_KEY: str | None = os.getenv("GEMINI_API_KEY")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    @property
    def gemini_api_keys(self) -> list[str]:
        if not self.GEMINI_API_KEY:
            return []
        return [k.strip() for k in self.GEMINI_API_KEY.split(",") if k.strip()]

    MEDIA_DIR: str = os.getenv("MEDIA_DIR", "uploaded_media")  # pictures used in questions
    OCR_UPLOAD_DIR: str = os.getenv("OCR_UPLOAD_DIR", "uploaded_ocr")
    OCR_WORKER_POLL_SECONDS: float = float(os.getenv("OCR_WORKER_POLL_SECONDS", "2"))
    OCR_STALE_SECONDS: int = int(os.getenv("OCR_STALE_SECONDS", "900"))
    # Delay between consecutive page OCR calls to strictly respect API rate limits
    OCR_PAGE_DELAY_SECONDS: float = float(os.getenv("OCR_PAGE_DELAY_SECONDS", "10.0"))

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()

EMBEDDING_DIM = 384  # dimension of intfloat/multilingual-e5-small
