"""Analysis pipeline: BPMN diff -> retrieval queries -> ranked affected code.

``run_analysis`` produces the full result document that the API stores and the
frontend renders (Analysis Results page). ``file_detail`` builds the payload for
the Code Inspector page.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timezone

from app.bpmn.diff import BpmnChange, ChangeDetail, diff_models
from app.bpmn.parser import parse_bpmn
from app.config import settings
from app.indexing.indexer import RepoIndex
from app.indexing.text import readable_words
from app.retrieval.explain import explain, recommend
from app.retrieval.query import query_from_change, query_from_text
from app.retrieval.retriever import ChunkScore, Retriever, matched_lines

MULTI_CHANGE_BONUS = 0.04
MULTI_CHANGE_BONUS_CAP = 0.08
CONTEXT_PADDING = 4
MAX_SNIPPET_LINES = 80


def _new_run_id() -> str:
    return f"RUN-{uuid.uuid4().hex[:8].upper()}"


def _match_dict(change: BpmnChange, s: ChunkScore, index: RepoIndex, closest: bool = False) -> dict:
    c = s.chunk
    lines = index.read_file_lines(c.file_id)
    return {
        "chunk_id": c.id,
        "change_id": change.id,
        "change_title": change.title,
        "change_status": change.status,
        "change_type": change.type_label,
        "element_id": change.element_id,
        "symbol": c.symbol,
        "qualified_name": c.qualified_name,
        "kind": c.kind,
        "start_line": c.start_line,
        "end_line": c.end_line,
        "relevance": s.relevance,
        "cosine": round(s.cosine, 4),
        "semantic": round(s.semantic, 4),
        "lexical": round(s.lexical, 4),
        "matched_terms": [
            {"term": m.term, "matched": m.matched, "where": m.where, "via": m.via, "source": m.source}
            for m in s.term_matches
        ],
        "matched_numbers": s.number_matches,
        "constants": [k for k in c.constants if k["value"] in s.number_matches],
        "highlighted_lines": matched_lines(c, s),
        "explanation": explain(change, s, index.embedder.name),
        "recommended_action": recommend(change, s, lines),
        "closest_match": closest,
    }


def _change_dict(change: BpmnChange) -> dict:
    d = change.to_dict()
    d["type"] = change.type_label  # field name used by the frontend cards
    return d


def run_analysis(index: RepoIndex, previous_bpmn: bytes, updated_bpmn: bytes, *,
                 previous_name: str = "previous.bpmn", updated_name: str = "updated.bpmn",
                 top_k: int | None = None, min_relevance: int | None = None,
                 include_structural: bool = False) -> dict:
    old_model = parse_bpmn(previous_bpmn)
    new_model = parse_bpmn(updated_bpmn)
    changes = diff_models(old_model, new_model)
    by_id = {c.id: c for c in changes}

    query_changes = [c for c in changes if include_structural or not c.structural_only]
    queries = [query_from_change(c) for c in query_changes]
    retriever = Retriever(index)
    threshold = settings.min_relevance if min_relevance is None else min_relevance
    ranked, closest = retriever.score(queries, top_k=top_k, min_relevance=threshold)

    matches_by_file: dict[str, list[dict]] = defaultdict(list)
    change_hits: dict[str, set[str]] = defaultdict(set)
    for change in query_changes:
        hits = ranked.get(change.id, [])
        is_closest = False
        if not hits and change.id in closest and closest[change.id].relevance >= threshold * 0.5:
            hits, is_closest = [closest[change.id]], True
        for s in hits:
            matches_by_file[s.chunk.file_id].append(_match_dict(change, s, index, closest=is_closest))
            change_hits[change.id].add(s.chunk.file_id)

    affected = []
    for file_id, matches in matches_by_file.items():
        f = index.file(file_id)
        matches.sort(key=lambda m: m["relevance"], reverse=True)
        best = matches[0]
        distinct_changes = list(dict.fromkeys(m["change_id"] for m in matches))
        bonus = min(MULTI_CHANGE_BONUS_CAP, MULTI_CHANGE_BONUS * (len(distinct_changes) - 1))
        score = min(100, int(round(best["relevance"] + bonus * 100)))
        affected.append({
            "id": f.id,
            "name": f.name,
            "path": f.path,
            "description": f.description,
            "language": f.language,
            "role": f.role,
            "lines": f.lines,
            "score": score,
            "similarity": best["cosine"],
            "lexical": best["lexical"],
            "matched_changes": [
                {"change_id": cid, "title": by_id[cid].title, "status": by_id[cid].status,
                 "type": by_id[cid].type_label,
                 "relevance": max(m["relevance"] for m in matches if m["change_id"] == cid)}
                for cid in distinct_changes
            ],
            "top_match": {k: best[k] for k in ("chunk_id", "symbol", "qualified_name", "kind",
                                                "start_line", "end_line", "change_id")},
            "explanation": best["explanation"],
            "match_count": len(matches),
        })
    affected.sort(key=lambda a: (-a["score"], a["path"]))
    affected = affected[: settings.max_affected_files]
    kept = {a["id"] for a in affected}

    change_dicts = []
    for c in changes:
        d = _change_dict(c)
        files = [fid for fid in change_hits.get(c.id, set()) if fid in kept]
        d["affected_file_ids"] = sorted(files, key=lambda fid: next(
            (i for i, a in enumerate(affected) if a["id"] == fid), 999))
        d["affected_file_count"] = len(files)
        change_dicts.append(d)

    reportable = [c for c in changes if not c.structural_only]
    return {
        "id": _new_run_id(),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "method": "Semantic Retrieval",
        "repository": {k: index.meta.get(k) for k in (
            "id", "name", "description", "languages", "file_count", "chunk_count", "total_lines",
            "embedder", "indexed_at")},
        "inputs": {
            "previous_file": previous_name,
            "updated_file": updated_name,
            "process": ", ".join(new_model.processes.values()),
        },
        "parameters": {"min_relevance": threshold,
                       "top_k_chunks_per_change": top_k or settings.top_k_chunks_per_change,
                       "weights": {"semantic": settings.weight_semantic, "lexical": settings.weight_lexical}},
        "summary": {
            "total_changes": len(reportable),
            "structural_changes": len(changes) - len(reportable),
            "added": sum(c.status == "Added" for c in reportable),
            "modified": sum(c.status == "Modified" for c in reportable),
            "deleted": sum(c.status == "Deleted" for c in reportable),
            "affected_files": len(affected),
            "affected_chunks": sum(a["match_count"] for a in affected),
            "unmatched_changes": [c.id for c in query_changes if not change_hits.get(c.id)],
        },
        "bpmn_changes": change_dicts,
        "affected_files": affected,
        "matches": {fid: m for fid, m in matches_by_file.items() if fid in kept},
    }


def public_view(analysis: dict) -> dict:
    """Analysis without the per-file match details (those come from the detail endpoint)."""
    return {k: v for k, v in analysis.items() if k != "matches"}


def _code_window(lines: list[str] | None, start: int, end: int, highlighted: set[int],
                 fallback_code: str, padding: int = CONTEXT_PADDING) -> list[dict]:
    if end - start + 1 > MAX_SNIPPET_LINES:
        end = start + MAX_SNIPPET_LINES - 1
    if lines is None:
        source = fallback_code.splitlines()
        return [{"number": start + i, "content": text, "highlighted": True,
                 "matched": (start + i) in highlighted}
                for i, text in enumerate(source[: end - start + 1])]
    lo = max(1, start - padding)
    hi = min(len(lines), end + padding)
    return [{"number": n, "content": lines[n - 1], "highlighted": start <= n <= end,
             "matched": n in highlighted}
            for n in range(lo, hi + 1)]


def _context_label(match: dict) -> str:
    words = readable_words(match["symbol"]) if match["kind"] not in {"route", "file"} else []
    if match["kind"] == "route":
        return f"API route {match['symbol']}"
    if match["kind"] == "file":
        return "File overview"
    label = " ".join(words).capitalize() or match["symbol"]
    return f"{label} — {match['change_title']}"


def file_detail(analysis: dict, index: RepoIndex, file_id: str, chunk_id: str | None = None,
                full_file: bool = False) -> dict | None:
    summary = next((a for a in analysis["affected_files"] if a["id"] == file_id), None)
    matches = analysis.get("matches", {}).get(file_id)
    if summary is None or not matches:
        return None
    chunk_by_id = {c.id: c for c in index.chunks}
    changes = {c["id"]: c for c in analysis["bpmn_changes"]}
    lines = index.read_file_lines(file_id)

    def segment(m: dict) -> dict:
        chunk = chunk_by_id.get(m["chunk_id"])
        code = chunk.code if chunk else ""
        return {**m, "context": _context_label(m),
                "code": _code_window(lines, m["start_line"], m["end_line"],
                                     set(m["highlighted_lines"]), code)}

    primary = next((m for m in matches if m["chunk_id"] == chunk_id), matches[0])
    change = changes.get(primary["change_id"], {})
    top_term = next((t["term"] for t in primary["matched_terms"] if t["where"] == "symbol"),
                    primary["matched_terms"][0]["term"] if primary["matched_terms"] else "")

    detail = {
        "id": summary["id"],
        "name": summary["name"],
        "path": summary["path"],
        "language": summary["language"],
        "description": summary["description"],
        "role": summary["role"],
        "lines": summary["lines"],
        "score": summary["score"],
        "project": analysis["repository"]["name"],
        "analysis_id": analysis["id"],
        "context": _context_label(primary),
        "code": segment(primary)["code"],
        "bpmn_activity": {
            "change_id": change.get("id"),
            "element_id": change.get("element_id"),
            "title": change.get("title"),
            "previous_title": change.get("previous_title"),
            "type": change.get("type_label"),
            "status": change.get("status"),
            "lane": change.get("lane"),
            "details": change.get("details", []),
        },
        "retrieval_explanation": primary["explanation"],
        "recommended_action": primary["recommended_action"],
        "alignment": {
            "similarity": primary["cosine"],
            "semantic": primary["semantic"],
            "lexical": primary["lexical"],
            "relevance": primary["relevance"],
        },
        "token": top_term,
        "symbol": primary["qualified_name"],
        "primary_match": primary["chunk_id"],
        "segments": [segment(m) for m in matches],
        "related_changes": summary["matched_changes"],
    }
    if full_file and lines is not None:
        ranges = [(m["start_line"], m["end_line"]) for m in matches]
        hl = {n for m in matches for n in m["highlighted_lines"]}
        detail["full_code"] = [
            {"number": n, "content": text, "highlighted": any(a <= n <= b for a, b in ranges),
             "matched": n in hl}
            for n, text in enumerate(lines, start=1)
        ]
    return detail


def search(index: RepoIndex, text: str, top_k: int = 10) -> list[dict]:
    """Free-text semantic search over the indexed code (debugging / exploration)."""
    query = query_from_text(text)
    ranked, closest = Retriever(index).score([query], top_k=top_k, min_relevance=0)
    out = []
    for s in ranked.get(query.key, []):
        c = s.chunk
        out.append({
            "chunk_id": c.id, "file_id": c.file_id, "path": c.path, "symbol": c.symbol,
            "qualified_name": c.qualified_name, "kind": c.kind, "start_line": c.start_line,
            "end_line": c.end_line, "relevance": s.relevance, "cosine": round(s.cosine, 4),
            "lexical": round(s.lexical, 4),
            "matched_terms": [m.term for m in s.term_matches], "signature": c.signature,
        })
    return out


def change_from_dict(d: dict) -> BpmnChange:  # pragma: no cover - helper for re-use
    details = [ChangeDetail(**x) for x in d.get("details", [])]
    fields = {k: v for k, v in d.items() if k in BpmnChange.__dataclass_fields__ and k != "details"}
    return BpmnChange(**fields, details=details)
