import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.api.v1.router import api_router
from app.services.embedding_service import EmbeddingsDisabled


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.RUN_OCR_WORKER:
        from app.workers import ocr_worker

        # Show the worker's progress in the server log without touching how other libraries log
        app_log = logging.getLogger("app")
        if not app_log.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
            app_log.addHandler(handler)
            app_log.setLevel(logging.INFO)
            app_log.propagate = False
        # A daemon thread ends with the process; a scan cut off by a restart resumes from its last saved page
        threading.Thread(target=ocr_worker.run, daemon=True, name="ocr-worker").start()
    yield


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)


@app.exception_handler(EmbeddingsDisabled)
def embeddings_disabled(request: Request, exc: EmbeddingsDisabled):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


# Allow your React app to call this backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],   # GET/POST/PUT/DELETE...
    allow_headers=["*"],   # Authorization, Content-Type, etc.
    expose_headers=["X-Paper-Seed", "Content-Disposition"],
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)

@app.get("/")
def root():
    return {"message": "Backend running"}