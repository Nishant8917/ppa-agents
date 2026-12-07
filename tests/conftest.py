import pytest

from ppa import config


@pytest.fixture(autouse=True)
def tmp_data_dir(tmp_path, monkeypatch):
    """Every test gets its own empty data/ so nothing touches real deal folders."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    return tmp_path / "data"
