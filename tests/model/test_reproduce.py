from captionguard.reproduce import compare

BASE = {"f1_ai": 0.99, "fpr_human": 0.017, "roc_auc": 0.9997, "baseline_f1": 0.659}


def test_within_tolerance_passes():
    assert not any(line.startswith("FAIL") for line in compare(BASE, {**BASE, "f1_ai": 0.985}, 0.01))


def test_drift_or_missing_key_fails():
    assert compare(BASE, {**BASE, "f1_ai": 0.97}, 0.01)[0].startswith("FAIL")
    assert any(line.startswith("FAIL") for line in compare(BASE, {"f1_ai": 0.99}, 0.01))
