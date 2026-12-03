import pytest

from app.bpmn.diff import diff_models
from app.bpmn.parser import BpmnParseError, parse_bpmn


def test_parse(bpmn_v1):
    model = parse_bpmn(bpmn_v1)
    task = model.elements["Task_ManualApprove_01b"]
    assert task.type == "userTask" and task.name == "Approve Order"
    assert task.lane == "Finance"
    assert model.elements["Service_AuthPayment_99x"].attributes["topic"] == "authorize-payment"
    assert "10000" in model.elements["Flow_HighValue_Yes"].condition


def test_diff_detects_semantic_changes(bpmn_v1, bpmn_v2):
    changes = diff_models(parse_bpmn(bpmn_v1), parse_bpmn(bpmn_v2))
    semantic = {(c.element_id, c.status) for c in changes if not c.structural_only}
    assert semantic == {
        ("Task_ManualApprove_01b", "Modified"),
        ("Service_AuthPayment_99x", "Modified"),
        ("Task_NotifyDelay_33a", "Added"),
        ("Task_PrintInvoice", "Deleted"),
        ("Flow_HighValue_Yes", "Modified"),
        ("Flow_HighValue_No", "Modified"),
    }
    approve = next(c for c in changes if c.element_id == "Task_ManualApprove_01b")
    assert approve.previous_title == "Approve Order"
    assert {d.field for d in approve.details} >= {"name", "documentation"}


def test_renaming_a_neighbour_is_not_a_change(bpmn_v1, bpmn_v2):
    changes = diff_models(parse_bpmn(bpmn_v1), parse_bpmn(bpmn_v2))
    gateway = [c for c in changes if c.element_id == "Gateway_HighValue"]
    assert gateway == []  # only its neighbours were renamed


def test_identical_files_have_no_changes(bpmn_v1):
    assert diff_models(parse_bpmn(bpmn_v1), parse_bpmn(bpmn_v1)) == []


@pytest.mark.parametrize("payload", [b"", b"not xml", b"<root/>", b"<definitions/>"])
def test_invalid_bpmn(payload):
    with pytest.raises(BpmnParseError):
        parse_bpmn(payload)
