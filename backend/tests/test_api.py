"""HTTP-level tests. Need fastapi + httpx (included in requirements-dev.txt)."""

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # runs startup: indexes the sample repository
        yield c


def test_health_and_sample_repo(client):
    assert client.get("/api/health").json()["status"] == "ok"
    repos = client.get("/api/repositories").json()
    assert repos and repos[0]["id"] == "ecommerce-management-system"


def test_full_flow(client, bpmn_v1, bpmn_v2):
    res = client.post("/api/analyses", files={
        "previous_bpmn": ("v1.bpmn", bpmn_v1, "application/xml"),
        "updated_bpmn": ("v2.bpmn", bpmn_v2, "application/xml"),
    })
    assert res.status_code == 201, res.text
    analysis = res.json()
    run_id = analysis["id"]
    assert analysis["summary"]["total_changes"] == 6
    assert analysis["affected_files"]

    file_id = analysis["affected_files"][0]["id"]
    detail = client.get(f"/api/analyses/{run_id}/files/{file_id}").json()
    assert detail["code"] and detail["retrieval_explanation"]

    change = client.get(f"/api/analyses/{run_id}/changes/chg-1").json()
    assert change["matches"]

    report = client.get(f"/api/analyses/{run_id}/report")
    assert "attachment" in report.headers["content-disposition"]

    assert client.post(f"/api/analyses/{run_id}/rerun").status_code == 201


def test_errors(client, bpmn_v2):
    bad_ext = client.post("/api/analyses", files={
        "previous_bpmn": ("notes.txt", b"hello", "text/plain"),
        "updated_bpmn": ("v2.bpmn", bpmn_v2, "application/xml"),
    })
    assert bad_ext.status_code == 415
    bad_xml = client.post("/api/analyses", files={
        "previous_bpmn": ("v1.bpmn", b"<foo/>", "application/xml"),
        "updated_bpmn": ("v2.bpmn", bpmn_v2, "application/xml"),
    })
    assert bad_xml.status_code == 422
    assert client.get("/api/analyses/RUN-MISSING").status_code == 404


def test_search(client):
    res = client.post("/api/repositories/ecommerce-management-system/search",
                      json={"query": "print invoice", "top_k": 3})
    assert res.json()["results"][0]["path"].endswith("invoiceService.ts")
