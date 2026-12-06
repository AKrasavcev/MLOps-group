from pathlib import Path

import pytest

from captionguard.config import load_params
from captionguard.data.prepare import run

FIXTURES = Path(__file__).parent / "data" / "fixtures"


@pytest.fixture(scope="session")
def params() -> dict:
    return load_params()


@pytest.fixture(scope="session")
def processed_fixture(tmp_path_factory, params) -> dict:
    """prepare run on the committed raw LP-MC sample (CI has no DVC remote access)."""
    out = tmp_path_factory.mktemp("processed")
    return run(FIXTURES / "lpmc", out, params)
