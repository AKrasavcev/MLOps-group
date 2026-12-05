import numpy as np
import pytest

from captionguard.metrics import binary_metrics, fpr, length_bucket, threshold_for_fpr, threshold_max_f1_under_fpr


def test_fpr_counts_only_humans():
    assert fpr([0, 0, 0, 0, 1], [1, 0, 0, 0, 0]) == pytest.approx(0.25)


def test_binary_metrics_perfect():
    m = binary_metrics([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9], 0.5)
    assert m["f1_ai"] == 1.0 and m["fpr_human"] == 0.0 and m["roc_auc"] == 1.0


@pytest.mark.parametrize("threshold_fn", [threshold_for_fpr, threshold_max_f1_under_fpr])
def test_thresholds_respect_fpr_cap(threshold_fn):
    rng = np.random.default_rng(0)
    y = np.array([0] * 500 + [1] * 500)
    p = np.concatenate([rng.beta(2, 5, 500), rng.beta(5, 2, 500)])  # overlapping classes
    t = threshold_fn(y, p, 0.05)
    assert fpr(y, (p >= t).astype(int)) <= 0.05


def test_max_f1_threshold_does_not_spend_whole_fpr_budget():
    # separable data: the best threshold flags no human at all, though 10 % would be allowed
    y = np.array([0] * 10 + [1] * 10)
    p = np.array([0.05 * i for i in range(10)] + [0.9] * 10)
    t = threshold_max_f1_under_fpr(y, p, 0.10)
    assert fpr(y, (p >= t).astype(int)) == 0.0


@pytest.mark.parametrize(("n", "bucket"), [(15, "15_29"), (29, "15_29"), (30, "30_49"), (50, "50_plus"), (3, "short")])
def test_length_bucket(n, bucket):
    assert length_bucket(n) == bucket
