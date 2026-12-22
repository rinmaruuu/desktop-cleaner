import pytest

from tests.world import World


@pytest.fixture
def world(tmp_path):
    return World(tmp_path / "world")
