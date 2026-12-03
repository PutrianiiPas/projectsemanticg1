"""Parse BPMN 2.0 XML into a flat model of elements.

Works with files from bpmn.io / Camunda Modeler / Signavio etc. Namespaces are
stripped, so ``bpmn:userTask``, ``bpmn2:userTask`` and ``userTask`` are equivalent.
Diagram-interchange (BPMNDI) layout data is ignored.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field


class BpmnParseError(ValueError):
    pass


FLOW_NODE_TYPES = {
    "task", "userTask", "serviceTask", "sendTask", "receiveTask", "scriptTask", "manualTask",
    "businessRuleTask", "callActivity", "subProcess", "transaction", "adHocSubProcess",
    "startEvent", "endEvent", "intermediateCatchEvent", "intermediateThrowEvent", "boundaryEvent",
    "exclusiveGateway", "inclusiveGateway", "parallelGateway", "eventBasedGateway", "complexGateway",
}
ACTIVITY_TYPES = {
    "task", "userTask", "serviceTask", "sendTask", "receiveTask", "scriptTask", "manualTask",
    "businessRuleTask", "callActivity", "subProcess", "transaction", "adHocSubProcess",
}
FLOW_TYPES = {"sequenceFlow", "messageFlow"}
DATA_TYPES = {"dataObjectReference", "dataStoreReference"}

# Vendor attributes that tell us how a task is implemented in code.
IMPLEMENTATION_ATTRS = {
    "implementation", "class", "delegateExpression", "expression", "topic", "type",
    "assignee", "candidateGroups", "candidateUsers", "formKey", "calledElement", "decisionRef",
    "resultVariable", "messageRef", "scriptFormat", "taskDefinition",
}


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag.split(":")[-1]


def type_label(tag: str) -> str:
    """'userTask' -> 'User Task', 'exclusiveGateway' -> 'Exclusive Gateway'."""
    words = re.sub(r"([a-z])([A-Z])", r"\1 \2", tag).split()
    label = " ".join(w[:1].upper() + w[1:] for w in words)
    return label.replace("Ad Hoc", "Ad-hoc")


@dataclass
class BpmnElement:
    id: str
    type: str
    name: str = ""
    documentation: str = ""
    process: str = ""
    lane: str = ""
    parent: str = ""                      # enclosing subprocess id
    incoming: list[str] = field(default_factory=list)
    outgoing: list[str] = field(default_factory=list)
    source_ref: str = ""                  # flows only
    target_ref: str = ""                  # flows only
    condition: str = ""                   # sequence flows only
    attributes: dict[str, str] = field(default_factory=dict)
    extension_text: str = ""              # flattened extensionElements (inputs, headers ...)
    event_definition: str = ""            # e.g. timerEventDefinition

    @property
    def label(self) -> str:
        return type_label(self.type)

    @property
    def category(self) -> str:
        if self.type in ACTIVITY_TYPES:
            return "activity"
        if self.type.endswith("Event"):
            return "event"
        if self.type.endswith("Gateway"):
            return "gateway"
        if self.type in FLOW_TYPES:
            return "flow"
        if self.type == "lane":
            return "lane"
        return "data" if self.type in DATA_TYPES else "other"


@dataclass
class BpmnModel:
    elements: dict[str, BpmnElement]
    processes: dict[str, str]             # process id -> name

    def display_name(self, element_id: str) -> str:
        el = self.elements.get(element_id)
        if el is None:
            return element_id
        return el.name or f"{el.label} {el.id}"

    def neighbour_ids(self, element_id: str) -> list[str]:
        """Ids of flow nodes directly connected to ``element_id`` by a sequence flow."""
        el = self.elements.get(element_id)
        if el is None:
            return []
        ids = []
        for flow_id in el.incoming + el.outgoing:
            flow = self.elements.get(flow_id)
            if not flow:
                continue
            other = flow.source_ref if flow.target_ref == element_id else flow.target_ref
            if other and other in self.elements and other not in ids:
                ids.append(other)
        return ids

    def neighbours(self, element_id: str) -> list[str]:
        """Names of flow nodes directly connected to ``element_id``."""
        return [self.display_name(i) for i in self.neighbour_ids(element_id)]


def _text(node) -> str:
    return " ".join(" ".join(node.itertext()).split()) if node is not None else ""


def parse_bpmn(xml_bytes: bytes) -> BpmnModel:
    if not xml_bytes or not xml_bytes.strip():
        raise BpmnParseError("The BPMN file is empty")
    if b"<!ENTITY" in xml_bytes[:4096]:
        raise BpmnParseError("XML entity declarations are not allowed")
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise BpmnParseError(f"Invalid XML: {exc}") from exc
    if local(root.tag) != "definitions":
        raise BpmnParseError("Not a BPMN 2.0 document (root element must be <definitions>)")

    elements: dict[str, BpmnElement] = {}
    processes: dict[str, str] = {}
    lane_of: dict[str, str] = {}

    def visit(node, process_name: str, parent_id: str):
        for child in node:
            tag = local(child.tag)
            if tag in {"laneSet", "childLaneSet"}:
                for lane in child.iter():
                    if local(lane.tag) != "lane":
                        continue
                    lane_name = lane.get("name", "")
                    for ref in lane:
                        if local(ref.tag) == "flowNodeRef" and ref.text:
                            lane_of[ref.text.strip()] = lane_name
                continue
            el_id = child.get("id")
            if not el_id or (tag not in FLOW_NODE_TYPES and tag not in FLOW_TYPES and tag not in DATA_TYPES):
                continue

            el = BpmnElement(id=el_id, type=tag, name=" ".join((child.get("name") or "").split()),
                             process=process_name, parent=parent_id)
            el.source_ref = child.get("sourceRef", "")
            el.target_ref = child.get("targetRef", "")
            for attr, value in child.attrib.items():
                key = local(attr)
                if key in IMPLEMENTATION_ATTRS or attr.startswith("{http://camunda") or \
                        attr.startswith("{http://camunda.org") or "zeebe" in attr:
                    el.attributes[key] = value
            for sub in child:
                sub_tag = local(sub.tag)
                if sub_tag == "documentation":
                    el.documentation = " ".join(filter(None, [el.documentation, _text(sub)]))
                elif sub_tag == "incoming" and sub.text:
                    el.incoming.append(sub.text.strip())
                elif sub_tag == "outgoing" and sub.text:
                    el.outgoing.append(sub.text.strip())
                elif sub_tag == "conditionExpression":
                    el.condition = _text(sub)
                elif sub_tag == "extensionElements":
                    el.extension_text = _text(sub)[:1000]
                    for ext in sub.iter():
                        for attr, value in ext.attrib.items():
                            key = local(attr)
                            if key in IMPLEMENTATION_ATTRS:
                                el.attributes.setdefault(key, value)
                elif sub_tag.endswith("EventDefinition"):
                    el.event_definition = sub_tag
            elements[el_id] = el

            if tag in {"subProcess", "transaction", "adHocSubProcess"}:
                visit(child, process_name, el_id)

    for node in root:
        tag = local(node.tag)
        if tag == "process":
            pid = node.get("id", "")
            processes[pid] = node.get("name", "") or pid
            visit(node, processes[pid], "")
        elif tag == "collaboration":
            for flow in node:
                if local(flow.tag) == "messageFlow" and flow.get("id"):
                    elements[flow.get("id")] = BpmnElement(
                        id=flow.get("id"), type="messageFlow", name=flow.get("name", ""),
                        source_ref=flow.get("sourceRef", ""), target_ref=flow.get("targetRef", ""),
                    )

    if not processes:
        raise BpmnParseError("No <process> element found in the BPMN file")

    for el_id, lane in lane_of.items():
        if el_id in elements:
            elements[el_id].lane = lane

    # Derive incoming/outgoing from flows if the modeller did not write them.
    for el in list(elements.values()):
        if el.type == "sequenceFlow":
            src, tgt = elements.get(el.source_ref), elements.get(el.target_ref)
            if src and el.id not in src.outgoing:
                src.outgoing.append(el.id)
            if tgt and el.id not in tgt.incoming:
                tgt.incoming.append(el.id)

    return BpmnModel(elements=elements, processes=processes)
