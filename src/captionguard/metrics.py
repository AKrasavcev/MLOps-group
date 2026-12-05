"""Metric helpers shared by train (threshold choice) and evaluate (metrics.json)."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score

LEN_BUCKETS = ((15, 29, "15_29"), (30, 49, "30_49"), (50, None, "50_plus"))


def fpr(y_true, y_pred) -> float:
    """False-positive rate on human text: share of human (0) rows predicted ai (1)."""
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    humans = y_true == 0
    return float(y_pred[humans].mean()) if humans.any() else float("nan")


def binary_metrics(y_true, p_ai, threshold: float) -> dict[str, float]:
    y_true, p_ai = np.asarray(y_true), np.asarray(p_ai)
    y_pred = (p_ai >= threshold).astype(int)
    out = {
        "f1_ai": float(f1_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "precision_ai": float(precision_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "recall_ai": float(recall_score(y_true, y_pred, pos_label=1, zero_division=0)),
        "fpr_human": fpr(y_true, y_pred),
        "accuracy": float((y_pred == y_true).mean()),
    }
    if len(set(y_true)) == 2:
        out["roc_auc"] = float(roc_auc_score(y_true, p_ai))
    return out


def threshold_for_fpr(y_true, p_ai, max_fpr: float) -> float:
    """Lowest threshold whose FPR on human rows is <= max_fpr (lowest -> best recall under the cap)."""
    y_true, p_ai = np.asarray(y_true), np.asarray(p_ai)
    human_scores = np.sort(p_ai[y_true == 0])[::-1]
    allowed = int(np.floor(max_fpr * len(human_scores)))  # humans we may flag
    if allowed >= len(human_scores):
        return 0.0
    # threshold just above the (allowed+1)-th highest human score
    return float(np.nextafter(human_scores[allowed], 1.0))


def threshold_max_f1_under_fpr(y_true, p_ai, max_fpr: float) -> float:
    """Best-F1 threshold among those with FPR(human) <= max_fpr. Taking the lowest allowed threshold instead
    spends the whole FPR budget on validation and overshoots on test (LP-MC test FPR 0.081 vs 0.017)."""
    y_true, p_ai = np.asarray(y_true), np.asarray(p_ai)
    best_t, best_f1 = None, -1.0
    for t in np.unique(np.round(p_ai, 6)):
        y_pred = (p_ai >= t).astype(int)
        if fpr(y_true, y_pred) <= max_fpr:
            f1 = f1_score(y_true, y_pred, zero_division=0)
            if f1 > best_f1:
                best_t, best_f1 = float(t), f1
    return best_t if best_t is not None else threshold_for_fpr(y_true, p_ai, max_fpr)


def threshold_max_f1(y_true, p_ai) -> float:
    """Threshold with the best F1 (used for the baseline, to give it its best shot)."""
    candidates = np.unique(np.round(np.asarray(p_ai), 6))
    scores = [f1_score(y_true, (np.asarray(p_ai) >= t).astype(int), zero_division=0) for t in candidates]
    return float(candidates[int(np.argmax(scores))])


def length_bucket(n_words: int) -> str:
    for low, high, name in LEN_BUCKETS:
        if n_words >= low and (high is None or n_words <= high):
            return name
    return "short"
