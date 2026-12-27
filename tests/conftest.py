import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture(scope="session")
def raw():
    from twin.data_gen import generate
    return generate(7, None, verbose=False)


@pytest.fixture(scope="session")
def data(raw):
    from twin.io import clean
    return clean({k: v for k, v in raw.items() if k != "truth"})[0]


@pytest.fixture(scope="session")
def twin(data):
    from twin.build import build_twin
    return build_twin(data, "2025-10-01")
