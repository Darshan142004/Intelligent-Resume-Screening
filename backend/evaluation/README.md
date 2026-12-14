# Matching Quality Evaluation Guide

This directory contains the reproducible evaluation workflow for measuring candidate-to-selected-job matching quality.

> **Important**: A candidate's matching score (`0.0` to `1.0`) is a similarity/fit score, **not** classification accuracy. True evaluation requires independent human relevance judgments.

---

## 1. Files in This Directory

- `relevance_labels_template.csv`: Unlabelled evaluation template containing 50 real `(candidate_id, job_id)` pairs (5 job requisitions × 10 candidate profiles) from the project database, with empty `relevance_label` and `annotation_notes` columns.
- `evaluate_matching.py`: Reproducible Python script that evaluates **TF-IDF Baseline**, **Semantic Similarity (`all-MiniLM-L6-v2`)**, and **Hybrid Matching (`0.25 / 0.45 / 0.30`)** on the exact same labelled pairs without modifying any database records.

---

## 2. How to Manually Label the Pairs

1. Copy the template to a separate working labels file so the blank template stays clean:
   ```bash
   cp backend/evaluation/relevance_labels_template.csv backend/evaluation/relevance_labels.csv
   ```
2. Read each job's description and required/preferred skills (from the UI or database) alongside each candidate's extracted resume text and skills **without looking at the model's predicted scores** (to prevent confirmation bias).
3. Fill the `relevance_label` column for each row using the 3-level graded relevance rubric:

| Label | Meaning | Suggested Annotation Criteria |
| :---: | :--- | :--- |
| **0** | **Not relevant** | Candidate lacks the core domain background and most required technical skills for the selected job. |
| **1** | **Partially relevant** | Candidate shares adjacent domain experience or satisfies some required skills, but has notable mandatory skill or seniority gaps. |
| **2** | **Relevant** | Candidate strongly aligns with the job description, domain context, and core required skills. |

4. Optionally record brief rationale in `annotation_notes` (e.g., `"Has Python/FastAPI but lacks PostgreSQL"`).

---

## 3. Running the Evaluation Script

Once `backend/evaluation/relevance_labels.csv` has manually filled `relevance_label` values:

```bash
docker compose exec -T backend python -m evaluation.evaluate_matching --labels evaluation/relevance_labels.csv --threshold 0.50 --k 5
```

### Supported Options
- `--threshold` (default `0.50`): Similarity score cutoff `score >= threshold` used to convert continuous scores `[0.0, 1.0]` into binary relevance predictions for Precision, Recall, and F1-score.
- `--positive-min-label` (default `1`, choices `1` or `2`): Minimum graded label treated as positive (`>= 1` treats Partially Relevant + Relevant as positive; `2` treats only strictly Relevant as positive) for binary metrics, `Precision@K`, and `Recall@K`.
- `--k` (default `5`): Rank cutoff `K` for per-job `Precision@K`, `Recall@K`, and `NDCG@K`.
- `--output-json`: Optional path to export measured metrics to JSON.

---

## 4. Metrics & Data Leakage Safeguards

- **Binary Metrics**: `Precision`, `Recall`, and `F1-score` computed over all labelled pairs at the documented `--threshold`.
- **Ranking Metrics**: `Precision@K`, `Recall@K`, and `NDCG@K` (with exponential gain $2^{\text{rel}} - 1$ and $\log_2(\text{rank}+1)$ discount) computed per `job_id` and macro-averaged across jobs.
- **Data Leakage & Splits**:
  - The current TF-IDF baseline fits only on each `(resume, job)` pair, `all-MiniLM-L6-v2` is a fixed zero-shot pretrained model, and the hybrid weights `(0.25, 0.45, 0.30)` are fixed a priori. Therefore, evaluating fixed baseline configurations on the labelled set introduces no training leakage.
  - However, if you **tune** the score threshold `--threshold` or optimize the hybrid weights `(w_tfidf, w_semantic, w_skill)`, you **must split by `job_id`** (e.g., 3 jobs for tuning/validation and 2 held-out jobs for final testing, or expand the labelled corpus) so that pairs from the same job do not leak across tuning and test sets.
- **Limitations**:
  - Small sample size (50 pairs across 5 jobs) yields high variance in macro-averaged `@K` metrics.
  - Single-annotator labels reflect subjective judgment unless inter-annotator agreement (e.g., Cohen's kappa) is measured across multiple reviewers.
  - Do not conclude that one method outperforms another unless the measured metrics on your labelled dataset support that conclusion.
