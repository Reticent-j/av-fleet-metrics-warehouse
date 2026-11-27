from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from fleetmetrics import warehouse
from fleetmetrics.simulate import SimConfig, write_raw

# Small but complete world: 8 weeks; the injected fault starts in week 3 so the final
# 28-day window is fully post-fault.
SMALL = replace(SimConfig(), n_weeks=8, fault_start_week=3)


@pytest.fixture(scope="session")
def raw_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("raw")
    write_raw(d, SMALL)
    return d


@pytest.fixture(scope="session")
def truth(raw_dir: Path) -> dict:
    return json.loads((raw_dir / "truth.json").read_text())


@pytest.fixture(scope="session")
def con(raw_dir: Path):
    c = warehouse.build(":memory:", raw_dir)
    yield c
    c.close()
