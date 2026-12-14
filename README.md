# Intelligent Resume Screening and Job Matching System Using NLP

An MCA Minor Project implementing an automated pipeline for resume ingestion, structured candidate information extraction, deterministic Natural Language Processing (NLP) candidate-to-selected-job matching, recruiter candidate ranking, structured skill-gap analysis, CSV/PDF reporting, and a reproducible matching-quality evaluation framework.

---

## Technical Overview & Problem Statement

Technical recruitment screening presents significant information extraction and document matching challenges:
1. **The Vocabulary Gap (Lexical Mismatch)**: Qualified candidates and job descriptions often employ differing terminology or abbreviations for equivalent technical skills, frameworks, and responsibilities. Keyword-only queries fail to capture these semantic relationships.
2. **Contextual Omission**: Frequency-based keyword counters cannot distinguish between core qualifications and incidental mentions, nor can they determine the surrounding technical context.
3. **Information Heterogeneity**: Resumes arrive in disparate unstructured formats (PDF, DOCX) with varied visual formatting, table layouts, and section conventions.

This project implements a multi-stage deterministic pipeline combining structured text extraction, a lexical matching baseline (TF-IDF), dense semantic vector proximity (Sentence Transformers), and structured qualification coverage (Skill Gap Analysis). The system serves as an algorithmic decision-support tool to assist recruiters in screening and ranking applicants against a specific, user-selected job requisition.

---

## Key Design Principles

- **Deterministic NLP Architecture**: The matching engine relies exclusively on deterministic text processing methods: TF-IDF vectorization, structured skill cataloging with synonym/alias mapping, and pretrained Sentence Transformer embeddings (`all-MiniLM-L6-v2`).
- **CPU-Based Inference**: Designed for deterministic CPU inference without requiring GPU hardware or any generative LLM runtime (no generative LLM integration and no Ollama).
- **Candidate-to-Selected-Job Matching**: Evaluates candidate profiles strictly against a specific job requisition selected by the recruiter or candidate, rather than matching across an uncurated job feed.
- **Fixed Vector Representations**: Pretrained sentence embeddings map resume and job text deterministically into 384-dimensional dense vectors without freeform text generation.
- **Offline Inference Operation**: The `all-MiniLM-L6-v2` model weights require an initial download from Hugging Face if not already cached in the container/environment. Once cached locally, inference runs without external network calls.
- **Test Isolation**: Development and demonstration database records and uploaded resume files are isolated during automated test execution via a separate `resume_screening_test_db` database and temporary upload directories.

---

## System Architecture

```text
               +--------------------------------------------+
               |          React + TypeScript UI             |
               | (Recruiter Workspace & Candidate Portal)   |
               +---------------------+----------------------+
                                     |
                                     | HTTP REST (/api/v1)
                                     v
               +--------------------------------------------+
               |              FastAPI Backend               |
               +---------------------+----------------------+
                                     |
            +------------------------+------------------------+
            |                                                 |
            v                                                 v
+-----------------------+                         +-----------------------+
|   Resume Ingestion    |                         |  PostgreSQL 15 DB     |
|   & Text Extraction   |                         | (Candidates, Jobs,    |
|   (PyMuPDF, docx)     |                         |  Skills, Results)     |
+-----------+-----------+                         +-----------+-----------+
            |                                                 |
            +------------------------+------------------------+
                                     |
                                     v
                        +-------------------------+
                        | Matching Orchestrator   |
                        +------------+------------+
                                     |
            +------------------------+------------------------+
            |                        |                        |
            v                        v                        v
+-----------------------+  +-------------------+  +-----------------------+
|  TF-IDF Matcher (25%) |  | Semantic Matcher  |  |  Skill Gap Analyzer   |
|  Lexical Overlap      |  | all-MiniLM-L6-v2  |  |  Required & Preferred |
|  Unigrams (1, 1)      |  | Dense Vectors(45%)|  |  Coverage (30%)       |
+-----------+-----------+  +---------+---------+  +-----------+-----------+
            |                        |                        |
            +------------------------+------------------------+
                                     |
                                     v
                        +-------------------------+
                        |  Hybrid Matcher Service |
                        |  Composite Score [0, 1] |
                        +------------+------------+
                                     |
                                     v
                        +-------------------------+
                        | Idempotent Persistence, |
                        | Ranking & CSV/PDF Export|
                        +-------------------------+
```

---

## Implemented Modules

### 1. Project Foundation & Persistence
- **Frontend**: React 18 + TypeScript single-page application built with Vite, Tailwind CSS, and Lucide icons, served via Nginx in production Docker builds.
- **Backend**: FastAPI service with modular routers under `/api/v1`, CORS middleware, Pydantic v2 schema validation, and interactive Swagger/OpenAPI documentation (`/api/v1/docs`).
- **Database**: PostgreSQL 15 relational schema managed with SQLAlchemy 2.0 and Alembic migrations (`001_initial_schema`, `002_phase2_candidate_fields`).
- **Containerization**: Multi-service Docker Compose setup orchestrating `postgres`, `backend`, and `frontend` with persistent `postgres_data` and `./backend/uploads` storage.

### 2. Resume Ingestion & Structured Extraction (`/api/v1/resumes`)
- Multi-format parsing for `.pdf` (PyMuPDF) and `.docx` (python-docx), rejecting empty, encrypted, or unsupported file extensions (`.doc`, `.txt`, etc.).
- Regex and heuristic extraction for candidate Name, Email (case-normalized), Phone, Education, Experience, Projects, Certifications, and Languages.
- Canonical skill normalization (`skill_vocabulary.py`) mapping aliases (e.g., `js` -> `JavaScript`, `postgres` -> `PostgreSQL`, `k8s` -> `Kubernetes`) to relational `Skill` records.
- Single (`POST /api/v1/resumes/upload/single`) and bulk (`POST /api/v1/resumes/upload/bulk`) upload endpoints with per-file error isolation, `409 Conflict` duplicate email protection, `update_existing=true` profile updating, and optional `job_id` initial matching.

### 3. Job Requisition Management (`/api/v1/jobs`)
- Create (`POST /api/v1/jobs`), list (`GET /api/v1/jobs`), retrieve (`GET /api/v1/jobs/{job_id}`), edit (`PUT` / `PATCH /api/v1/jobs/{job_id}`), and permanently delete (`DELETE /api/v1/jobs/{job_id}`) job postings with required and preferred skill lists.
- Idempotent creation when identical `(title, company, description)` tuples are submitted, non-empty field validation, and safe cascade deletion preserving shared `Skill` entities and candidate profiles.

### 4. Candidate Management (`/api/v1/candidates`)
- Candidate pool listing (`GET /api/v1/candidates`) supporting `unique=true` email-grouped representative selection (deterministic completeness tie-breaking and non-destructive in-memory skill aggregation) and `unique=false` full upload history.
- Candidate inspection (`GET /api/v1/candidates/{candidate_id}`) and permanent deletion (`DELETE /api/v1/candidates/{candidate_id}`) with cascade cleanup.

### 5. Deterministic NLP Matching & Skill Gap Analysis (`/api/v1/ranking`, `/api/v1/analysis`)
- **TF-IDF Baseline (`TFIDFMatcherService`)**: Sublinear TF-IDF cosine similarity with unigram tokenization (`ngram_range=(1, 1)`) preserving technical tokens (`C++`, `C#`, `Node.js`, `.NET`), returning normalized scores in `[0.0, 1.0]`.
- **Semantic Vector Matcher (`SemanticMatcherService`)**: Lazy-loaded CPU singleton using pretrained `all-MiniLM-L6-v2` (384-dimensional unit-normalized embeddings) computing cosine similarity in `[0.0, 1.0]`.
- **Skill Gap Analyzer (`SkillGapAnalysisService`)**: Compares normalized candidate skills against job required (`70%` weight when both tiers exist) and preferred (`30%` weight) skill sets, returning matched/missing lists for both tiers.
- **Hybrid Orchestration (`MatchingOrchestrationService`)**: Ranks unique candidates for a selected job (`GET /api/v1/ranking/job/{job_id}`), evaluates direct candidate-job pairs (`GET /api/v1/analysis/compare/{candidate_id}/{job_id}` and `/skill-gap/{candidate_id}/{job_id}`), and idempotently persists scores in `matching_results`.
- **Recruiter UI Controls**: Adjustable minimum hybrid score threshold slider and interactive 4-quadrant skill gap inspection modal on the Candidate Rankings page.

### 6. Screening & Analytics Reports (`/api/v1/reports`)
- **Candidate Screening Summary CSV (`GET /api/v1/reports/candidate-screening-summary`)**: Exports per-candidate, per-job hybrid and component scores alongside matched/missing required and preferred skills, encoded with UTF-8 BOM (`\ufeff`) for Excel compatibility.
- **Aggregate Skill Gap Analytics PDF (`GET /api/v1/reports/aggregate-skill-gap`)**: Generates multi-page A4 PDF diagnostics using PyMuPDF featuring executive KPI cards, top missing required/preferred skills, prevalent pool competencies, and per-job alignment summaries.

---

## Hybrid Scoring Formula

The composite hybrid match score $S \in [0.0, 1.0]$ for a candidate-job pair is computed deterministically as:

$$S = (w_{\text{semantic}} \times \text{Sim}_{\text{Semantic}}) + (w_{\text{skill}} \times \text{Score}_{\text{Skill}}) + (w_{\text{tfidf}} \times \text{Sim}_{\text{TF-IDF}})$$

Configured baseline weights (`HybridMatcherService`):
- $w_{\text{semantic}} = 0.45$ (Dense Sentence Transformer similarity via `all-MiniLM-L6-v2`)
- $w_{\text{skill}} = 0.30$ (Structured required/preferred skill overlap score)
- $w_{\text{tfidf}} = 0.25$ (TF-IDF lexical cosine similarity baseline)

> **Important Note on Weights & Scores**: A candidate's hybrid matching score is a similarity/alignment indicator, **not** classification accuracy. The weights (`0.45`, `0.30`, `0.25`) are initial experimental baseline parameters from the project specification; they are **not** empirically optimized or scientifically validated on an annotated benchmark.

---

## Automated Software Tests vs. Empirical Matching Evaluation

### Software Verification Results
- **Backend Automated Tests (`pytest`)**: **111 passed** (1 upstream PyMuPDF `fitz` deprecation warning inside test fixtures) in the verified Docker backend run against the isolated test database (`resume_screening_test_db`) and temporary test upload directory.
  - Covers resume parsing (PDF/DOCX/empty/unsupported), regex & skill extraction, TF-IDF and Semantic similarity bounds/determinism, skill-gap logic, hybrid weight validation, job CRUD + edit/delete validation, bulk upload error recovery, non-destructive deduplication, ranking idempotency, CSV/PDF report generation, and evaluation metric calculations.
- **Frontend Verification**: `npx tsc --noEmit` and `npm run build` (`vite build`) completed with exit code `0`, producing the production bundle (`dist/index.html`, CSS, and JS assets).
- **Important Distinction**: Passing software tests confirms pipeline stability, input validation, API contracts, and score bounds `[0.0, 1.0]`; it does **not** measure real-world ranking quality or hiring validity.

### Matching-Quality Evaluation Methodology (`backend/evaluation/`)
To evaluate matching quality rigorously without fabricating metrics, the repository includes a reproducible evaluation workflow:
- **Unlabelled Template**: [relevance_labels_template.csv](backend/evaluation/relevance_labels_template.csv) contains 50 `(candidate_id, job_id)` pairs (5 jobs $\times$ 10 candidates from existing database records) with empty `relevance_label` and `annotation_notes` columns.
- **Graded Relevance Rubric**:
  - `0` = Not relevant
  - `1` = Partially relevant
  - `2` = Relevant
- **Evaluation Script**: [evaluate_matching.py](backend/evaluation/evaluate_matching.py) evaluates **TF-IDF Baseline**, **Semantic Similarity (`all-MiniLM-L6-v2`)**, and **Hybrid Matching** on the **exact same manually labelled pairs** (read-only against PostgreSQL) and computes:
  - Binary metrics (`Precision`, `Recall`, `F1-score`) at a documented similarity threshold (default `--threshold 0.50`, `--positive-min-label 1`).
  - Per-job ranking metrics (`Precision@K`, `Recall@K`, `NDCG@K`, default `K=5`) using the graded relevance labels.
- **Data Leakage Protocol**: Fixed baseline evaluation incurs no training leakage because TF-IDF fits per pair and `all-MiniLM-L6-v2` is a zero-shot pretrained encoder. If weights or thresholds are tuned in future work, tuning must be split by `job_id` so pairs from the same requisition never appear in both tuning and held-out test sets.
- **Current Evaluation Status**: **Pending manual annotation.** No human relevance labels exist yet; therefore, no empirical Precision, Recall, F1, Precision@K, Recall@K, or NDCG@K results are published. See [backend/evaluation/README.md](backend/evaluation/README.md) for annotation and execution instructions.

---

## Limitations & Future Scope

### Current Limitations
1. **Unlabelled Empirical Benchmark**: Matching quality has not yet been benchmarked against human-annotated relevance judgments.
2. **Evaluation / Demonstration Mode**: The application runs without user authentication or role-based access control so reviewers can inspect both workspaces directly.
3. **Decision-Support Scope**: Scores and skill-gap lists are deterministic decision-support aids for human screening, not automated hiring decisions.
4. **Heuristic Section & Name Extraction**: Rule-based PDF/DOCX extraction can miss fields on heavily stylized, multi-column, or scanned image-only resumes (OCR is not implemented).

### Future Scope
- Complete manual relevance annotation on `relevance_labels.csv` (and expand to a larger multi-annotator corpus with inter-annotator agreement tracking).
- Perform grouped cross-validation by `job_id` to empirically compare TF-IDF, Semantic, and Hybrid configurations and calibrate thresholds/weights.
- Add OCR fallback for image-based PDFs and role-based authentication for multi-recruiter deployments.
- Audit embeddings and skill extraction for domain and demographic fairness.

---

## Model Attribution & Academic Citations

The semantic matching pipeline integrates pretrained third-party Sentence-Transformers weights (`all-MiniLM-L6-v2`):

```bibtex
@inproceedings{reimers-2019-sentence-bert,
  title     = {Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks},
  author    = {Reimers, Nils and Gurevych, Iryna},
  booktitle = {Proceedings of the 2019 Conference on Empirical Methods in Natural Language Processing (EMNLP)},
  month     = nov,
  year      = {2019},
  publisher = {Association for Computational Linguistics},
  url       = {https://arxiv.org/abs/1908.10084}
}

@inproceedings{wang-2020-minilm,
  title     = {MiniLM: Deep Self-Attention Distillation for Task-Agnostic Compression of Pre-Trained Transformers},
  author    = {Wang, Wenhui and Wei, Furu and Dong, Li and Bao, Hangbo and Yang, Nan and Zhou, Ming},
  booktitle = {Advances in Neural Information Processing Systems (NeurIPS 2020)},
  volume    = {33},
  pages     = {5776--5788},
  year      = {2020},
  url       = {https://proceedings.neurips.cc/paper/2020/file/3f5ee243547dee91fbd053c1c4a845aa-Paper.pdf}
}
```

---

## Setup & Execution Instructions

### Prerequisites
- [Docker](https://www.docker.com/) and [Docker Compose](https://docs.docker.com/compose/)
- (Optional for local frontend checks) Node.js 20+

### 1. Environment Configuration
Ensure `.env` exists in the project root (created from `.env.example` if needed):
```bash
cp .env.example .env
```

### 2. Start Services with Docker Compose
```bash
docker compose up --build -d
docker compose ps
```

### 3. Access Points
| Service | URL | Description |
| :--- | :--- | :--- |
| **Frontend Application** | `http://localhost:3000` | Recruiter & Candidate Web UI |
| **Backend API Docs (Swagger)** | `http://localhost:8000/api/v1/docs` | Interactive OpenAPI Documentation |
| **API Health Check** | `http://localhost:8000/api/v1/health` | Backend & PostgreSQL status |

### 4. Run Automated Verification & Evaluation
```bash
# Backend pytest suite (isolated test database)
docker compose exec -T backend pytest -v

# Matching-quality evaluation (after manually labelling evaluation/relevance_labels.csv)
docker compose exec -T backend python -m evaluation.evaluate_matching --labels evaluation/relevance_labels.csv --threshold 0.50 --k 5
```

### 5. Stop Services Safely
```bash
docker compose down
```
> **Important**: Never run `docker compose down -v`, as `-v` removes the `postgres_data` volume and deletes persisted database records.
