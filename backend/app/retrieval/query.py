"""Turn a BPMN change (or a free-text query) into a retrieval query.

A query carries weighted terms used for the lexical score, a text for the
embedder, and the numeric literals that appear in the change (thresholds in
gateway conditions and documentation are frequently hard-coded in source code).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.bpmn.diff import BpmnChange
from app.indexing.indexer import extract_numbers
from app.indexing.text import expand_tokens, readable_words, split_identifier, tokenize

PRIMARY = 1.0      # the activity name (current and previous)
BINDING = 1.0      # implementation binding: external-task topic, delegate class ...
SECONDARY = 0.5    # documentation, conditions, changed values
CONTEXT = 0.25     # lane, neighbouring activities (embedding text only)


@dataclass
class QueryTerm:
    stem: str
    word: str          # human readable form, for explanations
    weight: float
    source: str        # name | previous name | binding | documentation | condition | detail


@dataclass
class RetrievalQuery:
    key: str                                  # change id or "search"
    terms: list[QueryTerm] = field(default_factory=list)
    expansions: list[str] = field(default_factory=list)
    numbers: set[str] = field(default_factory=set)
    old_numbers: set[str] = field(default_factory=set)
    context_tokens: list[str] = field(default_factory=list)
    dense_text: str = ""

    def term_map(self) -> dict[str, QueryTerm]:
        return {t.stem: t for t in self.terms}

    def lexical_text(self) -> str:
        """Token string for the TF-IDF embedder (same token space as code chunks)."""
        seq: list[str] = []
        primary = [t.stem for t in self.terms if t.weight >= PRIMARY]
        secondary = [t.stem for t in self.terms if t.weight < PRIMARY]
        seq += primary * 3
        seq += secondary
        seq += self.expansions
        seq += self.context_tokens
        return " ".join(seq)


def _add_terms(query: RetrievalQuery, text: str, weight: float, source: str) -> None:
    existing = query.term_map()
    words = [w for w in split_identifier(text)]
    for word in words:
        for stem_ in tokenize(word):
            if stem_ in existing:
                if existing[stem_].weight < weight:
                    existing[stem_].weight = weight
                    existing[stem_].source = source
                continue
            term = QueryTerm(stem=stem_, word=word, weight=weight, source=source)
            query.terms.append(term)
            existing[stem_] = term


def _flow_name_and_condition(change: BpmnChange) -> str:
    # title for flows is "name (A → B)"; the arrow part is context, not the subject
    title = change.title
    if "(" in title and "→" in title:
        title = title.split("(")[0]
    elif "→" in title:
        title = ""
    return f"{title} {change.condition}".strip()


def query_from_change(change: BpmnChange) -> RetrievalQuery:
    q = RetrievalQuery(key=change.id)

    if change.category == "flow":
        _add_terms(q, _flow_name_and_condition(change), PRIMARY, "condition")
        for name in change.neighbours:
            _add_terms(q, name, SECONDARY, "connected activity")
    else:
        _add_terms(q, change.title, PRIMARY, "name")
        if change.previous_title:
            _add_terms(q, change.previous_title, PRIMARY, "previous name")

    for key, value in change.implementation.items():
        if key in {"topic", "class", "delegateExpression", "expression", "calledElement",
                   "decisionRef", "formKey", "type"} and value and value != "external":
            _add_terms(q, value, BINDING, "binding")

    if change.documentation:
        _add_terms(q, change.documentation, SECONDARY, "documentation")

    for detail in change.details:
        if detail.field in {"connections", "source", "target"}:
            continue
        _add_terms(q, f"{detail.before} {detail.after}", SECONDARY, "detail")
        q.old_numbers |= extract_numbers(detail.before)
        q.numbers |= extract_numbers(detail.before) | extract_numbers(detail.after)

    q.numbers |= extract_numbers(change.documentation) | extract_numbers(change.condition)

    q.expansions = expand_tokens([t.stem for t in q.terms if t.weight >= PRIMARY])
    context = " ".join([change.lane] + (change.neighbours if change.category != "flow" else []))
    q.context_tokens = tokenize(context)

    parts = [f"{change.type_label} \"{change.title}\" ({change.status.lower()})."]
    if change.previous_title:
        parts.append(f"Previously called \"{change.previous_title}\".")
    if change.documentation:
        parts.append(change.documentation)
    if change.condition:
        parts.append(f"Condition: {' '.join(readable_words(change.condition))}.")
    for detail in change.details:
        if detail.field not in {"connections", "source", "target", "name", "documentation", "condition"}:
            parts.append(f"{detail.label} changed from {detail.before or 'none'} to {detail.after or 'none'}.")
    if change.lane:
        parts.append(f"Performed by {change.lane}.")
    q.dense_text = " ".join(parts)
    return q


def query_from_text(text: str) -> RetrievalQuery:
    q = RetrievalQuery(key="search")
    _add_terms(q, text, PRIMARY, "query")
    q.expansions = expand_tokens([t.stem for t in q.terms])
    q.numbers = extract_numbers(text)
    q.dense_text = text
    return q
