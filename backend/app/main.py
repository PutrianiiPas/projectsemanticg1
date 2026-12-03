"""FastAPI application entry point.

Run:  uvicorn app.main:app --reload --port 8000
Docs: http://localhost:8000/docs
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import analyses, repositories
from app.bpmn.parser import BpmnParseError
from app.config import settings
from app.indexing.repo_source import RepoSourceError
from app.retrieval.embeddings import sbert_available
from app.schemas import HealthOut
from app.services.repositories import create_from_source
from app.store import NotFound, Store

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bpmn-impact")

SAMPLE_REPO_ID = "ecommerce-management-system"


def bootstrap_sample(store: Store) -> None:
    """Index the bundled sample repository on first start so the demo works out of the box."""
    if not settings.auto_index_sample or store.list_repos():
        return
    if not settings.sample_repo_path.is_dir():
        log.warning("Sample repository not found at %s", settings.sample_repo_path)
        return
    log.info("Indexing sample repository %s ...", settings.sample_repo_path)
    create_from_source(
        store, name="E-Commerce Management System", source=str(settings.sample_repo_path),
        description="A web application for managing orders and inventory", repo_id=SAMPLE_REPO_ID,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    store = Store()
    app.state.store = store
    try:
        bootstrap_sample(store)
    except Exception:  # never block startup because of the demo repository
        log.exception("Could not index the sample repository")
    yield


app = FastAPI(
    title="BPMN Change Impact Mapping — Semantic Retrieval API",
    version=__version__,
    description=(
        "Indexes a target repository's source code, detects changes between two BPMN versions, "
        "and retrieves the source code most likely affected by each change using semantic "
        "similarity, with relevance scores and retrieval explanations."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.exception_handler(NotFound)
async def _not_found(_: Request, exc: NotFound):
    return JSONResponse(status_code=404, content={"detail": str(exc) or "Not found"})


@app.exception_handler(BpmnParseError)
async def _bad_bpmn(_: Request, exc: BpmnParseError):
    return JSONResponse(status_code=422, content={"detail": f"Invalid BPMN: {exc}"})


@app.exception_handler(RepoSourceError)
async def _bad_source(_: Request, exc: RepoSourceError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(ValueError)
async def _value_error(_: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/api/health", response_model=HealthOut, tags=["System"])
def health(request: Request):
    return {
        "status": "ok",
        "version": __version__,
        "embedding_backend": settings.embedding_backend,
        "sbert_available": sbert_available(),
        "repositories": len(request.app.state.store.list_repos()),
    }


app.include_router(repositories.router)
app.include_router(analyses.router)
