"""Detect changes between two BPMN versions.

Elements are matched by id first. Elements whose id changed but which are clearly
the same thing (same category and a very similar name) are matched in a second
pass and reported as *Modified* rather than Deleted + Added.

Changes that only re-wire sequence flows (a node's incoming/outgoing list changed
because something was inserted next to it) are kept but marked ``structural_only``;
they count towards the totals but are not used as retrieval queries, because they
would make every neighbour of a new task look "modified".
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher

from app.bpmn.parser import BpmnElement, BpmnModel

FIELD_LABELS = {
    "name": "Name", "type": "Element type", "documentation": "Documentation", "lane": "Lane",
    "condition": "Condition", "source": "Source", "target": "Target", "connections": "Connections",
    "event_definition": "Event definition", "extension": "Extension properties",
}


@dataclass
class ChangeDetail:
    field: str
    label: str
    before: str
    after: str


@dataclass
class BpmnChange:
    id: str
    element_id: str
    element_type: str
    type_label: str
    category: str
    status: str                     # Added | Modified | Deleted
    title: str
    previous_title: str = ""
    previous_element_id: str = ""
    lane: str = ""
    process: str = ""
    documentation: str = ""
    condition: str = ""
    implementation: dict[str, str] = field(default_factory=dict)
    neighbours: list[str] = field(default_factory=list)
    details: list[ChangeDetail] = field(default_factory=list)
    structural_only: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _title(model: BpmnModel, el: BpmnElement) -> str:
    if el.type == "sequenceFlow" or el.type == "messageFlow":
        src, tgt = model.display_name(el.source_ref), model.display_name(el.target_ref)
        arrow = f"{src} → {tgt}"
        return f"{el.name} ({arrow})" if el.name else arrow
    return el.name or f"{el.label} {el.id}"


def _name_similarity(a: str, b: str) -> float:
    a, b = a.lower().strip(), b.lower().strip()
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _compare(old_m: BpmnModel, new_m: BpmnModel, old: BpmnElement, new: BpmnElement,
             id_map: dict[str, str]) -> list[ChangeDetail]:
    """Field-level differences. Connections are compared by element id (after id
    re-mapping), so renaming a neighbour does not mark this element as changed."""
    details: list[ChangeDetail] = []

    def add(field_name: str, before, after):
        before, after = (before or "").strip(), (after or "").strip()
        if before != after:
            details.append(ChangeDetail(field_name, FIELD_LABELS.get(field_name, field_name), before, after))

    add("name", old.name, new.name)
    if old.type != new.type:
        add("type", old.label, new.label)
    add("documentation", old.documentation, new.documentation)
    add("lane", old.lane, new.lane)
    add("condition", old.condition, new.condition)
    add("event_definition", old.event_definition, new.event_definition)
    for key in sorted(set(old.attributes) | set(new.attributes)):
        before, after = old.attributes.get(key, ""), new.attributes.get(key, "")
        if before != after:
            details.append(ChangeDetail(f"attr:{key}", key, before, after))
    if old.category == "flow":
        if id_map.get(old.source_ref, old.source_ref) != new.source_ref:
            add("source", old_m.display_name(old.source_ref), new_m.display_name(new.source_ref))
        if id_map.get(old.target_ref, old.target_ref) != new.target_ref:
            add("target", old_m.display_name(old.target_ref), new_m.display_name(new.target_ref))
    else:
        before_ids = {id_map.get(i, i) for i in old_m.neighbour_ids(old.id)}
        after_ids = set(new_m.neighbour_ids(new.id))
        if before_ids != after_ids:
            details.append(ChangeDetail(
                "connections", "Connections",
                ", ".join(sorted(old_m.neighbours(old.id))), ", ".join(sorted(new_m.neighbours(new.id)))))
    return details


def _is_reportable_new_or_deleted(el: BpmnElement) -> bool:
    if el.category == "flow":
        return bool(el.condition or el.name)  # plain arrows are structural
    return True


def diff_models(old_m: BpmnModel, new_m: BpmnModel) -> list[BpmnChange]:
    old_ids, new_ids = set(old_m.elements), set(new_m.elements)
    pairs: list[tuple[BpmnElement, BpmnElement]] = [
        (old_m.elements[i], new_m.elements[i]) for i in sorted(old_ids & new_ids)
    ]
    deleted = [old_m.elements[i] for i in sorted(old_ids - new_ids)]
    added = [new_m.elements[i] for i in sorted(new_ids - old_ids)]

    # Second pass: same element with a new id (same category, similar name).
    for old in list(deleted):
        if old.category == "flow" or not old.name:
            continue
        best, best_score = None, 0.0
        for new in added:
            if new.category != old.category or not new.name:
                continue
            score = _name_similarity(old.name, new.name)
            if score > best_score:
                best, best_score = new, score
        if best is not None and best_score >= 0.8:
            pairs.append((old, best))
            deleted.remove(old)
            added.remove(best)

    changes: list[BpmnChange] = []

    def make(el: BpmnElement, model: BpmnModel, status: str, **extra) -> BpmnChange:
        return BpmnChange(
            id="", element_id=el.id, element_type=el.type, type_label=el.label, category=el.category,
            status=status, title=_title(model, el), lane=el.lane, process=el.process,
            documentation=el.documentation, condition=el.condition, implementation=dict(el.attributes),
            neighbours=model.neighbours(el.id) if el.category != "flow" else [
                model.display_name(el.source_ref), model.display_name(el.target_ref)],
            **extra,
        )

    id_map = {old.id: new.id for old, new in pairs}
    for old, new in pairs:
        details = _compare(old_m, new_m, old, new, id_map)
        if not details:
            continue
        structural = all(d.field in {"connections", "source", "target"} for d in details)
        change = make(new, new_m, "Modified", details=details, structural_only=structural)
        if old.name != new.name:
            change.previous_title = _title(old_m, old)
        if old.id != new.id:
            change.previous_element_id = old.id
        if not new.documentation and old.documentation:
            change.documentation = old.documentation
        changes.append(change)

    for el in added:
        changes.append(make(el, new_m, "Added", structural_only=not _is_reportable_new_or_deleted(el)))
    for el in deleted:
        changes.append(make(el, old_m, "Deleted", structural_only=not _is_reportable_new_or_deleted(el)))

    order = {"activity": 0, "gateway": 1, "flow": 2, "event": 3, "data": 4, "lane": 5, "other": 6}
    status_order = {"Modified": 0, "Added": 1, "Deleted": 2}
    changes.sort(key=lambda c: (c.structural_only, order.get(c.category, 9), status_order[c.status], c.title))
    for i, change in enumerate(changes, start=1):
        change.id = f"chg-{i}"
    return changes
