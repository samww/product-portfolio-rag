# Backend: Architecture & RAG Pipeline

## Stack

| Layer | Technology |
|---|---|
| Language | Python 3.12 |
| Package manager | uv (all deps, venvs, script running — never pip) |
| Web framework | FastAPI |
| LLM | OpenAI GPT-6.1 Terra (generation), text-embedding-3-small (embeddings) |
| Vector store | ChromaDB — persistent, local file at `.chroma/`, single collection named `"portfolio"` |
| Document count | 44 total (30 applications + 14 products) |

**Build constraints:** No LangChain or LlamaIndex — RAG pipeline implemented directly with OpenAI SDK and ChromaDB SDK. All dependency management via `uv add`.

## Request flow

**Free-text query (`GET /query/stream` or `POST /query`):**
```
query → embed via text-embedding-3-small
      → ChromaDB: top-k application docs + top-k product docs, merged by distance
      → GPT-6.1 Terra (reasoning_effort=none, temperature=0) with SYSTEM_PROMPT + retrieved context
      → streamed token deltas (SSE) or full JSON
```

Top-k makes aggregate questions ("which apps…", "highest ROI…") incomplete. This is deliberate, kept as a demo of a RAG limitation — do not change retrieval or `top_k` unless asked. See ADR 8.

**Risk summary (`POST /summarise`, no body):**
```
→ ChromaDB metadata filter: High/Critical risk OR empty owner (no semantic search)
→ GPT-6.1 Terra (reasoning_effort=low) with SUMMARY_SYSTEM_PROMPT + filtered docs, response_format=SummaryReport
→ structured JSON (no streaming — structured output requires complete response)
```

## Module map

### Ingestion — `src/ingest/`

| Module | Responsibility |
|---|---|
| `_loader.py` | Reads `data/applications.json` + `data/products.json` → typed dataclass objects |
| `_joiner.py` | Enriches each product with computed fields (costs, ROI, risk, EOL, revenue at risk — see data-model.md). Also exports `compute_app_arr_at_risk` and `compute_app_product_exposures`. |
| `_chunker.py` | Formats each record as a labelled text block. First-line prefixes `"Application: "` / `"Product: "` are parsed by `retriever.parse_doc_source`. |
| `_indexer.py` | Embeds all 44 docs, upserts into `"portfolio"` collection with metadata, calls `pca.fit()`, returns `PcaArtifact`. |
| `pca.py` | `PcaArtifact`: `fit()` SVD → writes `.chroma/pca.npz` + `points.json` (path set by `--points-path`; production target is `src/api/static/points.json`); `project()` applies stored components. |
| `ingestor.py` | `Ingestor` orchestrates load→enrich→chunk→index→PCA. `run(reset=False)` is a no-op if already populated. `exposures()` returns per-app exposures dict. Only public exports from `src/ingest/`. |

Entry point: `scripts/ingest.py` — ≤20 lines; constructs `chromadb.PersistentClient`, an `embed` callable, and delegates everything to `Ingestor(collection, embed).run(reset=args.reset)`.

### Query — `src/rag/`

| Module | Responsibility |
|---|---|
| `retriever.py` | `retrieve()`: embeds query, fetches top-k apps + products, merges by distance. `retrieve_at_risk_docs()`: metadata filter for High/Critical/ownerless docs. `parse_doc_source(doc)`: returns `(kind, name)` from first line; `kind` ∈ `{"application","product",None}`. |
| `embeddings.py` | `build_embed(openai_client)`: the one embed function, used by ingestion, the API and the evals. Model is `EMBEDDING_MODEL`. |
| `prompts.py` | `SYSTEM_PROMPT`: cite app names, trace dependency chains, fallback phrase when context is insufficient. `SUMMARY_SYSTEM_PROMPT`: structured `SummaryReport` with prioritised findings. |
| `generator.py` | `generate_answer()` / `generate_answer_stream()`: free-text RAG; both send the request built by `_chat_request()`. `generate_summary()`: structured output via `chat.completions.parse` — `product_exposures` excluded from LLM schema and injected downstream by `SummaryService`. Model and per-call reasoning effort are module constants (`CHAT_MODEL`, `CHAT_REASONING_EFFORT`, `SUMMARY_REASONING_EFFORT`). GPT-6 models reject `temperature` unless reasoning effort is `"none"` — only the chat paths pass it. Rationale: ADR 7. |

### Summary orchestration — `src/rag/summary/`

Ports-and-adapters package owning the `/summarise` composition. Pure in-process; no FastAPI, Chroma, or OpenAI awareness in the domain module.

| Module | Responsibility |
|---|---|
| `ports.py` | `AtRiskRecordsSource` and `ExposureLookup` Protocols; `StructuredAnalyst` as a `Callable[[Sequence[RetrievedDoc]], SummaryReport]` type alias |
| `service.py` | `SummaryService` — frozen dataclass with a single `run()` method: fetch records → call analyst → inject `product_exposures` into each `RiskFinding` |
| `adapters.py` | `ChromaAtRiskSource` wraps `retrieve_at_risk_docs(collection)`; `DictExposureLookup` wraps the dict returned by `Ingestor(...).exposures()` (contract: returns `[]` for unknown apps, never raises) |

### Evals — `src/evals/`

24 fixed questions run through the chat pipeline and scored without an LLM judge. Entry points: `scripts/eval.py` and the `/evals` endpoints (see api.md). Tests use fake clients and never call OpenAI.

The suite doesn't cover `/summarise`. Answers can vary slightly between runs, so rerun a surprising result by ID before treating it as a regression.

| Module | Responsibility |
|---|---|
| `questions.json` / `questions.py` | The questions, expected answers and required records, and their validation. Tests recompute every expected answer from `data/*.json`, and check that all suggested queries in the frontend are included word for word. |
| `scorer.py` | `score_answer()` and `score_retrieval()`: deterministic, no network calls. |
| `runner.py` | Runs questions four at a time and classifies each as Pass, Known gap, Fail or Error. A known gap is an aggregate question that fails with incomplete retrieval (ADR 8) and didn't pass in the baseline. Also loads and saves the baseline. `build_pipeline()` sets the OpenAI timeout: 60 seconds for the script, 30 for the API. |
| `baseline.json` | Saved full run, with answers, date, models and `top_k`. Written only by `--update-baseline`; never edit it by hand. Changing a question's ID, type or wording needs a new baseline. If a new baseline changes the README's example queries or scores table, `tests/test_readme.py` fails and prints the text to paste in. |
| `cli.py` | Arguments, report and exit code: 1 on any regression or error, 0 for failures already in the baseline. |

### API — `src/api/`

| Module | Responsibility |
|---|---|
| `main.py` | FastAPI app + lifespan: composes `SummaryService`, loads `PcaArtifact` from `.chroma/pca.npz` (or `None`), attaches all shared state to `app.state`. |
| `routes.py` | Route handlers — access shared resources via `request.app.state`. |
| `models.py` | Pydantic request/response models for API layer |

Structured output models (`SummaryReport`, `RiskFinding`, `GovernanceGap`) live in `src/rag/models.py` — shared by the generator and the API response schema.

