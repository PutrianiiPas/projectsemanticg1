"""Code Indexing API: register target repositories, inspect the index, search it."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from app.api.deps import get_store
from app.schemas import ReindexRequest, RepositoryCreate, RepositoryOut, SearchRequest
from app.services import analysis as analysis_service
from app.services import repositories as repo_service
from app.store import Store

router = APIRouter(prefix="/api/repositories", tags=["Code Indexing"])


@router.get("", response_model=list[RepositoryOut], summary="List indexed repositories")
def list_repositories(store: Store = Depends(get_store)):
    return store.list_repos()


@router.post("", response_model=RepositoryOut, status_code=201,
             summary="Register and index a repository (local path or Git URL)")
def create_repository(body: RepositoryCreate, store: Store = Depends(get_store)):
    if body.id and store.has_repo(body.id):
        raise HTTPException(409, f"Repository '{body.id}' already exists; use /reindex")
    index = repo_service.create_from_source(
        store, name=body.name, source=body.source, description=body.description,
        branch=body.branch, repo_id=body.id, include_tests=body.include_tests,
        embedding_backend=body.embedding_backend,
    )
    return index.meta


@router.post("/upload", response_model=RepositoryOut, status_code=201,
             summary="Register and index a repository uploaded as a .zip archive")
def upload_repository(
    name: str = Form(...),
    archive: UploadFile = File(..., description="Repository source as .zip"),
    description: str = Form(""),
    include_tests: bool = Form(True),
    store: Store = Depends(get_store),
):
    if not (archive.filename or "").lower().endswith(".zip"):
        raise HTTPException(415, "Only .zip archives are accepted")
    with tempfile.TemporaryDirectory() as tmp:
        zip_path = Path(tmp) / "repo.zip"
        with open(zip_path, "wb") as out:
            shutil.copyfileobj(archive.file, out)
        index = repo_service.create_from_zip(store, name=name, zip_path=zip_path,
                                             description=description, include_tests=include_tests)
    return index.meta


@router.get("/{repo_id}", response_model=RepositoryOut, summary="Repository metadata")
def get_repository(repo_id: str, store: Store = Depends(get_store)):
    return store.get_index(repo_id).meta


@router.post("/{repo_id}/reindex", response_model=RepositoryOut, summary="Rebuild the code index")
def reindex_repository(repo_id: str, body: Optional[ReindexRequest] = None,
                       store: Store = Depends(get_store)):
    body = body or ReindexRequest()
    return repo_service.reindex(store, repo_id, pull=body.pull,
                                embedding_backend=body.embedding_backend).meta


@router.delete("/{repo_id}", status_code=204, summary="Delete a repository and its index")
def delete_repository(repo_id: str, store: Store = Depends(get_store)):
    store.delete_repo(repo_id)


@router.get("/{repo_id}/files", summary="Indexed source files")
def list_files(repo_id: str, store: Store = Depends(get_store)):
    index = store.get_index(repo_id)
    return [
        {"id": f.id, "path": f.path, "name": f.name, "language": f.language, "role": f.role,
         "description": f.description, "lines": f.lines, "chunks": len(f.chunk_ids)}
        for f in index.files
    ]


@router.get("/{repo_id}/chunks", summary="Indexed code chunks (functions, methods, classes ...)")
def list_chunks(repo_id: str, file_id: Optional[str] = Query(None),
                include_code: bool = Query(False), store: Store = Depends(get_store)):
    index = store.get_index(repo_id)
    chunks = [c for c in index.chunks if file_id is None or c.file_id == file_id]
    out = []
    for c in chunks:
        item = {
            "id": c.id, "file_id": c.file_id, "path": c.path, "kind": c.kind, "symbol": c.symbol,
            "qualified_name": c.qualified_name, "start_line": c.start_line, "end_line": c.end_line,
            "signature": c.signature, "doc": c.doc, "terms": c.symbol_terms,
            "numbers": c.numbers, "constants": c.constants,
        }
        if include_code:
            item["code"] = c.code
            item["embedding_text"] = c.dense_text if index.embedder.uses_dense_text else c.lexical_text
        out.append(item)
    return out


@router.post("/{repo_id}/search", summary="Free-text semantic search over the indexed code")
def search_code(repo_id: str, body: SearchRequest, store: Store = Depends(get_store)):
    index = store.get_index(repo_id)
    return {"query": body.query, "embedder": index.embedder.name,
            "results": analysis_service.search(index, body.query, body.top_k)}
