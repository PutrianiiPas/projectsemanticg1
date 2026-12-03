// Client for the Semantic Retrieval backend (see backend/README.md).
//
// By default requests go to /api/* on the web app itself, which next.config.ts
// forwards to the backend (http://127.0.0.1:8000). Set NEXT_PUBLIC_API_URL in
// .env.local only if you want the browser to call the backend directly.

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "");

export const BACKEND_HINT =
  "Cannot reach the analysis backend. Start it with `npm run dev:all` (or run uvicorn in backend/).";

export type ChangeStatus = "Added" | "Modified" | "Deleted";

export type ChangeDetail = {
  field: string;
  label: string;
  before: string;
  after: string;
};

export type BpmnChange = {
  id: string; // change id, e.g. "chg-1"
  element_id: string; // BPMN element id, e.g. "Task_ManualApprove_01b"
  element_type: string; // e.g. "userTask"
  type: string; // display label, e.g. "User Task"
  category: "activity" | "event" | "gateway" | "flow" | "data" | "lane" | "other";
  status: ChangeStatus;
  title: string;
  previous_title: string;
  lane: string;
  documentation: string;
  condition: string;
  details: ChangeDetail[];
  structural_only: boolean;
  affected_file_ids: string[];
  affected_file_count: number;
};

export type AffectedFile = {
  id: string; // use this in /code-inspector?file=<id>
  name: string;
  path: string;
  description: string; // e.g. "TypeScript Service"
  language: string;
  role: string;
  lines: number;
  score: number; // relevance 0-100
  similarity: number; // raw cosine similarity of the best match
  lexical: number;
  matched_changes: {
    change_id: string;
    title: string;
    status: ChangeStatus;
    type: string;
    relevance: number;
  }[];
  top_match: {
    chunk_id: string;
    symbol: string;
    qualified_name: string;
    kind: string;
    start_line: number;
    end_line: number;
    change_id: string;
  };
  explanation: string;
  match_count: number;
};

export type Analysis = {
  id: string; // e.g. "RUN-1A2B3C4D"
  created_at: string;
  method: string;
  repository: {
    id: string;
    name: string;
    description: string;
    languages: string[];
    file_count: number;
    chunk_count: number;
    total_lines: number;
    embedder: string;
    indexed_at: string;
  };
  inputs: { previous_file: string; updated_file: string; process: string };
  summary: {
    total_changes: number;
    structural_changes: number;
    added: number;
    modified: number;
    deleted: number;
    affected_files: number;
    affected_chunks: number;
    unmatched_changes: string[];
  };
  bpmn_changes: BpmnChange[];
  affected_files: AffectedFile[];
  rerun_of?: string;
};

export type CodeLine = {
  number: number;
  content: string;
  highlighted: boolean; // inside the affected code unit
  matched: boolean; // line contains a matched term / value
};

export type CodeMatch = {
  chunk_id: string;
  change_id: string;
  change_title: string;
  change_status: ChangeStatus;
  change_type: string;
  symbol: string;
  qualified_name: string;
  kind: string;
  start_line: number;
  end_line: number;
  relevance: number;
  cosine: number;
  semantic: number;
  lexical: number;
  matched_terms: { term: string; matched: string; where: string; via: string; source: string }[];
  matched_numbers: string[];
  explanation: string;
  recommended_action: string;
  closest_match: boolean;
  context: string;
  code: CodeLine[];
};

export type FileDetail = {
  id: string;
  name: string;
  path: string;
  language: string;
  description: string;
  role: string;
  lines: number;
  score: number;
  project: string;
  analysis_id: string;
  context: string;
  code: CodeLine[];
  bpmn_activity: {
    change_id: string;
    element_id: string;
    title: string;
    previous_title: string;
    type: string;
    status: ChangeStatus;
    lane: string;
    details: ChangeDetail[];
  };
  retrieval_explanation: string;
  recommended_action: string;
  alignment: { similarity: number; semantic: number; lexical: number; relevance: number };
  token: string;
  symbol: string;
  primary_match: string;
  segments: CodeMatch[];
  related_changes: AffectedFile["matched_changes"];
  full_code?: CodeLine[];
};

export type Repository = Analysis["repository"] & { source: string };

export type AnalysisListItem = {
  id: string;
  created_at: string;
  repository: string;
  repository_id: string;
  inputs: Analysis["inputs"];
  summary: Analysis["summary"];
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init });
  } catch {
    throw new Error(BACKEND_HINT);
  }
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    let fromApi = false;
    try {
      const body = await res.json();
      if (body?.detail) {
        fromApi = true;
        message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
      }
    } catch {
      // not a JSON error from the API
    }
    // The dev proxy answers 500 with an HTML page when the backend is down.
    if (!fromApi && res.status >= 500) message = BACKEND_HINT;
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export function listRepositories() {
  return request<Repository[]>("/api/repositories");
}

export function createAnalysis(previous: File, updated: File, repositoryId?: string) {
  const form = new FormData();
  form.append("previous_bpmn", previous);
  form.append("updated_bpmn", updated);
  if (repositoryId) form.append("repository_id", repositoryId);
  return request<Analysis>("/api/analyses", { method: "POST", body: form });
}

export function listAnalyses() {
  return request<AnalysisListItem[]>("/api/analyses");
}

/** Id of the most recent analysis, or null if none has been run yet. */
export async function getLatestAnalysisId(): Promise<string | null> {
  const runs = await listAnalyses();
  return runs[0]?.id ?? null;
}

export function getAnalysis(runId: string) {
  return request<Analysis>(`/api/analyses/${encodeURIComponent(runId)}`);
}

export function rerunAnalysis(runId: string) {
  return request<Analysis>(`/api/analyses/${encodeURIComponent(runId)}/rerun`, { method: "POST" });
}

export function getFileDetail(runId: string, fileId: string, chunkId?: string) {
  const qs = chunkId ? `?chunk_id=${encodeURIComponent(chunkId)}` : "";
  return request<FileDetail>(
    `/api/analyses/${encodeURIComponent(runId)}/files/${encodeURIComponent(fileId)}${qs}`
  );
}

export function reportUrl(runId: string) {
  return `${API_URL}/api/analyses/${encodeURIComponent(runId)}/report`;
}
