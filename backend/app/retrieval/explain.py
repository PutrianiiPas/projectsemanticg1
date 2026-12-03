"""Human-readable retrieval explanations and recommended actions.

Explanations are generated from the evidence the scorer actually used (which
terms matched where, synonyms, shared numeric literals, the similarity values),
so they are faithful to the ranking rather than a separate guess.
"""

from __future__ import annotations

from app.bpmn.diff import BpmnChange
from app.retrieval.retriever import ChunkScore, TermMatch

WHERE_PHRASE = {
    "symbol": "its name contains", "path": "the file path contains",
    "doc": "its comments mention", "body": "its code uses",
}


def _code_ref(score: ChunkScore) -> str:
    c = score.chunk
    if c.kind == "file":
        return f"`{c.path}`"
    if c.kind == "route":
        return f"route `{c.symbol}`"
    if c.kind == "window":
        return f"`{c.path}` (lines {c.start_line}\u2013{c.end_line})"
    return f"`{c.qualified_name}`"


def _join(words: list[str]) -> str:
    words = list(dict.fromkeys(words))
    if len(words) <= 1:
        return "".join(words)
    return ", ".join(words[:-1]) + " and " + words[-1]


def _group_matches(matches: list[TermMatch]) -> dict[str, list[TermMatch]]:
    grouped: dict[str, list[TermMatch]] = {}
    for m in sorted(matches, key=lambda m: -m.weight):
        grouped.setdefault(m.where, []).append(m)
    return grouped


def explain(change: BpmnChange, score: ChunkScore, embedder_name: str) -> str:
    ref = _code_ref(score)
    status = change.status.lower()
    head = f"{ref} is linked to the {status} {change.type_label} “{change.title}”"

    evidence: list[str] = []
    exact = [m for m in score.term_matches if m.via == "exact"]
    synonyms = [m for m in score.term_matches if m.via == "synonym"]
    for where, items in _group_matches(exact).items():
        terms = [m.term.lower() for m in items][:4]
        evidence.append(f"{WHERE_PHRASE[where]} {_join(terms)}")
    if synonyms:
        pairs = [f"{m.term.lower()} ≈ {_surface(score, m.matched)}" for m in synonyms[:3]]
        evidence.append(f"related concepts ({_join(pairs)})")
    if score.number_matches:
        consts = [c for c in score.chunk.constants if c["value"] in score.number_matches]
        if consts:
            c = consts[0]
            evidence.append(f"it uses {c['name']} = {c['value']}, a value from the BPMN rule")
        else:
            evidence.append(f"it contains the literal {_join(score.number_matches)} from the BPMN rule")
    prev_terms = [m for m in score.term_matches if m.source == "previous name"]
    if prev_terms and change.previous_title:
        evidence.append(f"the code still follows the previous name “{change.previous_title}”")
    binding = [m for m in score.term_matches if m.source == "binding" and m.where == "symbol"]
    if binding:
        topic = change.implementation.get("topic") or next(iter(change.implementation.values()), "")
        evidence.append(f"it is bound to the task's implementation ({topic})")

    method = "embedding cosine" if not embedder_name.startswith("tfidf") else "TF-IDF cosine"
    sim = f"Semantic similarity {score.cosine:.2f} ({method}), keyword alignment {score.lexical:.2f}."
    if evidence:
        return f"{head}: {'; '.join(evidence)}. {sim}"
    return f"{head} by overall semantic similarity. {sim}"


def _surface(score: ChunkScore, stem_: str) -> str:
    """Readable code word for a stem (e.g. 'availabilit' -> 'availability')."""
    from app.indexing.text import split_identifier, stem

    c = score.chunk
    for word in split_identifier(f"{c.symbol} {c.doc} {c.code}"):
        if stem(word) == stem_:
            return word
    return stem_


def _detail(change: BpmnChange, field: str):
    return next((d for d in change.details if d.field == field), None)


def recommend(change: BpmnChange, score: ChunkScore, file_lines: list[str] | None = None) -> str:
    ref = _code_ref(score)
    parts: list[str] = []

    if change.status == "Added":
        parts.append(
            f"“{change.title}” is a new {change.type_label} with no implementation yet; "
            f"{ref} is the closest existing code. Extend it or add a new handler alongside it"
        )
        if change.element_type == "sendTask" or "notif" in change.title.lower():
            parts[-1] += " (e.g. a new notification method)"
        topic = change.implementation.get("topic")
        if topic:
            parts[-1] += f", and register a worker for topic ‘{topic}’"
        parts[-1] += "."
        return " ".join(parts)

    if change.status == "Deleted":
        return (
            f"The {change.type_label} “{change.title}” was removed from the process. "
            f"Check whether {ref} is still needed; remove it or stop calling it from the workflow."
        )

    name = _detail(change, "name")
    if name and change.category != "flow":
        parts.append(
            f"The activity was renamed from “{name.before}” to “{name.after}”; "
            f"confirm {ref} matches the new scope and update names or labels that use the old one."
        )
    cond = _detail(change, "condition")
    if cond:
        line_hint = _number_location(score, cond.before, file_lines)
        parts.append(f"The condition changed from `{cond.before}` to `{cond.after}`{line_hint}.")
    elif score.number_matches:
        line_hint = _number_location(score, " ".join(score.number_matches), file_lines)
        if line_hint:
            parts.append(f"A threshold in the BPMN rule changed{line_hint}.")
    typ = _detail(change, "type")
    if typ:
        parts.append(
            f"The element type changed from {typ.before} to {typ.after}; automated logic may need to "
            "become a manual step, or the other way round."
        )
    for d in change.details:
        if d.field in {"attr:candidateGroups", "attr:assignee", "attr:candidateUsers", "lane"}:
            parts.append(
                f"Responsibility changed ({d.label}: {d.before or 'none'} → {d.after or 'none'}); "
                "check role or permission checks in this code."
            )
            break
    for d in change.details:
        if d.field in {"attr:topic", "attr:class", "attr:delegateExpression"}:
            parts.append(f"The implementation binding changed ({d.before} → {d.after}); update the worker registration.")
            break
    doc = _detail(change, "documentation")
    if doc and not cond:
        parts.append(f"The description changed; review the business rule against: “{doc.after[:160]}”.")

    if not parts:
        parts.append(f"Review {ref} against the updated BPMN definition.")
    return " ".join(parts[:3])


def _number_location(score: ChunkScore, text: str, file_lines: list[str] | None) -> str:
    from app.indexing.indexer import extract_numbers

    numbers = extract_numbers(text) & set(score.chunk.numbers)
    if not numbers:
        return ""
    for const in score.chunk.constants:
        if const["value"] in numbers:
            return f" — update {const['name']} (currently {const['value']}, line {const['line']})"
    lines = score.chunk.code.splitlines()
    for offset, line in enumerate(lines):
        clean = line.replace(",", "").replace("_", "")
        for n in numbers:
            if n in clean:
                return f" — the old value {n} is still at line {score.chunk.start_line + offset}"
    return ""
