from pathlib import Path

import pytest
import yaml

from captionguard.params_edit import set_extra_sets

BLOCK = """train:
  val_fraction: 0.2                   # grouped by item_id, used to pick the threshold
  extra_sets:                         # S4 retrain only: [s4_sdd_train]

  - s4_sdd_train
threshold:
  max_val_fpr: 0.04
"""


@pytest.mark.parametrize("sets", [[], ["s4_sdd_train"]])
def test_repo_params(sets):
    text = Path("params.yaml").read_text()
    new = set_extra_sets(text, sets)
    assert yaml.safe_load(new)["train"]["extra_sets"] == sets
    assert len(new.splitlines()) == len(text.splitlines())   # only that one line changed


def test_block_list_written_by_dvc_exp():
    new = set_extra_sets(BLOCK, [])
    assert "  extra_sets: []                      # S4 retrain only: [s4_sdd_train]\nthreshold:" in new
    assert yaml.safe_load(new)["threshold"]["max_val_fpr"] == 0.04


def test_no_extra_sets_line():
    with pytest.raises(ValueError):
        set_extra_sets("train:\n  val_fraction: 0.2\n", [])
