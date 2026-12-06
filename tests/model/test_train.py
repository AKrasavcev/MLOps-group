import copy

import pytest

from captionguard.train import grouped_split, load_training_data, subsample


def test_grouped_split_keeps_clips_together(processed_fixture):
    fit, val = grouped_split(processed_fixture["train"], 0.25, seed=0)
    assert not set(fit["item_id"]) & set(val["item_id"])
    assert len(fit) + len(val) == len(processed_fixture["train"])


def test_subsample_by_clip(processed_fixture):
    df = processed_fixture["train"]
    part = subsample(df, 0.5, seed=0)
    assert 0 < len(part) < len(df)
    assert part.groupby("item_id").size().equals(df[df["item_id"].isin(part["item_id"])].groupby("item_id").size())


@pytest.mark.parametrize("bad", [["s2_msd"], ["s3_cc_test"], ["s3_cc_train"], ["s4_sdd_test"]])
def test_only_s4_train_may_be_trained_on(params, bad):
    p = copy.deepcopy(params)
    p["train"]["extra_sets"] = bad
    with pytest.raises(SystemExit, match="extra_sets may only contain"):
        load_training_data(p)
