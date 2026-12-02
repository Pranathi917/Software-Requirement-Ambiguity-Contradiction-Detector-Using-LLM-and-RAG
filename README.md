# ClearSpec

ClearSpec is a requirement-quality workspace for organizing software projects and source requirements before analysis. Future analysis findings are intended to include evidence and remain subject to human review.

## Current Scope

The current phase provides a React/Vite projects dashboard, project CRUD, manual and document-imported requirements, rule-based and optional LLM+RAG analysis, saved findings, review decisions, immutable-original/revised requirement versions, acceptance criteria, test cases, traceability, project quality metrics, and downloadable SRS/report documents. PostgreSQL is supported for the intended application database. Local development uses a persistent SQLite database in `data/`, clearly labeled in the UI. Review decisions and revised requirements never overwrite `original_text`.

Document import supports TXT, PDF, DOCX, and pasted text with a preview/edit/confirm step. Rule-based candidate checks run locally. Optional OpenAI-compatible LLM analysis uses project-filtered Chroma retrieval, validates structured output and source quotations, and visibly falls back to rules when unavailable. The application stores proposed revisions separately from original requirements, supports acceptance criteria and review, generates test cases from approved criteria, provides a traceability matrix, calculates a transparent approved-revision coverage score, and generates downloadable SRS DOCX/PDF plus a quality PDF report. No fake findings or sample analysis are seeded.

## Prerequisites

- Python 3.11 or newer
- Node.js 20.19+ or 22.12+
- PostgreSQL 15 or newer for PostgreSQL mode; not required for the default SQLite development mode

## Windows PowerShell Setup

Run these commands from the repository root:

```powershell
Copy-Item .env.example .env
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r backend\requirements.txt
npm install
```

If PowerShell blocks activation, allow it for the current terminal only:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

The local `.env` uses SQLite by default, so no database service installation is necessary. It stores data in `data/clearspec.db`, which is ignored by Git. To use PostgreSQL instead, install/start PostgreSQL, create a database, and set `DATABASE_URL` in `.env` to your own connection string. Never commit credentials. For example, with PostgreSQL command-line tools available:

```powershell
psql -U postgres -c "CREATE DATABASE requirements_analyzer;"
```

`CORS_ORIGINS` is a JSON array. Add the exact frontend origin there if Vite uses a port other than `5173`. `VITE_API_BASE_URL` points to the API prefix and defaults in the example to `http://127.0.0.1:8001/api`.

## Database Migrations

Apply the current Alembic revision with the database URL selected in `.env` (SQLite development mode or PostgreSQL):

```powershell
python -m alembic -c backend\alembic.ini upgrade head
```

The phase-one `0001_foundation` migration is retained unchanged. Later revisions add workspace records (`0002`), finding clarification questions (`0003`), deliverable tables (`0004`), and finding impact/assumptions (`0005`). Apply all revisions with:

```powershell
python -m alembic -c backend\alembic.ini upgrade head
```

For future model changes, create and apply a new revision. Review generated migrations before applying them:

```powershell
python -m alembic -c backend\alembic.ini revision --autogenerate -m "describe schema change"
python -m alembic -c backend\alembic.ini upgrade head
```

The schema uses UUID primary keys, project-scoped requirement keys, foreign keys with cascading deletion, unique/check constraints, and indexes for project timelines, finding categories, and review history. Deleting a project removes its dependent records.

## API Endpoints

All endpoints are prefixed with `/api`. Interactive API documentation is available at `/docs` when the backend is running.

| Method | Path | Purpose |
| --- | --- | --- |
| GET, POST | `/projects` | List and create projects |
| GET, PATCH, DELETE | `/projects/{project_id}` | Read, update, and delete a project |
| GET, POST | `/projects/{project_id}/requirements` | List and create project requirements |
| GET, PATCH, DELETE | `/projects/{project_id}/requirements/{requirement_id}` | Read, edit, and delete a requirement |
| GET, POST | `/projects/{project_id}/analysis-runs` | List and create analysis runs |
| GET, PATCH, DELETE | `/projects/{project_id}/analysis-runs/{run_id}` | Read, update, and delete an analysis run |
| GET | `/projects/{project_id}/analysis-runs/{run_id}/findings` | List findings for a run |
| GET, POST | `/projects/{project_id}/analysis-runs/{run_id}/findings` | List and create findings |
| GET, PATCH, DELETE | `/projects/{project_id}/analysis-runs/{run_id}/findings/{finding_id}` | Read, update, and delete a finding |
| GET, POST | `/projects/{project_id}/analysis-runs/{run_id}/findings/{finding_id}/review-decisions` | List and append review decisions |
| POST | `/projects/{project_id}/documents/preview` | Parse TXT/PDF/DOCX in memory and return editable segments with duplicate warnings |
| POST | `/projects/{project_id}/documents/preview-text` | Preview manually pasted requirement text |
| POST | `/projects/{project_id}/documents/import` | Explicitly confirm and persist previewed segments |
| POST | `/projects/{project_id}/analysis-runs/run-rule-analysis` | Run deterministic rule-based candidate checks and persist a run |
| POST | `/projects/{project_id}/assistant/index` | Sync project requirements to project-scoped Chroma embeddings |
| GET | `/projects/{project_id}/requirements/{requirement_id}/related` | Retrieve related project requirements with cosine similarity |
| POST | `/projects/{project_id}/assistant/run` | Run structured LLM+RAG analysis or explicitly labeled rule fallback |
| GET, POST | `/projects/{project_id}/requirements/{requirement_id}/revisions` | List or save a separate revision draft |
| POST | `/projects/{project_id}/requirements/{requirement_id}/improve` | Generate an LLM revision draft and criteria (requires configured LLM and RAG) |
| PATCH | `/projects/{project_id}/revisions/{revision_id}` | Edit a revision draft without changing its original requirement |
| POST | `/projects/{project_id}/revisions/{revision_id}/decision` | Accept, reject, or return a revision to pending |
| GET | `/projects/{project_id}/acceptance-criteria` | List project acceptance criteria |
| POST | `/projects/{project_id}/requirements/{requirement_id}/acceptance-criteria` | Create acceptance criterion |
| PATCH | `/projects/{project_id}/acceptance-criteria/{criterion_id}` | Update criterion text or review status |
| GET, POST | `/projects/{project_id}/test-cases` | List or add test cases |
| POST | `/projects/{project_id}/test-cases/generate` | Generate cases from accepted revisions and criteria |
| GET, PATCH | `/projects/{project_id}/test-cases/{test_case_id}` | Read and edit test cases |
| GET | `/projects/{project_id}/test-cases.csv` | Download test case CSV |
| GET | `/projects/{project_id}/traceability` | Read project traceability matrix |
| GET | `/projects/{project_id}/traceability.csv` | Download traceability CSV |
| GET | `/projects/{project_id}/quality-report` | Calculate project metrics and transparent coverage score |
| GET | `/projects/{project_id}/quality-report.pdf` | Download quality report PDF |
| POST | `/projects/{project_id}/srs/generate?format=docx|pdf` | Generate SRS from accepted revisions and list unresolved requirements |
| GET | `/projects/{project_id}/srs/artifacts` | List generated SRS artifacts |
| GET | `/projects/{project_id}/srs/artifacts/{artifact_id}/download` | Download a generated SRS artifact |
| GET | `/health` | Check API and PostgreSQL readiness |

Validation, not-found, conflict, database-unavailable, and unexpected errors use a consistent JSON `error` envelope. Nested records are checked against the requested project; findings cannot reference requirements from a different project. Review decisions are append-only and separately stored, with the finding exposing the latest review status.

## Document Import and Rule Checks

The import endpoint accepts files up to 10 MB in TXT, PDF, or DOCX format. PDF pages with embedded images are rendered and OCR'd with the bundled RapidOCR CPU runtime; image-only/scanned pages are OCR'd even when they have no selectable text, while mixed pages retain both native and image text. No separate Tesseract installation is needed. Content is parsed in memory; temporary upload files are not retained. The API returns a preview first, including existing/in-preview duplicate warnings. It does not silently discard repeated segments. Users can edit extracted wording and confirm the import; exact confirmed text is saved as both `original_text` and initial `current_text`, with available document/page/section metadata.

OCR quality depends on scan clarity, page orientation, and text size. Review the preview before confirming; rotate or improve low-quality scans if OCR output is incomplete.

Rule checks are deterministic and run without an LLM key. Candidate categories include vague expressions, unmeasured quality criteria, possible missing actors/triggers/preconditions/outcomes/failure responses, a small configured set of terminology variants, and explicit conflicts for matching performance thresholds, quotas, permissions, and exact values. A measurable threshold suppresses some vague/quality candidates. Similarity alone is not treated as contradiction; values are compared only for matching actions/attributes and conflicting permission clauses. Each finding is a potential issue, not proof; confidence is a heuristic certainty indicator, not a calibrated probability. Results retain both source clauses and are presented for human review.

## Run Locally

Start the API in one PowerShell terminal:

```powershell
.\.venv\Scripts\Activate.ps1
python -m uvicorn backend.app.main:app --reload --reload-dir backend --port 8001
```

Start the frontend in a second terminal from the repository root:

```powershell
npm run dev
```

Open the Vite URL printed in the terminal, usually `http://localhost:5173`. API documentation is available at `http://localhost:8001/docs`; the readiness endpoint is `http://localhost:8001/api/health`.

The health endpoint returns HTTP `200` when the configured database accepts a `SELECT 1`, or HTTP `503` with a structured degraded payload when it is unavailable. Its `database_backend` field identifies `sqlite` or `postgresql`; the dashboard labels SQLite as local development mode. CRUD endpoints return a structured database error when the configured database cannot complete a request.

## Checks

```powershell
npm run build
npm run lint
python -m pytest -q
```

The backend tests use isolated SQLite test databases and do not require PostgreSQL. The default local application also runs on persistent SQLite. PostgreSQL mode and its migrations require a running PostgreSQL server.

## Optional AI Dependencies

Install the optional local embeddings/vector store and OpenAI-compatible client dependencies with:

```powershell
python -m pip install -r backend\requirements-ai.txt
```

Install optional embedding/vector and LLM dependencies using `python -m pip install -r backend\requirements-ai.txt`.

For a local model without an API key, install Ollama, then run:

```powershell
ollama pull qwen2.5:1.5b
```

Set these values in ignored `.env` and restart the backend:

```dotenv
LLM_PROVIDER=ollama
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_MODEL=qwen2.5:1.5b
```

Ollama must be running and the model must be pulled. The backend uses Ollama's local OpenAI-compatible endpoint and does not require `LLM_API_KEY`. For hosted APIs, set `LLM_PROVIDER=openai_compatible`, `LLM_API_KEY`, `LLM_BASE_URL` (optional for OpenAI's default endpoint), and `LLM_MODEL`. `EMBEDDING_MODEL`, `CHROMA_PERSIST_DIRECTORY`, `RAG_RETRIEVAL_LIMIT`, `RAG_SIMILARITY_THRESHOLD`, and `LLM_TIMEOUT_SECONDS` configure retrieval and requests. Never commit real credentials. Rule analysis remains available when the LLM is disabled; revision generation reports a connection/setup error if its provider is unavailable and never fabricates a rewrite.

## Deliverable Workflow

1. Import or manually add requirements and review the saved analysis findings.
2. Select a requirement in **Improve Requirements**. Configure the LLM and local embedding dependencies to generate a revision draft and acceptance criteria; edit the draft and accept/reject it. The original source stays unchanged.
3. Mark appropriate criteria accepted, then use **Test Cases** to generate editable, de-duplicated cases from accepted criteria.
4. Inspect **Traceability** and export its CSV.
5. In **Final Reports**, review project metrics and generate DOCX/PDF SRS. Only accepted revisions enter the approved baseline; unresolved original requirements appear in a separate unresolved section.

The quality score is approved-revision coverage: `100 × accepted revised requirements / total requirements`, rounded to an integer (zero for an empty project). It is not a defect probability or AI confidence score.