import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent)]


@pytest.fixture(autouse=True)
def private_folder(tmp_path, monkeypatch):
    """Tests never touch real saved data, and never use the network."""
    monkeypatch.setenv("EQUITIES_DATA_DIR", str(tmp_path))

    def blocked(*a, **k):
        raise AssertionError("a test tried to use the network")
    monkeypatch.setattr("socket.socket.connect", blocked)
    return tmp_path
