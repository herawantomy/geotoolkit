import pytest

from geotoolkit.datasets import make_dataset


@pytest.fixture(scope="session")
def ds():
    """The deterministic synthetic dataset (with planted errors)."""
    return make_dataset()
