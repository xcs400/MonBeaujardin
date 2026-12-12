import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
pytest_plugins = ["nicegui.testing.user_plugin"]


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    """Copie jetable de la base d'exemple + config et sauvegardes isolées."""
    dst = tmp_path / "qrop.db"
    shutil.copy(ROOT / "qrop.db", dst)
    import config
    import marche
    import rnm
    import store
    monkeypatch.setenv("QROP_NO_SAMPLE", "1")      # jamais de repli sur la base livrée
    monkeypatch.setattr(store, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(marche, "MAP_FILE", tmp_path / "rnm_mapping.json")   # jamais les vrais fichiers
    monkeypatch.setattr(rnm, "CACHE_DIR", tmp_path / "rnm_cache")
    config.save({**config.DEFAULTS, "db_path": str(dst)})
    return dst
