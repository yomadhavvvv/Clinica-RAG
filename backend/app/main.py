import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import init_db
from app.demo_limits import DemoLimits
from app.rag.embeddings import get_embedder
from app.routers import auth, chats, documents, query, system

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("clinicarag")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    init_db()
    if settings.onnx_model_dir is not None:
        get_embedder().embed(["ClinicaRAG readiness check"])
    elif settings.preload_models:
        try:
            get_embedder()
            logger.info("Embedding model loaded")
        except Exception:
            # Keep serving; upload/query endpoints return 503 until the model can load
            logger.exception("Could not load the embedding model at startup")
    yield


app = FastAPI(
    title="ClinicaRAG API",
    description="Retrieval-augmented question answering over uploaded medical documents.",
    version="0.1.0",
    lifespan=lifespan,
)

if get_settings().public_demo:
    app.add_middleware(DemoLimits, max_upload_bytes=get_settings().max_upload_mb * 1024 * 1024)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_credentials=True,  # the session cookie
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Total-Count"],
)

app.include_router(system.router)
app.include_router(auth.router)
app.include_router(chats.router)
app.include_router(documents.router)
app.include_router(query.router)

if (frontend_dist := get_settings().frontend_dist) is not None:
    @app.get("/", include_in_schema=False)
    def frontend():
        return FileResponse(frontend_dist / "index.html", headers={"Cache-Control": "no-cache"})

    app.mount("/assets", StaticFiles(directory=frontend_dist / "assets"), name="assets")

    @app.get("/healthz", include_in_schema=False)
    def deployment_health():
        # Startup checks Postgres and embeddings. Recurring host probes can now leave Postgres idle.
        return {"status": "ok"}

    @app.get("/demo-sample.txt", include_in_schema=False)
    def demo_sample():
        return FileResponse(frontend_dist / "demo-sample.txt", media_type="text/plain")

    @app.get("/demo-sample.pdf", include_in_schema=False)
    def demo_sample_pdf():
        return FileResponse(frontend_dist / "demo-sample.pdf", media_type="application/pdf")
