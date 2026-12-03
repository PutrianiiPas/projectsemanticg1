from app.services.analysis import file_detail, run_analysis, search


def _best_symbols(analysis, title_prefix):
    change = next(c for c in analysis["bpmn_changes"] if c["title"].startswith(title_prefix))
    found = []
    for ms in analysis["matches"].values():
        found += [m for m in ms if m["change_id"] == change["id"]]
    found.sort(key=lambda m: -m["relevance"])
    return [m["qualified_name"] for m in found]


def test_index_contents(sample_index):
    meta = sample_index.meta
    assert meta["file_count"] >= 20 and meta["chunk_count"] > 100
    chunk = next(c for c in sample_index.chunks if c.symbol == "evaluateOrderApproval")
    assert "10000" in chunk.numbers  # resolved through HIGH_VALUE_ORDER_THRESHOLD


def test_each_change_retrieves_the_expected_code(sample_index, bpmn_v1, bpmn_v2):
    a = run_analysis(sample_index, bpmn_v1, bpmn_v2)
    assert a["summary"]["total_changes"] == 6
    assert "OrderService.evaluateOrderApproval" in _best_symbols(a, "Approve High-Value Order")[:4]
    assert _best_symbols(a, "Verify Payment Authorization")[0].startswith("PaymentService.")
    assert _best_symbols(a, "Send Delay Notification")[0].startswith("NotificationService.")
    assert _best_symbols(a, "Print Paper Invoice")[0] == "InvoiceService.printPaperInvoice"
    assert _best_symbols(a, "amount >= 5000")[0] == "OrderService.evaluateOrderApproval"


def test_files_are_ranked_and_unrelated_code_is_excluded(sample_index, bpmn_v1, bpmn_v2):
    a = run_analysis(sample_index, bpmn_v1, bpmn_v2)
    scores = [f["score"] for f in a["affected_files"]]
    assert scores == sorted(scores, reverse=True)
    paths = {f["path"] for f in a["affected_files"]}
    assert "src/services/orderService.ts" in paths
    assert "src/services/authService.ts" not in paths
    assert "src/utils/logger.ts" not in paths


def test_explanations_and_actions(sample_index, bpmn_v1, bpmn_v2):
    a = run_analysis(sample_index, bpmn_v1, bpmn_v2)
    order_service = next(f for f in a["affected_files"] if f["name"] == "orderService.ts")
    detail = file_detail(a, sample_index, order_service["id"])
    assert detail["retrieval_explanation"]
    assert "HIGH_VALUE_ORDER_THRESHOLD" in detail["recommended_action"]
    assert any(line["highlighted"] for line in detail["code"])
    assert detail["bpmn_activity"]["status"] in {"Modified", "Added", "Deleted"}


def test_free_text_search_indonesian(sample_index):
    results = search(sample_index, "kirim email ke pelanggan", top_k=3)
    assert results[0]["path"].endswith("notificationService.ts")
