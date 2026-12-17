import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shadowops.sim.exchange import build_world  # noqa: E402
from shadowops.skills.loader import load_skills  # noqa: E402
from shadowops.tools.registry import ToolRegistry  # noqa: E402


@pytest.fixture(scope="session")
def world():
    return build_world(7)


@pytest.fixture(scope="session")
def skills():
    return load_skills()


@pytest.fixture()
def reg(world):
    return ToolRegistry(world.db)
