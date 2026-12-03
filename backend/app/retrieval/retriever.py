"""Semantic retrieval: score every code chunk against every BPMN change, rank,
and aggregate the results per source file.

Relevance of a chunk for a change (all components in [0, 1]):

    semantic = calibrate(cosine(embed(change), embed(chunk)))
    lexical  = weighted share of the change's key terms found in the chunk
               (symbol name > file path > comments > body; synonyms count partially)
               + a bonus for numeric literals shared with the change (thresholds)
    final    = W_SEM * semantic + W_LEX * lexical, times a small prior per chunk kind

    relevance score (0-100) = round(100 * final)

A file's score is its best chunk's score plus a small bonus when the file is
linked to several different changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.config import settings
from app.indexing.indexer import CodeChunk, RepoIndex
from app.indexing.text import related_tokens, tokenize
from app.retrieval.embeddings import cosine_similarity
from app.retrieval.query import RetrievalQuery

FIELD_STRENGTH = {"symbol": 1.0, "path": 0.9, "doc": 0.8, "body": 0.6}
SYNONYM_FACTOR = 0.5
NUMBER_BONUS = 0.15
NUMBER_BONUS_CAP = 0.25

KIND_PRIOR = {
    "method": 1.0, "function": 1.0, "route": 1.0, "handler": 1.0,
    "class": 0.85, "file": 0.8, "type": 0.75, "window": 0.9,
}
ROLE_PRIOR = {"Test": 0.85, "Type Definitions": 0.85, "Configuration": 0.85}


@dataclass
class TermMatch:
    term: str           # query word as written in BPMN
    stem: str
    matched: str        # stem found in the code
    where: str          # symbol | path | doc | body
    via: str            # exact | synonym
    weight: float
    source: str         # where the term came from on the BPMN side


@dataclass
class ChunkScore:
    chunk: CodeChunk
    query_key: str
    cosine: float
    semantic: float
    lexical: float
    final: float
    term_matches: list[TermMatch] = field(default_factory=list)
    number_matches: list[str] = field(default_factory=list)

    @property
    def relevance(self) -> int:
        return int(round(self.final * 100))


def _fields(chunk: CodeChunk) -> dict[str, set[str]]:
    return {
        "symbol": set(chunk.symbol_terms),
        "path": set(chunk.path_terms),
        "doc": set(chunk.doc_terms),
        "body": set(chunk.body_terms),
    }


def lexical_score(query: RetrievalQuery, chunk: CodeChunk) -> tuple[float, list[TermMatch], list[str]]:
    fields = _fields(chunk)
    total_weight = 0.0
    gained = 0.0
    matches: list[TermMatch] = []

    for term in query.terms:
        total_weight += term.weight
        best: TermMatch | None = None
        best_strength = 0.0
        for where, strength in FIELD_STRENGTH.items():
            tokens = fields[where]
            if term.stem in tokens and strength > best_strength:
                best_strength = strength
                best = TermMatch(term.word, term.stem, term.stem, where, "exact", term.weight, term.source)
        if best is None:
            related = related_tokens(term.stem)
            for where, strength in FIELD_STRENGTH.items():
                hit = sorted(related & fields[where])
                s = strength * SYNONYM_FACTOR
                if hit and s > best_strength:
                    best_strength = s
                    best = TermMatch(term.word, term.stem, hit[0], where, "synonym", term.weight, term.source)
        if best is not None:
            gained += term.weight * best_strength
            matches.append(best)

    score = gained / total_weight if total_weight else 0.0
    numbers = sorted(query.numbers & set(chunk.numbers))
    score = min(1.0, score + min(NUMBER_BONUS_CAP, NUMBER_BONUS * len(numbers)))
    return score, matches, numbers


class Retriever:
    def __init__(self, index: RepoIndex):
        self.index = index
        self.embedder = index.embedder
        self.w_sem = settings.weight_semantic
        self.w_lex = settings.weight_lexical
        total = self.w_sem + self.w_lex
        self.w_sem, self.w_lex = self.w_sem / total, self.w_lex / total
        roles = {f.id: f.role for f in index.files}
        self.priors = np.array([
            KIND_PRIOR.get(c.kind, 1.0) * ROLE_PRIOR.get(roles.get(c.file_id, ""), 1.0)
            * (0.6 if c.symbol == "constructor" or c.symbol == "__init__" else 1.0)
            for c in index.chunks
        ], dtype=np.float32)

    def embed_queries(self, queries: list[RetrievalQuery]):
        texts = [q.dense_text if self.embedder.uses_dense_text else q.lexical_text() for q in queries]
        return self.embedder.encode(texts)

    def score(self, queries: list[RetrievalQuery], top_k: int | None = None,
              min_relevance: int | None = None
              ) -> tuple[dict[str, list[ChunkScore]], dict[str, ChunkScore]]:
        """For each query, the ranked chunks with relevance >= ``min_relevance``, plus
        the single closest chunk for queries where nothing reached the threshold (useful
        for *Added* activities, which by definition have no implementation yet).

        Lexical scores are only computed for the chunks with the best semantic score
        plus every chunk sharing a key term, so this stays fast on large repositories.
        """
        if not queries:
            return {}, {}
        top_k = top_k or settings.top_k_chunks_per_change
        threshold = settings.min_relevance if min_relevance is None else min_relevance
        cos = cosine_similarity(self.embed_queries(queries), self.index.vectors)
        sem = self.embedder.calibrate(cos)

        results: dict[str, list[ChunkScore]] = {}
        closest: dict[str, ChunkScore] = {}
        chunks = self.index.chunks
        for qi, query in enumerate(queries):
            stems = {t.stem for t in query.terms} | set(query.expansions)
            candidates = set(np.argsort(-sem[qi])[: max(50, top_k * 10)].tolist())
            for ci, chunk in enumerate(chunks):
                if stems & (set(chunk.symbol_terms) | set(chunk.doc_terms)) or (query.numbers & set(chunk.numbers)):
                    candidates.add(ci)
            scored: list[ChunkScore] = []
            for ci in candidates:
                chunk = chunks[ci]
                lex, matches, numbers = lexical_score(query, chunk)
                final = (self.w_sem * float(sem[qi, ci]) + self.w_lex * lex) * float(self.priors[ci])
                scored.append(ChunkScore(chunk, query.key, float(cos[qi, ci]), float(sem[qi, ci]),
                                         lex, min(1.0, final), matches, numbers))
            scored.sort(key=lambda s: s.final, reverse=True)
            results[query.key] = [s for s in scored[:top_k] if s.relevance >= threshold]
            if not results[query.key] and scored:
                closest[query.key] = scored[0]
        return results, closest


def matched_lines(chunk: CodeChunk, score: ChunkScore) -> list[int]:
    """Line numbers inside the chunk that contain a matched term or number."""
    hits = {m.matched for m in score.term_matches}
    nums = set(score.number_matches)
    out = []
    for offset, line in enumerate(chunk.code.splitlines()):
        toks = set(tokenize(line))
        if toks & hits or any(n in line.replace(",", "").replace("_", "") for n in nums):
            out.append(chunk.start_line + offset)
    return out
