"""Analysis API: run BPMN change impact analysis and read affected source code."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response

from app.api.deps import get_store, read_upload
from app.bpmn.diff import diff_models
from app.bpmn.parser import parse_bpmn
from app.schemas import RerunRequest
from app.services import analysis as analysis_service
from app.store import Store

router = APIRouter(prefix="/api", tags=["Analysis"])

BPMN_EXT = (".bpmn", ".bpmn2", ".xml", ".bpm")


def _resolve_repo(store: Store, repository_id: Optional[str]) -> str:
    repo_id = repository_id or store.default_repo_id()
    if not repo_id:
        raise HTTPException(409, "No repository has been indexed yet. POST /api/repositories first.")
    return repo_id


@router.post("/analyses", status_code=201, summary="Run impact analysis for two BPMN versions")
def create_analysis(
    previous_bpmn: UploadFile = File(..., description="Previous (baseline) BPMN version"),
    updated_bpmn: UploadFile = File(..., description="Updated BPMN version"),
    repository_id: Optional[str] = Form(None, description="Defaults to the most recently indexed repository"),
    top_k: Optional[int] = Form(None, ge=1, le=50, description="Max code chunks per BPMN change"),
    min_relevance: Optional[int] = Form(None, ge=0, le=100, description="Relevance threshold (0-100)"),
    store: Store = Depends(get_store),
):
    previous = read_upload(previous_bpmn, "previous_bpmn", BPMN_EXT)
    updated = read_upload(updated_bpmn, "updated_bpmn", BPMN_EXT)
    repo_id = _resolve_repo(store, repository_id)
    index = store.get_index(repo_id)
    result = analysis_service.run_analysis(
        index, previous, updated,
        previous_name=previous_bpmn.filename or "previous.bpmn",
        updated_name=updated_bpmn.filename or "updated.bpmn",
        top_k=top_k, min_relevance=min_relevance,
    )
    store.save_analysis(result, previous, updated)
    return analysis_service.public_view(result)


@router.get("/analyses", summary="List previous analyses")
def list_analyses(repository_id: Optional[str] = Query(None), store: Store = Depends(get_store)):
    return store.list_analyses(repository_id)


@router.get("/analyses/{run_id}", summary="Analysis result: summary, BPMN changes, ranked affected files")
def get_analysis(run_id: str, store: Store = Depends(get_store)):
    return analysis_service.public_view(store.get_analysis(run_id))


@router.get("/analyses/{run_id}/changes", summary="Detected BPMN changes")
def get_changes(run_id: str, include_structural: bool = Query(False), store: Store = Depends(get_store)):
    changes = store.get_analysis(run_id)["bpmn_changes"]
    return [c for c in changes if include_structural or not c["structural_only"]]


@router.get("/analyses/{run_id}/changes/{change_id}", summary="One BPMN change and the code it maps to")
def get_change(run_id: str, change_id: str, store: Store = Depends(get_store)):
    analysis = store.get_analysis(run_id)
    change = next((c for c in analysis["bpmn_changes"] if c["id"] == change_id), None)
    if change is None:
        raise HTTPException(404, f"Change '{change_id}' not found")
    files = {f["id"]: f for f in analysis["affected_files"]}
    matches = [
        {**m, "file_id": fid, "file_name": files[fid]["name"], "path": files[fid]["path"]}
        for fid, ms in analysis["matches"].items() for m in ms if m["change_id"] == change_id
    ]
    matches.sort(key=lambda m: m["relevance"], reverse=True)
    return {"change": change, "matches": matches}


@router.get("/analyses/{run_id}/files", summary="Ranked potentially affected source files")
def get_affected_files(run_id: str, store: Store = Depends(get_store)):
    return store.get_analysis(run_id)["affected_files"]


@router.get("/analyses/{run_id}/files/{file_id}",
            summary="Affected code detail for one file (Code Inspector)")
def get_file_detail(
    run_id: str, file_id: str,
    chunk_id: Optional[str] = Query(None, description="Show this matched chunk instead of the best one"),
    full: bool = Query(False, description="Also return the whole file with highlighted ranges"),
    store: Store = Depends(get_store),
):
    analysis = store.get_analysis(run_id)
    index = store.get_index(analysis["repository"]["id"])
    detail = analysis_service.file_detail(analysis, index, file_id, chunk_id=chunk_id, full_file=full)
    if detail is None:
        raise HTTPException(404, f"File '{file_id}' is not among the affected files of {run_id}")
    return detail


@router.post("/analyses/{run_id}/rerun", status_code=201,
             summary="Re-run an analysis with the same BPMN files (e.g. after re-indexing)")
def rerun_analysis(run_id: str, body: Optional[RerunRequest] = None, store: Store = Depends(get_store)):
    body = body or RerunRequest()
    old = store.get_analysis(run_id)
    previous, updated = store.get_analysis_inputs(run_id)
    index = store.get_index(old["repository"]["id"])
    result = analysis_service.run_analysis(
        index, previous, updated,
        previous_name=old["inputs"]["previous_file"], updated_name=old["inputs"]["updated_file"],
        top_k=body.top_k or old["parameters"]["top_k_chunks_per_change"],
        min_relevance=body.min_relevance if body.min_relevance is not None else old["parameters"]["min_relevance"],
    )
    result["rerun_of"] = run_id
    store.save_analysis(result, previous, updated)
    return analysis_service.public_view(result)


@router.get("/analyses/{run_id}/report", summary="Download the full analysis report (JSON)")
def download_report(run_id: str, store: Store = Depends(get_store)):
    analysis = store.get_analysis(run_id)
    body = json.dumps(analysis, indent=2, ensure_ascii=False)
    return Response(
        content=body, media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="impact-analysis-{run_id}.json"'},
    )


@router.post("/bpmn/diff", tags=["BPMN"], summary="Detect changes between two BPMN files (no retrieval)")
def bpmn_diff(
    previous_bpmn: UploadFile = File(...),
    updated_bpmn: UploadFile = File(...),
    include_structural: bool = Form(False),
):
    old = parse_bpmn(read_upload(previous_bpmn, "previous_bpmn", BPMN_EXT))
    new = parse_bpmn(read_upload(updated_bpmn, "updated_bpmn", BPMN_EXT))
    changes = diff_models(old, new)
    return [
        {**c.to_dict(), "type": c.type_label}
        for c in changes if include_structural or not c.structural_only
    ]
