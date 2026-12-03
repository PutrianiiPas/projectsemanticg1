"""Application settings, read from environment variables (all optional)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _env_list(name: str, default: str) -> list[str]:
    return [item.strip() for item in os.getenv(name, default).split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    # Where indexes, cloned repositories and analysis results are stored.
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", BACKEND_DIR / "data")))

    # default "ollama" -> Llama via Ollama (TF-IDF is no longer the default)
    # "auto"  -> sentence-transformers if installed, otherwise TF-IDF
    # "sbert" -> force sentence-transformers
    # "tfidf" -> force TF-IDF (offline, no model download)
    # "ollama" -> Llama (or any model) served by a local Ollama server
    embedding_backend: str = os.getenv("EMBEDDING_BACKEND", "ollama").lower()
    sbert_model: str = os.getenv(
        "SBERT_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    )

    # Ollama (used when EMBEDDING_BACKEND=ollama)
    ollama_url: str = os.getenv("OLLAMA_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2")
    # Cosine range mapped to relevance 0..1 for Ollama embeddings (tune per model).
    ollama_cos_low: float = float(os.getenv("OLLAMA_COS_LOW", "0.20"))
    ollama_cos_high: float = float(os.getenv("OLLAMA_COS_HIGH", "0.80"))

    # Hybrid score weights: final = w_semantic * semantic + w_lexical * lexical
    weight_semantic: float = float(os.getenv("WEIGHT_SEMANTIC", "0.6"))
    weight_lexical: float = float(os.getenv("WEIGHT_LEXICAL", "0.4"))

    # Files/chunks below this relevance (0-100) are not reported as affected.
    min_relevance: int = int(os.getenv("MIN_RELEVANCE", "35"))
    top_k_chunks_per_change: int = int(os.getenv("TOP_K_CHUNKS", "5"))
    max_affected_files: int = int(os.getenv("MAX_AFFECTED_FILES", "15"))

    max_upload_bytes: int = int(os.getenv("MAX_UPLOAD_BYTES", str(5 * 1024 * 1024)))
    max_file_bytes_to_index: int = int(os.getenv("MAX_FILE_BYTES", str(400 * 1024)))

    cors_origins: list[str] = field(
        default_factory=lambda: _env_list("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    )

    # Index this repository automatically on startup (demo convenience).
    sample_repo_path: Path = field(
        default_factory=lambda: Path(
            os.getenv("SAMPLE_REPO_PATH", BACKEND_DIR / "samples" / "repos" / "ecommerce-management-system")
        )
    )
    auto_index_sample: bool = os.getenv("AUTO_INDEX_SAMPLE", "true").lower() in {"1", "true", "yes"}


settings = Settings()
