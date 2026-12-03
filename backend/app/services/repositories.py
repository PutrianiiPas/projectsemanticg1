"""Registering target repositories and (re)building their code index."""

from __future__ import annotations

import logging
from pathlib import Path

from app.indexing.indexer import RepoIndex, build_index, slugify
from app.indexing.repo_source import RepoSourceError, clone_git, extract_zip, is_git_url, resolve_local
from app.store import Store

log = logging.getLogger(__name__)


def _unique_id(store: Store, name: str, requested: str | None) -> str:
    base = slugify(requested or name)
    if requested:
        return base
    candidate, n = base, 2
    while store.has_repo(candidate):
        candidate, n = f"{base}-{n}", n + 1
    return candidate


def create_from_source(store: Store, *, name: str, source: str, description: str = "",
                       branch: str | None = None, repo_id: str | None = None,
                       include_tests: bool = True, embedding_backend: str | None = None) -> RepoIndex:
    """``source`` is a local directory path or a Git URL."""
    rid = _unique_id(store, name, repo_id)
    if is_git_url(source):
        path = clone_git(source, store.source_dir(rid), branch=branch)
    else:
        path = resolve_local(source)
    index = build_index(rid, name, path, description=description, source=source,
                        embedding_backend=embedding_backend, include_tests=include_tests)
    index.meta["branch"] = branch
    index.meta["include_tests"] = include_tests
    store.put_index(index)
    log.info("Indexed %s: %d files, %d chunks", rid, index.meta["file_count"], index.meta["chunk_count"])
    return index


def create_from_zip(store: Store, *, name: str, zip_path: Path, description: str = "",
                    include_tests: bool = True, embedding_backend: str | None = None) -> RepoIndex:
    rid = _unique_id(store, name, None)
    path = extract_zip(zip_path, store.source_dir(rid))
    index = build_index(rid, name, path, description=description, source=f"upload:{zip_path.name}",
                        embedding_backend=embedding_backend, include_tests=include_tests)
    index.meta["include_tests"] = include_tests
    store.put_index(index)
    return index


def reindex(store: Store, repo_id: str, *, pull: bool = True,
            embedding_backend: str | None = None) -> RepoIndex:
    old = store.get_index(repo_id)
    meta = old.meta
    source = meta.get("source", "")
    if pull and is_git_url(source):
        path = clone_git(source, store.source_dir(repo_id), branch=meta.get("branch"))
    else:
        path = Path(meta["source_path"])
        if not path.is_dir():
            raise RepoSourceError(f"Source directory no longer exists: {path}")
    index = build_index(repo_id, meta["name"], path, description=meta.get("description", ""),
                        source=source, embedding_backend=embedding_backend,
                        include_tests=meta.get("include_tests", True))
    index.meta["branch"] = meta.get("branch")
    index.meta["include_tests"] = meta.get("include_tests", True)
    store.put_index(index)
    return index
