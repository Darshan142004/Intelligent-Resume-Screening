import csv
import math
import pytest
from evaluation.evaluate_matching import (
    LabelledPair,
    compute_binary_metrics,
    compute_ranking_metrics_for_job,
    evaluate_predictions,
    load_labelled_pairs,
    main as eval_main,
)


def test_load_unlabelled_template_returns_zero_labelled(tmp_path):
    csv_path = tmp_path / "template.csv"
    csv_path.write_text(
        "candidate_id,job_id,relevance_label,annotation_notes\n"
        "4,2,,\n"
        "5,2,,\n",
        encoding="utf-8",
    )
    pairs, unlabelled = load_labelled_pairs(str(csv_path))
    assert pairs == []
    assert unlabelled == 2


def test_load_labelled_pairs_validates_graded_labels(tmp_path):
    csv_path = tmp_path / "bad_labels.csv"
    csv_path.write_text(
        "candidate_id,job_id,relevance_label,annotation_notes\n"
        "4,2,3,out of range\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="must be 0, 1, or 2"):
        load_labelled_pairs(str(csv_path))


def test_binary_metrics_exact_calculation():
    y_true = [1, 1, 0, 0]
    y_scores = [0.80, 0.40, 0.60, 0.20]
    # At threshold 0.50 -> preds = [1, 0, 1, 0] -> TP=1, FP=1, FN=1, TN=1
    m = compute_binary_metrics(y_true, y_scores, threshold=0.50)
    assert m["precision"] == 0.5
    assert m["recall"] == 0.5
    assert m["f1"] == 0.5
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 1, 1, 1)


def test_ranking_metrics_exact_calculation():
    # Ordered by score descending: rels = [2, 0, 1]
    items = [(0, 0.60), (2, 0.90), (1, 0.30)]
    metrics = compute_ranking_metrics_for_job(items, k=2, positive_min_label=1)
    # Top-2 rels: [2, 0] -> 1 relevant out of 2 -> P@2 = 0.5, total relevant = 2 -> R@2 = 0.5
    assert metrics["precision_at_k"] == 0.5
    assert metrics["recall_at_k"] == 0.5

    # DCG@2 = (2^2 - 1)/log2(2) + (2^0 - 1)/log2(3) = 3.0
    # Ideal top-2 = [2, 1] -> IDCG@2 = 3.0 + 1.0/log2(3)
    expected_ndcg = 3.0 / (3.0 + 1.0 / math.log2(3))
    assert pytest.approx(metrics["ndcg_at_k"], rel=1e-6) == expected_ndcg


def test_evaluate_predictions_compares_same_pairs():
    pairs = [
        LabelledPair(1, 10, 2),
        LabelledPair(2, 10, 1),
        LabelledPair(3, 10, 0),
    ]
    method_scores = {
        "Method A": [0.9, 0.6, 0.2],
        "Method B": [0.2, 0.3, 0.8],
    }
    res = evaluate_predictions(pairs, method_scores, threshold=0.50, k=2, positive_min_label=1)
    assert res["Method A"]["precision"] == 1.0
    assert res["Method A"]["recall"] == 1.0
    assert res["Method A"]["ndcg@2"] == 1.0
    assert res["Method B"]["precision"] == 0.0
    assert res["Method B"]["recall"] == 0.0


def test_main_exits_cleanly_on_unlabelled_template(capsys):
    import os
    template_path = os.path.join(
        os.path.dirname(os.path.dirname(__file__)),
        "evaluation",
        "relevance_labels_template.csv",
    )
    exit_code = eval_main(["--labels", template_path])
    assert exit_code == 0
    captured = capsys.readouterr().out
    assert "0 manually labelled pairs" in captured
    assert "No synthetic or fabricated metrics" in captured
