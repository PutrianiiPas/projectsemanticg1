# Backend — Semantic Retrieval API 🔎

Python (FastAPI) service that finds the source code most likely affected by a change
in a BPMN process. It covers the **Semantic Retrieval** phase of the project:

| Task | Where |
|---|---|
| Access and collect repository source code | `app/indexing/repo_source.py` — local folder, Git URL (shallow clone) or `.zip` upload |
| Extract relevant code information | `app/indexing/extractors.py` — classes, functions, methods, API routes, workflow handlers, numeric constants |
| Embed BPMN and source code | `app/retrieval/embeddings.py`, `app/retrieval/query.py`, `app/indexing/indexer.py` |
| Semantic similarity | `app/retrieval/retriever.py` — cosine similarity + keyword alignment |
| Ranking by relevance score | `app/retrieval/retriever.py`, `app/services/analysis.py` |
| Retrieval explanation | `app/retrieval/explain.py` — why it matched + recommended action |
| API for analysis and affected-code detail | `app/api/` — see [Endpoints](#endpoints) |

Outputs: **Code Indexing** (`/api/repositories/...`), **Semantic Retrieval** (`/api/analyses`,
`/api/repositories/{id}/search`) and **API Analysis** (`/api/analyses/{id}/files/{file_id}` ...).

BPMN parsing and change detection (`app/bpmn/`) are included so the pipeline runs end to
end; the BPMN Processing work can replace or extend them as long as it produces the
same `BpmnChange` objects.

---

## Quick start

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

* API docs (Swagger): http://localhost:8000/docs
* On first start the bundled sample repository
  (`samples/repos/ecommerce-management-system`) is indexed automatically.
* Try it with the sample BPMN files in `samples/bpmn/` (v1 → v2).

Without starting the server:

```bash
python scripts/demo.py                       # sample repo + sample BPMN
python scripts/demo.py --repo /path/to/repo --previous old.bpmn --updated new.bpmn --out reports/run.json
```

Tests: `pip install -r requirements-dev.txt && pytest`

### Better embeddings (optional)

```bash
pip install -r requirements-sbert.txt        # sentence-transformers
```

With `EMBEDDING_BACKEND=auto` (default) the API uses a multilingual transformer model
(`paraphrase-multilingual-MiniLM-L12-v2`) when the package is installed, otherwise it falls
back to TF-IDF. Re-index the repository after switching
(`POST /api/repositories/{id}/reindex`).

---

## How it works

```
             ┌──────────────── Code Indexing ────────────────┐
 repository ─▶ collect files ─▶ extract chunks ─▶ text repr. ─▶ embed ─▶ index (data/repos/<id>)
                               (method, class, route,          (TF-IDF or
                                handler, constants)             sentence-transformers)

             ┌──────────────── Semantic Retrieval ───────────────────────────────┐
 BPMN v1+v2 ─▶ parse ─▶ diff ─▶ change → query ─▶ cosine + keyword alignment ─▶ rank ─▶ explain
                         (Added / Modified /      (name, previous name,
                          Deleted)                  topic, docs, condition,
                                                    numbers)
```

### 1. Code indexing
* Skips `node_modules`, build output, minified and very large files.
* Splits every file into **chunks**: methods, functions, classes, TS interfaces/enums,
  Express-style routes (`router.post('/orders/:id/approve', …)`) and workflow handlers
  (`client.subscribe('authorize-payment', …)` — these map almost 1:1 to BPMN service tasks),
  plus one overview chunk per file. Python uses `ast`; brace languages (TS/JS, Java, Kotlin,
  C#, Go, PHP) use declaration patterns with a brace matcher; others use line windows.
* For each chunk it stores the identifier terms (`evaluateOrderApproval` → evaluate, order,
  approval), comments, code terms, path terms and **numeric constants it uses**
  (`HIGH_VALUE_ORDER_THRESHOLD = 10000`), so a BPMN condition `amount >= 10000` can match it.
* Text normalisation is shared by BPMN and code: identifier splitting, stemming, stop-word
  removal and an Indonesian→English glossary (`Setujui Pesanan` ≈ `approveOrder`).

### 2. Embedding & similarity
Each BPMN change becomes a query built from its name, previous name (code often still uses
the old one), implementation binding (Camunda topic / delegate class), documentation,
condition and changed values. Lane and neighbouring activities are added as light context.

```
semantic = calibrate(cosine(embed(change), embed(chunk)))          ∈ [0,1]
lexical  = Σ weight(term) · strength(where it matched) / Σ weight  ∈ [0,1]
           strength: name 1.0 · path 0.9 · comments 0.8 · code 0.6 · synonym ×0.5
           + 0.15 per shared numeric value (max 0.25)
final    = (0.6 · semantic + 0.4 · lexical) · prior(kind)          → relevance = round(100·final)
```

`prior` slightly prefers concrete units (methods, routes, handlers) over whole-file / class /
type chunks, and down-weights constructors and tests. Weights are configurable.

### 3. Ranking
Per change, the top-k chunks with relevance ≥ `MIN_RELEVANCE` (35) are kept. For an *Added*
activity with no match above the threshold, the closest existing code is still reported
(`closest_match: true`) as the place where the new logic will probably go. Files are ranked
by their best chunk, with a small bonus when one file is linked to several changes.

### 4. Retrieval explanation
Generated from the evidence the scorer actually used, e.g.

> `OrderService.evaluateOrderApproval` is linked to the modified Sequence Flow “amount >= 5000 …”:
> its code uses amount; its name contains order and approve; it uses
> HIGH_VALUE_ORDER_THRESHOLD = 10000, a value from the BPMN rule. Semantic similarity 0.37 …
>
> **Recommended action:** The condition changed from `${amount >= 10000}` to
> `${amount >= 5000}` — update HIGH_VALUE_ORDER_THRESHOLD (currently 10000, line 11).

---

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status, embedding backend |
| **Code Indexing** | | |
| GET | `/api/repositories` | Indexed repositories |
| POST | `/api/repositories` | Index a repo: `{"name", "source": "<local path or git URL>", "branch"?, "description"?}` |
| POST | `/api/repositories/upload` | Index a repo from a `.zip` (multipart: `name`, `archive`) |
| GET | `/api/repositories/{id}` | Repository metadata |
| POST | `/api/repositories/{id}/reindex` | Rebuild the index (re-clones Git sources) |
| DELETE | `/api/repositories/{id}` | Remove repository + index |
| GET | `/api/repositories/{id}/files` | Indexed files |
| GET | `/api/repositories/{id}/chunks?file_id=&include_code=` | Indexed code chunks |
| POST | `/api/repositories/{id}/search` | Free-text semantic search `{"query", "top_k"}` |
| **Analysis** | | |
| POST | `/api/analyses` | Multipart: `previous_bpmn`, `updated_bpmn`, optional `repository_id`, `top_k`, `min_relevance` |
| GET | `/api/analyses` | Analysis history |
| GET | `/api/analyses/{run}` | Summary, BPMN changes, ranked affected files |
| GET | `/api/analyses/{run}/changes` | BPMN changes (`?include_structural=true` for re-wiring only changes) |
| GET | `/api/analyses/{run}/changes/{change_id}` | One change + all code it maps to |
| GET | `/api/analyses/{run}/files` | Ranked affected files |
| GET | `/api/analyses/{run}/files/{file_id}?chunk_id=&full=` | **Code Inspector** payload: code lines with highlights, BPMN activity, explanation, alignment, recommended action, other matched segments |
| POST | `/api/analyses/{run}/rerun` | Re-run with the same BPMN files (e.g. after re-indexing) |
| GET | `/api/analyses/{run}/report` | Full JSON report download |
| POST | `/api/bpmn/diff` | BPMN change detection only |

```bash
curl -F previous_bpmn=@samples/bpmn/order_process_v1.bpmn \
     -F updated_bpmn=@samples/bpmn/order_process_v2.bpmn \
     http://localhost:8000/api/analyses
```

---

## Frontend integration

The web app is already wired to this API through `src/lib/api.ts`:

| Page | Call | Shows |
|---|---|---|
| Upload → "Start New Analysis" | `createAnalysis(prev, updated)` | navigates to `/analysis?run=<id>` |
| Analysis Results | `getAnalysis(run)` (latest run if no `?run=`) | pipeline id, summary, BPMN change cards, ranked affected files |
| Export Report / Re-run | `reportUrl(run)` / `rerunAnalysis(run)` | JSON download / new run |
| Code Inspector | `getFileDetail(run, fileId, chunkId?)` | highlighted code, BPMN activity, explanation, alignment, recommended action, other matched sections |

`next.config.ts` forwards `/api/*` from the web app to `http://127.0.0.1:8000` (override
with `BACKEND_URL`), so the browser only uses `http://localhost:3000`. Start both with
`npm run dev:all` from the project root. To call the API directly from the browser instead,
set `NEXT_PUBLIC_API_URL` in `.env.local`.

---|---|---|
| Home | `listRepositories()` | `name`, `description`, `languages` |
| Upload → "Start New Analysis" | `createAnalysis(prev, updated)` | returns `id`; navigate to `/analysis?run=<id>` |
| Analysis Results | `getAnalysis(run)` | `id` (pipeline id), `summary.total_changes`, `summary.affected_files`, `bpmn_changes[]` → `type`, `status`, `title`, `element_id`; `affected_files[]` → `name`, `path`, `description`, `lines`, `score`; link `View Code` with `file.id` |
| Export Report | `reportUrl(run)` | JSON download |
| Re-run | `rerunAnalysis(run)` | returns a new run id |
| Code Inspector | `getFileDetail(run, fileId)` | `code[]` (`number`, `content`, `highlighted`), `context`, `bpmn_activity`, `retrieval_explanation`, `alignment.similarity`, `token`, `symbol`, `recommended_action`, `score` |

Set `NEXT_PUBLIC_API_URL` in `.env.local` if the API is not on `http://localhost:8000`.

---

## Configuration

Environment variables (see `.env.example`; start with `uvicorn app.main:app --env-file .env`):
`EMBEDDING_BACKEND`, `SBERT_MODEL`, `WEIGHT_SEMANTIC`, `WEIGHT_LEXICAL`, `MIN_RELEVANCE`,
`TOP_K_CHUNKS`, `MAX_AFFECTED_FILES`, `CORS_ORIGINS`, `AUTO_INDEX_SAMPLE`, `DATA_DIR`.

## Project structure

```
backend/
├── app/
│   ├── main.py              FastAPI app, CORS, error handling, sample bootstrap
│   ├── config.py            settings (env vars)
│   ├── store.py             file-based storage for indexes and analyses
│   ├── schemas.py           request/response models
│   ├── api/                 repositories.py (Code Indexing), analyses.py (Analysis)
│   ├── bpmn/                parser.py, diff.py
│   ├── indexing/            repo_source.py, extractors.py, text.py, indexer.py
│   ├── retrieval/           embeddings.py, query.py, retriever.py, explain.py
│   └── services/            analysis.py (pipeline + detail), repositories.py
├── samples/                 sample target repo + BPMN v1/v2
├── scripts/demo.py          CLI demo
└── tests/
```

## Limitations

* TF-IDF (offline default) is lexical with synonym expansion; install sentence-transformers
  for real semantic matching of paraphrases.
* Brace-language extraction is pattern-based rather than a full parser; unusual syntax may be
  chunked as a larger unit or fall back to line windows.
* Relevance scores are heuristic and calibrated on the sample; tune `MIN_RELEVANCE` and the
  weights on your own repository.
* Storage is file-based and single-process; for large repositories swap the in-memory vector
  matrix for a vector database (FAISS, Chroma, pgvector).
