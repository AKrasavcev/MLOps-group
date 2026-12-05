"""Drift datasets (AGENTS.md §9): same contract as training data, right labels, no leakage."""
import copy
from pathlib import Path

import pandas as pd
import pytest

from captionguard.config import DRIFT_DIR
from captionguard.data.contracts import AI, HUMAN, check_processed
from captionguard.data.drift import DRIFT_SETS, run

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def drift(tmp_path_factory, params, processed_fixture):
    tmp = tmp_path_factory.mktemp("drift")
    processed_fixture["test"].to_parquet(tmp / "test.parquet", index=False)
    return run(FIXTURES, tmp / "test.parquet", tmp / "out", params)


def test_all_sets_present_and_valid(drift):
    assert set(drift) == set(DRIFT_SETS)
    for name, df in drift.items():
        assert check_processed(df) == [], name


@pytest.mark.parametrize(
    ("name", "label"), [("s2_msd", AI), ("s3_cc_train", AI), ("s3_cc_test", AI), ("s4_sdd", HUMAN)]
)
def test_labels(drift, name, label):
    assert set(drift[name]["label"]) == {label}


def test_s1_is_the_lpmc_test_split(drift, processed_fixture):
    pd.testing.assert_frame_equal(drift["s1_lpmc_test"], processed_fixture["test"])


def test_conceptcaps_train_has_no_test_ids(drift):
    raw_train = pd.read_parquet(FIXTURES / "conceptcaps" / "train.parquet")
    raw_test = pd.read_parquet(FIXTURES / "conceptcaps" / "test.parquet")
    assert set(raw_train["id"]) & set(raw_test["id"]), "fixture should contain leaked ids"
    assert not set(drift["s3_cc_train"]["item_id"]) & set(drift["s3_cc_test"]["item_id"])


def test_msd_never_uses_excluded_column(drift):
    raw = pd.read_parquet(FIXTURES / "msd" / "test.parquet")
    assert not set(drift["s2_msd"]["text"]) & set(raw["caption_attribute_prediction"].str.strip())


def test_msd_subsample_is_seeded(tmp_path, params, processed_fixture):
    p = copy.deepcopy(params)
    p["drift"]["msd_sample"] = 10
    processed_fixture["test"].to_parquet(tmp_path / "test.parquet", index=False)
    a = run(FIXTURES, tmp_path / "test.parquet", tmp_path / "a", p)["s2_msd"]
    b = run(FIXTURES, tmp_path / "test.parquet", tmp_path / "b", p)["s2_msd"]
    assert len(a) == 10
    pd.testing.assert_frame_equal(a, b)


@pytest.mark.skipif(not (DRIFT_DIR / "s3_cc_test.parquet").exists(), reason="real drift data not present")
def test_real_drift_data_passes_contract():
    for name in DRIFT_SETS:
        assert check_processed(pd.read_parquet(DRIFT_DIR / f"{name}.parquet")) == [], name
