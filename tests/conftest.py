import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")      # no windows pop up during the tests
os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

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


@pytest.fixture(autouse=True)
def flushed(monkeypatch):
    """Flushing is slow and matters only when the power goes, so tests just count the calls."""
    calls = []
    monkeypatch.setattr(os, "fsync", calls.append)
    return calls


@pytest.fixture(autouse=True)
def no_real_recycle_bin(monkeypatch):
    def refuse(path):
        raise AssertionError(f"a test tried to use the real Recycle Bin: {path}")

    monkeypatch.setattr("desktop_cleaner.recycle.send2trash", refuse)
