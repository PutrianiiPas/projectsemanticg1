"""Code indexing: walk a repository, extract code chunks, build their text
representations and embed them.

The resulting :class:`RepoIndex` is persisted under ``data/repos/<repo_id>/``:

    meta.json      repository metadata + index statistics
    files.json     one record per indexed source file
    chunks.json    one record per code chunk (function / method / class / handler ...)
    embedder/      fitted embedder state + chunk vectors
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.indexing.extractors import LANGUAGE_BY_EXT, extract_chunks
from app.indexing.text import readable_words, split_identifier, tokenize
from app.retrieval.embeddings import Embedder, create_embedder, load_embedder

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "bower_components", "dist", "build", "out", ".next",
    ".nuxt", "coverage", ".venv", "venv", "env", "__pycache__", ".mypy_cache", ".pytest_cache",
    "vendor", "target", "bin", "obj", ".idea", ".vscode", ".gradle", ".turbo", ".cache", "public",
    "migrations",
}

ROLE_RULES: list[tuple[str, str]] = [
    (r"(^|/)(tests?|__tests__|spec)(/|$)|\.(test|spec)\.", "Test"),
    (r"controller", "Controller"),
    (r"repositor|(^|/)repos?(/|\.)|dao\b", "Repository"),
    (r"service", "Service"),
    (r"route|router", "Router"),
    (r"middleware", "Middleware"),
    (r"worker|workflow|handler|listener|consumer|job", "Workflow Handler"),
    (r"(^|/)(models?|entit(y|ies)|schemas?)(/|\.)", "Model"),
    (r"(^|/)(types?|interfaces?|dtos?)(/|\.)", "Type Definitions"),
    (r"(^|/)(config|settings)(/|\.)", "Configuration"),
    (r"(^|/)(utils?|helpers?|lib)(/|\.)", "Utility"),
    (r"(^|/)(components?)(/|\.)", "UI Component"),
    (r"(^|/)(pages?|views?|screens?)(/|\.)", "Page"),
    (r"(^|/)(api)(/|\.)", "API"),
]

_CONSTANT_DEF = re.compile(
    r"\b([A-Z][A-Z0-9_]{2,})\s*(?::\s*[\w.]+)?\s*=\s*(-?\d[\d_,]*(?:\.\d+)?)\b")
_NUMBER = re.compile(r"(?<![\w.])\d[\d_,]*(?:\.\d+)?(?![\w])")
_STRING_LIT = re.compile(r"""(['"`])((?:(?!\1).){2,80}?)\1""")


def normalize_number(text: str) -> str | None:
    cleaned = text.replace(",", "").replace("_", "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if value.is_integer():
        return str(int(value))
    return str(value)


def extract_numbers(text: str, min_digits: int = 2) -> set[str]:
    out = set()
    for m in _NUMBER.finditer(text):
        norm = normalize_number(m.group(0))
        if norm and len(norm.split(".")[0]) >= min_digits:
            out.add(norm)
    return out


def detect_role(rel_path: str) -> str:
    p = rel_path.lower()
    for pattern, role in ROLE_RULES:
        if re.search(pattern, p):
            return role
    return "Module"


def file_id_for(path: str) -> str:
    return hashlib.sha1(path.encode("utf-8")).hexdigest()[:12]


@dataclass
class CodeChunk:
    id: str
    file_id: str
    path: str
    language: str
    kind: str
    symbol: str
    parent: str | None
    start_line: int
    end_line: int
    signature: str
    doc: str
    code: str
    symbol_terms: list[str] = field(default_factory=list)
    doc_terms: list[str] = field(default_factory=list)
    body_terms: list[str] = field(default_factory=list)
    path_terms: list[str] = field(default_factory=list)
    numbers: list[str] = field(default_factory=list)
    constants: list[dict] = field(default_factory=list)   # numeric constants used by this chunk
    lexical_text: str = ""
    dense_text: str = ""

    @property
    def qualified_name(self) -> str:
        if self.kind == "file":
            return Path(self.path).name
        if self.kind == "handler":
            return f"{self.symbol} in {self.parent}"
        if self.kind == "window":
            return f"{Path(self.path).name} (lines {self.start_line}-{self.end_line})"
        return f"{self.parent}.{self.symbol}" if self.parent else self.symbol


@dataclass
class SourceFile:
    id: str
    path: str
    name: str
    language: str
    role: str
    description: str
    lines: int
    size: int
    chunk_ids: list[str] = field(default_factory=list)


@dataclass
class RepoIndex:
    meta: dict
    files: list[SourceFile]
    chunks: list[CodeChunk]
    embedder: Embedder
    vectors: object  # np.ndarray or scipy.sparse matrix, rows aligned with ``chunks``

    _file_by_id: dict = field(default_factory=dict, repr=False)

    def __post_init__(self):
        self._file_by_id = {f.id: f for f in self.files}

    def file(self, file_id: str) -> SourceFile | None:
        return self._file_by_id.get(file_id)

    def file_by_path(self, path: str) -> SourceFile | None:
        for f in self.files:
            if f.path == path or f.name == path:
                return f
        return None

    def read_file_lines(self, file_id: str) -> list[str] | None:
        f = self.file(file_id)
        if f is None:
            return None
        full = Path(self.meta["source_path"]) / f.path
        try:
            return full.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return None


# --------------------------------------------------------------------------- #
# Building
# --------------------------------------------------------------------------- #

def collect_source_files(root: Path, include_tests: bool = True):
    max_bytes = settings.max_file_bytes_to_index
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            ext = os.path.splitext(name)[1].lower()
            language = LANGUAGE_BY_EXT.get(ext)
            if not language or name.endswith((".min.js", ".d.ts", ".map")):
                continue
            full = Path(dirpath) / name
            rel = full.relative_to(root).as_posix()
            if not include_tests and detect_role(rel) == "Test":
                continue
            try:
                size = full.stat().st_size
                if size == 0 or size > max_bytes:
                    continue
                text = full.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            lines = text.splitlines()
            if lines and sum(len(l) for l in lines) / len(lines) > 300:  # minified / generated
                continue
            yield rel, language, text


def _weighted(tokens: list[str], weight: int) -> list[str]:
    """Repeat the token *sequence* (not each token) so TF-IDF bigrams stay meaningful."""
    return list(tokens) * weight


def _top_identifiers(code: str, limit: int = 40) -> list[str]:
    words = readable_words(code)
    counts = Counter(w for w in words if len(w) > 2 and not w.isdigit())
    return [w for w, _ in counts.most_common(limit)]


def build_chunk(raw, file: SourceFile, idx: int) -> CodeChunk:
    path_parts = [p for p in Path(file.path).with_suffix("").parts]
    path_terms = tokenize(" ".join(path_parts[-2:]))
    symbol_terms = tokenize(raw.symbol if raw.kind != "file" else Path(file.path).stem)
    parent_terms = tokenize(raw.parent or "")
    doc_terms = tokenize(raw.doc)
    body_terms = tokenize(raw.code)
    if raw.kind == "file":
        body_terms += tokenize(" ".join(raw.extra.get("declares", [])))
    if raw.kind == "class":
        body_terms += tokenize(" ".join(raw.extra.get("members", [])))
    if raw.extra.get("topic"):
        symbol_terms += tokenize(raw.extra["topic"])

    lexical = (
        _weighted(symbol_terms, 3) + _weighted(parent_terms, 2) + _weighted(doc_terms, 2)
        + _weighted(path_terms, 2) + body_terms
    )

    literals = [m.group(2) for m in _STRING_LIT.finditer(raw.code)][:15]
    kind_word = {"route": "API route", "handler": "event handler", "file": "source file"}.get(raw.kind, raw.kind)
    dense_parts = [
        f"{kind_word} {' '.join(readable_words(raw.symbol))}"
        + (f" of {' '.join(readable_words(raw.parent))}" if raw.parent else ""),
        f"in {file.description.lower()} {' '.join(readable_words(Path(file.path).stem))}.",
        raw.doc,
        "uses " + " ".join(_top_identifiers(raw.code)),
        " ".join(literals),
    ]
    return CodeChunk(
        id=f"{file.id}:{idx}",
        file_id=file.id,
        path=file.path,
        language=file.language,
        kind=raw.kind,
        symbol=raw.symbol,
        parent=raw.parent,
        start_line=raw.start_line,
        end_line=raw.end_line,
        signature=raw.signature[:300],
        doc=raw.doc[:600],
        code=raw.code,
        symbol_terms=sorted(set(symbol_terms + parent_terms)),
        doc_terms=sorted(set(doc_terms)),
        body_terms=sorted(set(body_terms)),
        path_terms=sorted(set(path_terms)),
        numbers=sorted(extract_numbers(raw.code)),
        lexical_text=" ".join(lexical),
        dense_text=" ".join(p for p in dense_parts if p).strip()[:2000],
    )


def find_constants(text: str, path: str) -> list[dict]:
    """Numeric constants such as ``HIGH_VALUE_ORDER_THRESHOLD = 10000`` (any language)."""
    out = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for m in _CONSTANT_DEF.finditer(line):
            value = normalize_number(m.group(2))
            if value is not None:
                out.append({"name": m.group(1), "value": value, "path": path, "line": lineno})
    return out


def attach_constants(chunks: list["CodeChunk"], constants: list[dict]) -> None:
    """Give each chunk the numeric values of the named constants it references, so a
    BPMN threshold like ``amount >= 10000`` matches code that uses the constant."""
    by_name: dict[str, list[dict]] = {}
    for c in constants:
        by_name.setdefault(c["name"], []).append(c)
    if not by_name:
        return
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, by_name)) + r")\b")
    for chunk in chunks:
        if chunk.kind == "file":
            continue
        used = set(pattern.findall(chunk.code))
        for name in sorted(used):
            for const in by_name[name]:
                if const["value"] not in chunk.numbers:
                    chunk.numbers.append(const["value"])
                chunk.constants.append(const)


def build_index(repo_id: str, name: str, source_path: Path, *, description: str = "",
                source: str = "", embedding_backend: str | None = None,
                include_tests: bool = True) -> RepoIndex:
    files: list[SourceFile] = []
    chunks: list[CodeChunk] = []
    constants: list[dict] = []
    languages: Counter = Counter()

    for rel, language, text in collect_source_files(source_path, include_tests=include_tests):
        role = detect_role(rel)
        n_lines = len(text.splitlines())
        sf = SourceFile(
            id=file_id_for(rel), path=rel, name=Path(rel).name, language=language, role=role,
            description=f"{language} {role}", lines=n_lines, size=len(text.encode("utf-8")),
        )
        for i, raw in enumerate(extract_chunks(text, language)):
            chunk = build_chunk(raw, sf, i)
            sf.chunk_ids.append(chunk.id)
            chunks.append(chunk)
        files.append(sf)
        languages[language] += n_lines
        constants.extend(find_constants(text, rel))

    if not chunks:
        raise ValueError("No supported source files were found in the repository")

    attach_constants(chunks, constants)

    embedder = create_embedder(embedding_backend)
    texts = [c.dense_text if embedder.uses_dense_text else c.lexical_text for c in chunks]
    vectors = embedder.fit_transform(texts)

    meta = {
        "id": repo_id,
        "name": name,
        "description": description,
        "source": source or str(source_path),
        "source_path": str(source_path),
        "languages": [lang for lang, _ in languages.most_common()],
        "file_count": len(files),
        "chunk_count": len(chunks),
        "total_lines": sum(f.lines for f in files),
        "embedder": embedder.name,
        "indexed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return RepoIndex(meta=meta, files=files, chunks=chunks, embedder=embedder, vectors=vectors)


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #

def save_index(index: RepoIndex, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "meta.json").write_text(json.dumps(index.meta, indent=2), encoding="utf-8")
    (directory / "files.json").write_text(json.dumps([asdict(f) for f in index.files]), encoding="utf-8")
    (directory / "chunks.json").write_text(json.dumps([asdict(c) for c in index.chunks]), encoding="utf-8")
    index.embedder.save(directory / "embedder", index.vectors)


def load_index(directory: Path) -> RepoIndex:
    meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
    files = [SourceFile(**f) for f in json.loads((directory / "files.json").read_text(encoding="utf-8"))]
    chunks = [CodeChunk(**c) for c in json.loads((directory / "chunks.json").read_text(encoding="utf-8"))]
    embedder, vectors = load_embedder(directory / "embedder")
    return RepoIndex(meta=meta, files=files, chunks=chunks, embedder=embedder, vectors=vectors)


def slugify(text: str) -> str:
    slug = "-".join(split_identifier(text)) or "repo"
    return slug[:60]
