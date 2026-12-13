# ClinicaRAG

### Document Intelligence & Retrieval-Augmented Generation

[![Live Demo](https://img.shields.io/badge/Demo-Explore_ClinicaRAG-2563EB)](https://clinica-rag-1011.onrender.com)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)

ClinicaRAG is a full-stack document question-answering platform that combines hybrid retrieval, local semantic embeddings, OCR, cited answers and optional large language models. Originally designed for medical document intelligence, it also supports general PDF, DOCX and TXT documents.

Upload a document, ask a natural-language question, and inspect the evidence behind the response. The system supports document-scoped search, private user workspaces, persistent chat history, and retrieval-only operation without external inference APIs.

**[Live application](https://clinica-rag-1011.onrender.com) · [Current implementation](https://github.com/yomadhavvvv/Clinica-RAG/tree/deploy/zero-cost) · [Evaluation](https://github.com/yomadhavvvv/Clinica-RAG/blob/deploy/zero-cost/eval/README.md) · [Reliability audit](https://github.com/yomadhavvvv/Clinica-RAG/blob/deploy/zero-cost/eval/RAG-audit.md)**

> Educational document intelligence project, not a clinically validated diagnostic system. Do not upload confidential or patient-identifiable information to the public demo.

## Performance highlights

Recorded local release benchmarks and regression tests:

| Metric | Result | Scope |
|---|---:|---|
| Top-1 full evidence coverage | **43/45 (95.6%)** | Two local suites, 10 documents |
| Top-2 full evidence coverage | **45/45 (100%)** | Same answerable questions |
| Top-4 full evidence coverage | **45/45 (100%)** | Same answerable questions |
| Synthetic end-to-end QA | **15/28 → 28/28** | Expected facts, citations, scope and refusals |
| MRR@4 | **1.000** | First matching passage, 20 answerable synthetic cases |
| Retrieval-only smoke latency | **0.06 s median / 0.09 s p95** | Later local 33-question smoke run |
| Automated software tests | **97 backend + 67 frontend** | Recorded release checks; Vite build also passed |

Full evidence coverage requires all annotated expected facts to appear across retrieved passages. Sixteen unanswerable questions were excluded from the combined retrieval denominator and are evaluated through refusal checks. These are small controlled suites, not measurements of universal answer accuracy or clinical reliability. The test totals and combined coverage are reported release results; the linked audit documents an earlier 96-backend-test checkpoint.

### Reliability improvements

- Improved a 28-case synthetic QA suite from 15 to 28 passing cases, with a subsequent audit retaining 28/28.
- Corrected citation validation that previously allowed numbers to be associated with the wrong cited source.
- Normalized equivalent numeric formatting before validation.
- Added strict chunk-to-embedding pairing to prevent incomplete document ingestion from being marked ready.
- Distinguished evidence retrieval failures from excerpt-selection and answer-generation failures.
- Improved targeted extraction for project lists, numbered procedures and labeled skills sections.

See the [evaluation methods](https://github.com/yomadhavvvv/Clinica-RAG/blob/deploy/zero-cost/eval/README.md) and [reliability audit](https://github.com/yomadhavvvv/Clinica-RAG/blob/deploy/zero-cost/eval/RAG-audit.md).

## Key features

| Capability | Implementation |
|---|---|
| Document ingestion | PDF, DOCX and TXT; background processing and status tracking |
| Scanned PDFs | Tesseract OCR for pages without a text layer |
| Hybrid retrieval | MiniLM embeddings, pgvector cosine similarity and PostgreSQL full-text search |
| Evidence grounding | Selected document scope, relevance checks and cited passages |
| Answer validation | Citation, number and identifier checks; excerpt fallback |
| Structured extraction | Recognizable project lists, numbered procedures and labeled skills sections |
| Provider resilience | Configurable Gemini → Groq fallback before generation starts; retrieval-only fallback |
| Streaming | Server-Sent Events for sources and answers, with generated text subject to validation |
| User workspaces | Authentication, document ownership, chat management and history |
| Deployment | Docker Compose locally; Render and Neon for hosted use |

## System architecture

```mermaid
flowchart TD
    U[User] --> UI[React and TypeScript]
    UI --> API[FastAPI]
    API --> AUTH[Authentication and authorization]
    API --> UP[Background document ingestion]
    UP --> PARSE[PDF DOCX TXT extraction]
    PARSE --> OCR[OCR when needed]
    PARSE --> CH[Page-local overlapping chunks]
    OCR --> CH
    CH --> EMB[Local MiniLM embeddings]
    EMB --> DB[(PostgreSQL and pgvector)]
    AUTH --> DB
    API --> Q[Question and document scope]
    Q --> QE[Query embedding]
    QE --> HY[Hybrid vector and full-text retrieval]
    DB --> HY
    HY --> CHECK{Evidence sufficient?}
    CHECK -->|No| REF[Abstain]
    CHECK -->|Yes| ROUTE[Answer selection]
    ROUTE --> EX[Extractive or structured answer]
    ROUTE --> LLM[Optional Gemini or Groq]
    LLM --> VALID{Citation and value checks}
    VALID -->|Pass| OUT[Cited answer]
    VALID -->|Fail| EX
    EX --> OUT
    REF --> OUT
    OUT --> DB
    OUT --> SSE[SSE response]
    SSE --> UI
```

The diagram summarizes logical processing paths rather than independent microservices. Retrieval, extraction and validation are coordinated by the backend. Structured extraction can also use recognizable document sections directly.

## How the RAG pipeline works

1. **Ingest:** extract text and retain page metadata where available. Apply OCR to scanned PDF pages as needed.
2. **Chunk:** split extracted content into overlapping character passages.
3. **Embed:** encode passages using the local `all-MiniLM-L6-v2` model (384 dimensions), including the deployment's ONNX embedding path.
4. **Index:** persist passages and vectors in PostgreSQL; use pgvector and full-text search for retrieval.
5. **Retrieve:** combine cosine relevance and keyword ranking within the authenticated user's selected documents.
6. **Select evidence:** assess relevant terms, similarity and recognizable structured sections. Weak vector matches cannot automatically trigger LLM generation.
7. **Answer:** return cited excerpts or invoke a configured LLM with retrieved context. Check citations, numerical values and identifiers before presenting generated answers; fall back to excerpts when checks fail.
8. **Present:** deliver sources and answer events to the chat UI and persist question history.

Citation and numeric checks catch specific inconsistencies, not every semantic error. Relevant evidence in the retrieved passages does not guarantee that answer selection or generation will use it correctly.

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI, SQLAlchemy |
| Database | PostgreSQL 16, pgvector, HNSW, full-text search |
| Embeddings | MiniLM, Sentence Transformers, local ONNX inference |
| LLM integration | LangChain, Google Gemini, Groq |
| Document processing | PDF/DOCX/TXT extraction, Tesseract OCR |
| Communication | REST APIs, Server-Sent Events |
| Authentication | Argon2, hashed server-side sessions |
| Testing | Pytest, Vitest, Testing Library, evaluation harness |
| Infrastructure | Docker, Docker Compose, nginx |
| Hosted deployment | Render, Neon PostgreSQL |

## Try the public application

Visit **https://clinica-rag-1011.onrender.com**.

1. Sign in or register if registration is enabled.
2. Upload a non-sensitive document or use the built-in synthetic demo PDF where available.
3. Wait for processing to complete.
4. Select the documents to search and ask a question.
5. Open cited passages and compare the response with the source.
6. Ask an unsupported question to explore evidence handling.

The deployment configuration defaults to retrieval-only mode. A configured LLM can enable generation; provider availability and the currently hosted configuration may vary. The latest local benchmark is not a measurement of live hosted generation quality.

## Run locally

Prerequisites: Git, Docker Desktop or Docker Engine, and Docker Compose. Provider API keys are optional for retrieval-only mode.

```bash
git clone --branch deploy/zero-cost https://github.com/yomadhavvvv/Clinica-RAG.git
cd Clinica-RAG
```

Copy the environment template (do not overwrite existing credentials):

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```

```bash
# Linux/macOS
cp .env.example .env
```

Configure `.env` as needed. Set `LLM_PROVIDERS=none` for retrieval-only mode, or supply the appropriate `GEMINI_API_KEY` and/or `GROQ_API_KEY` for generation. Keep credentials out of Git.

```bash
docker compose up --build
```

| Resource | URL |
|---|---|
| Web application | http://localhost:8080 |
| Swagger API | http://localhost:8000/docs |
| Development frontend | http://localhost:5173 |

The first startup may download the embedding model. The backend Docker image includes English Tesseract OCR. Stop with `docker compose stop`; resume with `docker compose start`.

## API overview

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/auth/register` | Create an account |
| POST | `/api/auth/login` | Authenticate |
| POST | `/api/auth/logout` | Revoke current session |
| GET / DELETE | `/api/auth/me` | Account information or deletion |
| GET / POST | `/api/chats` | List or create chats |
| GET / PATCH / DELETE | `/api/chats/{id}` | Read, rename or delete a chat |
| GET | `/api/chats/{id}/messages` | Paginated chat history |
| GET / POST | `/api/documents` | List or upload documents |
| GET / DELETE | `/api/documents/{id}` | Document information or deletion |
| POST | `/api/search` | Retrieve relevant passages without generation |
| POST | `/api/query` | Answer a question |
| POST | `/api/query/stream` | Stream sources and answer events |
| GET | `/api/health` | Health check |

Private operations require authentication and are scoped to the owning user. See Swagger for request and response schemas.

## Configuration

| Variable | Documented baseline/default | Purpose |
|---|---|---|
| `LLM_PROVIDERS` | `gemini,groq` (local); `none` in demo deployment configuration | Generation mode and fallback order |
| `EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Embedding model |
| `EMBEDDING_DIM` | 384 | Vector dimensions |
| `CHUNK_SIZE` | 512 | Passage size |
| `CHUNK_OVERLAP` | 128 | Passage overlap |
| `TOP_K` | 4 | Retrieval depth |
| `MIN_SIMILARITY` | 0.35 local; 0.40 demo image | Minimum cosine relevance for generation |
| `OCR_ENABLED` | true | Scanned PDF processing |
| `OCR_LANGUAGE` | eng | OCR language |
| `MAX_UPLOAD_MB` | 25 | Local documented upload limit |
| `COOKIE_SECURE` | false locally | Enable for HTTPS |

Consult `.env.example` and the [deployment guide](https://github.com/yomadhavvvv/Clinica-RAG/blob/deploy/zero-cost/deploy/README.md) for environment-specific settings. Changing embedding models requires reindexing and reevaluating thresholds.

## Evaluation and reproducibility

The evaluation harness distinguishes retrieval coverage, final answer content, citation correctness, scope, refusal behavior and latency. Local synthetic fixtures are not independent clinical validation.

### Synthetic QA and retrieval traces

Use a running disposable local test instance with `LLM_PROVIDERS=none`, OCR enabled and appropriate test limits.

```bash
pip install -r eval/requirements.txt
python eval/qa_regression.py --base-url http://127.0.0.1:8000 --stream --trace-retrieval --json qa-trace.json
python eval/clinicarag_eval.py smoke --base-url http://127.0.0.1:8000
```

The trace separates retrieved passages from final answer evidence. MRR measures the rank of the first matching passage under the annotated lexical rules; full evidence coverage measures whether all expected facts were retrieved. Keep traces from private documents local.

### Historical Groq benchmarks

These older experiments used different fixtures and settings from the latest local release tests.

| Metric | Recorded result |
|---|---:|
| Smoke answerable cases with all expected facts | 25/25 |
| Smoke unsupported questions refused | 8/8 |
| Smoke PDF page checks | 14/14 |
| Smoke latency (median / p95) | 1.05 s / 1.30 s |
| PubMedQA gold abstract Top-1 | 882/900 (98.0%) |
| PubMedQA gold abstract Top-3 | 895/900 (99.4%) |
| PubMedQA gold abstract Top-10 | 896/900 (99.6%) |
| PubMedQA MRR@10 | 0.987 |
| Expert-label agreement among generated answerable labels | 40/52 (76.9%) |
| PubMedQA sampled generation latency (median / p95) | 1.53 s / 1.78 s |

PubMedQA retrieval indexed 900 abstracts and held back 100. Generation was sampled on 60 questions; two of 54 answerable cases were refused, and five of six held-out cases were refused. Groq answered the sampled generation requests. Expert-label agreement measures yes/no/maybe labels, not complete clinical correctness. At the historical 0.35 cutoff, only 1/100 held-out questions were caught before the LLM, illustrating why similarity alone is insufficient.

[Smoke report](https://github.com/yomadhavvvv/Clinica-RAG/blob/deploy/zero-cost/eval/results/20261004-120455-smoke.md) · [PubMedQA report](https://github.com/yomadhavvvv/Clinica-RAG/blob/deploy/zero-cost/eval/results/20261004-111532-pubmedqa.md)

For a larger reproduction run, follow the [evaluation guide](https://github.com/yomadhavvvv/Clinica-RAG/blob/deploy/zero-cost/eval/README.md) and use a separate database. Generation can consume external provider quota.

## Software testing

The recorded latest release checks report 97 backend and 67 frontend tests passing, plus a successful Vite production build. The earlier reliability audit records 96 passing backend tests. These are recorded local results, not a claim of current CI status.

Backend tests require a disposable PostgreSQL database with pgvector and the development dependencies. **Tests may drop and recreate tables. Never use a production database.**

```bash
cd backend
python -m pip install -r requirements-dev.txt
# Set DATABASE_URL to a disposable test database before running:
python -m pytest -q
```

From the repository root in a separate terminal:

```bash
cd frontend
npm ci
npm test
npm run build
```

OCR verification requires Tesseract. Refer to the deployment-branch README history and evaluation guide for database fixtures and test setup.

## Security and privacy

- Argon2 password hashing and hashed session tokens.
- HttpOnly, SameSite session cookies; enable secure cookies behind HTTPS.
- User-scoped documents, chats and queries.
- Login throttling and configurable registration.
- Document upload size limits, account deletion and session revocation.
- Keep API keys and database credentials in ignored environment files.

The first account on an upgraded legacy database may inherit pre-account records; initialize ownership before allowing registration. Login throttling is per backend process. When generation is enabled, selected document excerpts and questions may be sent to external LLM providers. No healthcare regulatory compliance or comprehensive security certification is claimed.

## Repository structure

```text
Clinica-RAG/
├── backend/             # API, ingestion, retrieval and answer processing
├── frontend/            # React and TypeScript interface
├── eval/                # Evaluation harness, fixtures and reports
├── deploy/              # Hosting and deployment documentation
├── docker-compose.yml   # Local services
├── .env.example         # Configuration template
└── README.md
```

The repository also retains the original research notebook for experiments with FAISS, ChromaDB and Pinecone. Those are notebook options, not the deployed application's primary vector store.

## Limitations

- Evidence coverage is not equivalent to end-to-end answer accuracy.
- Citation and value validation cannot establish semantic entailment.
- Small synthetic benchmarks can overestimate performance on unfamiliar documents.
- Page-local chunking and flattened PDF layout can lose cross-page context, table associations and multi-column reading order.
- OCR quality, multilingual retrieval, larger PDFs and concurrency need broader evaluation.
- Current hosted LLM quality and provider availability are not established by the local tests.
- The application is not clinically validated and must not replace medical judgment.

## Author

**Madhav Kumar** — Computer Science and Data Science, B.M.S. College of Engineering, Bengaluru.

[GitHub profile](https://github.com/yomadhavvvv) · [Live application](https://clinica-rag-1011.onrender.com)
