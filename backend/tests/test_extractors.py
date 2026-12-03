from app.indexing.extractors import extract_chunks


def _names(chunks):
    return {(c.kind, (c.parent + "." if c.parent else "") + c.symbol) for c in chunks}


def test_typescript_class_methods(sample_repo):
    src = (sample_repo / "src/services/orderService.ts").read_text()
    chunks = extract_chunks(src, "TypeScript")
    names = _names(chunks)
    assert ("method", "OrderService.evaluateOrderApproval") in names
    assert ("method", "OrderService.cancelOrder") in names
    chunk = next(c for c in chunks if c.symbol == "evaluateOrderApproval")
    assert chunk.start_line == 41 and chunk.end_line == 48
    assert "high-value" in chunk.doc


def test_type_literal_return_type_does_not_break_body(sample_repo):
    src = (sample_repo / "src/services/inventoryService.ts").read_text()
    chunk = next(c for c in extract_chunks(src, "TypeScript") if c.symbol == "checkStockAvailability")
    assert chunk.end_line - chunk.start_line >= 8


def test_routes_and_worker_handlers(sample_repo):
    routes = extract_chunks((sample_repo / "src/routes/orderRoutes.ts").read_text(), "TypeScript")
    assert ("route", "POST /orders/:orderId/approve") in _names(routes)
    workers = extract_chunks((sample_repo / "src/workflow/workflowDispatcher.ts").read_text(), "TypeScript")
    handler = next(c for c in workers if c.kind == "handler" and "authorize-payment" in c.symbol)
    assert "Authorize Payment" in handler.doc


def test_python_and_java():
    py = "class OrderService:\n    def approve_order(self, oid):\n        return oid\n\ndef notify(c):\n    pass\n"
    assert {("method", "OrderService.approve_order"), ("function", "notify")} <= _names(extract_chunks(py, "Python"))
    java = (
        "public class PaymentService {\n"
        "  public boolean verifyAuthorization(String code) throws IOException {\n"
        "    if (code == null) { return false; }\n    return true;\n  }\n}\n"
    )
    assert ("method", "PaymentService.verifyAuthorization") in _names(extract_chunks(java, "Java"))


def test_unknown_language_falls_back_to_windows():
    chunks = extract_chunks("\n".join(f"line {i}" for i in range(130)), "Ruby")
    assert any(c.kind == "window" for c in chunks)
