import shutil
import sqlite3
from datetime import date
import sys
from pathlib import Path

import pytest

from monbeaujardin.core import parcel_store

ROOT = Path(__file__).resolve().parent.parent       # racine du dépôt
TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
pytest_plugins = ["nicegui.testing.user_plugin"]


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    """Copie jetable de la base d'exemple + config et sauvegardes isolées."""
    dst = tmp_path / "dbgarden.db"
    # Jeu de test figé (ancienne base d'exemple) : les tests vérifient ses chiffres. La vraie `dbgarden.db`
    # évolue avec les saisies : elle ne doit jamais servir de fixture.
    shutil.copy(TESTS_DIR / "data" / "dbgarden_test.db", dst)
    con = sqlite3.connect(dst)          # même conversion qu'au démarrage de l'application
    con.row_factory = sqlite3.Row
    parcel_store.migrate(con, date.today().year)
    con.commit()
    con.close()
    from monbeaujardin.core import config
    from monbeaujardin.logic import marche
    from monbeaujardin.logic import rnm
    from monbeaujardin.core import store
    from monbeaujardin.logic import plants_reference, variety_images
    monkeypatch.setenv("DBGARDEN_NO_SAMPLE", "1")      # jamais de repli sur la base livrée
    monkeypatch.setattr(store, "BACKUP_DIR", tmp_path / "backups")
    monkeypatch.setattr(store, "DATABASE_IMPORT_DIR", tmp_path / "imports")      # bases importées / restaurées
    monkeypatch.setattr(config, "CONFIG_FILE", tmp_path / "config.json")
    monkeypatch.setattr(marche, "MAP_FILE", tmp_path / "rnm_mapping.json")   # jamais les vrais fichiers
    monkeypatch.setattr(marche, "SNAPSHOT_FILE", tmp_path / "rnm_derniere_recherche.json")
    monkeypatch.setattr(variety_images, "MAPPING_FILE", tmp_path / "variety_images.json")
    image_dir = tmp_path / "illustrations_potager"
    image_dir.mkdir()
    monkeypatch.setattr(variety_images, "IMAGE_DIR", image_dir)
    plants_reference_copy = tmp_path / "plants_de_reference.json"        # le calendrier est modifiable depuis l'UI
    shutil.copy(plants_reference.PATH, plants_reference_copy)
    monkeypatch.setattr(plants_reference, "PATH", plants_reference_copy)
    plants_reference.load.cache_clear()
    config.save({**config.DEFAULTS, "db_path": str(dst)})
    yield dst
    plants_reference.load.cache_clear()
