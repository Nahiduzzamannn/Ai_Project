import os
from pathlib import Path
from dotenv import load_dotenv, find_dotenv
from pydantic_settings import BaseSettings

# Load .env from current dir, ancestors, or explicit backend dir
load_dotenv(find_dotenv())
backend_env = Path(__file__).resolve().parents[2] / ".env"
if backend_env.exists():
    load_dotenv(backend_env)

def database_url(url: str) -> str:
    """Hosts such as Neon hand out postgresql:// or postgres://, which SQLAlchemy 2.1 reads as the newer
    psycopg driver; this app installs psycopg2, so name it explicitly."""
    for prefix in ("postgres://", "postgresql://", "postgresql+psycopg://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


class Settings(BaseSettings):
    APP_NAME: str = "AI PDF RAG Backend"
    API_V1_PREFIX: str = "/api/v1"

    # Load from environment with os.getenv for explicit control
    DATABASE_URL: str = database_url(os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg2://postgres:12345@localhost:5432/AI_ML_project"
    ))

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
    def cors_origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def gemini_api_keys(self) -> list[str]:
        if not self.GEMINI_API_KEY:
            return []
        return [k.strip() for k in self.GEMINI_API_KEY.split(",") if k.strip()]

    # Frontend addresses allowed to call this API, comma-separated (the Cloudflare Pages address on a server)
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")

    # false = never load the embedding model (it needs ~1.3 GB RAM): document search, AI chat and chapter
    # question generation answer "503 turned off" and the frontend hides those tabs. Use it on a small server.
    ENABLE_EMBEDDINGS: bool = os.getenv("ENABLE_EMBEDDINGS", "true").strip().lower() not in ("0", "false", "no", "off")

    # true = run the scan worker inside the API process (for hosts with no background workers, e.g. Render free)
    RUN_OCR_WORKER: bool = os.getenv("RUN_OCR_WORKER", "false").strip().lower() in ("1", "true", "yes", "on")

    # One shared password for the whole app. Empty = no login (fine on your own PC, not on a server).
    APP_PASSWORD: str | None = os.getenv("APP_PASSWORD")

    # Where uploaded files are kept: "folder" (the three folders below) or "r2" (Cloudflare R2 / any S3 bucket)
    STORAGE: str = os.getenv("STORAGE", "folder")
    R2_ACCOUNT_ID: str | None = os.getenv("R2_ACCOUNT_ID")
    R2_BUCKET: str | None = os.getenv("R2_BUCKET")
    R2_ACCESS_KEY_ID: str | None = os.getenv("R2_ACCESS_KEY_ID")
    R2_SECRET_ACCESS_KEY: str | None = os.getenv("R2_SECRET_ACCESS_KEY")

    PDF_DIR: str = os.getenv("PDF_DIR", "uploaded_pdfs")  # textbook PDFs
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
