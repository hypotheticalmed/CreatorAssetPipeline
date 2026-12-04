import os
from pathlib import Path
import pytest


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    """Tests never touch the real model cache and never inherit demo mode from another test."""
    monkeypatch.delenv("CAP_OFFLINE_DEMO", raising=False)
    from cap import models as md

    def cfg_dir():
        ws = os.environ.get("CAP_WORKSPACE")
        return (Path(ws) / "config") if ws else (tmp_path / "modelcache")
    monkeypatch.setattr(md, "config_dir", cfg_dir)
