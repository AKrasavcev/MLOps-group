"""Set train.extra_sets in params.yaml in place, keeping comments and layout (used by retrain.yml).

  python -m captionguard.params_edit s4_sdd_train    # extra_sets: [s4_sdd_train]
  python -m captionguard.params_edit                 # extra_sets: []

Works on both forms YAML allows: `extra_sets: [a]` and the block list that `dvc exp run -S` writes.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

PARAMS = Path("params.yaml")
COMMENT_COLUMN = 38   # where the inline comments start in params.yaml
_LINE = re.compile(r"^(  extra_sets:)[ \t]*(\[[^\]\n]*\])?[ \t]*(#[^\n]*)?\n(?:[ \t]*\n)*(?:  - [^\n]*\n)*", re.M)


def set_extra_sets(text: str, sets: list[str]) -> str:
    def line(m: re.Match) -> str:
        value = f"{m[1]} [{', '.join(sets)}]"
        return (value.ljust(COMMENT_COLUMN - 1) + " " + m[3] if m[3] else value) + "\n"

    new, n = _LINE.subn(line, text)
    if n != 1:
        raise ValueError(f"expected one `  extra_sets:` line in params.yaml, found {n}")
    if yaml.safe_load(new)["train"]["extra_sets"] != sets:
        raise ValueError("train.extra_sets did not take the new value")
    return new


def main() -> None:
    sets = sys.argv[1:]
    PARAMS.write_text(set_extra_sets(PARAMS.read_text(), sets))
    print(f"train.extra_sets = {sets}")


if __name__ == "__main__":
    main()
