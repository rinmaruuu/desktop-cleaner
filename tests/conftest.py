import pytest

from tests.world import World


@pytest.fixture
def world(tmp_path):
    return World(tmp_path / "world")


def pytest_addoption(parser):
    parser.addoption("--part", help="run one part of the tests, for example 2/6 (see run_tests.py)")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--part"):
        part, parts = map(int, config.getoption("--part").split("/"))
        items[:] = items[part - 1::parts]
