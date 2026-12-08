import pytest

from acil_dispatch.network import synthetic_grid


@pytest.fixture(scope="session")
def grid():
    return synthetic_grid(rows=10, cols=10, spacing_m=150, seed=3)
