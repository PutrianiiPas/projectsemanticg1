"""File-based persistence for repository indexes and analysis results.

data/
  repos/<repo_id>/index/...        code index (see indexing.indexer)
  repos/<repo_id>/source/...       cloned or extracted source (git / zip sources only)
  analyses/<run_id>.json           analysis result
  analyses/<run_id>/previous.bpmn  uploaded inputs (kept so an analysis can be re-run)
  analyses/<run_id>/updated.bpmn
"""

from __future__ import annotations

import json
import re
import shutil
import threading
from pathlib import Path

from app.config import settings
from app.indexing.indexer import RepoIndex, load_index, save_index

_SAFE_ID = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")


class NotFound(Exception):
    pass


def _check_id(value: str) -> str:
    if not _SAFE_ID.match(value or ""):
        raise NotFound(value)
    return value


class Store:
    def __init__(self, data_dir: Path | None = None):
        self.data_dir = Path(data_dir or settings.data_dir)
        self.repos_dir = self.data_dir / "repos"
        self.analyses_dir = self.data_dir / "analyses"
        self.repos_dir.mkdir(parents=True, exist_ok=True)
        self.analyses_dir.mkdir(parents=True, exist_ok=True)
        self._indexes: dict[str, RepoIndex] = {}
        self._analyses: dict[str, dict] = {}
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ repos
    def repo_dir(self, repo_id: str) -> Path:
        return self.repos_dir / _check_id(repo_id)

    def source_dir(self, repo_id: str) -> Path:
        return self.repo_dir(repo_id) / "source"

    def list_repos(self) -> list[dict]:
        out = []
        for meta_file in sorted(self.repos_dir.glob("*/index/meta.json")):
            try:
                out.append(json.loads(meta_file.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError):
                continue
        return sorted(out, key=lambda m: m.get("indexed_at", ""), reverse=True)

    def has_repo(self, repo_id: str) -> bool:
        return (self.repo_dir(repo_id) / "index" / "meta.json").exists()

    def get_index(self, repo_id: str) -> RepoIndex:
        with self._lock:
            if repo_id in self._indexes:
                return self._indexes[repo_id]
            if not self.has_repo(repo_id):
                raise NotFound(f"Repository '{repo_id}' not found")
            index = load_index(self.repo_dir(repo_id) / "index")
            self._indexes[repo_id] = index
            return index

    def put_index(self, index: RepoIndex) -> None:
        with self._lock:
            save_index(index, self.repo_dir(index.meta["id"]) / "index")
            self._indexes[index.meta["id"]] = index

    def delete_repo(self, repo_id: str) -> None:
        with self._lock:
            if not self.has_repo(repo_id):
                raise NotFound(f"Repository '{repo_id}' not found")
            self._indexes.pop(repo_id, None)
            shutil.rmtree(self.repo_dir(repo_id), ignore_errors=True)

    def default_repo_id(self) -> str | None:
        repos = self.list_repos()
        return repos[0]["id"] if repos else None

    # -------------------------------------------------------------- analyses
    def save_analysis(self, analysis: dict, previous: bytes, updated: bytes) -> None:
        run_id = _check_id(analysis["id"])
        with self._lock:
            inputs = self.analyses_dir / run_id
            inputs.mkdir(parents=True, exist_ok=True)
            (inputs / "previous.bpmn").write_bytes(previous)
            (inputs / "updated.bpmn").write_bytes(updated)
            (self.analyses_dir / f"{run_id}.json").write_text(json.dumps(analysis), encoding="utf-8")
            self._analyses[run_id] = analysis

    def get_analysis(self, run_id: str) -> dict:
        _check_id(run_id)
        with self._lock:
            if run_id in self._analyses:
                return self._analyses[run_id]
            path = self.analyses_dir / f"{run_id}.json"
            if not path.exists():
                raise NotFound(f"Analysis '{run_id}' not found")
            analysis = json.loads(path.read_text(encoding="utf-8"))
            self._analyses[run_id] = analysis
            return analysis

    def get_analysis_inputs(self, run_id: str) -> tuple[bytes, bytes]:
        inputs = self.analyses_dir / _check_id(run_id)
        try:
            return (inputs / "previous.bpmn").read_bytes(), (inputs / "updated.bpmn").read_bytes()
        except OSError as exc:
            raise NotFound(f"Inputs for analysis '{run_id}' not found") from exc

    def list_analyses(self, repo_id: str | None = None) -> list[dict]:
        out = []
        for path in self.analyses_dir.glob("*.json"):
            try:
                a = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if repo_id and a["repository"]["id"] != repo_id:
                continue
            out.append({
                "id": a["id"], "created_at": a["created_at"], "repository": a["repository"]["name"],
                "repository_id": a["repository"]["id"], "inputs": a["inputs"], "summary": a["summary"],
            })
        return sorted(out, key=lambda a: a["created_at"], reverse=True)
