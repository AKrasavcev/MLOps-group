"""Data contract tests (AGENTS.md §3, §11; NFR-09). Run on the committed fixture, and on the real
processed data too when it is present locally (after `dvc pull` / `dvc repro`)."""
from pathlib import Path

import pandas as pd
import pytest

from captionguard.config import MANIFEST_PATH, PROCESSED_DIR, load_manifest
from captionguard.data.contracts import (
    AI,
    COLUMNS,
    HUMAN,
    ContractError,
    check_manifest,
    check_processed,
    item_overlap,
    validate_split,
)
from captionguard.data.prepare import run
from captionguard.text import MIN_WORDS, count_words

FIXTURES = Path(__file__).parent / "fixtures"



def test_fixture_passes_contract(processed_fixture):
    validate_split(processed_fixture["train"], processed_fixture["test"])


@pytest.mark.parametrize("split", ["train", "test"])
def test_schema_and_min_length(processed_fixture, split):
    df = processed_fixture[split]
    assert list(df.columns) == COLUMNS
    assert df["n_words"].min() >= MIN_WORDS
    assert set(df["label"]) == {HUMAN, AI}


def test_no_item_overlap(processed_fixture):
    assert item_overlap(processed_fixture["train"], processed_fixture["test"]) == 0


@pytest.mark.parametrize("split", ["train", "test"])
def test_excluded_column_never_used(processed_fixture, split):
    raw = pd.read_parquet(FIXTURES / "lpmc" / f"{split}.parquet")
    excluded = set(raw["caption_attribute_prediction"].str.strip())
    df = processed_fixture[split]
    assert not set(df["text"]) & excluded
    assert not df["source"].str.contains("attribute").any()


@pytest.mark.parametrize("split", ["train", "test"])
def test_balanced_one_ai_caption_per_clip(processed_fixture, split):
    df = processed_fixture[split]
    assert df.groupby("item_id")["label"].sum().max() == 1  # at most one AI caption per clip
    counts = df["label"].value_counts()
    assert abs(counts[HUMAN] - counts[AI]) <= 0.1 * len(df)


def test_short_texts_dropped_not_kept(processed_fixture):
    raw = pd.read_parquet(FIXTURES / "lpmc" / "train.parquet")
    short_humans = raw.loc[raw["caption_ground_truth"].map(count_words) < MIN_WORDS, "ytid"]
    assert not short_humans.empty, "fixture should contain short human captions"
    df = processed_fixture["train"]
    kept = df[(df["label"] == HUMAN) & df["item_id"].isin(short_humans)]
    assert kept.empty


def test_prepare_is_deterministic(tmp_path, params, processed_fixture):
    again = run(FIXTURES / "lpmc", tmp_path, params)
    for split in ("train", "test"):
        pd.testing.assert_frame_equal(again[split], processed_fixture[split])


def test_contract_catches_violations(processed_fixture):
    df = processed_fixture["train"]
    short = df.copy()
    short.loc[short.index[0], ["text", "n_words"]] = ["too short", 2]
    assert any("fewer than" in e for e in check_processed(short))
    assert check_processed(df.drop(columns="source"))
    bad_label = df.assign(label=df["label"].replace(AI, 2))
    assert any("labels" in e for e in check_processed(bad_label))
    with pytest.raises(ContractError, match="both train and test"):
        validate_split(df, df)


def test_params_min_words_matches_api_rule(params):
    assert params["prepare"]["min_words"] == MIN_WORDS


def test_params_never_use_excluded_column(params):
    cols = [params["prepare"]["human_column"], *params["prepare"]["ai_columns"]]
    assert "caption_attribute_prediction" not in cols


def test_manifest_has_license_for_every_dataset():
    manifest = load_manifest(MANIFEST_PATH)
    assert check_manifest(manifest) == []
    assert {"lpmc", "msd", "conceptcaps", "song_describer"} <= set(manifest["datasets"])


def test_manifest_check_catches_missing_license():
    manifest = {"datasets": {"x": {"hf_id": "a/b", "url": "u", "revision": "0" * 40, "role": "r", "files": {}}}}
    errors = check_manifest(manifest)
    assert "x: missing license" in errors


@pytest.mark.skipif(not (PROCESSED_DIR / "train.parquet").exists(), reason="real processed data not present")
def test_real_processed_data_passes_contract():
    train = pd.read_parquet(Path(PROCESSED_DIR) / "train.parquet")
    test = pd.read_parquet(Path(PROCESSED_DIR) / "test.parquet")
    validate_split(train, test)
