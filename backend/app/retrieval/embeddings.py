"""Embedding backends for BPMN changes and code chunks.

Two interchangeable backends share one interface:

* ``SbertEmbedder`` — dense sentence embeddings from a pre-trained transformer
  (sentence-transformers). Default model is multilingual so Indonesian BPMN
  labels and English identifiers land in the same vector space. Needs
  ``pip install sentence-transformers`` and a one-time model download.

* ``TfidfEmbedder`` — sparse TF-IDF vectors over normalised tokens (identifier
  splitting, stemming, ID→EN glossary). Runs fully offline; synonym expansion of
  the query (see ``text.expand_tokens``) gives it a degree of semantic matching.

* ``OllamaEmbedder`` — dense embeddings from a model served by a local Ollama
  server (default ``llama3.2``). Select with ``EMBEDDING_BACKEND=ollama``.

``EMBEDDING_BACKEND=auto`` uses SBERT when the package is importable and falls back
to TF-IDF otherwise. Both return L2-normalised vectors, so cosine similarity is a
dot product.
"""

from __future__ import annotations

import json
import logging
import pickle
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from scipy import sparse

from app.config import settings

log = logging.getLogger(__name__)


class Embedder:
    name: str = "base"
    uses_dense_text: bool = False
    # Cosine values mapped to [0, 1]: (cos - low) / (high - low), clipped.
    calibration: tuple[float, float] = (0.0, 1.0)

    def fit_transform(self, texts: list[str]):
        raise NotImplementedError

    def encode(self, texts: list[str]):
        raise NotImplementedError

    def calibrate(self, cos: np.ndarray) -> np.ndarray:
        low, high = self.calibration
        return np.clip((cos - low) / (high - low), 0.0, 1.0)

    def save(self, directory: Path, vectors) -> None:
        raise NotImplementedError


def cosine_similarity(query_vectors, doc_vectors) -> np.ndarray:
    """(n_queries x n_docs) cosine matrix for L2-normalised dense or sparse inputs."""
    sims = query_vectors @ doc_vectors.T
    if sparse.issparse(sims):
        sims = sims.toarray()
    return np.asarray(sims, dtype=np.float32)


# --------------------------------------------------------------------------- #
# TF-IDF
# --------------------------------------------------------------------------- #

class TfidfEmbedder(Embedder):
    name = "tfidf"
    uses_dense_text = False
    calibration = (0.02, 0.40)

    def __init__(self, vectorizer=None):
        self.vectorizer = vectorizer

    def fit_transform(self, texts: list[str]):
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.vectorizer = TfidfVectorizer(
            analyzer="word", token_pattern=r"\S+", lowercase=False, ngram_range=(1, 2),
            sublinear_tf=True, min_df=1, norm="l2",
        )
        return self.vectorizer.fit_transform(texts).tocsr()

    def encode(self, texts: list[str]):
        return self.vectorizer.transform(texts).tocsr()

    def save(self, directory: Path, vectors) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        with open(directory / "vectorizer.pkl", "wb") as fh:
            pickle.dump(self.vectorizer, fh)
        sparse.save_npz(directory / "vectors.npz", vectors)
        (directory / "embedder.json").write_text(json.dumps({"type": "tfidf"}), encoding="utf-8")


# --------------------------------------------------------------------------- #
# Sentence-Transformers
# --------------------------------------------------------------------------- #

_MODEL_CACHE: dict = {}


class SbertEmbedder(Embedder):
    uses_dense_text = True
    calibration = (0.15, 0.70)

    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or settings.sbert_model
        self.name = f"sbert:{self.model_name}"

    @property
    def model(self):
        if self.model_name not in _MODEL_CACHE:
            from sentence_transformers import SentenceTransformer

            log.info("Loading sentence-transformers model %s", self.model_name)
            _MODEL_CACHE[self.model_name] = SentenceTransformer(self.model_name)
        return _MODEL_CACHE[self.model_name]

    def encode(self, texts: list[str]):
        vecs = self.model.encode(texts, batch_size=32, normalize_embeddings=True,
                                 show_progress_bar=False, convert_to_numpy=True)
        return np.asarray(vecs, dtype=np.float32)

    def fit_transform(self, texts: list[str]):
        return self.encode(texts)

    def save(self, directory: Path, vectors) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        np.save(directory / "vectors.npy", vectors)
        (directory / "embedder.json").write_text(
            json.dumps({"type": "sbert", "model": self.model_name}), encoding="utf-8")


# --------------------------------------------------------------------------- #
# Ollama (Llama and other local models)
# --------------------------------------------------------------------------- #

class OllamaEmbedder(Embedder):
    uses_dense_text = True

    def __init__(self, model_name: str | None = None, url: str | None = None):
        self.model_name = model_name or settings.ollama_model
        self.url = (url or settings.ollama_url).rstrip("/")
        self.name = f"ollama:{self.model_name}"
        self.calibration = (settings.ollama_cos_low, settings.ollama_cos_high)

    def _embed(self, texts: list[str]) -> list[list[float]]:
        payload = json.dumps({"model": self.model_name, "input": texts}).encode("utf-8")
        req = urllib.request.Request(f"{self.url}/api/embed", data=payload,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Cannot reach Ollama at {self.url} ({exc}). Start Ollama and run "
                f"'ollama pull {self.model_name}'."
            ) from exc
        return data["embeddings"]

    def encode(self, texts: list[str]):
        out: list[list[float]] = []
        for i in range(0, len(texts), 16):
            out.extend(self._embed(texts[i:i + 16]))
        vecs = np.asarray(out, dtype=np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        return vecs / np.clip(norms, 1e-12, None)

    def fit_transform(self, texts: list[str]):
        return self.encode(texts)

    def save(self, directory: Path, vectors) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        np.save(directory / "vectors.npy", vectors)
        (directory / "embedder.json").write_text(
            json.dumps({"type": "ollama", "model": self.model_name, "url": self.url}), encoding="utf-8")


# --------------------------------------------------------------------------- #
# Factory
# --------------------------------------------------------------------------- #

def sbert_available() -> bool:
    try:
        import sentence_transformers  # noqa: F401
        return True
    except Exception:
        return False


def create_embedder(backend: str | None = None) -> Embedder:
    backend = (backend or settings.embedding_backend).lower()
    if backend == "ollama":
        emb = OllamaEmbedder()
        emb.encode(["ping"])  # fail early if Ollama or the model is unavailable
        return emb
    if backend == "sbert" or (backend == "auto" and sbert_available()):
        try:
            emb = SbertEmbedder()
            emb.model  # fail early if the model cannot be loaded
            return emb
        except Exception as exc:  # pragma: no cover - depends on environment
            if backend == "sbert":
                raise
            log.warning("sentence-transformers unavailable (%s); falling back to TF-IDF", exc)
    return TfidfEmbedder()


def load_embedder(directory: Path):
    info = json.loads((directory / "embedder.json").read_text(encoding="utf-8"))
    if info["type"] == "tfidf":
        with open(directory / "vectorizer.pkl", "rb") as fh:
            vectorizer = pickle.load(fh)  # our own file, written by save()
        return TfidfEmbedder(vectorizer), sparse.load_npz(directory / "vectors.npz").tocsr()
    if info["type"] == "ollama":
        return OllamaEmbedder(info.get("model"), info.get("url")), np.load(directory / "vectors.npy")
    emb = SbertEmbedder(info.get("model"))
    return emb, np.load(directory / "vectors.npy")
