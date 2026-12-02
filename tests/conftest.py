from pathlib import Path

import pytest

ALZ_CACHE = Path(__file__).resolve().parents[1] / "data" / "cache" / "MONDO_0004975"


@pytest.fixture
def alz_cache():
    if not (ALZ_CACHE / "opentargets.json").exists():
        pytest.skip(f"Alzheimer cache not found at {ALZ_CACHE}")
    return ALZ_CACHE
