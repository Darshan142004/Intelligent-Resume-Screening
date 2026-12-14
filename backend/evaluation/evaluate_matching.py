"""
Reproducible Matching-Quality Evaluation Script.

Evaluates three matching methods on the SAME manually labelled candidate-job pairs:
1. TF-IDF baseline (TFIDFMatcherService)
2. Semantic similarity (SemanticMatcherService / all-MiniLM-L6-v2)
3. Hybrid matching (HybridMatcherService: 0.25 TF-IDF + 0.45 Semantic + 0.30 Skill Overlap)

Metrics computed when manual relevance labels (0, 1, 2) are present:
- Binary classification metrics (using a documented score threshold & positive label cutoff):
  Precision, Recall, F1-score
- Per-job ranking metrics (averaged across jobs):
  Precision@K, Recall@K, NDCG@K (using graded relevance labels 0, 1, 2)

This script NEVER auto-labels pairs, NEVER invents labels, and NEVER writes to PostgreSQL.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy.orm import selectinload

from app.database.database import SessionLocal
from app.models.candidate import Candidate
from app.models.job import Job
from app.services.hybrid_matcher import HybridMatcherService
from app.services.semantic_matcher import SemanticMatcherService
from app.services.skill_gap import SkillGapAnalysisService
from app.services.tfidf_matcher import TFIDFMatcherService


VALID_GRADED_LABELS = {0, 1, 2}


@dataclass(frozen=True)
class LabelledPair:
    candidate_id: int
    job_id: int
    relevance_label: int
    annotation_notes: str = ""


def load_labelled_pairs(csv_path: str) -> Tuple[List[LabelledPair], int]:
    """
    Loads manually labelled (candidate_id, job_id, relevance_label) rows from CSV.

    Returns:
        (valid_labelled_pairs, unlabelled_row_count)
    Raises:
        ValueError if a non-empty relevance_label is invalid (not in {0, 1, 2}).
    """
    if not os.path.isfile(csv_path):
        raise FileNotFoundError(f"Evaluation label file not found: {csv_path}")

    labelled: List[LabelledPair] = []
    unlabelled_count = 0
    seen_pairs = set()

    with open(csv_path, mode="r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required_cols = {"candidate_id", "job_id", "relevance_label"}
        if not reader.fieldnames or not required_cols.issubset(set(reader.fieldnames)):
            raise ValueError(
                f"CSV must contain columns {sorted(required_cols)}. Found: {reader.fieldnames}"
            )

        for row_idx, row in enumerate(reader, start=2):
            raw_cand = (row.get("candidate_id") or "").strip()
            raw_job = (row.get("job_id") or "").strip()
            raw_label = (row.get("relevance_label") or "").strip()
            notes = (row.get("annotation_notes") or "").strip()

            if not raw_cand or not raw_job:
                raise ValueError(f"Row {row_idx}: candidate_id and job_id are required.")

            cand_id = int(raw_cand)
            job_id = int(raw_job)

            if raw_label == "":
                unlabelled_count += 1
                continue

            try:
                label = int(raw_label)
            except ValueError as exc:
                raise ValueError(
                    f"Row {row_idx}: relevance_label must be 0, 1, or 2; got '{raw_label}'."
                ) from exc

            if label not in VALID_GRADED_LABELS:
                raise ValueError(
                    f"Row {row_idx}: relevance_label must be 0, 1, or 2; got {label}."
                )

            pair_key = (cand_id, job_id)
            if pair_key in seen_pairs:
                raise ValueError(
                    f"Row {row_idx}: duplicate (candidate_id={cand_id}, job_id={job_id}) entry."
                )
            seen_pairs.add(pair_key)

            labelled.append(
                LabelledPair(
                    candidate_id=cand_id,
                    job_id=job_id,
                    relevance_label=label,
                    annotation_notes=notes,
                )
            )

    return labelled, unlabelled_count


def compute_binary_metrics(
    y_true_binary: Sequence[int],
    y_scores: Sequence[float],
    threshold: float,
) -> Dict[str, float]:
    """Compute Precision, Recall, and F1-score at a fixed similarity score threshold."""
    if len(y_true_binary) != len(y_scores):
        raise ValueError("y_true_binary and y_scores must have equal length.")

    tp = fp = fn = tn = 0
    for truth, score in zip(y_true_binary, y_scores):
        pred = 1 if score >= threshold else 0
        if pred == 1 and truth == 1:
            tp += 1
        elif pred == 1 and truth == 0:
            fp += 1
        elif pred == 0 and truth == 1:
            fn += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0

    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
    }


def compute_dcg_at_k(relevances: Sequence[int], k: int) -> float:
    """Compute DCG@K using exponential gain (2^rel - 1) and log2(rank + 1) discount."""
    dcg = 0.0
    for idx, rel in enumerate(relevances[:k], start=1):
        dcg += ((2 ** rel) - 1) / math.log2(idx + 1)
    return dcg


def compute_ranking_metrics_for_job(
    ranked_items: Sequence[Tuple[int, float]],
    k: int,
    positive_min_label: int = 1,
) -> Dict[str, Optional[float]]:
    """
    Compute Precision@K, Recall@K, and NDCG@K for a single job.

    Parameters:
        ranked_items: Sequence of (graded_relevance_label, score) tuples.
        k: Cutoff rank.
        positive_min_label: Minimum graded label counted as positive for P@K and R@K.
    """
    if not ranked_items or k <= 0:
        return {"precision_at_k": None, "recall_at_k": None, "ndcg_at_k": None}

    sorted_items = sorted(ranked_items, key=lambda item: item[1], reverse=True)
    effective_k = min(k, len(sorted_items))
    top_k_rels = [rel for rel, _ in sorted_items[:effective_k]]
    all_rels = [rel for rel, _ in sorted_items]

    relevant_in_top_k = sum(1 for rel in top_k_rels if rel >= positive_min_label)
    total_relevant = sum(1 for rel in all_rels if rel >= positive_min_label)

    precision_at_k = relevant_in_top_k / effective_k
    recall_at_k = (relevant_in_top_k / total_relevant) if total_relevant > 0 else None

    dcg = compute_dcg_at_k(all_rels, effective_k)
    ideal_rels = sorted(all_rels, reverse=True)
    idcg = compute_dcg_at_k(ideal_rels, effective_k)
    ndcg_at_k = (dcg / idcg) if idcg > 0 else None

    return {
        "precision_at_k": precision_at_k,
        "recall_at_k": recall_at_k,
        "ndcg_at_k": ndcg_at_k,
    }


def evaluate_predictions(
    labelled_pairs: Sequence[LabelledPair],
    method_scores: Dict[str, Sequence[float]],
    threshold: float = 0.50,
    k: int = 5,
    positive_min_label: int = 1,
) -> Dict[str, Dict[str, Optional[float]]]:
    """
    Evaluate multiple matching methods on the exact same labelled pairs.
    """
    y_true_binary = [1 if p.relevance_label >= positive_min_label else 0 for p in labelled_pairs]
    results: Dict[str, Dict[str, Optional[float]]] = {}

    for method_name, scores in method_scores.items():
        binary_metrics = compute_binary_metrics(y_true_binary, scores, threshold=threshold)

        by_job: Dict[int, List[Tuple[int, float]]] = defaultdict(list)
        for pair, score in zip(labelled_pairs, scores):
            by_job[pair.job_id].append((pair.relevance_label, score))

        p_at_k_vals: List[float] = []
        r_at_k_vals: List[float] = []
        ndcg_at_k_vals: List[float] = []

        for job_items in by_job.values():
            job_metrics = compute_ranking_metrics_for_job(
                job_items, k=k, positive_min_label=positive_min_label
            )
            if job_metrics["precision_at_k"] is not None:
                p_at_k_vals.append(job_metrics["precision_at_k"])
            if job_metrics["recall_at_k"] is not None:
                r_at_k_vals.append(job_metrics["recall_at_k"])
            if job_metrics["ndcg_at_k"] is not None:
                ndcg_at_k_vals.append(job_metrics["ndcg_at_k"])

        results[method_name] = {
            "precision": binary_metrics["precision"],
            "recall": binary_metrics["recall"],
            "f1": binary_metrics["f1"],
            f"precision@{k}": round(sum(p_at_k_vals) / len(p_at_k_vals), 4) if p_at_k_vals else None,
            f"recall@{k}": round(sum(r_at_k_vals) / len(r_at_k_vals), 4) if r_at_k_vals else None,
            f"ndcg@{k}": round(sum(ndcg_at_k_vals) / len(ndcg_at_k_vals), 4) if ndcg_at_k_vals else None,
            "num_jobs": len(by_job),
            "num_pairs": len(labelled_pairs),
            "tp": binary_metrics["tp"],
            "fp": binary_metrics["fp"],
            "fn": binary_metrics["fn"],
            "tn": binary_metrics["tn"],
        }

    return results


def score_pairs_from_db(labelled_pairs: Sequence[LabelledPair]) -> Dict[str, List[float]]:
    """
    Loads Candidate and Job models read-only from PostgreSQL and computes
    TF-IDF, Semantic, and Hybrid scores for each labelled pair without DB writes.
    """
    db = SessionLocal()
    try:
        cand_ids = sorted({p.candidate_id for p in labelled_pairs})
        job_ids = sorted({p.job_id for p in labelled_pairs})

        candidates = {
            c.id: c
            for c in db.query(Candidate)
            .options(selectinload(Candidate.skills))
            .filter(Candidate.id.in_(cand_ids))
            .all()
        }
        jobs = {
            j.id: j
            for j in db.query(Job)
            .options(selectinload(Job.required_skills), selectinload(Job.preferred_skills))
            .filter(Job.id.in_(job_ids))
            .all()
        }

        missing_cands = [cid for cid in cand_ids if cid not in candidates]
        missing_jobs = [jid for jid in job_ids if jid not in jobs]
        if missing_cands or missing_jobs:
            raise ValueError(
                f"Missing database records for evaluation. "
                f"Missing candidate IDs: {missing_cands}; missing job IDs: {missing_jobs}."
            )

        tfidf = TFIDFMatcherService()
        semantic = SemanticMatcherService()
        skill_gap = SkillGapAnalysisService()
        hybrid = HybridMatcherService()

        tfidf_scores: List[float] = []
        semantic_scores: List[float] = []
        hybrid_scores: List[float] = []

        for pair in labelled_pairs:
            cand = candidates[pair.candidate_id]
            job = jobs[pair.job_id]
            res = hybrid.match_candidate_job(
                candidate=cand,
                job=job,
                tfidf_matcher=tfidf,
                semantic_matcher=semantic,
                skill_gap_service=skill_gap,
            )
            tfidf_scores.append(res["tfidf_score"])
            semantic_scores.append(res["semantic_score"])
            hybrid_scores.append(res["hybrid_score"])

        return {
            "TF-IDF Baseline": tfidf_scores,
            "Semantic Similarity (all-MiniLM-L6-v2)": semantic_scores,
            "Hybrid Matching (0.25/0.45/0.30)": hybrid_scores,
        }
    finally:
        db.close()


def format_markdown_table(results: Dict[str, Dict[str, Optional[float]]], k: int) -> str:
    """Render evaluation metrics as a Markdown table."""
    def fmt(val: Optional[float]) -> str:
        return f"{val:.4f}" if isinstance(val, float) else "N/A"

    lines = [
        f"| Method | Precision | Recall | F1-score | Precision@{k} | Recall@{k} | NDCG@{k} |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for method, m in results.items():
        lines.append(
            f"| {method} | {fmt(m['precision'])} | {fmt(m['recall'])} | {fmt(m['f1'])} | "
            f"{fmt(m[f'precision@{k}'])} | {fmt(m[f'recall@{k}'])} | {fmt(m[f'ndcg@{k}'])} |"
        )
    return "\n".join(lines)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate TF-IDF, Semantic, and Hybrid matching against manually labelled pairs."
    )
    default_csv = os.path.join(os.path.dirname(__file__), "relevance_labels.csv")
    parser.add_argument(
        "--labels",
        default=default_csv,
        help="Path to manually labelled CSV file (default: evaluation/relevance_labels.csv).",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.50,
        help="Binary relevance score threshold in [0.0, 1.0] (default: 0.50).",
    )
    parser.add_argument(
        "--positive-min-label",
        type=int,
        choices=[1, 2],
        default=1,
        help="Minimum graded label treated as positive for binary metrics, P@K, and R@K (default: 1).",
    )
    parser.add_argument(
        "--k",
        type=int,
        default=5,
        help="Cutoff K for Precision@K, Recall@K, and NDCG@K (default: 5).",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="Optional path to save measured evaluation metrics JSON.",
    )
    args = parser.parse_args(argv)

    if not (0.0 <= args.threshold <= 1.0):
        print("Error: --threshold must be between 0.0 and 1.0.", file=sys.stderr)
        return 2

    if not os.path.isfile(args.labels):
        template_path = os.path.join(os.path.dirname(__file__), "relevance_labels_template.csv")
        print(
            f"Manual evaluation labels file not found at '{args.labels}'.\n"
            f"Copy '{template_path}' to '{args.labels}', manually fill relevance_label (0, 1, or 2), "
            f"and re-run this script. No synthetic or fabricated metrics were computed."
        )
        return 0

    labelled_pairs, unlabelled_count = load_labelled_pairs(args.labels)
    if not labelled_pairs:
        print(
            f"Found 0 manually labelled pairs in '{args.labels}' ({unlabelled_count} unlabelled rows).\n"
            f"Please populate 'relevance_label' with 0 (Not relevant), 1 (Partially relevant), or 2 (Relevant) "
            f"and re-run. No synthetic or fabricated metrics were computed."
        )
        return 0

    method_scores = score_pairs_from_db(labelled_pairs)
    results = evaluate_predictions(
        labelled_pairs=labelled_pairs,
        method_scores=method_scores,
        threshold=args.threshold,
        k=args.k,
        positive_min_label=args.positive_min_label,
    )

    print(f"Evaluated {len(labelled_pairs)} manually labelled pairs ({unlabelled_count} unlabelled skipped).")
    print(f"Binary cutoff: score >= {args.threshold:.2f}, positive relevance_label >= {args.positive_min_label}.")
    print()
    print(format_markdown_table(results, k=args.k))

    if args.output_json:
        payload = {
            "labels_file": args.labels,
            "num_labelled_pairs": len(labelled_pairs),
            "unlabelled_rows_skipped": unlabelled_count,
            "threshold": args.threshold,
            "positive_min_label": args.positive_min_label,
            "k": args.k,
            "results": results,
        }
        with open(args.output_json, mode="w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        print(f"\nSaved JSON results to {args.output_json}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
