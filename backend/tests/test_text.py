from app.indexing.text import expand_tokens, split_identifier, tokenize


def test_split_identifier():
    assert split_identifier("evaluateOrderApproval") == ["evaluate", "order", "approval"]
    assert split_identifier("HIGH_VALUE_threshold") == ["high", "value", "threshold"]
    assert split_identifier("Approve High-Value Order") == ["approve", "high", "value", "order"]


def test_bpmn_label_and_identifier_share_tokens():
    label = set(tokenize("Approve High-Value Order"))
    code = set(tokenize("evaluateOrderApproval"))
    assert {"approv", "order"} <= label & code


def test_indonesian_labels_are_translated():
    assert set(tokenize("Kirim Notifikasi Keterlambatan")) == set(tokenize("sendDelayNotification"))


def test_synonym_expansion():
    added = expand_tokens(tokenize("Verify Payment"))
    assert "valid" in added and "check" in added
