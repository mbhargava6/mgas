"""
MGAS Vault API — FastAPI application entry point.
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from vault.config import settings  # type: ignore
from vault.database.db import init_db  # type: ignore
from vault.crypto.envelope import init_session  # type: ignore
from vault.routes import ingest, review, decode, audit  # type: ignore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("MGAS Vault starting (env=%s)", settings.mgas_env)
    await init_db()
    init_session()
    logger.info("Vault ready")
    yield
    logger.info("MGAS Vault shutting down")


app = FastAPI(
    title="MGAS Vault API",
    description="Medical Grade Anonymization System — Vault (HIPAA/PHIPA compliant)",
    version="1.0.0",
    lifespan=lifespan,
    # Disable /docs and /redoc in production to reduce attack surface
    docs_url="/docs" if settings.is_dev else None,
    redoc_url="/redoc" if settings.is_dev else None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=(
        ["http://localhost:5173", "http://portal:5173"]
        if settings.is_dev
        else []  # TODO(prod): set explicit allowed origins
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingest.router)
app.include_router(review.router)
app.include_router(decode.router)
app.include_router(audit.router)


@app.get("/health")
async def health():
    return {"status": "ok", "env": settings.mgas_env}
